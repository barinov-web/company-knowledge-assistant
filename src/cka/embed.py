"""Embeddings (BGE-M3) and reranking (bge-reranker-v2-m3) with a cache on disk.

The models are large (about 2.2 GB each), so their results for the document base and for every question
in the test set are stored in `data/index/`. The tests, CI, the evals and the demo read the cache and
need no model. A new question (`cka ask "..."`) is encoded live if `pip install -e ".[local]"` was run;
without it the assistant falls back to keyword search only and says so.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from . import INDEX_DIR

EMBED_MODEL = "BAAI/bge-m3"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"


def text_key(text: str) -> str:
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:16]


class ModelMissing(RuntimeError):
    pass


class _Store:
    """A dict of key -> vector, saved as one .npz file (keys + float16 matrix)."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, np.ndarray] = {}
        if path.exists():
            z = np.load(path, allow_pickle=False)
            for k, v in zip(z["keys"], z["vecs"]):
                self.data[str(k)] = v.astype(np.float32)
        self.dirty = False

    def get(self, key):
        return self.data.get(key)

    def put(self, key, vec):
        self.data[key] = np.asarray(vec, dtype=np.float32)
        self.dirty = True

    def save(self):
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        keys = sorted(self.data)
        vecs = np.stack([self.data[k] for k in keys]).astype(np.float16)
        np.savez_compressed(self.path, keys=np.array(keys), vecs=vecs)
        self.dirty = False


class Encoder:
    """Dense text vectors. Cached first, live model second."""

    def __init__(self, cache_dir: Path | None = None, allow_live: bool = True):
        self.cache = _Store((cache_dir or INDEX_DIR) / "embeddings.npz")
        self.allow_live = allow_live
        self._model = None

    def _load(self):
        if self._model is None:
            if not self.allow_live:
                raise ModelMissing("live embeddings are switched off")
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as e:
                raise ModelMissing("pip install -e '.[local]' to embed new text") from e
            self._model = SentenceTransformer(EMBED_MODEL)
        return self._model

    def encode(self, texts: list[str], batch_size: int = 16) -> np.ndarray:
        out: list[np.ndarray | None] = [self.cache.get(text_key(t)) for t in texts]
        missing = [i for i, v in enumerate(out) if v is None]
        if missing:
            model = self._load()
            vecs = model.encode([texts[i] for i in missing], batch_size=batch_size,
                                normalize_embeddings=True, show_progress_bar=len(missing) > 50)
            for i, v in zip(missing, vecs):
                self.cache.put(text_key(texts[i]), v)
                out[i] = np.asarray(v, dtype=np.float32)
        return np.stack(out) if out else np.zeros((0, 1024), dtype=np.float32)

    def has(self, text: str) -> bool:
        return self.cache.get(text_key(text)) is not None

    def save(self):
        self.cache.save()


class Reranker:
    """Cross-encoder relevance score in 0..1 for (question, chunk) pairs. Cached first, live model second."""

    def __init__(self, cache_dir: Path | None = None, allow_live: bool = True):
        self.path = (cache_dir or INDEX_DIR) / "rerank.json"
        self.cache: dict[str, float] = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.allow_live = allow_live
        self._model = None
        self.dirty = False

    @staticmethod
    def pair_key(question: str, chunk_text: str) -> str:
        return text_key(question) + ":" + text_key(chunk_text)

    def _load(self):
        if self._model is None:
            if not self.allow_live:
                raise ModelMissing("live reranking is switched off")
            try:
                from sentence_transformers import CrossEncoder
            except ImportError as e:
                raise ModelMissing("pip install -e '.[local]' to rerank new text") from e
            self._model = CrossEncoder(RERANK_MODEL, max_length=1024)
        return self._model

    def score(self, question: str, texts: list[str]) -> list[float]:
        keys = [self.pair_key(question, t) for t in texts]
        out = [self.cache.get(k) for k in keys]
        missing = [i for i, v in enumerate(out) if v is None]
        if missing:
            model = self._load()
            raw = model.predict([(question, texts[i]) for i in missing], batch_size=16,
                                show_progress_bar=False)
            for i, r in zip(missing, np.atleast_1d(raw)):
                p = float(1 / (1 + np.exp(-float(r)))) if not 0.0 <= float(r) <= 1.0 else float(r)
                self.cache[keys[i]] = round(p, 5)
                out[i] = self.cache[keys[i]]
                self.dirty = True
        return [float(v) for v in out]

    def has(self, question: str, text: str) -> bool:
        return self.pair_key(question, text) in self.cache

    def save(self):
        if self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.cache, sort_keys=True, separators=(",", ":")))
            self.dirty = False
