"""Load the document base and cut it into chunks.

A document is a Markdown file with a small YAML front matter block. A chunk is one section
(`## § 3. Heading`) of one document version. Each chunk keeps the metadata the assistant needs to
cite it and to filter it: doc id, version, effective date, section label, language and the access list.

Versioning: several files may share a `doc_id`. The one with the latest `effective_date` is current;
the others are marked `superseded`. Superseded chunks are kept (the stale report lists them) but they
are never searchable.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import DOCS_DIR


@dataclass
class Document:
    doc_id: str
    title: str
    version: str
    effective_date: str
    review_by: str
    owner: str
    acl: list[str]
    language: str
    path: str
    body: str
    status: str = "current"  # or "superseded"

    @property
    def key(self) -> str:
        return f"{self.doc_id}@{self.version}"


@dataclass
class Chunk:
    chunk_id: str          # e.g. "PROC-URL@3.0#5"
    doc_id: str
    version: str
    title: str             # document title
    section: str           # e.g. "§ 5. Urlop na żądanie"
    text: str              # section body (without the heading line)
    effective_date: str
    acl: list[str]
    language: str
    status: str
    flags: list[str] = field(default_factory=list)  # e.g. ["injection_suspected"]

    @property
    def searchable_text(self) -> str:
        return f"{self.title}. {self.section}\n{self.text}"

    def citation_label(self) -> str:
        return f"{self.title}, {self.section} (wersja {self.version}, obowiązuje od {self.effective_date})"


_FM = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def parse_front_matter(text: str) -> tuple[dict, str]:
    """Parse the tiny YAML subset used in the documents: `key: value` and `key: [a, b]`."""
    m = _FM.match(text)
    if not m:
        raise ValueError("document has no front matter")
    meta: dict = {}
    for line in m.group(1).splitlines():
        line = line.split(" #", 1)[0].rstrip()
        if not line.strip():
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            meta[key.strip()] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
        else:
            meta[key.strip()] = value.strip("'\"")
    return meta, text[m.end():]


def load_documents(folder: Path | None = None) -> list[Document]:
    folder = folder or DOCS_DIR
    docs = []
    for path in sorted(folder.glob("*_v*.md")):  # SPEC.md, LEGAL_SOURCES.md are not documents
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        docs.append(Document(
            doc_id=meta["doc_id"], title=meta["title"], version=str(meta["version"]),
            effective_date=str(meta["effective_date"]), review_by=str(meta.get("review_by", "")),
            owner=meta.get("owner", ""), acl=list(meta["acl"]), language=meta.get("language", "pl"),
            path=path.name,
            body=body,
        ))
    _mark_versions(docs)
    return docs


def _mark_versions(docs: list[Document]) -> None:
    latest: dict[str, Document] = {}
    for d in docs:
        cur = latest.get(d.doc_id)
        if cur is None or d.effective_date > cur.effective_date:
            latest[d.doc_id] = d
    for d in docs:
        d.status = "current" if latest[d.doc_id] is d else "superseded"


_SECTION = re.compile(r"^## +(.+?)\s*$", re.M)


def chunk_document(doc: Document) -> list[Chunk]:
    parts = _SECTION.split(doc.body)
    # parts = [preamble, heading1, body1, heading2, body2, ...]
    chunks = []
    for i in range(1, len(parts), 2):
        heading = parts[i].strip()
        text = parts[i + 1].strip()
        if not text:
            continue
        num = _section_number(heading) or str((i + 1) // 2)
        chunks.append(Chunk(
            chunk_id=f"{doc.key}#{num}", doc_id=doc.doc_id, version=doc.version, title=doc.title,
            section=heading, text=text, effective_date=doc.effective_date, acl=list(doc.acl),
            language=doc.language, status=doc.status,
        ))
    return chunks


def _section_number(heading: str) -> str | None:
    m = re.match(r"(?:§|Розділ|Section)\s*(\d+[a-z]?)", heading)
    return m.group(1) if m else None


def load_chunks(folder: Path | None = None, include_superseded: bool = True) -> list[Chunk]:
    chunks = []
    for doc in load_documents(folder):
        if doc.status == "superseded" and not include_superseded:
            continue
        chunks.extend(chunk_document(doc))
    return chunks


def is_past_review(doc: Document, today: dt.date | None = None) -> bool:
    if not doc.review_by:
        return False
    today = today or dt.date.today()
    return dt.date.fromisoformat(doc.review_by) < today
