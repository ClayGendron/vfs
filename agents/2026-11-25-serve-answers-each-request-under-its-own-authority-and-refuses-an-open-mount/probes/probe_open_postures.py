"""Probe 2: Prototype open_postures() SQL query, statement count, and query plan on live SQLite DatabaseStorage."""

from __future__ import annotations

import asyncio

from sqlalchemy import event, select, text

from vfs import AsyncVirtualFileSystem, Authority, DatabaseStorage, Principal
from vfs.authority import EVERYONE_NAME
from vfs.ops import RUNGS

WRITING_POSTURES = tuple(rung for rung in RUNGS if rung in {"add", "contribute", "read_write"})


async def open_postures_proto(storage: DatabaseStorage) -> list[tuple[str, str]]:
    """Prototype of DatabaseStorage.open_postures(): finish provisioning, then one SELECT on vfs_grants."""
    refusal = await storage._host.ensure_ready()
    if refusal is not None:
        raise RuntimeError(f"storage provisioning failed: {refusal.message}")
    grants = storage._host.tables.grants
    stmt = (
        select(grants.c.path_prefix, grants.c.level)
        .where(
            grants.c.principal_id == EVERYONE_NAME,
            grants.c.level.in_(WRITING_POSTURES),
        )
        .order_by(grants.c.path_prefix)
    )
    async with storage._host.session_factory() as session:
        rows = (await session.execute(stmt)).all()
    return [(row.path_prefix, row.level) for row in rows]


async def main() -> None:
    print("WRITING_POSTURES:", WRITING_POSTURES)
    storage = DatabaseStorage(url="sqlite+aiosqlite:///:memory:", posture="read")
    fs = AsyncVirtualFileSystem(storage=storage)
    sys_auth = Authority.system()
    alice = Authority.of(Principal("alice"))

    await fs.mkdir("/nested", authority=sys_auth)
    await fs.mkdir("/contrib", authority=sys_auth)
    await fs.mkdir("/rw", authority=sys_auth)
    await fs.mkdir("/sealed", authority=sys_auth)
    await fs.mkdir("/private", authority=sys_auth)
    await fs.mkdir("/eng", authority=sys_auth)

    assert (await fs.set_posture("/nested", "add", authority=sys_auth)).success
    assert (await fs.set_posture("/contrib", "contribute", authority=sys_auth)).success
    assert (await fs.set_posture("/rw", "read_write", authority=sys_auth)).success
    assert (await fs.set_posture("/sealed", "none", authority=sys_auth)).success
    assert (await fs.grant("/private", "alice", "read_write", authority=sys_auth)).success
    assert (await fs.grant("/eng", "group:eng", "read_write", authority=sys_auth)).success

    executed: list[str] = []

    def on_exec(conn, cursor, statement, parameters, context, executemany):
        executed.append(statement)

    event.listen(storage.engine.sync_engine, "before_cursor_execute", on_exec)
    try:
        found = await open_postures_proto(storage)
    finally:
        event.remove(storage.engine.sync_engine, "before_cursor_execute", on_exec)

    print("open_postures found:", found)
    selects = [s for s in executed if s.lstrip().upper().startswith("SELECT")]
    print("Total SQL statements:", len(executed), "SELECT statements:", len(selects))
    for i, sql in enumerate(executed, 1):
        print(f"  SQL {i}: {sql}")

    # Check EXPLAIN QUERY PLAN on SQLite
    async with storage._host.session_factory() as session:
        plan = (
            await session.execute(
                text(
                    "EXPLAIN QUERY PLAN SELECT path_prefix, level FROM vfs_grants "
                    "WHERE principal_id = '*' AND level IN ('add', 'contribute', 'read_write') "
                    "ORDER BY path_prefix"
                )
            )
        ).all()
        print("SQLite EXPLAIN QUERY PLAN:", [tuple(r) for r in plan])

    # Also test a fresh unprovisioned storage (lazy provisioning during open_postures)
    fresh_open = DatabaseStorage(url="sqlite+aiosqlite:///:memory:")  # default posture="read_write"
    fresh_found = await open_postures_proto(fresh_open)
    print("fresh default DatabaseStorage open_postures:", fresh_found)

    fresh_closed = DatabaseStorage(url="sqlite+aiosqlite:///:memory:", posture="read")
    closed_found = await open_postures_proto(fresh_closed)
    print("fresh posture='read' DatabaseStorage open_postures:", closed_found)

    # Confirm anonymous write at / vs /nested
    anon = Authority.anonymous()
    r_root = await fs.write(path="/anon.txt", content="nope", authority=anon)
    r_nested = await fs.write(path="/nested/anon.txt", content="ok", authority=anon)
    print("anon write at / (read):", r_root.success, [e.kind for e in r_root.errors])
    print("anon write at /nested (add):", r_nested.success)
    r_alice_private = await fs.write(path="/private/a.txt", content="mine", authority=alice)
    print("alice write at /private (named grant):", r_alice_private.success)

    await fs.close()
    await fresh_open.close()
    await fresh_closed.close()


if __name__ == "__main__":
    asyncio.run(main())
