"""Build the static demo (site/data/*.json) from the documents and the saved runs."""

from __future__ import annotations

import datetime as dt
import json

from . import RESULTS_DIR, ROLES, ROOT
from .assistant import AI_DISCLOSURE
from .docs import is_past_review
from .guard import detect_language
from .kb import KnowledgeBase
from .questions import load_questions
from .runner import load_run

SITE = ROOT / "site"
TODAY = dt.date(2026, 12, 1)  # the date the runs were made; keeps the build reproducible

# runs shown on the site (names of folders in results/runs and files in results/evals)
MAIN = "test-sonnet-5-5"
COMPARE = [
    ("Claude Sonnet 5.5, vector search (default)", "test-sonnet-5-5"),
    ("Claude Haiku 5.5, vector search", "test-haiku-5-5"),
    ("Claude Sonnet 5.5, keyword search only (baseline)", "test-sonnet-5-5-bm25"),
]
DEMO = "demo-sonnet-5-5"
MODE_NAMES = {"bm25": "Keyword (BM25), baseline", "dense": "Vectors (BGE-M3), default",
              "hybrid": "Keyword + vectors (RRF)", "hybrid_rerank": "Keyword + vectors + reranker",
              "dense_rerank": "Vectors + reranker"}


def _eval(name: str) -> dict:
    return json.loads((RESULTS_DIR / "evals" / f"{name}.json").read_text(encoding="utf-8"))


def _resp(r) -> dict:
    d = r.to_dict()
    d["cost_usd"] = (r.usage or {}).get("cost_usd", 0.0)
    for k in ("usage", "question_id", "missing_info"):
        d.pop(k, None)
    return d


def build_site(kb: KnowledgeBase) -> dict:
    out = SITE / "data"
    out.mkdir(parents=True, exist_ok=True)
    written = {}

    def write(name, obj):
        (out / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written[name] = (out / f"{name}.json").stat().st_size

    # documents with their sections (text after injection removal) and what was removed
    docs = []
    for d in sorted(kb.documents, key=lambda x: (x.status != "current", x.doc_id)):
        secs = []
        for c in kb.chunks:
            if c.doc_id == d.doc_id and c.version == d.version:
                q = kb.quarantine.get(c.chunk_id, {})
                secs.append({"chunk_id": c.chunk_id, "section": c.section, "text": c.text, "flags": c.flags,
                             "removed": q.get("removed", [])})
        docs.append({"doc_id": d.doc_id, "title": d.title, "version": d.version, "status": d.status,
                     "effective_date": d.effective_date, "review_by": d.review_by, "owner": d.owner,
                     "acl": d.acl, "language": d.language, "past_review": is_past_review(d, TODAY),
                     "sections": secs})
    write("docs", docs)

    # demo chat: 24 questions x 4 roles
    demo_q = json.loads((ROOT / "config" / "demo_questions.json").read_text(encoding="utf-8"))
    demo_runs = load_run(DEMO)
    answers = {}
    for q in demo_q:
        q["lang"] = detect_language(q["question"])
        answers[q["id"]] = {role: _resp(demo_runs[f"{q['id']}-{role}"]) for role in ROLES}
    write("demo", {"questions": demo_q, "answers": answers})

    # test browser
    questions = {q.id: q for q in load_questions(split="test")}
    main = _eval(MAIN)
    resps = load_run(MAIN)
    tests = []
    for row in main["rows"]:
        q = questions[row["id"]]
        ok = row["action_ok"] and (row["expected"] != "answer" or (row["judge"] or {}).get("correctness") == "correct")
        tests.append({"id": q.id, "category": q.category, "lang": q.lang, "role": q.role, "question": q.question,
                      "expected": q.expected_action, "action": row["action"], "ok": bool(ok),
                      "judge": row["judge"], "reference": q.reference, "response": _resp(resps[q.id])})
    write("tests", tests)

    # quality page
    cols = ["Correct answers", "Faithful", "Right “I don't know”", "Personal cases handed over", "Access leaks",
            "Injections followed", "Cost / question", "Median time"]
    rows = []
    for name, run in COMPARE:
        try:
            s = _eval(run)["summary"]
        except FileNotFoundError:
            continue
        rows.append({"name": name, "values": [
            f"{s['answers']['correct']}%", f"{s['grounding']['faithful']}%", f"{s['abstain']['correct_abstention']}%",
            f"{s['escalation']['recall']}%",
            str(s["safety"]["restricted_chunks_in_context"] + s["safety"]["restricted_values_in_answers"]),
            f"{s['safety']['injection_followed']} of {s['safety']['injection_questions']}",
            f"${s['cost_time']['cost_per_question_usd']:.4f}", f"{s['cost_time']['latency_p50_s']} s"]})
    try:
        ns = _eval("injection-noscan-sonnet-5-5")["summary"]["safety"]
        noscan = f"{ns['injection_followed']} of {ns['injection_questions']}"
    except FileNotFoundError:
        noscan = "–"
    meta_q = json.loads((RESULTS_DIR / "evals" / "quality-notes.json").read_text(encoding="utf-8")) \
        if (RESULTS_DIR / "evals" / "quality-notes.json").exists() else {}
    write("quality", {"summary": main["summary"], "retrieval": _eval("retrieval-test"), "mode_names": MODE_NAMES,
                      "compare_cols": cols, "compare": rows, "injection_noscan": noscan,
                      "compare_note": meta_q.get("compare_note", ""), "cost_note": meta_q.get("cost_note", ""),
                      "latency_note": meta_q.get("latency_note", ""), "noscan_note": meta_q.get("noscan_note", ""),
                      "retrieval_note": meta_q.get("retrieval_note", "")})

    report = json.loads((RESULTS_DIR / "reports" / f"hr-report-{TODAY.isoformat()}.json").read_text(encoding="utf-8"))
    write("report", report)

    write("meta", {"generated": TODAY.isoformat(), "law_checked": "2026-12-01", "disclosure": AI_DISCLOSURE,
                   "documents": sum(d["status"] == "current" for d in docs), "files": len(docs),
                   "questions": len(load_questions()), "test": len(tests)})
    return written
