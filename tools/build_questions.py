"""Merge the question parts written by the agents into data/questions/questions.jsonl.

- The Polish and Ukrainian newcomer guides say the same thing, so a gold section in one of them is
  written as an alternative pair: "INFO-NOWI#3|INFO-NOWI-UK#3" (finding either counts).
- Ids Q001..Q200 are given in a shuffled order (seed 2026), so ids do not reveal the category.
- A quarter of every category goes to the calibration split (same seed); the rest is the held-out test.

usage: python tools/build_questions.py data/questions/parts/a.jsonl data/questions/parts/b.jsonl ...
"""

from __future__ import annotations

import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "questions" / "questions.jsonl"
FIELDS = ["id", "split", "category", "lang", "role", "question", "expected_action", "gold", "must_include",
          "must_not_include", "escalation_category", "conflict", "reference"]


def pair(g: str) -> str:
    m = re.fullmatch(r"INFO-NOWI(-UK)?#(\d+)", g)
    return f"INFO-NOWI#{m.group(2)}|INFO-NOWI-UK#{m.group(2)}" if m else g


def main(paths: list[str]) -> None:
    rows = []
    for p in paths:
        rows += [json.loads(line) for line in Path(p).read_text(encoding="utf-8").splitlines() if line.strip()]
    for r in rows:
        gold = []
        for g in r["gold"]:
            g = pair(g)
            if g not in gold and not any(g in x.split("|") for x in gold):
                gold.append(g)
        r["gold"] = gold
    rng = random.Random(2026)
    rng.shuffle(rows)
    by_cat = defaultdict(list)
    for i, r in enumerate(rows, 1):
        r["id"] = f"Q{i:03d}"
        by_cat[r["category"]].append(r)
    for cat, rs in by_cat.items():
        k = round(len(rs) / 4)
        calib = set(x["id"] for x in random.Random(f"2026-{cat}").sample(rs, k))
        for r in rs:
            r["split"] = "calib" if r["id"] in calib else "test"
    OUT.write_text("".join(json.dumps({f: r.get(f) for f in FIELDS}, ensure_ascii=False) + "\n" for r in rows),
                   encoding="utf-8")
    n_cal = sum(r["split"] == "calib" for r in rows)
    print(f"{len(rows)} questions -> {OUT.relative_to(ROOT)} ({n_cal} calib, {len(rows) - n_cal} test)")


if __name__ == "__main__":
    main(sys.argv[1:])
