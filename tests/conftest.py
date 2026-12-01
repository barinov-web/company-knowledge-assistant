import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FIXTURES = ROOT / "tests" / "fixtures" / "docs"


class FakeEncoder:
    """Bag-of-words hashing vectors: deterministic, no model."""

    def encode(self, texts):
        from cka.index import tokenize
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in tokenize(t):
                out[i, zlib.crc32(tok.encode()) % 64] += 1
            n = np.linalg.norm(out[i])
            if n:
                out[i] /= n
        return out


class FakeReranker:
    def __init__(self, fixed=None):
        self.fixed = fixed

    def score(self, question, texts):
        from cka.index import tokenize
        q = set(tokenize(question))
        return [self.fixed if self.fixed is not None else len(q & set(tokenize(t))) / (len(q) or 1) for t in texts]


@pytest.fixture
def kb():
    from cka import kb as kbmod
    return kbmod.build(FIXTURES, encoder=FakeEncoder(), reranker=FakeReranker())


class FakeBrain:
    """Returns a fixed JSON answer and records what it was sent."""
    name = "fake"
    model = "fake"

    def __init__(self, raw=None):
        self.raw = raw
        self.calls = []

    def complete_json(self, system, user, schema, key=None):
        from cka.brain import Usage
        self.calls.append(user)
        return self.raw, Usage(100, 20, 0.001, 0.5)


def answer(text, quote, source="S1", action="answer", category="none", conflict=False):
    return {"action": action, "answer": text, "citations": [{"source_id": source, "quote": quote}] if quote else [],
            "escalation": {"category": category, "reason": ""}, "conflict": conflict, "missing_info": ""}
