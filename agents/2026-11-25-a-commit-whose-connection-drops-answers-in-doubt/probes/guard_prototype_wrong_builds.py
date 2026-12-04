"""The guard of decisions 1 to 5 as a prototype, against the wrong builds tests 27 and 28 are written to fail, with the pool counted after each answer.

Run from the repository root; the Postgres half runs when the leg's URL is set:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://... uv run python agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/guard_prototype_wrong_builds.py

Nothing under ``src/`` is edited. A storage's ``_mutate`` is replaced, on the instance, by a copy of the
runner at ``bd9bc4d1`` whose bare commit is the guard of the spec (its three awaits, its ``except`` arm and
its re-raise test), and whose escaped-failure arm hands a ``CommitInDoubt`` to a stand-in of the classifier's
new branch. ``ErrorKind.in_doubt`` cannot be added without editing ``src/``, so the stand-in answers
``vfs.unavailable`` with ``retryable=False`` and a detail that holds ``failed at its commit``.

Three builds are run: ``right`` (the spec's text), ``analysis-in-finally`` (a runner that requests the
planner-statistics pass in a ``finally``, so an in-doubt answer requests one: the wrong build of test 27),
and ``catches-base-exception`` (a guard whose arm is ``BaseException``: the wrong build of test 28). For
each in-doubt answer the probe prints the pool's checked-out count and, on Postgres, how many backends of
the probe's own role sit in a transaction, so what the session and the pool are left holding is counted.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import types
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, Result, classified
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.database.dialects import StaleSnapshot, driver_origin, is_retryable
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ.get("VFS_TEST_POSTGRES_URL")


class CommitInDoubt(Exception):  # noqa: N818
    def __init__(self, context: str) -> None:
        super().__init__(context)
        self.context = context


def is_disconnect(dialect: Any, exc: BaseException) -> bool:
    if isinstance(exc, DBAPIError) and exc.connection_invalidated:
        return True
    origin = driver_origin(exc)
    try:
        return bool(isinstance(origin, Exception) and dialect.is_disconnect(origin, None, None))
    except Exception:
        return False


def guard(catch: tuple[type[BaseException], ...]) -> Any:
    async def commit(session: AsyncSession, profile: Any, dialect: Any) -> None:
        try:
            await seam("mutate:before-commit")
            await session.commit()
            await seam("mutate:after-commit")
        except catch as exc:
            if isinstance(exc, DBAPIError) and is_retryable(profile, exc) and not is_disconnect(dialect, exc):
                raise
            raise CommitInDoubt(str(driver_origin(exc))) from exc

    return commit


def classify(storage: DatabaseStorage, exc: BaseException, op: str) -> Any:
    if isinstance(exc, CommitInDoubt):
        return classified(ErrorKind.unavailable, retryable=False, detail=f"{op} failed at its commit: {exc.context}")
    return storage._host.classify_failure(exc, context=op)


def prototype(build: str) -> Any:
    commit = guard((BaseException,) if build == "catches-base-exception" else (DBAPIError, OSError))

    async def _mutate(self: DatabaseStorage, op: str, fn: Any, options: Any) -> Result:
        refusal = await self._host.ensure_ready()
        if refusal is not None:
            return Result(ops=(op,), errors=[refusal])
        due: Any = frozenset()

        async def attempt() -> Result:
            nonlocal due
            due = frozenset()
            async with self._host.session_factory() as session:
                await session.connection(execution_options=options)
                result = await fn(session)
                if result.success:
                    if self._host.statistics_enabled:
                        due = await self._host.detect_due(await session.connection())
                    await commit(session, self._host.profile, self._host.engine.dialect)
                return result

        if build == "analysis-in-finally":
            try:
                return await self._host.with_retry(attempt)
            except StaleSnapshot as exc:
                detail = f"{op} kept losing to concurrent changes: {exc.context}"
                return Result(ops=(op,), errors=[classified(ErrorKind.conflict, retryable=True, detail=detail)])
            except (CommitInDoubt, SQLAlchemyError, OSError) as exc:
                return Result(ops=(op,), errors=[classify(self, exc, op)])
            finally:
                if isinstance(due, frozenset) and due:
                    self._host.request_analysis()
        try:
            result = await self._host.with_retry(attempt)
        except StaleSnapshot as exc:
            detail = f"{op} kept losing to concurrent changes: {exc.context}"
            return Result(ops=(op,), errors=[classified(ErrorKind.conflict, retryable=True, detail=detail)])
        except (CommitInDoubt, SQLAlchemyError, OSError) as exc:
            return Result(ops=(op,), errors=[classify(self, exc, op)])
        if isinstance(due, frozenset) and due:
            self._host.request_analysis()
        return result

    return _mutate


def install_build(storage: DatabaseStorage, build: str) -> list[str]:
    storage._mutate = types.MethodType(prototype(build), storage)  # ty: ignore[invalid-assignment]
    entered: list[str] = []

    async def count() -> None:
        entered.append("entered")

    seams.install("mutate:before-commit", count)
    return entered


def lost() -> DBAPIError:
    return DBAPIError("COMMIT", None, Exception("lost"), connection_invalidated=True)


def describe(result: Result) -> str:
    error = result.errors[0] if result.errors else None
    if error is None:
        return f"success={result.success}"
    in_doubt = "failed at its commit" in error.message
    return f"errors={len(result.errors)} kind={error.kind} retryable={error.retryable} in_doubt={in_doubt}"


async def in_transaction(storage: DatabaseStorage) -> int:
    if URL is None or not isinstance(storage, PostgresStorage):
        return 0
    return await autocommit(
        "SELECT count(*) FROM pg_stat_activity WHERE usename = current_user AND pid <> pg_backend_pid() "
        "AND state LIKE 'idle in transaction%'"
    )


async def autocommit(statement: str, **binds: Any) -> Any:
    assert URL is not None
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text(statement), binds)
            return result.scalar() if result.returns_rows else None
    finally:
        await engine.dispose()


async def held(storage: DatabaseStorage) -> str:
    return f"pool checked out={storage._host.engine.pool.checkedout()} backends in a transaction={await in_transaction(storage)}"


async def test_27(storage: DatabaseStorage, build: str) -> None:
    calls: list[str] = []

    async def due(_conn: Any) -> frozenset[str]:
        return frozenset({"vfs_entries"})

    storage._host.detect_due = due  # ty: ignore[invalid-assignment]
    storage._host.request_analysis = lambda: calls.append("pass")  # ty: ignore[invalid-assignment]
    entered = install_build(storage, build)
    first = await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])
    after_control = len(calls)

    async def raise_lost() -> None:
        raise lost()

    seams.install("mutate:after-commit", raise_lost)
    second = await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")])
    seams.clear("mutate:after-commit")
    verdict = "passes" if (after_control, len(calls)) == (1, 1) and "in_doubt=True" in describe(second) else "FAILS"
    print(
        f"  test 27, build {build}: control write success={first.success}, spy after control={after_control}; "
        f"in-doubt write {describe(second)}; spy after it={len(calls)}; guard entered={len(entered)} -> {verdict}"
    )
    print(f"    after the in-doubt answer: {await held(storage)}")


async def test_28(storage: DatabaseStorage, build: str) -> None:
    entered = install_build(storage, build)

    async def raise_cancel() -> None:
        raise asyncio.CancelledError

    seams.install("mutate:after-commit", raise_cancel)
    outcome: str
    try:
        result = await storage.write(entries=[Entry(path=Path("/c.txt"), content="c")])
        outcome = f"returned {describe(result)}"
    except asyncio.CancelledError:
        outcome = "raised CancelledError"
    finally:
        seams.clear("mutate:after-commit")
    present = (await storage.stat(path=Path("/c.txt"))).success
    ok = outcome == "raised CancelledError" and len(entered) == 1 and present
    print(
        f"  test 28, build {build}: {outcome}; guard entered={len(entered)}; stat /c.txt success={present} -> {'passes' if ok else 'FAILS'}"
    )
    print(f"    after the answer: {await held(storage)}")


async def staged_counts(storage: DatabaseStorage) -> None:
    install_build(storage, "right")
    for where in ("mutate:before-commit", "mutate:after-commit"):
        entered: list[str] = []

        async def handler(where: str = where, entered: list[str] = entered) -> None:
            entered.append("x")
            raise lost()

        seams.install(where, handler)
        result = await storage.write(entries=[Entry(path=Path(f"/s-{where[7:]}.txt"), content="s")])
        seams.clear(where)
        print(f"  staged loss at {where}: {describe(result)}; {await held(storage)}")


async def real_loss(storage: DatabaseStorage, server: bool) -> None:
    install_build(storage, "right")
    entered: list[str] = []
    sessions: list[AsyncSession] = []
    gate = storage._gate

    async def recorded(session: AsyncSession, *args: Any, **kwargs: Any) -> Any:
        sessions.append(session)
        return await gate(session, *args, **kwargs)

    storage._gate = recorded  # ty: ignore[invalid-assignment]

    async def end() -> None:
        entered.append("x")
        seams.clear("mutate:before-commit")
        session = sessions[-1]
        if server:
            pid = (await session.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            print(
                "    pg_terminate_backend returned:", await autocommit("SELECT pg_terminate_backend(:p, 5000)", p=pid)
            )
        else:
            raw = await (await session.connection()).get_raw_connection()
            await raw.driver_connection.close()  # ty: ignore[possibly-missing-attribute]

    seams.install("mutate:before-commit", end)
    result = await storage.write(entries=[Entry(path=Path("/r.txt"), content="r")])
    storage._gate = gate  # ty: ignore[invalid-assignment]
    absent = (await storage.stat(path=Path("/r.txt"))).errors
    print(
        f"  real loss at mutate:before-commit: {describe(result)}; guard entered={len(entered)}; attempts={len(sessions)}; "
        f"stat after: {absent[0].kind if absent else 'present'}; {await held(storage)}"
    )
    root = await storage.stat(path=Path("/"))
    again = await storage.write(entries=[Entry(path=Path("/r2.txt"), content="r")])
    print(f"    next stat / success={root.success}, next write success={again.success}; {await held(storage)}")


async def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        print("SQLite file")
        for build in ("right", "analysis-in-finally"):
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/{build}-27.sqlite")
            try:
                await test_27(storage, build)
            finally:
                seams.clear("mutate:before-commit")
                await storage.close()
        for build in ("right", "catches-base-exception"):
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/{build}-28.sqlite")
            try:
                await test_28(storage, build)
            finally:
                seams.clear("mutate:before-commit")
                await storage.close()
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/counts.sqlite")
        try:
            await staged_counts(storage)
            await real_loss(storage, server=False)
        finally:
            seams.clear("mutate:before-commit")
            await storage.close()
    if URL is None:
        print("Postgres: VFS_TEST_POSTGRES_URL is unset")
        return 0
    print("Postgres", await autocommit("SHOW server_version"))
    for build in ("right", "catches-base-exception", "counts"):
        schema = f"vfs_probe_{uuid4().hex[:10]}"
        await autocommit(f"CREATE SCHEMA {schema}")
        storage = PostgresStorage(url=URL, schema=schema)
        try:
            if build == "counts":
                await staged_counts(storage)
                await real_loss(storage, server=True)
            else:
                await test_28(storage, build)
        finally:
            seams.clear("mutate:before-commit")
            await storage.close()
            await autocommit(f"DROP SCHEMA {schema} CASCADE")
    print("schemas left:", await autocommit("SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'vfs_probe_%'"))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
