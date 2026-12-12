"""Count engine commands. Verify two alternatives, including a first-transaction COPY rollback probe."""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path as LocalPath
from statistics import median, quantiles
from time import perf_counter_ns
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from fixture import NAMED, emit, ensure, fixture, run, write
from sqlalchemy import Column, Integer, MetaData, Table, event, select
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.util.concurrency import await_only

from vfs import AsyncVirtualFileSystem, Decision, Step, policy
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import bulk

if TYPE_CHECKING:
    from collections.abc import Awaitable, Iterator

    from vfs.storage.backends.database import DatabaseStorage


REPEATS = 32


@policy
async def allow(_step: Step) -> Decision:
    return Decision.allow()


class Commands:
    """Count from PostgreSQL's session statement log or SQLite's native trace."""

    def __init__(self, schema: str | None) -> None:
        self.schema = schema
        self.rows = []
        self.installed = set()

    def before(self, conn: Any, *_: Any) -> None:
        driver = conn.connection.driver_connection
        if driver not in self.installed:
            if self.schema:
                driver.add_log_listener(self.logged)
            else:
                await_only(driver.set_trace_callback(self.trace))
            self.installed.add(driver)

    def trace(self, sql: str) -> None:
        if not sql.startswith("--"):
            self.rows.append(sql)

    def logged(self, _conn: Any, message: Any) -> None:
        if message.message.startswith(("execute ", "statement: ")):
            self.rows.append(message.message.split(": ", 1)[1])

    async def measure(self, store: DatabaseStorage, op: Awaitable[Any]) -> dict[str, Any]:
        await store._host.settle_statistics()
        self.rows.clear()
        ensure(await op)
        sequence = [_label(sql.replace(f"{self.schema}.", "").replace(f'"{self.schema}".', "")) for sql in self.rows]
        return {"calls": len(sequence), "sequence": sequence}


@contextmanager
def transport(variant: str) -> Iterator[None]:
    """Intercept only the COPY prologue. The unsafe control runs solely on a throwaway table."""
    if variant == "current":
        yield
        return
    if variant == "insert":
        with patch.object(bulk, "bulk_insert_mode", return_value="core"):
            yield
        return
    if variant not in {"guarded", "unsafe"}:
        raise ValueError(variant)
    original = AsyncConnection.exec_driver_sql
    marker = "".join(["SELECT ", "1"])
    assert marker == bulk._COPY_PROLOGUE

    async def issue(conn: AsyncConnection, sql: str, *args: Any, **kwargs: Any) -> Any:
        if sql is marker:
            driver = (await conn.get_raw_connection()).driver_connection
            if driver is not None and (variant == "unsafe" or driver.is_in_transaction()):
                return None
        return await original(conn, sql, *args, **kwargs)

    with patch.object(bulk, "_COPY_PROLOGUE", marker), patch.object(AsyncConnection, "exec_driver_sql", issue):
        yield


async def rollback_proof(store: DatabaseStorage, observer: Any, schema: str | None) -> dict[str, Any]:
    """Detect autocommit on a raw bulk insert before the first adapter statement."""
    table = Table("scratch", MetaData(), Column("n", Integer, nullable=False), schema=schema)
    async with store.engine.begin() as conn:
        await conn.run_sync(table.create)
    result = {}
    for number, variant in enumerate(("current", "guarded", "unsafe")):
        record = {}
        for offset, branch in enumerate(("first", "primed", "savepoint")):
            value = number * 3 + offset
            with transport(variant):
                async with store._host.session_factory() as session:
                    await session.connection(execution_options={"vfs_writer": True})
                    if branch == "primed":
                        await session.execute(select(1))
                    nested = await session.begin_nested() if branch == "savepoint" else None
                    await bulk.bulk_insert(session, table, [{"n": value}])
                    if nested is None:
                        await session.rollback()
                    else:
                        await nested.rollback()
                        await session.commit()
            if schema:
                count = await observer.fetchval(f"SELECT count(*) FROM {schema}.scratch WHERE n=$1", value)
            else:
                count = observer.execute("SELECT count(*) FROM scratch WHERE n=?", (value,)).fetchone()[0]
            record[branch] = count
        result[variant] = record
    return result


