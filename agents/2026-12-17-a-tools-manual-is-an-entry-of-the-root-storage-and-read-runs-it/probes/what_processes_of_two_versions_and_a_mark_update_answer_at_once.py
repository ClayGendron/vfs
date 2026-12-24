"""What processes of two versions answer when they write different manuals at the same paths at once, and what an update of a mark answers.

Run from the repository root, with a Postgres server whose URL is in ``VFS_TEST_POSTGRES_URL``:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@localhost:5432/vfs \
        uv run --no-sync python agents/2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/probes/what_processes_of_two_versions_and_a_mark_update_answer_at_once.py

Nothing of the rebuild is built. Each "process" is a file system with its own storage and engine on one
schema. First, with the 112 manuals present, four file systems write at once: two the texts as shipped
and two the same texts with one line added, each batch in sorted path order; the run is repeated with
the second pair sending its batch in reverse order. Second, the mark is stood in for by the existing
``executable`` column: four connections each clear and then set it on the 112 rows at once, once with a
plain ``UPDATE ... WHERE path IN (...)`` with the list shuffled for each, and once with the rows taken
first in path order by ``SELECT ... ORDER BY path FOR UPDATE`` in the same statement. Each run is
repeated five times. Nothing is asserted; it prints what each answered and what stands after.
"""

from __future__ import annotations

import asyncio
import os
import random
import uuid
from collections import Counter
from typing import Any

from sqlalchemy import text

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.native import extension
from vfs.shell.manuals import HOST_MANUALS
from vfs.storage.backends.postgres import PostgresStorage
from vfs.tools import shipped_words

SYSTEM = Authority.system()
HEAD = "/shipped"
ROUNDS = 5


def texts() -> dict[str, str]:
    native = extension()
    host = dict(HOST_MANUALS)
    names = [*shipped_words(), *(name for name in native.SHELL_BUILTINS if name != ".")]
    return {f"{HEAD}/{name}": host.get(name) or native.shell_manual(name) or "" for name in sorted(names)}


def batch(found: dict[str, str], suffix: str, *, reverse: bool = False) -> list[Entry]:
    paths = sorted(found, reverse=reverse)
    return [Entry(path=p, content=found[p] + suffix, executable=True) for p in paths]


def outcome(answer: Any) -> str:
    if isinstance(answer, BaseException):
        return repr(answer)[:100]
    if answer.success:
        return f"ok, {len(answer.rows)} rows"
    return f"refused: {answer.errors[0].kind.value}: {answer.errors[0].message[:80]}"


async def standing(conn: Any, schema: str) -> tuple[int, int, int]:
    live = await conn.execute(
        text(f'SELECT count(*) FROM "{schema}".vfs_entries WHERE path LIKE :p AND deleted_at IS NULL'), {"p": HEAD + "/%"}
    )
    versions = await conn.execute(
        text(
            f'SELECT count(*) FROM "{schema}".vfs_versions v JOIN "{schema}".vfs_entries e '
            "ON e.entry_id = v.entry_id WHERE e.path LIKE :p"
        ),
        {"p": HEAD + "/%"},
    )
    hashes = await conn.execute(
        text(f'SELECT count(DISTINCT content_hash) FROM "{schema}".vfs_entries WHERE path LIKE :p'), {"p": HEAD + "/%"}
    )
    return int(live.scalar_one()), int(versions.scalar_one()), int(hashes.scalar_one())


async def mark_round(maker: PostgresStorage, schema: str, paths: list[str], ordered: bool, value: bool) -> Counter[str]:
    async def one(seed: int) -> str:
        mine = list(paths)
        random.Random(seed).shuffle(mine)
        listed = ", ".join(f":p{i}" for i in range(len(mine)))
        binds: dict[str, Any] = {f"p{i}": p for i, p in enumerate(mine)}
        binds["v"] = value
        if ordered:
            sql = (
                f'UPDATE "{schema}".vfs_entries SET executable = :v WHERE id IN ('
                f'SELECT id FROM "{schema}".vfs_entries WHERE path IN ({listed}) AND deleted_at IS NULL '
                "AND executable <> :v ORDER BY path FOR UPDATE)"
            )
        else:
            sql = (
                f'UPDATE "{schema}".vfs_entries SET executable = :v WHERE path IN ({listed}) '
                "AND deleted_at IS NULL AND executable <> :v"
            )
        try:
            async with maker.engine.begin() as conn:
                result = await conn.execute(text(sql), binds)
                await asyncio.sleep(0.01)
                return f"ok, {result.rowcount} updated"
        except Exception as exc:  # noqa: BLE001
            return type(exc).__name__ + ": " + str(exc).splitlines()[0][:80]

    return Counter(await asyncio.gather(*(one(seed) for seed in range(4))))


async def main() -> None:
    url = os.environ["VFS_TEST_POSTGRES_URL"]
    found = texts()
    print(f"{len(found)} manuals, {ROUNDS} rounds each.")
    schema = f"probe_{uuid.uuid4().hex[:10]}"
    maker = PostgresStorage(url=url)
    async with maker.engine.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    systems = [AsyncVirtualFileSystem(storage=PostgresStorage(url=url, schema=schema)) for _ in range(4)]
    try:
        await systems[0].stat("/", authority=SYSTEM)
        await asyncio.gather(*(fs.stat("/", authority=SYSTEM) for fs in systems[1:]))
        assert (await systems[0].write(batch(found, ""), parents=True, authority=SYSTEM)).success
        print("\n## Two versions writing at once, four file systems\n")
        print("| Run | Round | What the writes answered | Live rows | Versions | Distinct hashes |")
        print("|---|---|---|---|---|---|")
        for label, reverse in (("both sorted", False), ("second pair reversed", True)):
            for round_ in range(ROUNDS):
                suffix = f"\nround {label} {round_}\n"
                sends = [batch(found, ""), batch(found, ""), batch(found, suffix, reverse=reverse)]
                sends.append(batch(found, suffix, reverse=reverse))
                answers = await asyncio.gather(
                    *(fs.write(b, parents=True, authority=SYSTEM) for fs, b in zip(systems, sends, strict=True)),
                    return_exceptions=True,
                )
                async with maker.engine.connect() as conn:
                    live, versions, hashes = await standing(conn, schema)
                shown = dict(Counter(outcome(a) for a in answers))
                print(f"| {label} | {round_} | {shown} | {live} | {versions} | {hashes} |")
        print("\n## Four connections updating one column of the same 112 rows at once\n")
        print("| Statement | Round | Set to | What the updates answered |")
        print("|---|---|---|---|")
        paths = list(found)
        for label, ordered in (("plain UPDATE, list shuffled", False), ("UPDATE of ids taken ORDER BY path FOR UPDATE", True)):
            for round_ in range(ROUNDS):
                for value in (False, True):
                    shown = dict(await mark_round(maker, schema, paths, ordered, value))
                    print(f"| {label} | {round_} | {value} | {shown} |")
    finally:
        for fs in systems:
            await fs.close()
        async with maker.engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await maker.close()


asyncio.run(main())
