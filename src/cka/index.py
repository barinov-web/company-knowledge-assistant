"""Search over the document base: keyword (BM25), dense vectors, hybrid, rerank.

Access control is applied when the index is built, not after the search: every role gets its own
index that contains only the chunks the role may read. A restricted chunk is never scored for a
`robotnik`, so it cannot reach the model's context, and even the keyword statistics (IDF) of a role's
index are computed only from that role's chunks. See ADR 0003.

Superseded document versions and chunks quarantined by the injection scanner are not indexed at all.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .docs import Chunk
from .embed import Encoder, ModelMissing, Reranker

# --- tokenization -----------------------------------------------------------------------------------

_STOP = set("""
a aby albo ale ani az bo by byc ci co czy dla do gdy gdzie i ich ile im ja jak jaki jaka jakie je jego jej
jest jestem juz kiedy kto ktora ktore ktory ma mam mi mnie moge moj moja mozna na nad nie nim o od oraz po
pod przez przy sa sie si so ta tak te tego tej to tu ty w we wiec z za ze
the a an and or of to in on for is are be can do does how what when where who which my i me at by with
що як де коли чи я мені мій моя на в у з до за це та і а не про від
""".split())


def fold(text: str) -> str:
    text = text.lower().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


_WORD = re.compile(r"[0-9]+(?:[.,][0-9]+)?|[^\W\d_]+", re.U)


def tokenize(text: str) -> list[str]:
    """Lowercase, fold diacritics, drop stop words, cut words to 6 characters (a crude Polish stemmer)."""
    toks = []
    for w in _WORD.findall(fold(text)):
        if w in _STOP or len(w) == 1 and not w.isdigit():
            continue
        toks.append(w if w[0].isdigit() else w[:6])
    return toks


# --- BM25 -------------------------------------------------------------------------------------------

class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = np.array([len(d) for d in docs], dtype=np.float32)
        self.avg = float(self.len.mean()) if len(docs) else 0.0
        df = Counter(t for d in self.tf for t in d)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        out = np.zeros(len(self.tf), dtype=np.float32)
        for t in set(query):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(t)
                if f:
                    out[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return out


# --- results ----------------------------------------------------------------------------------------

@dataclass
class Hit:
    chunk: Chunk
    score: float                       # final score used for ranking (meaning depends on the mode)
    parts: dict = field(default_factory=dict)  # bm25 / dense / rrf / rerank


MODES = ("bm25", "dense", "hybrid", "hybrid_rerank", "dense_rerank")


class RoleIndex:
    """Everything one role may search."""

    def __init__(self, role: str, chunks: list[Chunk], encoder: Encoder | None):
        self.role = role
        self.chunks = chunks
        self.bm25 = BM25([tokenize(c.searchable_text) for c in chunks])
        self.vecs = None
        if encoder is not None and chunks:
            try:
                self.vecs = encoder.encode([c.searchable_text for c in chunks])
            except ModelMissing:
                self.vecs = None

    def bm25_rank(self, query: str) -> np.ndarray:
        return self.bm25.scores(tokenize(query))

    def dense_rank(self, qvec: np.ndarray) -> np.ndarray:
        return self.vecs @ qvec


class Index:
    def __init__(self, chunks: list[Chunk], roles: tuple[str, ...], encoder: Encoder | None = None,
                 reranker: Reranker | None = None):
        self.all_chunks = chunks
        searchable = [c for c in chunks if c.status == "current" and "quarantined" not in c.flags]
        self.encoder = encoder
        self.reranker = reranker
        self.roles = {r: RoleIndex(r, [c for c in searchable if r in c.acl], encoder) for r in roles}

    def search(self, query: str, role: str, mode: str = "hybrid_rerank", k: int = 5,
               pool: int = 20, extra_queries: list[str] | None = None, keywords: bool = True) -> list[Hit]:
        """Top-k chunks for `query` among the chunks `role` may read.

        `extra_queries` (e.g. a Polish translation of a Ukrainian question) are fused into the
        candidate list with the same weight as the original question.
        """
        if role not in self.roles:
            raise ValueError(f"unknown role: {role}")
        ri = self.roles[role]
        n = len(ri.chunks)
        if n == 0:
            return []
        queries = [query] + list(extra_queries or [])
        if ri.vecs is None and mode != "bm25":
            mode = "bm25"  # no vectors: degrade to keywords

        rank_lists: list[np.ndarray] = []
        bm = np.max([ri.bm25_rank(q) for q in queries], axis=0)
        dn = None
        # `keywords=False` leaves BM25 out of the fusion (used for questions not in Polish: a Ukrainian
        # question shares almost no words with Polish documents, so BM25 only adds noise)
        if mode == "bm25" or (mode in ("hybrid", "hybrid_rerank") and keywords):
            rank_lists.append(bm)
        if mode in ("dense", "hybrid", "hybrid_rerank", "dense_rerank"):
            try:
                qv = self.encoder.encode(queries)
                dn = np.max(ri.vecs @ qv.T, axis=1)
                rank_lists.append(dn)
            except ModelMissing:
                if mode == "dense":
                    raise
        if mode == "bm25":
            order = np.argsort(-bm, kind="stable")
            return [Hit(ri.chunks[i], float(bm[i]), {"bm25": float(bm[i])}) for i in order[:k] if bm[i] > 0]
        if mode == "dense":
            order = np.argsort(-dn, kind="stable")
            return [Hit(ri.chunks[i], float(dn[i]), {"dense": float(dn[i])}) for i in order[:k]]
        if mode == "dense_rerank":
            rank_lists = [dn]

        rrf = np.zeros(n, dtype=np.float32)
        for scores in rank_lists:
            order = np.argsort(-scores, kind="stable")
            ranks = np.empty(n, dtype=np.int32)
            ranks[order] = np.arange(n)
            valid = scores > 0 if scores is bm else np.ones(n, dtype=bool)  # no keyword match = not ranked
            rrf += np.where(valid, 1.0 / (60 + ranks + 1), 0.0)
        order = [i for i in np.argsort(-rrf, kind="stable") if rrf[i] > 0]

        def parts(i):
            p = {"bm25": float(bm[i]), "rrf": float(rrf[i])}
            if dn is not None:
                p["dense"] = float(dn[i])
            return p

        if mode == "hybrid" or self.reranker is None:
            return [Hit(ri.chunks[i], float(rrf[i]), parts(i)) for i in order[:k]]

        cand = order[:pool]
        try:
            rr = self.reranker.score(query, [ri.chunks[i].searchable_text for i in cand])
        except ModelMissing:
            return [Hit(ri.chunks[i], float(rrf[i]), parts(i)) for i in order[:k]]
        ranked = sorted(zip(cand, rr), key=lambda x: -x[1])
        hits = []
        for i, s in ranked[:k]:
            p = parts(i)
            p["rerank"] = s
            hits.append(Hit(ri.chunks[i], s, p))
        return hits
