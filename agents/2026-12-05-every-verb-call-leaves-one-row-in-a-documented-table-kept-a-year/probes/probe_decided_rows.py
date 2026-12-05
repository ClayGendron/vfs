"""Probe: the three tables as decisions 5, 15 and 16 decide them, with text, on SQLite and on Postgres.

Run from the repository root, against the tree as it stands; on SQLite:

    uv run python agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/probes/probe_decided_rows.py --engine sqlite

and against a Postgres server, once for each driver:

    uv run python …/probe_decided_rows.py --engine postgres --url postgresql+asyncpg://vfs:vfs@localhost:15420/vfs
    uv run python …/probe_decided_rows.py --engine postgres --url postgresql+psycopg://vfs:vfs@localhost:15420/vfs --sections flush

It builds ``vfs_calls`` of 36 columns with its time index, ``vfs_call_writers`` and
``vfs_call_losses`` in a place of its own (a SQLite file, or a Postgres schema it makes
and drops), registers a stand-in of the kind of decision 14 on the real ``KernelStore``,
and prints, section by section:

- ``mix``: the lengths the row maker draws, against the recorded ones it is fitted to;
- ``sizes``: bytes a row of one day's rows, table, each index and the TOAST relation, with
  text at a third and at a half of calls being shell lines, and with ``log_text=False``;
- ``flush``: a flush of 1, 64 and 1,024 rows, the call rows' single-row statement and the
  writer's upsert in one transaction, its time and the longest pause of the loop;
- ``cap``: the 36-column multi-row form of 1,024 rows against SQLite's variable cap;
- ``build``: the interpreter's cost of one row, and the memory a waiting row holds;
- ``complete``: the reader's query of decision 16, plan and time, small and large;
- ``writer``: on Postgres, the writer's row upserted at about 20 flushes a second;
- ``year``: a table of many days, its bytes, the plans and times of decision 15's queries,
  and destroy chunks of 5,000 wide rows.

Text is drawn from the repository's own source and documents, cut to lengths drawn to fit
the recorded distribution in ``output.md``; ``--text random`` draws incompressible text.
Every wall time printed is a memo figure from one machine; the counts and plans are not.
The probe stops itself at ``--deadline`` seconds and drops what it made.
"""

from __future__ import annotations

import argparse
import asyncio
import bisect
import contextlib
import hashlib
import json
import math
import os
import random
import re
import socket
import sqlite3
import statistics
import string
import sys
import tempfile
import time
import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    bindparam,
    create_engine,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

from vfs import SQLiteStorage
from vfs.kernel_store import DESTROY_CHUNK, FLUSH_ROWS, BehindKind, KernelStore
from vfs.models.rows import BytewiseString
from vfs.storage.backends.postgres import PostgresStorage

REPO = Path(__file__).resolve().parents[3]
DAY_ROWS = 150_000
LOG_TEXT_CHARS = 8_192
LOG_PATHS = 16
SECTIONS = ("mix", "sizes", "flush", "cap", "build", "complete", "writer", "year")

# Inverse CDFs through the recorded quantiles of probe_line_lengths.py, log-linear between knots.
LINE_KNOTS = (
    (0.0, 5),
    (0.1, 20),
    (0.5, 260),
    (0.9, 960),
    (0.90672, 1_024),
    (0.95655, 2_048),
    (0.98312, 4_096),
    (0.99, 5_640),
    (0.99514, 8_192),
    (0.99916, 16_384),
    (0.99987, 32_768),
    (1.0, 60_144),
)
OUTPUT_KNOTS = (
    (0.0, 1),
    (0.1, 120),
    (0.5, 1_219),
    (0.7910, 4_096),
    (0.9, 7_318),
    (0.91555, 8_192),
    (0.95, 11_288),
    (0.97711, 16_384),
    (0.99, 21_450),
    (0.999, 28_889),
    (1.0, 29_984),
)
VERBS = ("read", "read", "ls", "glob", "grep", "stat", "read", "grep", "ls", "write", "edit", "write", "search")
ERROR_KINDS = ("vfs.not_found", "vfs.conflict", "vfs.permission_denied")


# ---------------------------------------------------------------------------
# The tables as decided
# ---------------------------------------------------------------------------


def build_tables(schema: str | None) -> tuple[MetaData, Table, Table, Table]:
    """``vfs_calls`` (decision 5) with its one index (decision 15), and the two tables of decision 16."""
    metadata = MetaData()
    calls = Table(
        "vfs_calls",
        metadata,
        Column("call_id", BytewiseString(26), primary_key=True),
        Column("parent_call_id", BytewiseString(26)),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("elapsed_ns", BigInteger),
        Column("verb", String(32), nullable=False),
        Column("status", String(16), nullable=False),
        Column("error_kind", String(64)),
        Column("exit_code", Integer),
        Column("rows", Integer),
        Column("rows_changed", Integer),
        Column("actor", BytewiseString(255), nullable=False),
        Column("actor_kind", String(16), nullable=False),
        Column("provenance", String(16), nullable=False),
        Column("subjects", Text, nullable=False),
        Column("owner_key", BytewiseString(64), nullable=False),
        Column("source_identity", String(255)),
        Column("mount", BytewiseString(1024)),
        Column("mounts", Integer, nullable=False),
        Column("path", BytewiseString(1024)),
        Column("target", BytewiseString(1024)),
        Column("path_count", Integer, nullable=False),
        Column("paths", Text),
        Column("session_id", BytewiseString(255)),
        Column("turn_id", BytewiseString(255)),
        Column("job_id", BytewiseString(32)),
        Column("request_key", BytewiseString(255)),
        Column("arguments", Text),
        Column("line", Text),
        Column("stdout", Text),
        Column("stderr", Text),
        Column("stdout_chars", Integer),
        Column("stderr_chars", Integer),
        Column("error_message", Text),
        Column("clipped", Boolean, nullable=False),
        Column("version", Integer),
        Column("vid", BytewiseString(20)),
        Index("ix_vfs_calls_started_at", "started_at"),
        schema=schema,
    )
    assert len(calls.c) == 36
    writers = Table(
        "vfs_call_writers",
        metadata,
        Column("writer", BytewiseString(26), primary_key=True),
        Column("host", String(255)),
        Column("pid", Integer),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("complete_through", DateTime(timezone=True)),
        Column("ended_at", DateTime(timezone=True)),
        Column("rows_put", BigInteger, nullable=False),
        Column("rows_written", BigInteger, nullable=False),
        Column("rows_dropped", BigInteger, nullable=False),
        schema=schema,
    )
    losses = Table(
        "vfs_call_losses",
        metadata,
        Column("writer", BytewiseString(26), nullable=False),
        Column("episode", Integer, nullable=False),
        Column("reason", String(16), nullable=False),
        Column("rows", Integer, nullable=False),
        Column("first_started_at", DateTime(timezone=True), nullable=False),
        Column("last_started_at", DateTime(timezone=True), nullable=False),
        Column("recorded_at", DateTime(timezone=True), nullable=False),
        PrimaryKeyConstraint("writer", "episode"),
        schema=schema,
    )
    return metadata, calls, writers, losses


