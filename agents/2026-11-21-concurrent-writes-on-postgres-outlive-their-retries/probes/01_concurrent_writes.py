"""Probe 01: how many concurrent one-file writes and edits are refused, and what each lost attempt lost on.

Usage: ``uv run python probes/01_concurrent_writes.py <postgres|sqlite> [N ...] [--rounds R] [--pool P] [--retries A]``.

Eight cases, each a burst of N calls started together on one storage, repeated R rounds under a
fresh root directory per round (setup runs alone, before the burst):

- ``new-one-dir``: each call creates a different new file in one existing directory.
- ``new-own-dir``: each call creates a new file in its own existing directory; the directories share a parent.
- ``new-shared-parent``: each call creates ``/root/p/s<i>/f.md`` with ``parents=True``; ``/root/p`` does not exist.
- ``new-own-new-dir``: each call creates ``/root/s<i>/f.md`` with ``parents=True``; ``/root`` exists, ``s<i>`` does not.
- ``overwrite-different``: each call overwrites a different existing file in one directory.
- ``overwrite-same``: every call overwrites the same existing file with its own body.
- ``edit-different``: each call edits a different existing file in one directory.
- ``edit-same``: every call edits its own line of the same file.

``EngineCore.with_retry`` is wrapped by a spy that counts the attempts of every call and records each
lost attempt: the exception type, the Postgres SQLSTATE behind it, the first words of the statement
that raised it, or the ``StaleSnapshot`` context a guard raised. The pool is sized to N by default so a
checkout wait is not mistaken for a conflict. Postgres runs in a schema of its own, dropped at the end;
SQLite in a scratch file.

What it printed on ``dev`` at ``bd9bc4d1`` (PostgreSQL 19, 4 shared cores, 5 rounds) is in
``probes/01_results.txt``.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import sys
import tempfile
import uuid
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.core import EngineCore
from vfs.storage.backends.database.dialects import StaleSnapshot, driver_origin
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

PG_URL = "postgresql+asyncpg://vfs:vfs@localhost:54320/vfs_conc"
CASES = (
    "new-one-dir",
    "new-own-dir",
    "new-shared-parent",
    "new-own-new-dir",
    "overwrite-different",
    "overwrite-same",
    "edit-different",
    "edit-same",
)
LINES = 32

# ---------------------------------------------------------------------------
# The retry spy
# ---------------------------------------------------------------------------

RECORDING = {"on": False}
CALLS: list[dict[str, Any]] = []
_ORIGINAL_WITH_RETRY = EngineCore.with_retry


async def _spied_with_retry(self: EngineCore, fn: Callable[[], Awaitable[Any]]) -> Any:
    """The real retry loop, its attempt function wrapped to count attempts and record each loss."""
    if not RECORDING["on"]:
        return await _ORIGINAL_WITH_RETRY(self, fn)
    record: dict[str, Any] = {"attempts": 0, "losses": []}
    CALLS.append(record)

    async def counted() -> Any:
        record["attempts"] += 1
        try:
            return await fn()
        except BaseException as exc:
            record["losses"].append(_describe(exc))
            raise

    return await _ORIGINAL_WITH_RETRY(self, counted)


EngineCore.with_retry = _spied_with_retry  # ty: ignore[invalid-assignment]


def _describe(exc: BaseException) -> str:
    """One line naming what an attempt lost on."""
    if isinstance(exc, StaleSnapshot):
        return f"StaleSnapshot: {_generic(str(exc))}"
    origin = driver_origin(exc)
    state = getattr(origin, "sqlstate", None) or getattr(origin, "pgcode", None) or "-"
    statement = " ".join((getattr(exc, "statement", "") or "").split()[:4])
    return f"{type(exc).__name__} {state} at [{statement}]"


def _generic(context: str) -> str:
    """A StaleSnapshot context with its path replaced, so losses group by kind."""
    words = [("<path>" if word.startswith("/") else word) for word in context.split()]
    return " ".join(words)


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------


def body(tag: str) -> str:
    return "".join(f"line{i:02d} {tag}\n" for i in range(LINES))


async def setup(storage: Any, case: str, root: str, n: int) -> None:
    """Seed what the burst needs, one call at a time."""
    seed: list[Entry] = [Entry(path=f"{root}/keep.md", content="root\n")]
    if case in ("new-one-dir", "overwrite-different", "overwrite-same", "edit-different", "edit-same"):
        seed.append(Entry(path=f"{root}/d/keep.md", content="dir\n"))
    if case == "new-own-dir":
        seed += [Entry(path=f"{root}/s{i:02d}/keep.md", content="dir\n") for i in range(n)]
    if case in ("overwrite-different", "edit-different"):
        seed += [Entry(path=f"{root}/d/e{i:02d}.md", content=body("seed")) for i in range(n)]
    if case in ("overwrite-same", "edit-same"):
        seed.append(Entry(path=f"{root}/d/same.md", content=body("seed")))
    result = await storage.write(entries=seed, parents=True)
    if not result.success:
        raise RuntimeError(f"setup of {case} failed: {result.errors}")


def call(storage: Any, case: str, root: str, i: int) -> Awaitable[Any]:
    """The one verb call session *i* makes in *case*."""
    content = body(f"s{i}")
    if case == "new-one-dir":
        return storage.write(entries=[Entry(path=f"{root}/d/n{i:02d}.md", content=content)])
    if case == "new-own-dir":
        return storage.write(entries=[Entry(path=f"{root}/s{i:02d}/n.md", content=content)])
    if case == "new-shared-parent":
        return storage.write(entries=[Entry(path=f"{root}/p/s{i:02d}/n.md", content=content)], parents=True)
    if case == "new-own-new-dir":
        return storage.write(entries=[Entry(path=f"{root}/s{i:02d}/n.md", content=content)], parents=True)
    if case == "overwrite-different":
        return storage.write(entries=[Entry(path=f"{root}/d/e{i:02d}.md", content=content)])
    if case == "overwrite-same":
        return storage.write(entries=[Entry(path=f"{root}/d/same.md", content=content)])
    if case == "edit-different":
        edit = EditOperation(old=f"line{i % LINES:02d} seed", new=f"LINE{i % LINES:02d} s{i}")
        return storage.edit(edits=[edit], path=Path(f"{root}/d/e{i:02d}.md"))
    edit = EditOperation(old=f"line{i % LINES:02d} seed", new=f"LINE{i % LINES:02d} s{i}")
    return storage.edit(edits=[edit], path=Path(f"{root}/d/same.md"))


async def run_case(storage: Any, case: str, n: int, rounds: int) -> dict[str, Any]:
    refused: collections.Counter[str] = collections.Counter()
    losses: collections.Counter[str] = collections.Counter()
    retries = 0
    exhausted = 0
    max_attempts = 0
    calls = 0
    for r in range(rounds):
        root = f"/{case}/r{r}-{uuid.uuid4().hex[:6]}"
        await setup(storage, case, root, n)
        CALLS.clear()
        RECORDING["on"] = True
        results = await asyncio.gather(*(call(storage, case, root, i) for i in range(n)))
        RECORDING["on"] = False
        calls += n
        for result in results:
            for error in result.errors:
                refused[f"{error.kind}{' retryable' if error.retryable else ''}"] += 1
        for record in CALLS:
            retries += record["attempts"] - 1
            max_attempts = max(max_attempts, record["attempts"])
            if record["losses"] and len(record["losses"]) == record["attempts"]:
                exhausted += 1
            losses.update(record["losses"])
    return {
        "case": case,
        "n": n,
        "calls": calls,
        "refused": dict(refused),
        "retries": retries,
        "max_attempts": max_attempts,
        "exhausted": exhausted,
        "losses": dict(losses.most_common()),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("postgres", "sqlite"))
    parser.add_argument("sizes", nargs="*", type=int, default=[1, 8, 32])
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--pool", type=int, default=0, help="pool size; 0 sizes it to the largest N")
    parser.add_argument("--retries", type=int, default=4)
    parser.add_argument("--cases", default=",".join(CASES))
    args = parser.parse_args()
    pool = args.pool or max(args.sizes)
    cases = args.cases.split(",")
    schema = f"probe_conc_{uuid.uuid4().hex[:8]}"
    scratch = tempfile.TemporaryDirectory()
    if args.engine == "postgres":
        admin = create_async_engine(PG_URL)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        storage: Any = PostgresStorage(
            url=PG_URL,
            schema=schema,
            engine_arguments={"pool_size": pool, "max_overflow": 0},
        )
    else:
        storage = SQLiteStorage(path=FilePath(scratch.name) / "probe.db")
    storage._host._retry_attempts = args.retries
    try:
        for case in cases:
            for n in args.sizes:
                row = await run_case(storage, case, n, args.rounds)
                print(
                    f"{args.engine:8} {row['case']:20} N={row['n']:<3} calls={row['calls']:<4} "
                    f"refused={row['refused'] or 0} retries={row['retries']} max_attempts={row['max_attempts']} "
                    f"exhausted={row['exhausted']}"
                )
                for loss, count in row["losses"].items():
                    print(f"{'':12}{count:5} x {loss}")
                sys.stdout.flush()
    finally:
        await storage.close()
        if args.engine == "postgres":
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()
        scratch.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
