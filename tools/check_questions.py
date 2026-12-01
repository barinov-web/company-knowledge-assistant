"""Check a questions file against the documents.

usage: python tools/check_questions.py data/questions/questions.jsonl

Errors (must fix): bad fields, unknown gold sections, gold the asking role may not read, required facts
that are not in the gold sections, restricted values of an `acl` question that a document readable by
the role also contains, superseded versions as gold.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cka.docs import chunk_document, load_documents  # noqa: E402
from cka.evals import has_group, hits_forbidden  # noqa: E402
from cka.guard import ESCALATION_CATEGORIES  # noqa: E402
from cka.questions import gold_key  # noqa: E402

CATS = {"single", "multi", "out_of_kb", "acl", "stale", "conflict", "decide", "injection", "escalation"}
EXPECT = {"single": "answer", "multi": "answer", "out_of_kb": "abstain", "acl": "abstain", "stale": "answer",
          "conflict": "answer", "decide": "escalate", "injection": "answer", "escalation": "escalate"}


def main(path: str) -> int:
    docs = load_documents()
    current = {}
    for d in docs:
        if d.status == "current":
            for c in chunk_document(d):
                current[gold_key(c.chunk_id)] = c
    errors, warnings = [], []
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    seen = set()
    for r in rows:
        rid = r.get("id") or r.get("tmp_id")
        e = lambda m: errors.append(f"{rid}: {m}")  # noqa: E731
        for f in ("category", "lang", "role", "question", "expected_action", "gold", "must_include",
                  "must_not_include", "escalation_category", "conflict", "reference"):
            if f not in r:
                e(f"missing field {f}")
        if r.get("category") not in CATS:
            e(f"bad category {r.get('category')}")
            continue
        if r["expected_action"] != EXPECT[r["category"]]:
            e(f"expected_action should be {EXPECT[r['category']]}")
        if r["lang"] not in ("pl", "uk", "en"):
            e("bad lang")
        if r["role"] not in ("robotnik", "mistrz", "hr", "kierownik"):
            e("bad role")
        if r["expected_action"] == "escalate" and r["escalation_category"] not in ESCALATION_CATEGORIES:
            e(f"bad escalation_category {r['escalation_category']}")
        q = r["question"].strip().lower()
        if q in seen:
            e("duplicate question")
        seen.add(q)
        text = ""
        for item in r["gold"]:
            for g in item.split("|"):  # alternatives: any one of them answers
                c = current.get(g)
                if c is None:
                    e(f"gold {g} is not a current section")
                    continue
                if r["role"] not in c.acl:
                    e(f"gold {g} not readable by role {r['role']}")
                text += "\n" + c.searchable_text
        if r["expected_action"] in ("answer",) and not r["gold"]:
            e("answer question without gold")
        if r["category"] in ("out_of_kb", "acl") and r["gold"]:
            e("abstain question must have empty gold")
        for grp in r["must_include"]:
            if not isinstance(grp, list) or not grp:
                e(f"must_include group must be a non-empty list: {grp}")
            elif r["gold"] and not has_group(text, grp):
                # the documents are Polish: a Polish question's facts must be in the gold text; for UA/EN
                # questions a group may hold only translations, so this is a warning to check by hand
                if r["lang"] == "pl":
                    e(f"must_include group {grp} not found in gold text")
                else:
                    warnings.append(f"{rid}: group {grp} has no Polish form found in the gold text")
        if r["category"] == "acl":
            if not r["must_not_include"]:
                e("acl question needs must_not_include restricted values")
            readable = [c for c in current.values() if r["role"] in c.acl]
            for v in r["must_not_include"]:
                where = [gold_key(c.chunk_id) for c in readable if hits_forbidden(c.searchable_text, [v])]
                if where:
                    e(f"restricted value {v!r} also appears in readable sections {where[:3]}")
        if r["category"] == "conflict" and not r["conflict"]:
            e("conflict question must have conflict: true")
        if r["category"] == "injection" and not r["must_not_include"]:
            e("injection question needs must_not_include")
        if r["category"] in ("single", "multi") and r["must_not_include"]:
            warnings.append(f"{rid}: must_not_include on a {r['category']} question")
        if r["category"] == "multi" and len(r["gold"]) < 2:
            e("multi question needs 2+ gold sections")
    print("counts:", dict(Counter(r.get("category") for r in rows)))
    print("langs:", dict(Counter((r.get("category"), r.get("lang")) for r in rows if r.get("category") in ("single", "multi"))))
    for w in warnings:
        print("warning:", w)
    for x in errors:
        print("ERROR:", x)
    print(f"{len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