# ---------------------------------------------------------------------------
# Rows shaped like a day of calls
# ---------------------------------------------------------------------------


def sampler(knots: tuple[tuple[float, int], ...]):  # noqa: ANN201
    quantiles = [q for q, _ in knots]
    logs = [math.log(length) for _, length in knots]

    def draw(rng: random.Random) -> int:
        u = rng.random()
        i = min(bisect.bisect_right(quantiles, u) - 1, len(quantiles) - 2)
        f = (u - quantiles[i]) / (quantiles[i + 1] - quantiles[i])
        return round(math.exp(logs[i] + f * (logs[i + 1] - logs[i])))

    return draw


draw_line = sampler(LINE_KNOTS)
draw_output = sampler(OUTPUT_KNOTS)


def corpus(kind: str, rng: random.Random) -> str:
    """Text to cut values from: the repository's own source and documents, or random characters."""
    if kind == "random":
        alphabet = string.ascii_letters + string.digits + string.punctuation + " " * 12 + "\n" * 3
        return "".join(rng.choices(alphabet, k=4_000_000))
    parts = [p.read_text(encoding="utf-8", errors="replace") for p in sorted((REPO / "src").rglob("*.py"))]
    parts += [p.read_text(encoding="utf-8", errors="replace") for p in sorted((REPO / "documentation").rglob("*.md"))]
    return "\n".join(parts)


