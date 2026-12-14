"""Joe's J-Eats knowledge base: markdown files in assistant/knowledge/, searched with BM25.

Each file starts with a front-matter block:

    ---
    id: ordering
    title: Placing, changing and cancelling orders
    roles: customer, admin          (or "all")
    source_files: backend/routes/orders.py, ...
    last_verified: 2026-12-09
    ---

and is split into chunks at its "## " headings. The index is built once per
process (each worker builds its own; it is read-only). Gemini calls
`search_help` with an English query, which also covers Tamil and Sinhala
questions without a translation step of ours.
"""
from __future__ import annotations

import hashlib
import math
import re
import threading
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).with_name("knowledge")
ROLES = ("customer", "courier", "cafeteria", "admin")
_K1, _B = 1.4, 0.75
MIN_SCORE = 1.0
_STOP = set(
    "a an and are as at be by can do does for from has have how i if in is it its me my of on or our "
    "so that the their them then there this to was we what when where which who why will with you your".split()
)
_lock = threading.Lock()
_index: "Index | None" = None


@dataclass
class Doc:
    file_id: str
    title: str
    roles: tuple[str, ...]
    source_files: tuple[str, ...]
    statuses: tuple[str, ...]


@dataclass
class Chunk:
    id: str
    doc: Doc
    heading: str
    text: str
    tokens: list[str]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out = []
    for w in words:
        if w in _STOP:
            continue
        # light stemming so "orders"/"ordering"/"ordered" meet
        for suffix in ("ing", "ed", "es", "s", "e"):
            if len(w) > 4 and w.endswith(suffix):
                w = w[: -len(suffix)]
                break
        out.append(w)
    return out


def parse_file(path: Path) -> tuple[Doc, list[tuple[str, str]]]:
    raw = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n(.*)", raw, re.S)
    if not m:
        raise ValueError(f"{path.name}: missing front matter")
    meta = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    split = lambda v: tuple(p.strip() for p in (v or "").split(",") if p.strip())  # noqa: E731
    roles = split(meta.get("roles"))
    doc = Doc(
        file_id=meta["id"],
        title=meta["title"],
        roles=ROLES if roles in ((), ("all",)) else roles,
        source_files=split(meta.get("source_files")),
        statuses=split(meta.get("statuses")),
    )
    sections, heading, lines = [], doc.title, []
    for line in m.group(2).splitlines():
        if line.startswith("## "):
            if "".join(lines).strip():
                sections.append((heading, "\n".join(lines).strip()))
            heading, lines = line[3:].strip(), []
        else:
            lines.append(line)
    if "".join(lines).strip():
        sections.append((heading, "\n".join(lines).strip()))
    return doc, sections


class Index:
    def __init__(self, folder: Path = FOLDER):
        self.chunks: list[Chunk] = []
        self.docs: list[Doc] = []
        digest = hashlib.sha1()
        for path in sorted(folder.glob("*.md")):
            digest.update(path.read_bytes())
            doc, sections = parse_file(path)
            self.docs.append(doc)
            for n, (heading, text) in enumerate(sections, 1):
                tokens = tokenize(f"{doc.title} {heading} {heading} {text}")
                self.chunks.append(Chunk(f"{doc.file_id}#{n}", doc, heading, text, tokens))
        self.version = digest.hexdigest()[:12]
        self.avg_len = sum(len(c.tokens) for c in self.chunks) / max(1, len(self.chunks))
        self.df: dict[str, int] = {}
        for c in self.chunks:
            for t in set(c.tokens):
                self.df[t] = self.df.get(t, 0) + 1

    def _score(self, query: list[str], chunk: Chunk) -> float:
        n, score = len(self.chunks), 0.0
        counts: dict[str, int] = {}
        for t in chunk.tokens:
            counts[t] = counts.get(t, 0) + 1
        for t in set(query):
            f = counts.get(t)
            if not f:
                continue
            idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
            score += idf * f * (_K1 + 1) / (f + _K1 * (1 - _B + _B * len(chunk.tokens) / self.avg_len))
        return score

    def search(self, query: str, role: str, category: str | None = None, limit: int = 4) -> list[dict]:
        q = tokenize(query)
        if not q:
            return []
        hits = []
        for c in self.chunks:
            if role not in c.doc.roles:
                continue
            if category and category not in (c.doc.file_id, c.doc.title.lower()):
                continue
            s = self._score(q, c)
            if s >= MIN_SCORE:
                hits.append((s, c))
        hits.sort(key=lambda h: -h[0])
        return [
            {"id": c.id, "title": c.doc.title, "section": c.heading, "text": c.text, "score": round(s, 2)}
            for s, c in hits[:limit]
        ]


def index() -> Index:
    global _index
    with _lock:
        if _index is None:
            _index = Index()
        return _index


def version() -> str:
    """Changes whenever a knowledge file changes (the answer cache uses it)."""
    return index().version


def categories() -> list[str]:
    return [d.file_id for d in index().docs]
