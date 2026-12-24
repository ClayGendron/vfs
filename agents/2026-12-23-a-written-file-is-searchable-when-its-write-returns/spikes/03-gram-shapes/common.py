"""What every run shares: the entry and body tables, the patterns, the plan, and today's scan side."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from corpus import NEEDLE

from vfs.models.code_grams import gram_query
from vfs.offload import CONTENT_BYTE_BUDGET
from vfs.pattern_matching import compile_verifier
from vfs.storage.backends.database.grep import _plan_groups

RESULTS = Path(__file__).parent / "results"

PATTERNS: dict[str, tuple[str, str, bool]] = {
    "rare": (NEEDLE, "sensitive", True),
    "identifier": ("ExecInitNode", "sensitive", True),
    "insensitive": ("memorycontext", "insensitive", True),
    "alternation": (r"(begin|commit|abort)_[a-d]\w+\(", "sensitive", False),
    "short": ("xid", "sensitive", True),
    "common": ("return", "sensitive", True),
    "no-gram": (r"[0-9]+\.[0-9]+\.[0-9]+", "sensitive", False),
}


def verifier_of(name: str) -> Any:
    pattern, case_mode, fixed = PATTERNS[name]
    return compile_verifier(pattern, fixed_strings=fixed, word_regexp=False, case_mode=case_mode)


def plan_of(verifier: Any) -> list[list[int]] | None:
    """grep's AND-groups for a compiled pattern, or None when it names no gram."""
    query = gram_query(verifier.gram_plan())
    return None if query.is_any() else [list(group) for group in _plan_groups(query)]


async def make_common(db: Any) -> None:
    """The entry and body tables, cut to what the scan side reads."""
    big = "INTEGER" if db.name == "sqlite" else "BIGINT"
    await db.run(
        f"CREATE TABLE entries (id {big} PRIMARY KEY, path TEXT, name TEXT, ext TEXT, size_bytes {big},"
        " version INTEGER, encoded BOOLEAN)"
    )
    await db.run("CREATE INDEX entries_pending ON entries (id) WHERE NOT encoded")
    await db.run(f"CREATE TABLE content (id {big} PRIMARY KEY, content TEXT)")


async def add_common(db: Any, docs: list[tuple[int, str, str]]) -> None:
    rows = [(i, n, n.rsplit("/", 1)[-1], n.rsplit(".", 1)[-1], len(b.encode()), 1, False) for i, n, b in docs]
    await db.insert("entries", ("id", "path", "name", "ext", "size_bytes", "version", "encoded"), rows)
    await db.insert("content", ("id", "content"), [(i, b) for i, _, b in docs])


FACTS = "SELECT id, path, name, ext, size_bytes, version FROM entries WHERE"


async def verify(db: Any, verifier: Any, facts: list[tuple]) -> tuple[int, float]:
    """Each candidate's body, fetched under grep's 32 MB batch and matched. Returns the hits and the matcher's seconds."""
    cast = "CAST(content AS BLOB)" if db.name == "sqlite" else "content"
    hits, seconds, batch, held = 0, 0.0, [], 0
    for entry, *_, size, _version in [*facts, (None, None, CONTENT_BYTE_BUDGET, None)]:
        if batch and held + size > CONTENT_BYTE_BUDGET:
            texts = [body for _, body in await db.fetch_in(f"SELECT id, {cast} FROM content WHERE id", batch)]
            start = time.perf_counter()
            counts, _ = verifier.count_lines(texts, cap=1, invert=False, budget=60.0)
            seconds += time.perf_counter() - start
            hits += sum(1 for c in counts if c)
            batch, held = [], 0
        batch.append(entry)
        held += size
    return hits, seconds


async def scan_side(db: Any, verifier: Any) -> dict[str, Any]:
    """E: today's scan side, every pending body fetched and matched."""
    db.stats.clear()
    start = time.perf_counter()
    facts = await db.fetch(f"{FACTS} NOT encoded ORDER BY path LIMIT 25001")
    hits, match_seconds = await verify(db, verifier, facts)
    took = time.perf_counter() - start
    return {"candidates": len(facts), "hits": hits, "ms": ms(took), "match_ms": ms(match_seconds), **db.stats}


async def index_side(db: Any, shape: Any, groups: list[list[int]], df: dict[int, int], verifier: Any) -> dict[str, Any]:
    """A shape's whole read: nominate, fetch the entry rows, then verify each candidate's live body."""
    db.stats.clear()
    start = time.perf_counter()
    found = await shape.nominate(db, groups, df)
    nominated = time.perf_counter() - start
    read = dict(db.stats)
    facts = await db.fetch_in(f"{FACTS} id", sorted(found)) if found else []
    hits, _ = await verify(db, verifier, facts)
    took = time.perf_counter() - start
    return {
        "candidates": len(found),
        "hits": hits,
        "ms": ms(took),
        "nominate_ms": ms(nominated),
        "nominate": read,
        **db.stats,
    }


def ms(seconds: float) -> float:
    return round(seconds * 1000, 3)


def median_run(runs: list[dict[str, Any]]) -> dict[str, Any]:
    return sorted(runs, key=lambda r: r["ms"])[len(runs) // 2]


def base_counts(grams: list[Any]) -> dict[int, int]:
    """Each gram's file count over the whole corpus, standing for the base index's stored `doc_count`."""
    df: Counter[int] = Counter()
    for one in grams:
        df.update(one)
    return dict(df)


def save(name: str, out: Any) -> None:
    RESULTS.joinpath(f"{name}.json").write_text(json.dumps(out, indent=1) + "\n")
