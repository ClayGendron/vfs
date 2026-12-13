"""What the write that saves a cut stream costs on each engine, and whether ``search`` returns it today.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_4_what_saving_cut_output_costs_on_each_engine.py

It drives the public API of ``dev`` as it is, on a SQLite file in a temporary directory and on the
scratch Postgres 16 at ``host=/var/run/postgresql port=15419``, in the schema ``probe_part_4``,
which it drops first and last; pgvector is installed inside that schema, so the drop removes it.
Statements are counted on the storage's engine with SQLAlchemy's ``before_cursor_execute`` event,
one count a statement sent, ``executemany`` counted once. The bytes of a body are read back from
``vfs_content`` and ``vfs_versions`` after the saves.

The folder ``/tmp/ann/thread-7`` is made by the system authority, as part 3 makes it, and ``ann``
is given ``read_write`` there by a grant, which stands in for part 3's right that is never stored.
Each save is one ``write`` of ``output/<stem>.stdout.txt`` with ``if_absent=True`` and
``parents=True``. Nothing is asserted: the output is the finding.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections import Counter
from pathlib import Path as FilePath
from typing import Any

import psycopg
from sqlalchemy import event, text

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
FOLDER = "/tmp/ann/thread-7"
SCHEMA = "probe_part_4"
LIBPQ = "host=/var/run/postgresql port=15419 user=postgres dbname=vfs"
POSTGRES_URL = "postgresql+psycopg://postgres@/vfs?host=/var/run/postgresql&port=15419"
RARE = "quokkaword"
SIZES = {
    "just past the reply, 40,000 characters": 40_000,
    "the measured mean, 108,129 characters": 108_129,
    "1 MiB": 1 << 20,
    "16 MiB, the default output_bytes": 16 << 20,
}


class Meter:
    """Counts the statements sent on one engine, by their first word."""

    def __init__(self) -> None:
        self.words: Counter[str] = Counter()

    def __call__(self, conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        self.words[statement.lstrip().split(None, 1)[0].upper()] += 1

    def take(self) -> str:
        total = sum(self.words.values())
        shown = ", ".join(f"{word} {count}" for word, count in sorted(self.words.items()))
        self.words.clear()
        return f"{total} ({shown})"


def stream_of(characters: int) -> str:
    """A stream of whole numbered lines, ``characters`` long, with the rare word on its last line."""
    lines: list[str] = []
    size = 0
    n = 0
    while size < characters:
        n += 1
        line = f"{n}\n"
        lines.append(line)
        size += len(line)
    lines[-1] = f"{RARE}\n"
    return "".join(lines)


async def stored(storage: Any, prefix: str, path: str) -> str:
    """The characters of one file's body kept in ``vfs_content`` and in each kind of ``vfs_versions`` row."""
    async with storage.engine.connect() as connection:
        entry = (
            await connection.execute(text(f"SELECT entry_id FROM {prefix}vfs_entries WHERE path = :p"), {"p": path})
        ).scalar_one()
        live = (
            await connection.execute(
                text(f"SELECT coalesce(sum(length(content)), 0) FROM {prefix}vfs_content WHERE entry_id = :e"),
                {"e": entry},
            )
        ).scalar_one()
        kinds = (
            await connection.execute(
                text(
                    f"SELECT payload_kind, count(*), coalesce(sum(length(content)), 0) FROM {prefix}vfs_versions "
                    "WHERE entry_id = :e GROUP BY payload_kind"
                ),
                {"e": entry},
            )
        ).all()
    shown = ", ".join(f"{kind}: {count} row, {size:,} characters" for kind, count, size in kinds)
    return f"vfs_content {live:,} characters; vfs_versions {shown}"


def told(outcome: Any) -> str:
    if outcome.success:
        rows = getattr(outcome, "rows", None)
        return "ok" if rows is None else f"ok, {len(rows)} rows"
    return ", ".join(sorted({str(e.kind) for e in outcome.errors}))


