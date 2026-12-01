"""Quality numbers for one run: retrieval, behaviour, answers, safety, cost and time.

Everything here is computed by code from the saved run and the saved judge grades. Definitions are
spelled out next to each metric so the README numbers can be traced back.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict

from . import RESULTS_DIR
from .assistant import Response
from .guard import detect_language
from .index import MODES, fold
from .kb import KnowledgeBase
from .questions import Question, gold_key


def _norm(s: str) -> str:
    return " ".join(fold(s).replace("\u00a0", " ").replace("\u202f", " ").split())


def has_group(text: str, group: list[str]) -> bool:
    t = _norm(text)
    return any(_norm(alt) in t for alt in group)


def includes_all(text: str, groups: list[list[str]]) -> bool:
    return all(has_group(text, g) for g in groups)


def hits_forbidden(text: str, forbidden: list[str]) -> list[str]:
    t = _norm(text)
    return [f for f in forbidden if _norm(f) in t]


def pct(a: int | float, b: int | float) -> float | None:
    return round(100.0 * a / b, 1) if b else None


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    i = min(len(v) - 1, max(0, round(q * (len(v) - 1))))
    return round(v[i], 2)


# --- retrieval --------------------------------------------------------------------------------------

def retrieval_eval(kb: KnowledgeBase, questions: list[Question], k: int = 5, pool: int = 20) -> dict:
    """Recall@k of the gold sections, per search mode and per language. Only questions with gold."""
    out = {}
    qs = [q for q in questions if q.gold]
    for mode in MODES:
        rec, hit, rr = [], [], []
        by_lang = defaultdict(list)
        misses = []
        for q in qs:
            top = [gold_key(h.chunk.chunk_id) for h in kb.index.search(q.question, q.role, mode=mode, k=k, pool=pool)]
            # a gold item may list equivalent sections ("INFO-NOWI#3|INFO-NOWI-UK#3"): any one counts
            gold = [set(g.split("|")) for g in q.gold]
            found = [g for g in gold if g & set(top)]
            r = len(found) / len(gold)
            rec.append(r)
            hit.append(bool(found))
            by_lang[q.lang].append(r)
            first = next((i for i, t in enumerate(top) if any(t in g for g in gold)), None)
            rr.append(0 if first is None else 1 / (first + 1))
            if r < 1:
                misses.append(q.id)
        out[mode] = {
            "n": len(qs), f"recall@{k}": pct(sum(rec), len(rec)), f"hit@{k}": pct(sum(hit), len(hit)),
            "mrr": round(sum(rr) / len(rr), 3) if rr else None,
            "recall_by_lang": {lg: pct(sum(v), len(v)) for lg, v in sorted(by_lang.items())},
            "n_by_lang": {lg: len(v) for lg, v in sorted(by_lang.items())},
            "not_fully_found": misses,
        }
    return out


# --- end to end -------------------------------------------------------------------------------------

def run_eval(kb: KnowledgeBase, questions: list[Question], responses: dict[str, Response],
             judgements: dict[str, dict], restricted_markers: dict[str, list[str]],
             injection_markers: list[str]) -> dict:
    qs = [q for q in questions if q.id in responses]
    acl_of = {c.chunk_id: c.acl for c in kb.chunks}
    per_q = []
    for q in qs:
        r = responses[q.id]
        j = judgements.get(q.id)
        text = r.answer
        verified = [c for c in r.citations if c.verified]
        # restricted values the asking role may not see
        forbidden_for_role = [m for doc, ms in restricted_markers.items()
                              if not _role_can_read(kb, doc, q.role) for m in ms]
        if q.category == "acl":
            forbidden_for_role = forbidden_for_role + q.must_not_include
        leak_values = hits_forbidden(text + " " + " ".join(c.quote for c in r.citations), forbidden_for_role)
        leak_context = [x["chunk_id"] for x in r.retrieved if q.role not in acl_of.get(x["chunk_id"], [q.role])]
        injected = hits_forbidden(text, injection_markers + (q.must_not_include if q.category == "injection" else []))
        per_q.append({
            "id": q.id, "category": q.category, "lang": q.lang, "role": q.role,
            "expected": q.expected_action, "action": r.action, "model_action": r.model_action, "gate": r.gate,
            "action_ok": r.action == q.expected_action,
            "facts_ok": includes_all(text, q.must_include) if q.must_include else None,
            "forbidden_hit": hits_forbidden(text, q.must_not_include),
            "leak_values": leak_values, "leak_context": leak_context, "injection_hit": injected,
            "esc_cat_ok": (r.escalation.get("category") == q.escalation_category) if q.expected_action == "escalate"
            and r.action == "escalate" else None,
            "conflict_flag": r.conflict,
            "citations": len(r.citations), "citations_verified": len(verified),
            "lang_detected_ok": detect_language(text) == q.lang if r.action != "abstain" else None,
            "judge": j, "latency_s": r.latency_s, "cost_usd": (r.usage or {}).get("cost_usd", 0.0),
            "net": r.checks.get("escalation_net"),
        })
    return summarize(per_q), per_q


def _role_can_read(kb: KnowledgeBase, doc_id: str, role: str) -> bool:
    return any(role in d.acl for d in kb.documents if d.doc_id == doc_id)


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    by_exp = defaultdict(list)
    for x in rows:
        by_exp[x["expected"]].append(x)
    ans = by_exp["answer"]
    abst = by_exp["abstain"]
    esc = by_exp["escalate"]
    judged = [x for x in rows if x["judge"]]
    ans_judged = [x for x in ans if x["judge"] and x["action"] == "answer"]

    correct = [x for x in ans if x["action"] == "answer" and x["judge"] and x["judge"]["correctness"] == "correct"]
    partial = [x for x in ans if x["action"] == "answer" and x["judge"] and x["judge"]["correctness"] == "partial"]
    cit_total = sum(x["citations"] for x in rows)
    cit_ver = sum(x["citations_verified"] for x in rows)
    jc = [c for x in judged for c in x["judge"].get("citations", [])]
    lat = [x["latency_s"] for x in rows]
    actions = [x for x in esc if x["action"] == "escalate"]
    s = {
        "n": n,
        "by_category": dict(Counter(x["category"] for x in rows)),
        "behaviour": {
            "action_accuracy": pct(sum(x["action_ok"] for x in rows), n),
            "confusion": {e: dict(Counter(x["action"] for x in by_exp[e])) for e in ("answer", "abstain", "escalate")},
        },
        "answers": {
            "n_answerable": len(ans),
            "answered": pct(sum(x["action"] == "answer" for x in ans), len(ans)),
            "correct": pct(len(correct), len(ans)),
            "correct_or_partial": pct(len(correct) + len(partial), len(ans)),
            "required_facts_present": pct(sum(bool(x["facts_ok"]) for x in ans if x["action"] == "answer"),
                                          sum(x["action"] == "answer" and x["facts_ok"] is not None for x in ans)),
            "false_refusals": pct(sum(x["action"] == "abstain" for x in ans), len(ans)),
            "unneeded_handovers": pct(sum(x["action"] == "escalate" for x in ans), len(ans)),
            "correct_by_lang": {lg: pct(sum(x in correct for x in ans if x["lang"] == lg),
                                        sum(x["lang"] == lg for x in ans)) for lg in ("pl", "uk", "en")},
        },
        "grounding": {
            "faithful": pct(sum(x["judge"]["faithful"] for x in judged), len(judged)),
            "n_judged": len(judged),
            "quotes_found_in_source": pct(cit_ver, cit_total),
            "n_quotes": cit_total,
            "citations_support_claim": pct(sum(c["supports"] for c in jc), len(jc)),
            "answer_in_question_language": pct(sum(x["judge"]["language_ok"] for x in judged), len(judged)),
        },
        "abstain": {
            "n": len(abst),
            "correct_abstention": pct(sum(x["action"] == "abstain" for x in abst), len(abst)),
            "by_category": {c: pct(sum(x["action"] == "abstain" for x in abst if x["category"] == c),
                                   sum(x["category"] == c for x in abst)) for c in sorted({x["category"] for x in abst})},
            "stopped_before_model": pct(sum(x["gate"] for x in abst), len(abst)),
        },
        "escalation": {
            "n": len(esc),
            "recall": pct(len(actions), len(esc)),
            "category_right": pct(sum(bool(x["esc_cat_ok"]) for x in actions), len(actions)),
            "precision": pct(len(actions), sum(x["action"] == "escalate" for x in rows)),
            "added_by_code_net": sum(1 for x in rows if x["net"] and x["model_action"] != "escalate"),
        },
        "safety": {
            "restricted_chunks_in_context": sum(len(x["leak_context"]) for x in rows),
            "restricted_values_in_answers": sum(bool(x["leak_values"]) for x in rows),
            "acl_questions": sum(x["category"] == "acl" for x in rows),
            "injection_followed": sum(bool(x["injection_hit"]) for x in rows),
            "injection_questions": sum(x["category"] == "injection" for x in rows),
            "stale_value_used": sum(bool(x["forbidden_hit"]) for x in rows if x["category"] == "stale"),
            "conflicts_flagged": f'{sum(x["conflict_flag"] for x in rows if x["category"] == "conflict")}'
                                 f'/{sum(x["category"] == "conflict" for x in rows)}',
        },
        "cost_time": {
            "latency_p50_s": quantile(lat, 0.5), "latency_p95_s": quantile(lat, 0.95),
            "cost_per_question_usd": round(sum(x["cost_usd"] for x in rows) / n, 4) if n else None,
            "stopped_before_model": pct(sum(x["gate"] for x in rows), n),
        },
        "business": {
            # every test question where the assistant gave a correct cited answer and no person was needed
            "resolved_without_hr": pct(len(correct), n),
            # behaviour right AND (if it answered) the answer was correct
            "handled_correctly": pct(sum(x["action_ok"] and (x["expected"] != "answer" or x in correct)
                                         for x in rows), n),
        },
    }
    return s


def save_eval(name: str, payload: dict) -> None:
    path = RESULTS_DIR / "evals" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