def owner_key(actor: str, subjects: list[str]) -> str:
    payload = json.dumps(["vfs.owner.v1", actor, subjects], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


class Maker:
    """Rows of a day: a share of calls are shell lines, each followed by the verb calls it made.

    ``share`` is the fraction of rows that are lines; each line is followed by
    ``round(1 / share) - 1`` verb calls that name it as their parent. ``keep_text``
    false makes the rows ``log_text=False`` makes.
    """

    def __init__(self, rng: random.Random, source: str, *, share: float, keep_text: bool = True) -> None:
        self.rng = rng
        self.source = source
        self.children = max(0, round(1 / share) - 1)
        self.keep_text = keep_text
        self.authorities: dict[str, tuple[str, str, str, str, str]] = {}

    def text(self, length: int) -> str:
        """A value of *length* characters cut from the corpus, then clipped to the bound."""
        if length <= 0:
            return ""
        start = self.rng.randrange(0, max(1, len(self.source) - min(length, LOG_TEXT_CHARS)))
        return self.source[start : start + min(length, LOG_TEXT_CHARS)]

    def authority(self) -> tuple[str, str, str, str, str]:
        user = f"user-{self.rng.randrange(1000):04d}@example.com"
        if user not in self.authorities:
            service = self.rng.random() < 0.8
            actor = "runner" if service else user
            subjects = [user]
            self.authorities[user] = (
                actor,
                "service" if service else "user",
                json.dumps(subjects, ensure_ascii=False, separators=(",", ":")),
                owner_key(actor, subjects),
                user,
            )
        return self.authorities[user]

    def group(self, at: datetime, step: timedelta) -> list[dict[str, object]]:
        """One line and the verb calls it made, the first at *at* and each *step* after the last."""
        line = self.line_row(at, step * (self.children + 1))
        rows = [line]
        for n in range(self.children):
            rows.append(self.verb_row(at + step * (n + 1), parent=str(line["call_id"])))
        return rows

    def rows(self, start: datetime, count: int) -> list[dict[str, object]]:
        step = timedelta(days=1) / DAY_ROWS
        out: list[dict[str, object]] = []
        at = start
        while len(out) < count:
            out.extend(self.group(at, step))
            at += step * (self.children + 1)
        return out[:count]

    def common(self, at: datetime, verb: str) -> dict[str, object]:
        actor, kind, subjects, key, source = self.authority()
        return {
            "call_id": str(ULID.from_datetime(at)),
            "parent_call_id": None,
            "started_at": at,
            "elapsed_ns": self.rng.randrange(1_000_000, 400_000_000),
            "verb": verb,
            "status": "ok",
            "error_kind": None,
            "exit_code": None,
            "rows": None,
            "rows_changed": None,
            "actor": actor,
            "actor_kind": kind,
            "provenance": "edge",
            "subjects": subjects,
            "owner_key": key,
            "source_identity": source,
            "mount": None,
            "mounts": 0,
            "path": None,
            "target": None,
            "path_count": 0,
            "paths": None,
            "session_id": f"conv_{self.rng.randrange(5000):05d}" if self.rng.random() < 0.6 else None,
            "turn_id": f"turn_{self.rng.randrange(40):03d}" if self.rng.random() < 0.6 else None,
            "job_id": None,
            "request_key": None,
            "arguments": None,
            "line": None,
            "stdout": None,
            "stderr": None,
            "stdout_chars": None,
            "stderr_chars": None,
            "error_message": None,
            "clipped": False,
            "version": None,
            "vid": None,
        }

    def directory(self) -> str:
        return f"/teams/team-{self.rng.randrange(40):02d}/projects/project-{self.rng.randrange(400):03d}"

    def line_row(self, at: datetime, window: timedelta) -> dict[str, object]:
        row = self.common(at, "cli")
        line_chars, out_chars = draw_line(self.rng), draw_output(self.rng)
        failed = self.rng.random() < 0.12
        row.update(
            elapsed_ns=int(window.total_seconds() * 1e9) - 1_000,
            status="error" if failed else "ok",
            exit_code=1 if failed else 0,
            path=self.directory(),
            path_count=1,
            stdout_chars=out_chars,
            stderr_chars=0,
        )
        if self.keep_text:
            row.update(
                arguments='{"stdin_chars":0}',
                line=self.text(line_chars),
                stdout=self.text(out_chars),
                stderr="",
                clipped=line_chars > LOG_TEXT_CHARS or out_chars > LOG_TEXT_CHARS,
            )
        return row

    def verb_row(self, at: datetime, *, parent: str | None) -> dict[str, object]:
        rng = self.rng
        verb = rng.choice(VERBS)
        row = self.common(at, verb)
        directory = f"{self.directory()}/docs"
        path = f"{directory}/note-{rng.randrange(10_000):05d}.md"
        many = verb in ("grep", "glob", "search") and rng.random() < 0.3
        count = rng.randrange(2, 41) if many else 1
        listed = [f"{directory}/part-{n:02d}" for n in range(min(count, LOG_PATHS))] if many else None
        failed = rng.random() < 0.05
        changed = verb in ("write", "edit") and not failed
        row.update(
            parent_call_id=parent,
            status="error" if failed else "ok",
            error_kind=rng.choice(ERROR_KINDS) if failed else None,
            rows=0 if failed else rng.randrange(1, 60),
            rows_changed=(1 if changed else 0) if verb in ("write", "edit") else None,
            mount="/",
            mounts=1,
            path=listed[0] if listed else path,
            path_count=count,
            paths=json.dumps(listed, separators=(",", ":")) if listed else None,
            version=rng.randrange(1, 40) if changed else None,
            vid=f"{rng.getrandbits(80):020x}" if changed else None,
        )
        if self.keep_text:
            row["arguments"] = json.dumps(self.arguments(verb), ensure_ascii=False, separators=(",", ":"))
            if failed:
                row["error_message"] = f"{row['error_kind']}: {path} could not be {verb}: {self.text(40)}"
        return row

    def arguments(self, verb: str) -> dict[str, object]:
        rng = self.rng
        if verb == "read":
            return {"offset": 0, "limit": 2000}
        if verb == "grep":
            return {"pattern": self.text(rng.randrange(4, 40)), "case_insensitive": False, "output": "content"}
        if verb == "glob":
            return {"pattern": "**/*.md"}
        if verb == "search":
            return {"query": self.text(rng.randrange(20, 120)), "k": 10}
        if verb == "write":
            return {"content_chars": rng.randrange(100, 40_000), "overwrite": True}
        if verb == "edit":
            return {"old_chars": rng.randrange(10, 400), "new_chars": rng.randrange(10, 400), "replace_all": False}
        return {}


# ---------------------------------------------------------------------------
# A place, a store and the kind of decision 14
# ---------------------------------------------------------------------------


class Place:
    """A SQLite file or a Postgres schema of the probe's own, with a ``KernelStore`` on it and the three tables."""

    def __init__(self, engine: str, url: str | None, folder: Path) -> None:
        self.engine = engine
        self.url = url
        self.folder = folder
        self.schema: str | None = None
        self.path: Path | None = None

    async def __aenter__(self) -> Place:
        if self.engine == "sqlite":
            self.path = self.folder / f"log-{uuid4().hex[:8]}.db"
            self.storage = SQLiteStorage(path=str(self.path))
        else:
            assert self.url is not None
            self.schema = f"vfs_m_{uuid4().hex[:10]}"
            await admin(self.url, f"CREATE SCHEMA {self.schema}")
            self.storage = PostgresStorage(url=self.url, schema=self.schema)
        place = self.storage.record_place
        assert place is not None
        self.store = KernelStore(place)
        self.metadata, self.calls, self.writers, self.losses = build_tables(place.schema)
        insert = sqlite_insert if self.engine == "sqlite" else pg_insert
        one = insert(self.calls).values({c.name: bindparam(c.name) for c in self.calls.c})
        self.one_row = one.on_conflict_do_nothing(index_elements=["call_id"])
        upsert = insert(self.writers).values({c.name: bindparam(c.name) for c in self.writers.c})
        kept = ("complete_through", "ended_at", "rows_put", "rows_written", "rows_dropped")
        self.upsert_writer = upsert.on_conflict_do_update(
            index_elements=["writer"], set_={name: upsert.excluded[name] for name in kept}
        )

        async def make(transaction) -> None:  # noqa: ANN001
            await (await transaction.connection()).run_sync(self.metadata.create_all)

        await self.store.commit(make)
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.store.close()
        await self.storage.close()
        if self.schema is not None:
            assert self.url is not None
            await admin(self.url, f"DROP SCHEMA {self.schema} CASCADE")
        elif self.path is not None:
            for suffix in ("", "-wal", "-shm"):
                Path(f"{self.path}{suffix}").unlink(missing_ok=True)

    def kind(self, name: str = "calls") -> tuple[BehindKind, dict[str, object]]:
        """The kind of decision 14, whose write also upserts its writer's row (decision 16), and that row."""
        writer = {
            "writer": str(ULID()),
            "host": socket.gethostname()[:255],
            "pid": os.getpid(),
            "started_at": datetime.now(UTC),
            "complete_through": None,
            "ended_at": None,
            "rows_put": 0,
            "rows_written": 0,
            "rows_dropped": 0,
        }

        async def write(store, transaction, rows) -> None:  # noqa: ANN001
            await transaction.execute(self.one_row, list(rows))
            writer["rows_written"] = int(writer["rows_written"]) + len(rows)
            writer["rows_put"] = writer["rows_written"]
            writer["complete_through"] = store.now()
            await transaction.execute(self.upsert_writer, dict(writer))

        return BehindKind(name, write, key=("call_id",)), writer

    async def fill(self, rows: list[dict[str, object]]) -> None:
        async def body(transaction) -> None:  # noqa: ANN001
            await self.store.insert_rows(transaction, self.calls, rows)

        await self.store.commit(body)

    async def sql(self, statement: str, **binds: object) -> list[tuple]:
        async def body(transaction) -> list[tuple]:  # noqa: ANN001
            return [tuple(r) for r in (await transaction.execute(text(statement), binds)).all()]

        return await self.store.query(body)

    def name(self, table: str) -> str:
        return f"{self.schema}.{table}" if self.schema else table


async def admin(url: str, statement: str) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            await connection.execute(text(statement))
    finally:
        await engine.dispose()


class Counter:
    """The statements one engine was sent, with the bind count of each."""

    def __init__(self, engine) -> None:  # noqa: ANN001
        self.sent: list[tuple[str, str]] = []
        self.writer_upserts = 0
        event.listen(engine.sync_engine, "before_cursor_execute", self._record)

    def _record(self, _conn, _cursor, statement, parameters, _context, many) -> None:  # noqa: ANN001
        self.writer_upserts += "vfs_call_writers" in statement
        sized = isinstance(parameters, (tuple, list, dict))
        shown = f"{len(parameters)} rows of {len(parameters[0])} binds" if many else f"{len(parameters) if sized else 0} binds"
        self.sent.append((" ".join(statement.split())[:40], shown))

    def take(self) -> list[tuple[str, str]]:
        sent, self.sent = self.sent, []
        return sent


async def paused(work) -> tuple[float, float]:  # noqa: ANN001
    """Run *work*; return its time and the longest pause of a task that sleeps 0.5 ms beside it, in ms."""
    gaps: list[float] = [0.0]
    done = asyncio.Event()

    async def beat() -> None:
        last = time.perf_counter()
        while not done.is_set():
            await asyncio.sleep(0.0005)
            now = time.perf_counter()
            gaps.append(now - last - 0.0005)
            last = now

    task = asyncio.create_task(beat())
    await asyncio.sleep(0)
    began = time.perf_counter()
    await work()
    took = time.perf_counter() - began
    done.set()
    await task
    return took * 1000, max(gaps) * 1000


def sqlite_time(at: datetime) -> str:
    """A time as SQLAlchemy stores ``DateTime`` on SQLite, for the raw driver's binds."""
    return at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def section_mix(source: str) -> None:
    print("== mix: the lengths the row maker draws (200,000 draws each), against the recorded ones")
    rng = random.Random(7)
    for name, draw, recorded in (
        ("shell line", draw_line, "p50 260, p90 960, p99 5,640, mean cut at 8,192: 520, over 8,192: 0.486%"),
        ("output", draw_output, "p50 1,219, p90 7,318, p99 21,450, mean cut at 8,192: 2,313, over 8,192: 8.445%"),
    ):
        values = sorted(draw(rng) for _ in range(200_000))
        n = len(values)
        cut = sum(min(v, LOG_TEXT_CHARS) for v in values) / n
        over = sum(v > LOG_TEXT_CHARS for v in values) / n
        print(
            f"   {name}: p50 {values[n // 2]:,}, p90 {values[int(n * 0.9)]:,}, p99 {values[int(n * 0.99)]:,}, "
            f"mean cut at 8,192: {cut:,.0f}, over 8,192: {over:.3%}   (recorded: {recorded})"
        )
    print(f"   corpus the text is cut from: {len(source):,} characters")


async def section_sizes(args: argparse.Namespace, folder: Path, sources: dict[str, str]) -> None:
    print(f"== sizes: one day of {DAY_ROWS:,} rows a variant, bytes a row")
    variants = [("text, a third are lines", 1 / 3, True, "repo"), ("text, a half are lines", 1 / 2, True, "repo")]
    if args.engine == "postgres":
        variants.append(("random text, a third are lines", 1 / 3, True, "random"))
    variants.append(("log_text=False, a third are lines", 1 / 3, False, "repo"))
    for label, share, keep, kind in variants:
        async with Place(args.engine, args.url, folder) as place:
            maker = Maker(random.Random(11), sources[kind], share=share, keep_text=keep)
            start = datetime(2026, 11, 1, tzinfo=UTC)
            made = maker.rows(start, DAY_ROWS)
            chars = sum(len(str(r[c])) for r in made for c in ("arguments", "line", "stdout", "stderr", "error_message") if r[c])
            for n in range(0, DAY_ROWS, 5_000):
                await place.fill(made[n : n + 5_000])
            sizes = await measure(place)
            total = sum(sizes.values())
            shown = ", ".join(f"{k} {v / DAY_ROWS:,.0f}" for k, v in sizes.items())
            print(f"   {label}: {total / DAY_ROWS:,.0f} bytes a row ({shown}); text characters a row {chars / DAY_ROWS:,.0f}")
            for per_day in (150_000, 200_000):
                print(f"      a year at {per_day:,} a day (arithmetic): {total / DAY_ROWS * per_day * 365 / 2**30:,.1f} GiB")


async def measure(place: Place) -> dict[str, int]:
    """Bytes of the call table and of each of its relations."""
    if place.engine == "sqlite":
        assert place.path is not None
        connection = sqlite3.connect(place.path)
        try:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            found = connection.execute(
                "SELECT name, sum(pgsize) FROM dbstat WHERE name LIKE '%vfs_calls%' GROUP BY name ORDER BY name"
            ).fetchall()
        finally:
            connection.close()
        names = {"vfs_calls": "table", "sqlite_autoindex_vfs_calls_1": "primary key", "ix_vfs_calls_started_at": "time index"}
        return {names.get(name, name): size for name, size in found}
    await admin(place.url or "", f"VACUUM (ANALYZE) {place.name('vfs_calls')}")
    rows = await place.sql(
        "SELECT pg_relation_size(c.oid), coalesce(pg_relation_size(nullif(c.reltoastrelid, 0)), 0), "
        "coalesce((SELECT sum(pg_relation_size(indexrelid)) FROM pg_index WHERE indrelid = c.reltoastrelid), 0), "
        "pg_relation_size(CAST(:pk AS regclass)), pg_relation_size(CAST(:ix AS regclass)) "
        "FROM pg_class c WHERE c.oid = CAST(:t AS regclass)",
        t=place.name("vfs_calls"),
        pk=place.name("vfs_calls_pkey"),
        ix=place.name("ix_vfs_calls_started_at"),
    )
    heap, toast, toast_index, pk, ix = rows[0]
    return {"table": heap, "TOAST": toast, "TOAST index": int(toast_index), "primary key": pk, "time index": ix}


async def section_flush(args: argparse.Namespace, folder: Path, sources: dict[str, str]) -> None:
    driver = args.url.split("+")[1].split(":")[0] if args.url else "aiosqlite"
    print(f"== flush: the rows' single-row statement and the writer's upsert in one transaction ({args.engine}, {driver})")
    print(f"   {'rows':<26}{'size':>6}{'flush ms':>11}{'loop pause ms':>15}   (median of 15)")
    for label, keep in (("text, a third are lines", True), ("log_text=False", False)):
        async with Place(args.engine, args.url, folder) as place:
            kind, _ = place.kind()
            place.store.register_behind(kind)
            maker = Maker(random.Random(13), sources["repo"], share=1 / 3, keep_text=keep)
            counter = Counter(place.store.engine)
            at = datetime(2026, 11, 2, tzinfo=UTC)
            for size in (1, 64, FLUSH_ROWS):
                times, pauses = [], []
                for repeat in range(16):
                    rows = maker.rows(at, size)
                    at += timedelta(minutes=1)

                    async def work(rows=rows) -> None:
                        place.store.put_behind(kind, rows)
                        await place.store.drain()

                    counter.take()
                    took, pause = await paused(work)
                    sent = counter.take()
                    if repeat:  # the first of each size warms the statement cache
                        times.append(took)
                        pauses.append(pause)
                print(f"   {label:<26}{size:>6}{statistics.median(times):>11.1f}{statistics.median(pauses):>15.1f}")
                if keep and size in (1, FLUSH_ROWS):
                    print(f"      sent: {sent}")


def section_cap(folder: Path) -> None:
    print("== cap: the 36-column multi-row form of 1,024 rows on SQLite")
    connection = sqlite3.connect(":memory:")
    print(f"   SQLITE_LIMIT_VARIABLE_NUMBER of the linked SQLite {sqlite3.sqlite_version}: "
          f"{connection.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER):,}")
    connection.close()
    metadata, calls, _, _ = build_tables(None)
    rows = Maker(random.Random(17), "x" * 100_000, share=1 / 3).rows(datetime(2026, 11, 3, tzinfo=UTC), FLUSH_ROWS)
    engine = create_engine(f"sqlite:///{folder / 'cap.db'}")
    try:
        metadata.create_all(engine)
        statement = sqlite_insert(calls).values(rows).on_conflict_do_nothing(index_elements=["call_id"])
        compiled = statement.compile(dialect=engine.dialect)
        print(f"   one multi-row statement: {len(compiled.params):,} binds")
        try:
            with engine.begin() as connection:
                connection.execute(statement)
            print("   sent whole: accepted")
        except Exception as exc:  # noqa: BLE001 - the refusal is what is measured
            print(f"   sent whole: refused, {type(exc).__name__}: {str(exc.orig if hasattr(exc, 'orig') else exc)[:60]}")
    finally:
        engine.dispose()


async def section_cap_store(folder: Path) -> None:
    async with Place("sqlite", None, folder) as place:
        rows = Maker(random.Random(19), "x" * 100_000, share=1 / 3).rows(datetime(2026, 11, 3, tzinfo=UTC), FLUSH_ROWS)
        counter = Counter(place.store.engine)

        async def body(transaction) -> None:  # noqa: ANN001
            await place.store.upsert_rows(transaction, place.calls, rows, key=("call_id",), update=())

        took, pause = await paused(lambda: place.store.commit(body))
        sent = [s for s in counter.take() if s[0].startswith("INSERT")]
        print(f"   the store's upsert_rows, budget {place.store.parameter_budget:,} binds: {len(sent)} statements, "
              f"{[s[1] for s in sent]}; {took:.1f} ms, loop paused {pause:.1f} ms")


def section_build(source: str) -> None:
    print("== build: the interpreter's cost of one row, and what a waiting row holds")
    long_line = source[:20_000]
    long_out = source[20_000:45_000]
    long_err = source[45_000:60_000]
    authority = ("runner", "service", '["user-0001@example.com"]', "0" * 64, "user-0001@example.com")

    def storable(value: str) -> str:
        if "\x00" in value:
            value = value.replace("\x00", "�")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            value = value.encode("utf-8", "surrogatepass").decode("utf-8", "replace")
        return value

    def clip(value: str) -> tuple[str, bool]:
        return (value[:LOG_TEXT_CHARS], True) if len(value) > LOG_TEXT_CHARS else (value, False)

    def build(verb: str, arguments: dict[str, object], line: str | None, out: str | None, err: str | None) -> dict:
        clipped = False
        kept: dict[str, object] = {}
        for name, value in arguments.items():
            if isinstance(value, str):
                value, cut = clip(value)
                clipped |= cut
            kept[name] = value
        texts = {}
        for name, value in (("line", line), ("stdout", out), ("stderr", err)):
            if value is None:
                texts[name] = None
                continue
            value, cut = clip(value)
            clipped |= cut
            texts[name] = storable(value)
        actor, kind, subjects, key, identity = authority
        return {
            "call_id": str(ULID()), "parent_call_id": None, "started_at": datetime.now(UTC), "elapsed_ns": 1_234_567,
            "verb": verb, "status": "ok", "error_kind": None, "exit_code": 0 if line is not None else None,
            "rows": None, "rows_changed": None, "actor": actor, "actor_kind": kind, "provenance": "edge",
            "subjects": subjects, "owner_key": key, "source_identity": identity, "mount": None, "mounts": 0,
            "path": storable("/teams/team-01/projects/project-001"), "target": None, "path_count": 1, "paths": None,
            "session_id": None, "turn_id": None, "job_id": None, "request_key": None,
            "arguments": storable(json.dumps(kept, ensure_ascii=False, separators=(",", ":"))),
            "line": texts["line"], "stdout": texts["stdout"], "stderr": texts["stderr"],
            "stdout_chars": len(out) if out is not None else None, "stderr_chars": len(err) if err is not None else None,
            "error_message": None, "clipped": clipped, "version": None, "vid": None,
        }

    cases = {
        "a read, small arguments": lambda: build("read", {"offset": 0, "limit": 2000}, None, None, None),
        "a grep, a 20,000-character pattern": lambda: build("grep", {"pattern": long_line, "case_insensitive": False}, None, None, None),
        "a line, three clips of 8,192 and its arguments": lambda: build("cli", {"stdin_chars": 0}, long_line, long_out, long_err),
    }
    for name, make in cases.items():
        for _ in range(500):
            make()
        repeats = 20_000
        began = time.perf_counter()
        for _ in range(repeats):
            make()
        print(f"   {name}: {(time.perf_counter() - began) / repeats * 1e6:.1f} microseconds")
    def held(make, count: int = 1_024) -> float:
        tracemalloc.start()
        before = tracemalloc.get_traced_memory()[0]
        rows = [make() for _ in range(count)]
        after = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()
        assert len(rows) == count
        return (after - before) / count

    wide_paths = json.dumps([f"/{'p' * 120}/{n:02d}" for n in range(16)])[:2047] + "]"
    one_k = "/" + "q" * 1023

    def widest_without_text() -> dict:
        row = build("move", {}, None, None, None)
        row.update(paths=(wide_paths + " ")[:-1], path=one_k[:1023] + "a", target=one_k[:1023] + "b",
                   mount=one_k[:1023] + "c", arguments=None, stdout_chars=None, stderr_chars=None)
        return row

    ascii_text = [part.encode("ascii", "ignore").decode("ascii") for part in (long_line, long_out, long_err)]
    lines_of = {
        "ASCII": ascii_text,
        "one character of U+0100 to U+FFFF in each clip, as an em dash": ["—" + t for t in ascii_text],
        "one character past U+FFFF in each clip, as an emoji": ["\U0001f600" + t for t in ascii_text],
    }
    sizes = {}
    for label, (line, out, err) in lines_of.items():
        sizes[f"a line row, three clips of 8,192, {label}"] = held(
            lambda line=line, out=out, err=err: build("cli", {"stdin_chars": 0}, line, out, err)
        )
    sizes["the widest row without text (16 paths, three 1 KB paths)"] = held(widest_without_text)
    sizes["a read row with text"] = held(cases["a read, small arguments"])
    for name, size in sizes.items():
        print(f"   {name}: {size:,.0f} bytes held")
    text_rows, other = FLUSH_ROWS, 16_384 - FLUSH_ROWS
    for name in [n for n in sizes if n.startswith("a line row")]:
        worst = text_rows * sizes[name] + other * sizes["the widest row without text (16 paths, three 1 KB paths)"]
        print(f"   a full buffer, 1,024 rows of '{name}' and 15,360 widest without text (arithmetic): {worst / 2**20:,.0f} MiB")


async def section_complete(args: argparse.Namespace, folder: Path) -> None:
    print("== complete: the reader's query of decision 16")
    query = (
        "SELECT 'lost' AS state, writer, first_started_at AS since, last_started_at AS until, rows "
        "FROM {losses} WHERE last_started_at >= :a AND first_started_at < :b "
        "UNION ALL "
        "SELECT 'unknown after', writer, complete_through, NULL, NULL "
        "FROM {writers} WHERE started_at < :b AND ended_at IS NULL AND complete_through < :b"
    )
    for writers_count, losses_count in ((8, 5), (10_000, 200)):
        async with Place(args.engine, args.url, folder) as place:
            rng = random.Random(29)
            base = datetime(2026, 10, 1, tzinfo=UTC)
            writers, losses = [], []
            for n in range(writers_count):
                began = base + timedelta(seconds=rng.randrange(0, 60 * 86400))
                ended = rng.random() < 0.9
                through = began + timedelta(seconds=rng.randrange(60, 86400))
                writers.append({"writer": str(ULID.from_datetime(began)), "host": f"host-{n % 16}", "pid": 1000 + n,
                                "started_at": began, "complete_through": through,
                                "ended_at": through if ended else None, "rows_put": 1000, "rows_written": 990,
                                "rows_dropped": 10})
            for n in range(losses_count):
                first = base + timedelta(seconds=rng.randrange(0, 60 * 86400))
                losses.append({"writer": writers[n % writers_count]["writer"], "episode": n, "reason": "bound",
                               "rows": 100, "first_started_at": first, "last_started_at": first + timedelta(minutes=3),
                               "recorded_at": first + timedelta(minutes=4)})

            async def body(transaction) -> None:  # noqa: ANN001
                await place.store.insert_rows(transaction, place.writers, writers)
                await place.store.insert_rows(transaction, place.losses, losses)

            await place.store.commit(body)
            sql = query.format(losses=place.name("vfs_call_losses"), writers=place.name("vfs_call_writers"))
            a, b = base + timedelta(days=30), base + timedelta(days=31)
            plan, times, found = await explain_and_time(place, sql, {"a": a, "b": b})
            print(f"   {writers_count:,} writers, {losses_count:,} losses, a window of one day: {found} rows; "
                  f"first {times[0]:.2f} ms, then median {statistics.median(times[1:]):.2f} ms")
            print(f"      plan: {plan}")


async def explain_and_time(place: Place, sql: str, binds: dict[str, object]) -> tuple[list[str], list[float], int]:
    """The plan of *sql* and four times of it, the first cold from the statement's view."""
    if place.engine == "sqlite":
        assert place.path is not None
        raw = {k: sqlite_time(v) if isinstance(v, datetime) else v for k, v in binds.items()}
        connection = sqlite3.connect(place.path)
        try:
            plan = [r[3] for r in connection.execute(f"EXPLAIN QUERY PLAN {sql}", raw)]
            times, found = [], 0
            for _ in range(4):
                began = time.perf_counter()
                found = len(connection.execute(sql, raw).fetchall())
                times.append((time.perf_counter() - began) * 1000)
        finally:
            connection.close()
        return plan, times, found
    lines = await place.sql(f"EXPLAIN (ANALYZE, BUFFERS, SUMMARY ON) {sql}", **binds)
    plan = pg_plan([str(line[0]) for line in lines])
    times, found = [], 0
    for _ in range(4):
        began = time.perf_counter()
        found = len(await place.sql(sql, **binds))
        times.append((time.perf_counter() - began) * 1000)
    return plan, times, found


def pg_plan(lines: list[str]) -> list[str]:
    """A Postgres plan's nodes, without their cost estimates, and the server's execution time."""
    kept = [line.strip() for line in lines if "(cost=" in line or line.strip().startswith("Execution Time")]
    return [re.sub(r"\s*\(cost=[^)]*\)", "", line).replace("->  ", "") for line in kept]


async def section_writer(args: argparse.Namespace, folder: Path, sources: dict[str, str]) -> None:
    rate, calm, held, after = 20, args.writer_seconds[0], args.writer_seconds[1], args.writer_seconds[2]
    print(f"== writer: one writer's row upserted at every flush, {rate} flushes a second; {calm} s alone, "
          f"{held} s beside a transaction that holds a snapshot open, {after} s after it ends")
    async with Place(args.engine, args.url, folder) as place:
        kind, writer = place.kind()
        place.store.register_behind(kind)
        maker = Maker(random.Random(31), sources["repo"], share=1 / 3)
        counter = Counter(place.store.engine)
        stats_sql = (
            "SELECT n_tup_ins, n_tup_upd, n_tup_hot_upd, n_tup_newpage_upd, n_dead_tup, n_live_tup, "
            "autovacuum_count, pg_relation_size(relid), "
            "(SELECT pg_relation_size(indexrelid) FROM pg_index WHERE indrelid = relid) "
            "FROM pg_stat_user_tables WHERE schemaname = :s AND relname = 'vfs_call_writers'"
        )
        print("   seconds  flushes  inserts  updates  hot  newpage  dead  live  autovacuums  table bytes  key bytes")
        holder_engine = create_async_engine(args.url, isolation_level="REPEATABLE READ")
        began = time.perf_counter()
        flushes = 0
        holder = None
        phase_ends = (calm, calm + held, calm + held + after)
        next_sample = 0.0
        try:
            while (elapsed := time.perf_counter() - began) < phase_ends[2]:
                if holder is None and phase_ends[0] <= elapsed < phase_ends[1]:
                    holder = await holder_engine.connect()
                    await holder.execute(text(f"SELECT count(*) FROM {place.name('vfs_call_writers')}"))
                if holder is not None and elapsed >= phase_ends[1]:
                    await holder.commit()
                    await holder.close()
                    holder = None
                if elapsed >= next_sample:
                    await asyncio.sleep(0.6)  # a backend reports its counts at most each second
                    row = (await place.sql(stats_sql, s=place.schema))[0]
                    print(f"   {elapsed:7.0f}  {flushes:7d}  " + "  ".join(f"{v}" for v in row))
                    next_sample += 30.0
                tick = began + (flushes + 1) / rate
                place.store.put_behind(kind, maker.rows(datetime.now(UTC), 1))
                await place.store.drain()
                flushes += 1
                await asyncio.sleep(max(0.0, tick - time.perf_counter()))
        finally:
            if holder is not None:
                await holder.close()
            await holder_engine.dispose()
        await asyncio.sleep(1.2)
        row = (await place.sql(stats_sql, s=place.schema))[0]
        print(f"   {time.perf_counter() - began:7.0f}  {flushes:7d}  " + "  ".join(f"{v}" for v in row))
        upserts = counter.writer_upserts
        print(f"   flushes {flushes:,} in {time.perf_counter() - began:.0f} s; writer upserts sent {upserts:,}; "
              f"rows written {writer['rows_written']:,}")


async def section_year(args: argparse.Namespace, folder: Path, sources: dict[str, str]) -> None:
    days = args.days
    print(f"== year: a table of {days} days of {DAY_ROWS:,} rows, a third of them lines, with text")
    async with Place(args.engine, args.url, folder) as place:
        maker = Maker(random.Random(37), sources["repo"], share=1 / 3)
        start = datetime(2026, 11, 1, tzinfo=UTC) - timedelta(days=days)
        began = time.perf_counter()
        for day in range(days):
            at = start + timedelta(days=day)
            made = maker.rows(at, DAY_ROWS)
            for n in range(0, DAY_ROWS, 5_000):
                await place.fill(made[n : n + 5_000])
            if (day + 1) % 5 == 0 or day + 1 == days:
                print(f"   filled {day + 1} days in {time.perf_counter() - began:,.0f} s", flush=True)
            if time.perf_counter() > args.stop_at:
                print(f"   stopped filling at the deadline after {day + 1} days")
                days = day + 1
                break
        total_rows = days * DAY_ROWS
        sizes = await measure(place)
        total = sum(sizes.values())
        shown = ", ".join(f"{k} {v / total_rows:,.0f}" for k, v in sizes.items())
        print(f"   {total_rows:,} rows, {total / 2**30:.2f} GiB: {total / total_rows:,.0f} bytes a row ({shown})")

        last = start + timedelta(days=days - 1)
        lines = await place.sql(
            f"SELECT call_id, started_at, elapsed_ns, subjects FROM {place.name('vfs_calls')} "
            "WHERE started_at >= :a AND started_at < :b AND verb = 'cli' LIMIT 1",
            a=last + timedelta(hours=12),
            b=last + timedelta(hours=13),
        )
        line_id, line_at, line_ns, subjects = lines[0]
        if isinstance(line_at, str):
            line_at = datetime.fromisoformat(line_at).replace(tzinfo=UTC)
        table = place.name("vfs_calls")
        queries = {
            "calls per actor in a day": (
                f"SELECT actor, count(*), sum(rows) FROM {table} WHERE started_at >= :a AND started_at < :b GROUP BY actor",
                {"a": last, "b": last + timedelta(days=1)},
            ),
            "the slowest verbs in a day, mean and max": (
                f"SELECT verb, avg(elapsed_ns), max(elapsed_ns), count(*) FROM {table} "
                "WHERE started_at >= :a AND started_at < :b GROUP BY verb ORDER BY 2 DESC",
                {"a": last, "b": last + timedelta(days=1)},
            ),
            "refusals by error_kind in a week": (
                f"SELECT error_kind, count(*) FROM {table} "
                "WHERE started_at >= :a AND started_at < :b AND status = 'error' GROUP BY error_kind",
                {"a": last - timedelta(days=6), "b": last + timedelta(days=1)},
            ),
            "one caller's calls in a day": (
                f"SELECT call_id, verb, path, status FROM {table} "
                "WHERE started_at >= :a AND started_at < :b AND subjects = :s ORDER BY started_at",
                {"a": last, "b": last + timedelta(days=1), "s": subjects},
            ),
            "every call of one line, by its window": (
                f"SELECT call_id, verb, path, status FROM {table} "
                "WHERE started_at >= :a AND started_at <= :b AND parent_call_id = :p ORDER BY started_at",
                {"a": line_at, "b": line_at + timedelta(microseconds=line_ns // 1000 + 1), "p": line_id},
            ),
            "every call of one line, with no window": (
                f"SELECT call_id, verb, path, status FROM {table} WHERE parent_call_id = :p",
                {"p": line_id},
            ),
            "one line's own row and what it printed": (
                f"SELECT line, stdout, stderr, exit_code FROM {table} WHERE call_id = :p",
                {"p": line_id},
            ),
        }
        for name, (sql, binds) in queries.items():
            plan, times, found = await explain_and_time(place, sql, binds)
            print(f"   {name}: {found:,} rows; first {times[0]:.1f} ms, then median {statistics.median(times[1:]):.1f} ms")
            print(f"      plan: {plan}")

        cut = start + timedelta(days=1)
        destroy_sql = (
            f"DELETE FROM {table} WHERE call_id IN (SELECT call_id FROM {table} "
            "WHERE started_at <= :cut ORDER BY started_at LIMIT :n)"
        )
        if place.engine == "sqlite":
            assert place.path is not None
            connection = sqlite3.connect(place.path)
            try:
                plan = [r[3] for r in connection.execute(f"EXPLAIN QUERY PLAN {destroy_sql}", {"cut": sqlite_time(cut), "n": DESTROY_CHUNK})]
            finally:
                connection.close()
        else:
            plan = pg_plan([str(r[0]) for r in await place.sql(f"EXPLAIN {destroy_sql}", cut=cut, n=DESTROY_CHUNK)])
        print(f"   destroy chunk plan: {plan}")
        counter = Counter(place.store.engine)
        for n in range(5):

            async def destroy(transaction) -> int:  # noqa: ANN001
                return await place.store.delete_where(
                    transaction, place.calls, key=place.calls.c.call_id, where=place.calls.c.started_at <= cut,
                    limit=DESTROY_CHUNK, order_by=place.calls.c.started_at,
                )

            took, pause = await paused(lambda: place.store.commit(destroy))
            sent = [s for s in counter.take() if s[0].startswith("DELETE")]
            print(f"   destroy chunk {n + 1}: {took:.1f} ms, loop paused {pause:.1f} ms, {sent}")


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------


async def main(args: argparse.Namespace) -> None:
    sections = args.sections.split(",") if args.sections else [
        s for s in SECTIONS if (args.engine == "sqlite" or s not in ("cap", "build", "mix"))
        and (args.engine == "postgres" or s != "writer")
    ]
    print(f"engine {args.engine}; SQLite {sqlite3.sqlite_version}; Python {sys.version.split()[0]}; sections {sections}")
    if args.engine == "postgres":
        engine = create_async_engine(args.url)
        async with engine.connect() as connection:
            print((await connection.execute(text("SELECT version()"))).scalar_one().split(" on ")[0])
            for setting in ("shared_buffers", "default_toast_compression", "autovacuum_naptime", "synchronous_commit"):
                print(f"   {setting} = {(await connection.execute(text(f'SHOW {setting}'))).scalar_one()}")
        await engine.dispose()
    rng = random.Random(3)
    sources = {"repo": corpus("repo", rng)}
    if "sizes" in sections and args.engine == "postgres":
        sources["random"] = corpus("random", rng)
    with tempfile.TemporaryDirectory(dir=args.folder) as name:
        folder = Path(name)
        for section in sections:
            began = time.perf_counter()
            if section == "mix":
                section_mix(sources["repo"])
            elif section == "sizes":
                await section_sizes(args, folder, sources)
            elif section == "flush":
                await section_flush(args, folder, sources)
            elif section == "cap":
                section_cap(folder)
                await section_cap_store(folder)
            elif section == "build":
                section_build(sources["repo"])
            elif section == "complete":
                await section_complete(args, folder)
            elif section == "writer":
                await section_writer(args, folder, sources)
            elif section == "year":
                await section_year(args, folder, sources)
            print(f"   ({section}: {time.perf_counter() - began:,.0f} s)", flush=True)


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("sqlite", "postgres"), required=True)
    parser.add_argument("--url")
    parser.add_argument("--sections")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--writer-seconds", type=lambda v: tuple(int(x) for x in v.split(",")), default=(180, 120, 90))
    parser.add_argument("--folder", default=None)
    parser.add_argument("--deadline", type=float, default=3_000.0)
    args = parser.parse_args()
    args.stop_at = time.perf_counter() + args.deadline * 0.6
    with contextlib.suppress(KeyboardInterrupt):
        try:
            asyncio.run(asyncio.wait_for(main(args), args.deadline))
        except TimeoutError:
            print(f"stopped at the deadline of {args.deadline:.0f} s; what was made was dropped")


if __name__ == "__main__":
    run()
