"""Run the assistant over the test questions and save everything needed to replay the run.

results/runs/<run>/<question id>.json holds the raw model output and usage (what ReplayBrain reads)
plus the final response after the code checks. results/runs/<run>/run.json holds the setup.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import RESULTS_DIR
from .assistant import PROMPT_VERSION, Response, ask
from .brain import Brain, BrainError, ReplayBrain
from .kb import KnowledgeBase
from .questions import Question


class RecordingBrain(Brain):
    """Wraps a brain and keeps the raw output of each call, keyed by question id."""

    def __init__(self, inner: Brain):
        self.inner = inner
        self.name = getattr(inner, "source_brain", inner.name)
        self.model = inner.model
        self.records: dict[str, dict] = {}

    def complete_json(self, system, user, schema, key=None):
        raw, usage = self.inner.complete_json(system, user, schema, key=key)
        self.records[key] = {"raw": raw, "usage": {"input_tokens": usage.input_tokens,
                                                    "output_tokens": usage.output_tokens,
                                                    "cost_usd": usage.cost_usd, "latency_s": usage.latency_s}}
        return raw, usage


def run_questions(kb: KnowledgeBase, questions: list[Question], brain: Brain, run: str, *,
                  settings: dict, workers: int = 1, out_dir: Path | None = None,
                  resume: bool = True) -> list[Response]:
    out = (out_dir or RESULTS_DIR / "runs") / run
    out.mkdir(parents=True, exist_ok=True)
    r = settings.get("retrieval", {})
    routes = settings.get("escalation", {})
    rec = RecordingBrain(brain)

    def one(q: Question) -> Response | None:
        path = out / f"{q.id}.json"
        if resume and path.exists() and not isinstance(brain, ReplayBrain):
            return _load(path)
        try:
            resp = ask(q.question, q.role, brain=rec, index=kb.index, question_id=q.id,
                       mode=r.get("mode", "dense"), top_k=r.get("top_k", 5), pool=r.get("pool", 20),
                       min_score=r.get("min_rerank_score", 0.0), routes=routes)
        except BrainError as e:
            print(f"  {q.id}: model error: {e}")
            return None
        saved = rec.records.get(q.id, {"raw": None, "usage": {}})
        path.write_text(json.dumps({**saved, "response": resp.to_dict()}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        return resp

    t0 = time.monotonic()
    if workers > 1:
        with ThreadPoolExecutor(workers) as ex:
            responses = list(ex.map(one, questions))
    else:
        responses = [one(q) for q in questions]
    meta = {"run": run, "brain": rec.name, "model": rec.model, "prompt": PROMPT_VERSION,
            "retrieval": r, "n": len(questions), "wall_s": round(time.monotonic() - t0, 1)}
    meta_path = out / "run.json"
    if not (isinstance(brain, ReplayBrain) and meta_path.exists()):
        meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return [x for x in responses if x is not None]


def _load(path: Path) -> Response:
    from .assistant import Citation
    d = json.loads(path.read_text(encoding="utf-8"))["response"]
    d["citations"] = [Citation(**c) for c in d.get("citations", [])]
    return Response(**d)


def load_run(run: str, base: Path | None = None) -> dict[str, Response]:
    folder = (base or RESULTS_DIR / "runs") / run
    return {p.stem: _load(p) for p in sorted(folder.glob("*.json")) if p.name != "run.json"}
