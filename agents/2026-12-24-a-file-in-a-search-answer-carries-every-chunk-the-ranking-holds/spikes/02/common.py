"""Shared pieces of the cap study: the corpus, the queries, the two arms and what one search is counted by."""
from __future__ import annotations

import csv
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path as Disk

ROOT = Disk("/home/user/vfs")
HERE = Disk("/tmp/claude-0/s/006390282487/scratchpad/chunks")
sys.path.insert(0, str(ROOT))

from sqlalchemy import event

from vfs.mcp.budgets import compact_bytes
from vfs.mcp.reply import to_call_tool_result
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import search as sm
from vfs.storage.ranking import MaxP, Ranker

NO_CAP = 10**9
EXT = ("md", "py", "rs", "ts", "svelte", "toml", "sql", "yml")
REVISION = "2025-11-25"


def repo_files() -> dict[str, str]:
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode()
    out = {}
    for name in names.split("\0"):
        if not name or name.startswith("tests/fixtures/ranking/") or name.rsplit(".", 1)[-1] not in EXT:
            continue
        try:
            body = (ROOT / name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        if body and "\0" not in body:
            out["/" + name] = body
    return out


COMMON = """search lock write index chunk session grant transaction file test error path statement
postgres sqlite commit mount rebuild vector budget""".split()
PHRASES = """how a write is made durable
what happens when a rebuild is interrupted
row level permission check on read
deadlock between two writers
bind parameter limit per statement
where is the embedding provider configured
retry after a serialization failure
trash retention and purge
cross mount copy of a directory
session folder reclaim
MCP reply byte budget
shell pipeline exit status
tree sitter grammar chunking
cosine distance pgvector index
glob brace expansion
grep trigram posting intersection
versions of a file and restore
anonymous caller refused
wall clock deadline in grep
cancelled call leaves no connection open""".splitlines()
IDENTS = """search_rows _entries_for_chunks FUSION_K DialectProfile SearchRegion chunk_ranking Deadline.after
render_result StaleSnapshot current_generation HEAD_BLOCKS score_blocks membership_budget class DatabaseStorage
def test import pytest return None async def await session.execute self SELECT FROM vfs_entries""".split()
IDENTS = ["search_rows", "_entries_for_chunks", "FUSION_K", "DialectProfile", "SearchRegion", "chunk_ranking",
          "Deadline.after", "render_result", "StaleSnapshot", "current_generation", "HEAD_BLOCKS", "score_blocks",
          "class DatabaseStorage", "import pytest", "return None", "await session.execute", "SELECT FROM vfs_entries",
          "the", "a file", "agent"]


def queries() -> dict[str, str]:
    with (ROOT / "tests/fixtures/ranking/vfs_native/queries.tsv").open(newline="") as handle:
        out = {row["qid"]: row["query"] for row in csv.DictReader(handle, delimiter="\t")}
    out |= {f"c{i:02}": q for i, q in enumerate(COMMON)}
    out |= {f"p{i:02}": q for i, q in enumerate(PHRASES)}
    out |= {f"i{i:02}": q for i, q in enumerate(IDENTS)}
    return out


@contextmanager
def arm(storage, cap: int):
    """The per-file cap set at run time: the constant the lexical leg reads, and the ranker's aggregate."""
    held, ranker = sm.TOP_CHUNKS, storage.ranker
    sm.TOP_CHUNKS = cap
    storage.ranker = Ranker(aggregate=MaxP(cap))
    try:
        yield
    finally:
        sm.TOP_CHUNKS, storage.ranker = held, ranker


class Meter:
    """What one call sent and read: statements, and the chunk texts asked for and fetched."""

    def __init__(self, storage) -> None:
        self.sql: list[str] = []
        self.wanted = self.fetched = self.fetched_bytes = 0
        self.lexical_chunks = 0

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def seen(conn, cursor, statement, parameters, context, executemany):
            if not statement.startswith(("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")):
                self.sql.append(statement)

        self._real = sm._chunk_texts

        async def texts(session, tables, ids, profile, budget):
            found = await self._real(session, tables, ids, profile, budget)
            self.wanted += len({i for i in ids if i >= 0})
            self.fetched += len(found)
            self.fetched_bytes += sum(len((m["content"] if "content" in m else m.content).encode()) for m in found.values())
            return found

        sm._chunk_texts = texts

    def reset(self) -> None:
        self.sql.clear()
        self.wanted = self.fetched = self.fetched_bytes = 0

    def chunk_reads(self) -> int:
        return sum(1 for s in self.sql if re.search(r"\bFROM vfs_chunks\b", s) and "ORDER BY" not in s)


def measured(result, meter: Meter) -> dict:
    regions = [r for row in result.rows for r in row.regions]
    reply = to_call_tool_result(result, revision=REVISION)
    text = reply.content[0].text
    structure = reply.structured_content
    old = to_call_tool_result(result, revision="2025-03-26")
    cut = [e for e in structure["errors"] if "vfs.elided" in (e.get("data") or {})]
    return {
        "files": len(result.rows),
        "per_file": [len(row.regions) for row in result.rows],
        "regions": len(regions),
        "content_bytes": sum(len((r.content or "").encode()) for r in regions),
        "preview_chars": sum(len(r.preview or "") for r in regions),
        "to_str": len(result.to_str()),
        "row_json": sum(len(row.model_dump_json().encode()) for row in result.rows),
        "statements": len(meter.sql),
        "chunk_reads": meter.chunk_reads(),
        "wanted": meter.wanted,
        "fetched": meter.fetched,
        "fetched_bytes": meter.fetched_bytes,
        "mcp_text": len(text),
        "mcp_json": compact_bytes(structure),
        "mcp_rows": len(structure["rows"]),
        "mcp_text_only_len": len(old.content[0].text),
        "mcp_cut": cut[0]["data"]["vfs.elided"] if cut else None,
        "records": [str(e.kind) + ":" + (e.message or "")[:90] for e in result.errors],
    }


def entries(files: dict[str, str]) -> list[Entry]:
    return [Entry(path=Path(p), content=b) for p, b in files.items()]


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else 0


def spread(values) -> str:
    return f"median {pct(values, .5)}  p90 {pct(values, .9)}  p99 {pct(values, .99)}  max {max(values)}  mean {sum(values)/len(values):.1f}"
