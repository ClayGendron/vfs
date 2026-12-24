"""The two databases, the tables and the readers the engine runs share. The database faces are study 03's."""

from __future__ import annotations

import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from data import SCRATCH, load
from signature import FORM, Form, compiled, postgres_test

from vfs.models.code_grams import folded_bytes
from vfs.offload import CONTENT_BYTE_BUDGET
from vfs.pattern_matching import compile_verifier

sys.path.append(str(Path(__file__).parents[1] / "03-gram-shapes"))
import engines  # noqa: E402

engines.SCRATCH, engines.DATABASE = SCRATCH, "spike_09"
FACTS = "e.id, e.path, e.name, e.ext, e.size_bytes, e.version"
TERM = re.compile(r"[a-z0-9]{2,40}")


def words(text: str) -> bytes:
    """A stand-in for the row's words, of the size study 08's hold: length, term, then (chunk, count) a distinct term."""
    out = bytearray()
    for term, count in Counter(TERM.findall(text.lower())).items():
        out += bytes([len(term)]) + term.encode() + bytes([min(count, 255) & 127, min(count, 127)])
    return bytes(out)


class Tier:
    """The corpus as rows, and the entry and body tables both engines hold."""

    def __init__(self) -> None:
        self.data = load()
        self.files = self.data["tier"]
        self.folded = [folded_bytes(t) for _, _, t in self.files]
        self.sizes = [len(t.encode()) for _, _, t in self.files]
        self.words = [words(t) for _, _, t in self.files]
        self.patterns = [{**self.data["patterns"][i], "hits": self.data["hits"][i]} for i in self.data["kept"]]

    def bits(self, start: int, stop: int, form: Form = FORM) -> list[bytes]:
        return [compiled(self.folded[i], form) for i in range(start, stop)]

    def truth(self, pattern: dict, size: int) -> int:
        return sum(pattern["hits"][:size])

    async def make(self, db: Any) -> None:
        big = "INTEGER" if db.name == "sqlite" else "BIGINT"
        await db.run(f"CREATE TABLE entries (id {big} PRIMARY KEY, path TEXT, name TEXT, ext TEXT, size_bytes {big}, version INTEGER, encoded BOOLEAN)")  # fmt: skip
        await db.run("CREATE INDEX entries_pending ON entries (id) WHERE NOT encoded")
        await db.run(f"CREATE TABLE content (id {big} PRIMARY KEY, content TEXT)")

    async def grow(self, db: Any, start: int, stop: int) -> None:
        span = range(start, stop)
        names = [self.files[i][0] for i in span]
        rows = [(i, n, n.rsplit("/", 1)[-1], n.rsplit(".", 1)[-1][:20], self.sizes[i], 1, False) for i, n in zip(span, names, strict=True)]
        await db.insert("entries", ("id", "path", "name", "ext", "size_bytes", "version", "encoded"), rows)
        await db.insert("content", ("id", "content"), [(i, self.files[i][2]) for i in span])


async def make_fresh(db: Any, name: str) -> None:
    big, blob = ("INTEGER", "BLOB") if db.name == "sqlite" else ("BIGINT", "BYTEA")
    await db.run(f"CREATE TABLE {name} (entry {big} PRIMARY KEY, stamp INTEGER NOT NULL, tag {big} NOT NULL, bits {blob} NOT NULL, words {blob} NOT NULL)")  # fmt: skip
    if db.name == "postgres":
        await db.run(f"ALTER TABLE {name} ALTER bits SET STORAGE MAIN, ALTER words SET STORAGE EXTERNAL")


async def verify(db: Any, verifier: Any, facts: list[tuple]) -> int:
    """Each candidate's body, fetched under grep's own byte budget a batch and matched by grep's own matcher."""
    cast = "CAST(content AS BLOB)" if db.name == "sqlite" else "content"
    hits, batch, held = 0, [], 0
    for row in [*facts, None]:
        size = CONTENT_BYTE_BUDGET if row is None else row[4]
        if batch and held + size > CONTENT_BYTE_BUDGET:
            texts = [body for _, body in await db.fetch_in(f"SELECT id, {cast} FROM content WHERE id", batch)]
            counts, _ = verifier.count_lines(texts, cap=1, invert=False, budget=60.0)
            hits += sum(1 for c in counts if c)
            batch, held = [], 0
        if row is not None:
            batch.append(row[0])
            held += size
    return hits


def narrowed(name: str, test: str, tag: int) -> str:
    """The scan side's one statement, narrowed: a row passes when its signature admits it, or when it has none that counts."""
    return (
        f"SELECT {FACTS} FROM entries e LEFT JOIN {name} s ON s.entry = e.id AND s.stamp = e.version AND s.tag = {tag}"
        f" WHERE NOT e.encoded AND (s.entry IS NULL OR {test}) ORDER BY e.path LIMIT 25001"
    )


def verifier_of(p: dict) -> Any:
    return compile_verifier(p["pattern"], fixed_strings=p["fixed"], word_regexp=False, case_mode=p["case"])


def median(values: list[float]) -> float:
    return round(statistics.median(values), 3)


async def timed(times: int, run: Any) -> tuple[float, Any]:
    took, got = [], None
    for _ in range(times):
        start = time.perf_counter()
        got = await run()
        took.append((time.perf_counter() - start) * 1e3)
    return median(took), got


__all__ = ["FACTS", "FORM", "Tier", "engines", "make_fresh", "median", "narrowed", "postgres_test", "timed", "verifier_of", "verify"]
