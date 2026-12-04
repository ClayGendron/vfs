"""Commit-time failures on Postgres that certainly rolled back, and what the spec's guard text answers for each.

Run from the repository root with the leg's URL set:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://... uv run python \
        agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/postgres_definite_commit_failures.py

vfs declares no deferred constraint, so each failure is staged by DDL added to the probe's own schema
after first touch: a real deferrable unique constraint (23505 at COMMIT), a real deferrable foreign key
added NOT VALID (23503 at COMMIT), and a deferred constraint trigger that raises 40001 on its first firing
only (a serialization failure at COMMIT, which vfs's REPEATABLE READ pin cannot produce naturally) or
P0001 (an operator's audit trigger refusing at COMMIT). For each it prints what ``session.commit()``
raised, the guard's verdict under the spec's decisions 1 to 3, the answer ``dev`` gives today, how many
attempts ran, and whether the file landed.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.dialects import driver_origin, is_retryable
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ["VFS_TEST_POSTGRES_URL"]

CASES: dict[str, list[str]] = {
    "deferred unique violation (23505)": [
        "ALTER TABLE {s}.vfs_entries ADD CONSTRAINT probe_one_kind UNIQUE (kind) DEFERRABLE INITIALLY DEFERRED",
    ],
    "deferred foreign key violation (23503)": [
        "CREATE TABLE {s}.probe_parent (id uuid PRIMARY KEY)",
        "ALTER TABLE {s}.vfs_entries ADD CONSTRAINT probe_fk FOREIGN KEY (entry_id) "
        "REFERENCES {s}.probe_parent (id) DEFERRABLE INITIALLY DEFERRED NOT VALID",
    ],
    # Raised once: the trigger counts its firings in a sequence, which a rollback does not undo.
    "serialization failure at COMMIT, first firing only (40001)": [
        "CREATE SEQUENCE {s}.probe_firings",
        "CREATE FUNCTION {s}.probe_refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
        "IF nextval('{s}.probe_firings') = 1 THEN "
        "RAISE EXCEPTION 'could not serialize' USING ERRCODE = '40001'; END IF; RETURN NULL; END $$",
        "CREATE CONSTRAINT TRIGGER probe_refuse AFTER INSERT ON {s}.vfs_entries "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.probe_refuse()",
    ],
    "an operator's deferred trigger refuses at COMMIT (P0001)": [
        "CREATE FUNCTION {s}.probe_refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
        "RAISE EXCEPTION 'audit refused'; END $$",
        "CREATE CONSTRAINT TRIGGER probe_refuse AFTER INSERT ON {s}.vfs_entries "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {s}.probe_refuse()",
    ],
}


def spec_guard_verdict(exc: BaseException, storage: PostgresStorage) -> str:
    """The guard of the spec's decisions 1 to 3, applied to an exception that left the commit call."""
    if not isinstance(exc, (DBAPIError, OSError)):
        return "not caught by the guard"
    disconnect = False
    if isinstance(exc, DBAPIError):
        try:
            disconnect = exc.connection_invalidated or bool(
                storage._host.engine.dialect.is_disconnect(driver_origin(exc), None, None)
            )
        except Exception:
            disconnect = bool(exc.connection_invalidated)
    if isinstance(exc, DBAPIError) and is_retryable(storage._host.profile, exc) and not disconnect:
        return "re-raised: redriven by with_retry"
    return "CommitInDoubt: vfs.unavailable.in_doubt, retryable=False"


async def ddl(statements: list[str]) -> None:
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


async def run_case(name: str, statements: list[str]) -> None:
    schema = f"vfs_probe_{uuid4().hex[:10]}"
    await ddl([f"CREATE SCHEMA {schema}"])
    storage = PostgresStorage(url=URL, schema=schema)
    original_commit = AsyncSession.commit
    raised: list[BaseException] = []
    commits = {"n": 0}

    async def commit(self: AsyncSession) -> None:
        commits["n"] += 1
        try:
            await original_commit(self)
        except BaseException as exc:
            raised.append(exc)
            raise

    try:
        assert (await storage.first_touch()).success
        # One file before the DDL, so a unique constraint on the kind column holds now and breaks at the next file.
        assert (await storage.write(entries=[Entry(path=Path("/warm.txt"), content="w")])).success
        await ddl([s.format(s=schema) for s in statements])
        AsyncSession.commit = commit  # ty: ignore[invalid-assignment]
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        AsyncSession.commit = original_commit  # ty: ignore[invalid-assignment]
        for exc in raised:
            origin = driver_origin(exc)
            facts: dict[str, Any] = {
                "raised": type(exc).__name__,
                "sqlstate": getattr(origin, "sqlstate", None),
                "connection_invalidated": getattr(exc, "connection_invalidated", None),
                "is_retryable": is_retryable(storage._host.profile, exc),
            }
            print("  raised by session.commit():", facts)
            print("  spec's guard verdict:", spec_guard_verdict(exc, storage))
        print(f"  commit calls: {commits['n']}")
        if result.errors:
            [error] = result.errors
            print(f"  dev answers: kind={error.kind} retryable={error.retryable} message={error.message[:110]!r}")
        else:
            print("  dev answers: success")
        landed = await storage.stat(path=Path("/f.txt"))
        print(f"  file landed: {landed.success}")
    finally:
        AsyncSession.commit = original_commit  # ty: ignore[invalid-assignment]
        await storage.close()
        await ddl([f"DROP SCHEMA {schema} CASCADE"])


async def main() -> None:
    for name, statements in CASES.items():
        print(f"\n== {name}")
        await run_case(name, statements)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
