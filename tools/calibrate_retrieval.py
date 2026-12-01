"""Calibration only: compare search settings on the 48 calibration questions and look at the scores that
could serve as the "I don't know" gate. Needs the models (pip install -e ".[local]"); new reranker
scores are added to the cache. Writes results/evals/calib-retrieval-configs.json.

usage: python tools/calibrate_retrieval.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cka import kb as K  # noqa: E402
from cka.guard import detect_language  # noqa: E402
from cka.questions import gold_key, load_questions  # noqa: E402

CONFIGS = {
    "dense": dict(mode="dense"),
    "hybrid (all languages)": dict(mode="hybrid", kw="all"),
    "hybrid (keywords only for Polish)": dict(mode="hybrid", kw="pl"),
    "hybrid + rerank (all languages)": dict(mode="hybrid_rerank", kw="all"),
    "hybrid + rerank (keywords only for Polish)": dict(mode="hybrid_rerank", kw="pl"),
    "dense + rerank": dict(mode="dense_rerank"),
}


def main():
    kb = K.default(live_models=True)
    qs = load_questions(split="calib")
    out = {}
    for name, cfg in CONFIGS.items():
        rows = []
        for q in qs:
            kw = cfg.get("kw", "all") == "all" or detect_language(q.question) == "pl"
            hits = kb.index.search(q.question, q.role, mode=cfg["mode"], k=5, pool=20, keywords=kw)
            top = [gold_key(h.chunk.chunk_id) for h in hits]
            gold = [set(g.split("|")) for g in q.gold]
            rec = sum(bool(g & set(top)) for g in gold) / len(gold) if gold else None
            rows.append({"id": q.id, "lang": q.lang, "category": q.category, "expected": q.expected_action,
                         "recall": rec, "top_score": round(hits[0].score, 4) if hits else 0,
                         "top_dense": round(hits[0].parts.get("dense", 0), 4) if hits else 0})
        with_gold = [r for r in rows if r["recall"] is not None]
        by_lang = {}
        for lg in ("pl", "uk", "en"):
            v = [r["recall"] for r in with_gold if r["lang"] == lg]
            by_lang[lg] = round(100 * sum(v) / len(v), 1) if v else None
        out[name] = {"recall@5": round(100 * sum(r["recall"] for r in with_gold) / len(with_gold), 1),
                     "by_lang": by_lang, "rows": rows}
        print(f"{name:45s} recall@5 {out[name]['recall@5']}%  {by_lang}")
    kb.index.encoder.save()
    kb.index.reranker.save()
    (ROOT / "results" / "evals" / "calib-retrieval-configs.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