async def counts(engine: str) -> dict[str, Any]:
    async with fixture(engine, log=True) as (store, observer, schema):
        monitor = Commands(schema)
        event.listen(store.engine.sync_engine, "before_cursor_execute", monitor.before)
        ensure(await write(store, "/d/prep", authority=NAMED))
        outputs = {}
        for variant in ("current", "insert", "guarded"):
            with transport(variant):
                path = f"/d/{variant}"
                create = await monitor.measure(store, write(store, path, authority=NAMED))
                changed = await monitor.measure(store, write(store, path, "needle beta", authority=NAMED))
                outputs[variant] = {"create": create, "overwrite": changed}
            for version, expected in enumerate(("needle alpha", "needle beta"), 1):
                read = ensure(await store.read(path=Path(path), version=version, authority=NAMED))
                assert [row.content for row in read.rows] == [expected]
            with transport(variant):
                conflict = await write(store, path, "refused", authority=NAMED, if_absent=True)
                assert not conflict.success
            assert len(ensure(await store.versions(path=Path(path), authority=NAMED)).rows) == 2
        outputs["after_rollback"] = await rollback_proof(store, observer, schema)
        fs = AsyncVirtualFileSystem(storage=store)
        try:
            for variant in ("router", "policy"):
                if variant == "policy":
                    fs.add_policy(allow)
                path = f"/d/{variant}"
                outputs[variant] = {}
                for op, word in (("create", "alpha"), ("overwrite", "beta")):
                    call = fs.write(path=path, content=word, authority=NAMED)
                    outputs[variant][op] = await monitor.measure(store, call)
        finally:
            await fs.close()
        return outputs


class Window:
    """Bounds include the statement acquiring the lock and extend to return of its connection."""

    def __init__(self, store: DatabaseStorage, schema: str | None) -> None:
        self.engine = store.engine.sync_engine
        self.schema = schema
        self.stamps = {}

    def before(self, _conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        sql = statement.replace(f"{self.schema}.", "")
        for marker, step in [
            ("BEGIN IMMEDIATE", "writer"),
            ("UPDATE vfs_entries SET version=", "parent"),
            ("FOR SHARE", "stamp"),
        ]:
            if marker in sql:
                self.stamps.setdefault(step, perf_counter_ns())

    def checkin(self, *_: Any) -> None:
        self.stamps.setdefault("end", perf_counter_ns())

    async def sample(self, op: Awaitable[Any]) -> dict[str, float]:
        self.stamps = {}
        event.listen(self.engine, "before_cursor_execute", self.before)
        event.listen(self.engine, "checkin", self.checkin)
        try:
            start = perf_counter_ns()
            ensure(await op)
            elapsed = (perf_counter_ns() - start) / 1e6
        finally:
            event.remove(self.engine, "before_cursor_execute", self.before)
            event.remove(self.engine, "checkin", self.checkin)
        end = self.stamps.pop("end")
        return {"call": elapsed, **{step: (end - ns) / 1e6 for step, ns in self.stamps.items()}}


async def bench(engine: str, compare: str) -> dict[str, Any]:
    async with fixture(engine) as (store, _, schema):
        window = Window(store, schema)
        samples = defaultdict(list)
        for index in range(-2, REPEATS):
            variants = ["current", compare]
            if index % 2:
                variants.reverse()
            for variant in variants:
                path = f"/d/{variant}{index}"
                with transport(variant):
                    for op, word in [("create", "alpha"), ("overwrite", "beta")]:
                        await store._host.settle_statistics()
                        result = await window.sample(write(store, path, word, authority=NAMED))
                        if index >= 0:
                            for key, value in result.items():
                                samples[f"{variant}.{op}.{key}"].append(value)
        result = {}
        for key, values in sorted(samples.items()):
            result[key] = {
                "n": len(values),
                "median_ms": round(median(values), 3),
                "p95_ms": round(quantiles(values, n=20, method="inclusive")[18], 3),
            }
        batch = [Entry(path=Path(f"/d/batch{i:05d}"), content="alpha") for i in range(10_000)]
        await store._host.settle_statistics()
        result["batch_ms"] = {
            k: round(v, 3) for k, v in (await window.sample(store.write(entries=batch, authority=NAMED))).items()
        }
        return result


async def main(target: LocalPath) -> None:
    results = {}
    for engine in ("postgres", "sqlite"):
        results[engine] = await counts(engine)
        emit(engine, results[engine])
    (target / "commands.json").write_text(json.dumps(results, indent=2) + "\n")
    if "--timings" in sys.argv:
        for engine in ("postgres", "sqlite"):
            compare = "guarded" if "--guarded" in sys.argv else "insert"
            emit(engine, json.dumps(await bench(engine, compare), indent=2))


def _label(sql: str) -> str:
    sql = sql.strip().replace('"', "")
    kind = sql.split()[0].upper().rstrip(";")
    name = re.search(r"\bvfs_\w+", sql)
    if kind == "SELECT" and "FROM" not in sql:
        return "SELECT literal"
    if kind == "SELECT" and name is None:
        return " ".join(sql.split())[:100]
    return kind + (" " + name[0] if name else "")


if __name__ == "__main__":
    run(main(LocalPath(sys.argv[1])), seconds=180)
