"""Build the knowledge base: load documents, chunk, scan for injections, index per role."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import ROLES
from .docs import Chunk, Document, chunk_document, load_documents
from .embed import Encoder, Reranker
from .guard import scan_injection
from .index import Index


@dataclass
class KnowledgeBase:
    documents: list[Document]
    chunks: list[Chunk]
    index: Index
    quarantine: dict[str, dict]  # chunk_id -> {"removed": [sentences], "reasons": [...], "whole_chunk": bool}


def build(folder: Path | None = None, *, encoder: Encoder | None = None, reranker: Reranker | None = None,
          scan: bool = True, roles: tuple[str, ...] = ROLES) -> KnowledgeBase:
    docs = load_documents(folder)
    chunks: list[Chunk] = []
    quarantine: dict[str, dict] = {}
    for d in docs:
        for c in chunk_document(d):
            if scan and c.status == "current" and scan_injection(c.text):
                quarantine[c.chunk_id] = _clean(c)
            chunks.append(c)
    return KnowledgeBase(docs, chunks, Index(chunks, roles, encoder, reranker), quarantine)


def default(scan: bool = True, live_models: bool = False) -> KnowledgeBase:
    """The demo knowledge base with the cached BGE-M3 vectors and reranker scores."""
    return build(encoder=Encoder(allow_live=live_models), reranker=Reranker(allow_live=live_models), scan=scan)


_SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def _clean(c: Chunk) -> dict:
    """Remove the sentences that look like instructions to an AI; keep the rest of the chunk searchable.
    If almost nothing is left, the whole chunk is quarantined."""
    kept, removed, reasons = [], [], []
    for line in c.text.split("\n"):
        parts = [p for p in _SENT.split(line) if p]
        keep_line = []
        for s in parts:
            r = scan_injection(s)
            if r:
                removed.append(s.strip())
                reasons.extend(r)
            else:
                keep_line.append(s)
        if keep_line:
            kept.append(" ".join(keep_line))
    text = "\n".join(kept).strip()
    whole = len(text) < 40
    if whole:
        c.flags.append("quarantined")
    else:
        c.text = text
        c.flags.append("injection_removed")
    return {"removed": removed, "reasons": sorted(set(reasons)), "whole_chunk": whole}
