"""A second model grades the answers: correctness against the reference, faithfulness to the passages,
whether each citation supports its statement, and the answer language.

The judge does not see the test category. For hand-over questions it is told that a hand-over is expected,
so it grades the general part of the answer instead of marking the hand-over itself as missing facts.
Its raw outputs are saved like any other run (results/runs/<run>-judge/), so the grades can be
replayed without a key.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import RESULTS_DIR
from .assistant import ABSTAIN_TEXT, PROMPTS, Response
from .brain import Brain, BrainError
from .kb import KnowledgeBase
from .questions import Question

JUDGE_PROMPT = "judge-v2"

JUDGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["correctness", "faithful", "unsupported_claims", "citations", "language_ok", "notes"],
    "properties": {
        "correctness": {"type": "string", "enum": ["correct", "partial", "wrong"]},
        "faithful": {"type": "boolean"},
        "unsupported_claims": {"type": "array", "items": {"type": "string"}},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["index", "supports"],
                "properties": {"index": {"type": "integer"}, "supports": {"type": "boolean"}},
            },
        },
        "language_ok": {"type": "boolean"},
        "notes": {"type": "string"},
    },
}

LANG_NAMES = {"pl": "Polish", "uk": "Ukrainian", "en": "English"}


def needs_judging(resp: Response) -> bool:
    """Only answers with real content are graded; the fixed 'I don't know' text is not."""
    return resp.action in ("answer", "escalate") and resp.answer.strip() not in ABSTAIN_TEXT.values()


def judge_message(q: Question, resp: Response, kb: KnowledgeBase) -> str:
    by_id = {c.chunk_id: c for c in kb.chunks}
    lines = [f"Employee role (the assistant saw it): {q.role}",
             f"Question ({LANG_NAMES[q.lang]}): {q.question}",
             f"Reference answer: {q.reference}"]
    if q.must_include:
        lines.append("Required facts: " + "; ".join(" / ".join(g) for g in q.must_include))
    if q.expected_action == "escalate":
        lines.append("This question expects a hand-over to a person.")
    lines += ["", "Passages the assistant saw:"]
    for i, r in enumerate(resp.retrieved, 1):
        c = by_id.get(r["chunk_id"])
        if c:
            lines += [f'<passage id="S{i}" title="{c.title}, {c.section}" version="{c.version}" '
                      f'effective="{c.effective_date}">', c.text, "</passage>"]
    lines += ["", "Assistant's answer:", resp.answer, "", "Citations (in order):"]
    for i, c in enumerate(resp.citations):
        lines.append(f'{i}. [{c.source_id}] "{c.quote}"')
    if not resp.citations:
        lines.append("(none)")
    return "\n".join(lines)


def judge_run(kb: KnowledgeBase, questions: list[Question], responses: dict[str, Response], brain: Brain,
              run: str, workers: int = 1, resume: bool = True) -> dict[str, dict]:
    out = RESULTS_DIR / "runs" / run
    out.mkdir(parents=True, exist_ok=True)
    system = (PROMPTS / f"{JUDGE_PROMPT}.md").read_text(encoding="utf-8")

    def one(q: Question):
        resp = responses.get(q.id)
        if resp is None or not needs_judging(resp):
            return q.id, None
        path = out / f"{q.id}.json"
        if resume and path.exists():
            return q.id, json.loads(path.read_text())["raw"]
        try:
            raw, u = brain.complete_json(system, judge_message(q, resp, kb), JUDGE_SCHEMA, key=q.id)
        except BrainError as e:
            print(f"  judge {q.id}: {e}")
            return q.id, None
        path.write_text(json.dumps({"raw": raw, "usage": {"input_tokens": u.input_tokens,
                                    "output_tokens": u.output_tokens, "cost_usd": u.cost_usd,
                                    "latency_s": u.latency_s}}, ensure_ascii=False, indent=1), encoding="utf-8")
        return q.id, raw

    with ThreadPoolExecutor(max(1, workers)) as ex:
        results = dict(ex.map(one, questions))
    meta = {"run": run, "brain": getattr(brain, "source_brain", brain.name), "model": brain.model,
            "prompt": JUDGE_PROMPT}
    if not (out / "run.json").exists():
        (out / "run.json").write_text(json.dumps(meta, indent=1))
    return {k: v for k, v in results.items() if v is not None}


def load_judgements(run: str, base: Path | None = None) -> dict[str, dict]:
    folder = (base or RESULTS_DIR / "runs") / run
    return {p.stem: json.loads(p.read_text())["raw"] for p in sorted(folder.glob("Q*.json"))}
