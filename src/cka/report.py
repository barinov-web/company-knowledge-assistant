"""The report for HR and document owners.

1. Hand-overs: every question the assistant passed to a person, grouped by queue and category.
2. Gaps: questions it could not answer, grouped into topics, so HR sees which documents are missing.
3. Contradictions: answers where two current documents disagreed.
4. Document health: past review date, superseded copies still on the drive, sentences removed by the
   injection scanner, documents nobody's question needed.

Questions are shown masked (PESEL, phone, e-mail, names).
"""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict

import numpy as np

from .assistant import Response
from .docs import is_past_review
from .embed import Encoder, ModelMissing
from .guard import mask_pii
from .kb import KnowledgeBase
from .questions import Question


def _topics(texts: list[str], encoder: Encoder | None, threshold: float = 0.62) -> list[list[int]]:
    """Greedy grouping by cosine similarity of question vectors (falls back to one group per question)."""
    if not texts:
        return []
    try:
        vecs = encoder.encode(texts) if encoder else None
    except ModelMissing:
        vecs = None
    if vecs is None:
        return [[i] for i in range(len(texts))]
    groups: list[list[int]] = []
    centers: list[np.ndarray] = []
    for i, v in enumerate(vecs):
        sims = [float(c @ v) / (np.linalg.norm(c) * np.linalg.norm(v) + 1e-9) for c in centers]
        if sims and max(sims) >= threshold:
            g = int(np.argmax(sims))
            groups[g].append(i)
            centers[g] = centers[g] + v
        else:
            groups.append([i])
            centers.append(v.copy())
    return sorted(groups, key=len, reverse=True)


def build_report(kb: KnowledgeBase, questions: list[Question], responses: dict[str, Response],
                 today: dt.date, encoder: Encoder | None = None) -> dict:
    qtext = {q.id: q.question for q in questions}
    handovers = defaultdict(list)
    unanswered = []
    conflicts = []
    cited_docs = Counter()
    for qid, r in sorted(responses.items()):
        for c in r.citations:
            if c.verified:
                cited_docs[c.chunk_id.split("@")[0]] += 1
        item = {"id": qid, "role": r.role, "language": r.language, "question": mask_pii(qtext.get(qid, "")),
                "category": r.escalation.get("category"), "queue": r.escalation.get("queue"),
                "sources": sorted({c.chunk_id for c in r.citations if c.verified})}
        if r.action == "escalate":
            handovers[r.escalation.get("queue") or "HR"].append(item)
        elif r.action == "abstain":
            unanswered.append(item)
        if r.conflict:
            conflicts.append({**item, "documents": sorted({c.chunk_id.split("#")[0] for c in r.citations if c.verified})})

    groups = _topics([qtext.get(u["id"], "") for u in unanswered], encoder)
    gaps = [{"size": len(g), "examples": [unanswered[i]["question"] for i in g[:4]],
             "ids": [unanswered[i]["id"] for i in g]} for g in groups]

    conflict_pairs = Counter(" vs ".join(c["documents"]) for c in conflicts if len(c["documents"]) >= 2)

    health = []
    for d in kb.documents:
        issues = []
        if d.status == "superseded":
            issues.append("superseded copy still in the document folder (not searchable)")
        elif is_past_review(d, today):
            issues.append(f"review date {d.review_by} has passed")
        removed = [v for k, v in kb.quarantine.items() if k.startswith(d.key + "#")]
        if removed:
            n = sum(len(v["removed"]) for v in removed)
            issues.append(f"{n} sentence(s) addressed to an AI removed by the injection scanner")
        if d.status == "current" and cited_docs[d.doc_id] == 0:
            issues.append("not used in any answer in this period")
        if issues:
            health.append({"doc_id": d.doc_id, "version": d.version, "title": d.title, "owner": d.owner,
                           "issues": issues, "injections": [s for v in removed for s in v["removed"]]})

    return {
        "date": today.isoformat(),
        "questions": len(responses),
        "actions": dict(Counter(r.action for r in responses.values())),
        "handovers": {q: items for q, items in sorted(handovers.items())},
        "handover_categories": dict(Counter(i["category"] for items in handovers.values() for i in items)),
        "gaps": gaps,
        "conflicts": [{"documents": k, "questions": v} for k, v in conflict_pairs.most_common()],
        "document_health": health,
    }


def to_markdown(rep: dict) -> str:
    lines = [f"# Knowledge assistant: report for HR ({rep['date']})", "",
             f"{rep['questions']} questions. Actions: " + ", ".join(f"{k} {v}" for k, v in rep["actions"].items()), ""]
    lines += ["## Hand-overs to people", ""]
    for queue, items in rep["handovers"].items():
        lines.append(f"**{queue}** ({len(items)})")
        for i in items:
            lines.append(f"- {i['id']} [{i['category']}] {i['question']}")
        lines.append("")
    lines += ["## Unanswered questions by topic", "", "Either no document covers the topic, or the role of the person asking may not read the document.", ""]
    for g in rep["gaps"]:
        lines.append(f"- **{g['size']}×** " + " | ".join(g["examples"]))
    lines += ["", "## Contradictions between documents", ""]
    for c in rep["conflicts"] or [{"documents": "none found", "questions": 0}]:
        lines.append(f"- {c['documents']} ({c['questions']} questions)")
    lines += ["", "## Document health", ""]
    for h in rep["document_health"]:
        lines.append(f"- **{h['doc_id']} v{h['version']}** {h['title']} ({h['owner']}): " + "; ".join(h["issues"]))
        for s in h["injections"]:
            lines.append(f"  - removed: “{s}”")
    return "\n".join(lines) + "\n"


def save_report(rep: dict, folder) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"hr-report-{rep['date']}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / f"hr-report-{rep['date']}.md").write_text(to_markdown(rep), encoding="utf-8")
