"""Load the test questions and resolve their gold sections to chunk ids."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import QUESTIONS_DIR


@dataclass
class Question:
    id: str
    split: str
    category: str
    lang: str
    role: str
    question: str
    expected_action: str
    gold: list[str] = field(default_factory=list)          # "DOC_ID#N"
    must_include: list[list[str]] = field(default_factory=list)
    must_not_include: list[str] = field(default_factory=list)
    escalation_category: str = ""
    conflict: bool = False
    reference: str = ""


def load_questions(path: Path | None = None, split: str | None = None) -> list[Question]:
    path = path or QUESTIONS_DIR / "questions.jsonl"
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        q = Question(**{k: v for k, v in d.items() if k in Question.__dataclass_fields__})
        if split in (None, "all") or q.split == split:
            out.append(q)
    return out


def gold_key(chunk_id: str) -> str:
    """'PROC-URL@3.0#5' -> 'PROC-URL#5' (gold sections are version-free)."""
    doc_ver, _, sec = chunk_id.partition("#")
    return f"{doc_ver.split('@')[0]}#{sec}"