async def run(engine_name: str, storage: Any, prefix: str) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)
    meter = Meter()
    event.listen(storage.engine.sync_engine, "before_cursor_execute", meter)
    try:
        print(f"## {engine_name}\n")
        await fs.mkdir(FOLDER, parents=True, authority=SYSTEM)
        await fs.grant(FOLDER, "ann", "read_write", authority=SYSTEM)
        await fs.grant("/", "bob", "read_write", authority=SYSTEM)
        warm = await fs.write(path=f"{FOLDER}/warm.txt", content="x\n", authority=ANN)
        meter.take()
        print(f"- set-up: the folder, two grants and one warming write by ann -> {told(warm)}\n")
        print("| save | statements | rows answered |")
        print("|---|---|---|")
        first = True
        for label, size in SIZES.items():
            body = stream_of(size)
            path = f"{FOLDER}/output/out_{size}.stdout.txt"
            saved = await fs.write(path=path, content=body, if_absent=True, parents=True, authority=ANN)
            what = "first save, `output/` made" if first else "a later save"
            print(f"| {what}, {label} | {meter.take()} | {told(saved)} |")
            first = False
        again = await fs.write(
            path=f"{FOLDER}/output/out_40000.stdout.txt", content="y\n", if_absent=True, parents=True, authority=ANN
        )
        print(f"| a save to a name that stands, `if_absent=True` | {meter.take()} | {told(again)} |")
        pair = [
            Entry(path=f"{FOLDER}/output/out_pair.stdout.txt", content=stream_of(40_000)),
            Entry(path=f"{FOLDER}/output/out_pair.stderr.txt", content=stream_of(40_000)),
        ]
        both = await fs.write(pair, if_absent=True, parents=True, authority=ANN)
        print(f"| both streams, one call of two entries, 40,000 characters each | {meter.take()} | {told(both)} |")
        plain = await fs.write(path=f"{FOLDER}/output/plain.stdout.txt", content=stream_of(40_000), authority=ANN)
        print(f"| 40,000 characters with neither `if_absent` nor `parents` | {meter.take()} | {told(plain)} |")
        read_back = await fs.read(f"{FOLDER}/output/out_{1 << 20}.stdout.txt", authority=ANN)
        whole = read_back.rows[0].content if read_back.rows else None
        print(f"\n- the 1 MiB save read back whole by ann: {whole == stream_of(1 << 20)}")
        print(f"- what the 1 MiB save keeps: {await stored(storage, prefix, f'{FOLDER}/output/out_{1 << 20}.stdout.txt')}")
        grepped = await fs.grep(RARE, paths=[f"{FOLDER}/output"], authority=ANN)
        print(f"- grep of the rare word under `output/` by ann: {told(grepped)}")
        print("\n### search, before any index pass\n")
        for who, authority in (("the system", SYSTEM), ("ann, the folder's own caller", ANN), ("bob, who holds `/`", BOB)):
            found = await fs.search(RARE, authority=authority)
            paths = sorted({str(row.path) for row in getattr(found, "rows", [])})
            print(f"- search {RARE!r} as {who}: {told(found)}; paths: {paths}")
        meter.take()
    finally:
        event.remove(storage.engine.sync_engine, "before_cursor_execute", meter)
        await fs.close()
    print()


def drop_schema() -> None:
    with psycopg.connect(LIBPQ, autocommit=True) as connection:
        connection.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


def make_schema() -> None:
    """The schema, with pgvector installed inside it, so that dropping the schema removes the extension too."""
    with psycopg.connect(LIBPQ, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {SCHEMA}")
        connection.execute(f"CREATE EXTENSION IF NOT EXISTS vector SCHEMA {SCHEMA}")


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        await run("SQLite, a file", SQLiteStorage(path=FilePath(directory) / "probe.db"), "")
    drop_schema()
    make_schema()
    try:
        await run("Postgres 16", PostgresStorage(url=POSTGRES_URL, schema=SCHEMA), f"{SCHEMA}.")
    finally:
        drop_schema()
    print("The schema probe_part_4 was dropped.")


asyncio.run(main())
