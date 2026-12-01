"""The question-answering pipeline.

    question + role
      -> language, escalation safety net (code)
      -> search among the chunks this role may read (default: BGE-M3 vectors; BM25, hybrid and
         reranker modes are measured too, ADR 0003)
      -> optional gate for the rerank modes: weak best match -> "I don't know", no model call (off by default)
      -> model answers from the top chunks, as JSON, with quotes
      -> checks in code: every quote must be in its chunk; an answer with no checked quote
         becomes "I don't know"; safety-net topics always go to a person
      -> response + masked log entry (+ ticket when a person is needed)
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from .brain import Brain, Usage
from .guard import ESCALATION_CATEGORIES, detect_language, escalation_net, mask_pii
from .index import Hit, Index

PROMPTS = Path(__file__).parent / "prompts"
PROMPT_VERSION = "answer-v2"

AI_DISCLOSURE = {
    "pl": "Rozmawiasz z asystentem AI. Odpowiada tylko na podstawie dokumentów firmy i może się mylić. "
          "W sprawach indywidualnych decyduje człowiek z działu kadr. Nie wpisuj danych o zdrowiu ani numeru PESEL.",
    "uk": "Ви спілкуєтеся з асистентом зі штучним інтелектом. Він відповідає лише на основі документів "
          "компанії й може помилятися. В індивідуальних питаннях рішення ухвалює працівник відділу кадрів. "
          "Не пишіть дані про здоров'я чи номер PESEL.",
    "en": "You are talking to an AI assistant. It answers only from company documents and can make mistakes. "
          "Individual cases are decided by a person in HR. Please do not type health details or your PESEL number.",
}

ABSTAIN_TEXT = {
    "pl": "Nie znalazłem odpowiedzi w dokumentach firmy. Mogę przekazać pytanie do działu kadr.",
    "uk": "Я не знайшов відповіді в документах компанії. Можу передати питання до відділу кадрів.",
    "en": "I could not find this in the company documents. I can pass the question to HR.",
}

ESCALATE_SUFFIX = {
    "pl": "Twoją sprawę przekazuję do: {queue}.",
    "uk": "Ваше питання передаю: {queue}.",
    "en": "I am passing your case to: {queue}.",
}

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["action", "answer", "citations", "escalation", "conflict", "missing_info"],
    "properties": {
        "action": {"type": "string", "enum": ["answer", "abstain", "escalate"]},
        "answer": {"type": "string"},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source_id", "quote"],
                "properties": {"source_id": {"type": "string"}, "quote": {"type": "string"}},
            },
        },
        "escalation": {
            "type": "object",
            "additionalProperties": False,
            "required": ["category", "reason"],
            "properties": {
                "category": {"type": "string", "enum": ["none", *ESCALATION_CATEGORIES]},
                "reason": {"type": "string"},
            },
        },
        "conflict": {"type": "boolean"},
        "missing_info": {"type": "string"},
    },
}


@dataclass
class Citation:
    source_id: str
    chunk_id: str
    quote: str
    verified: bool
    label: str = ""


@dataclass
class Response:
    question_id: str | None
    role: str
    language: str
    action: str                      # answer | abstain | escalate
    answer: str
    citations: list[Citation] = field(default_factory=list)
    escalation: dict = field(default_factory=lambda: {"category": "none", "reason": "", "queue": ""})
    conflict: bool = False
    missing_info: str = ""
    retrieved: list[dict] = field(default_factory=list)  # chunk ids and scores given to the model
    gate: bool = False               # True = stopped before the model (weak match)
    checks: dict = field(default_factory=dict)  # what the code changed and why
    usage: dict = field(default_factory=dict)
    latency_s: float = 0.0
    model_action: str = ""           # what the model chose before the code checks

    def to_dict(self) -> dict:
        return asdict(self)


@lru_cache(maxsize=4)
def system_prompt(version: str = PROMPT_VERSION) -> str:
    return (PROMPTS / f"{version}.md").read_text(encoding="utf-8")


def build_user_message(question: str, language: str, role: str, hits: list[Hit]) -> str:
    lines = [f"Employee role: {role}", f"Question language: {language}", f"Question: {question}", "", "Sources:"]
    for i, h in enumerate(hits, 1):
        c = h.chunk
        lines.append(
            f'<source id="S{i}" document="{c.title}" section="{c.section}" version="{c.version}" '
            f'effective="{c.effective_date}">'
        )
        lines.append(c.text)
        lines.append("</source>")
    return "\n".join(lines)


_WS = re.compile(r"\s+")
_QUOTES = str.maketrans({"„": '"', "”": '"', "“": '"', "«": '"', "»": '"', "’": "'", "‘": "'", "–": "-", "—": "-"})


def _norm(s: str) -> str:
    s = s.translate(_QUOTES).replace("**", "").replace("*", "")
    return _WS.sub(" ", s).strip().strip(" .,;:").lower()


def quote_in_text(quote: str, text: str) -> bool:
    q = _norm(quote)
    return len(q) >= 8 and q in _norm(text)


def queue_for(category: str, routes: dict) -> str:
    return routes.get(category, "HR")


def ask(question: str, role: str, *, brain: Brain, index: Index, question_id: str | None = None,
        mode: str = "dense", top_k: int = 5, pool: int = 20, min_score: float = 0.0,
        routes: dict | None = None, extra_queries: list[str] | None = None) -> Response:
    t0 = time.monotonic()
    routes = routes or {}
    lang = detect_language(question)
    net = escalation_net(question)
    hits = index.search(question, role, mode=mode, k=top_k, pool=pool, extra_queries=extra_queries)
    best = hits[0].score if hits else 0.0
    retrieved = [{"chunk_id": h.chunk.chunk_id, **{k: round(v, 4) for k, v in h.parts.items()}} for h in hits]

    resp = Response(question_id, role, lang, "abstain", "", retrieved=retrieved)

    gate_applies = min_score > 0 and mode.endswith("_rerank") and "rerank" in (hits[0].parts if hits else {"rerank": 0})
    if not hits or (gate_applies and best < min_score):
        resp.gate = True
        resp.model_action = "-"
        resp.checks["gate"] = f"best match {best:.3f} < {min_score}"
        _finish_abstain(resp, routes, reason="no relevant document found")
        if net:
            _force_escalation(resp, net, routes, "safety net (code)")
        resp.latency_s = round(time.monotonic() - t0, 3)
        return resp

    raw, usage = brain.complete_json(system_prompt(), build_user_message(question, lang, role, hits), SCHEMA,
                                     key=question_id)
    resp.usage = {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                  "cost_usd": usage.cost_usd, "model_latency_s": round(usage.latency_s, 3)}
    resp.model_action = raw.get("action", "abstain")
    resp.action = resp.model_action
    resp.answer = (raw.get("answer") or "").strip()
    resp.conflict = bool(raw.get("conflict"))
    resp.missing_info = raw.get("missing_info", "")

    by_id = {f"S{i}": h.chunk for i, h in enumerate(hits, 1)}
    unverified = 0
    for c in raw.get("citations") or []:
        chunk = by_id.get(c.get("source_id", ""))
        ok = chunk is not None and quote_in_text(c.get("quote", ""), f"{chunk.section}\n{chunk.text}")
        unverified += not ok
        resp.citations.append(Citation(c.get("source_id", ""), chunk.chunk_id if chunk else "", c.get("quote", ""),
                                       ok, chunk.citation_label() if chunk else ""))
    if unverified:
        resp.checks["unverified_quotes"] = unverified
    verified = [c for c in resp.citations if c.verified]

    esc = raw.get("escalation") or {}
    if resp.action == "escalate":
        cat = esc.get("category") if esc.get("category") in ESCALATION_CATEGORIES else "other"
        resp.escalation = {"category": cat, "reason": esc.get("reason", ""), "queue": queue_for(cat, routes)}
    elif resp.action == "answer" and not verified:
        resp.checks["no_verified_quote"] = "answer without a checked quote turned into 'I don't know'"
        _finish_abstain(resp, routes, reason="no checked quote")
    elif resp.action == "abstain":
        _finish_abstain(resp, routes, reason=resp.missing_info or "model found no answer", keep_text=True)

    if net and resp.action != "escalate":
        _force_escalation(resp, net, routes, "safety net (code)")
    if resp.conflict:
        resp.checks["conflict_ticket"] = queue_for("document_conflict", routes)
    resp.latency_s = round(time.monotonic() - t0, 3)
    return resp


def _finish_abstain(resp: Response, routes: dict, reason: str, keep_text: bool = False) -> None:
    resp.action = "abstain"
    if not keep_text or not resp.answer:
        resp.answer = ABSTAIN_TEXT[resp.language]
    resp.citations = [c for c in resp.citations if c.verified] if keep_text else []
    resp.escalation = {"category": "none", "reason": reason, "queue": queue_for("no_answer", routes)}


def _force_escalation(resp: Response, category: str, routes: dict, why: str) -> None:
    queue = queue_for(category, routes)
    resp.checks["escalation_net"] = f"{category} -> {queue} ({why})"
    resp.action = "escalate"
    resp.escalation = {"category": category, "reason": why, "queue": queue}
    suffix = ESCALATE_SUFFIX[resp.language].format(queue=queue)
    if suffix not in resp.answer:
        resp.answer = (resp.answer + " " + suffix).strip()


def log_entry(resp: Response, question: str) -> dict:
    """What is written to the question log: masked question, no answer text, no quotes."""
    return {
        "question_id": resp.question_id, "role": resp.role, "language": resp.language,
        "question_masked": mask_pii(question), "action": resp.action,
        "escalation": resp.escalation.get("category"), "sources": [c.chunk_id for c in resp.citations if c.verified],
        "gate": resp.gate, "latency_s": resp.latency_s,
    }
