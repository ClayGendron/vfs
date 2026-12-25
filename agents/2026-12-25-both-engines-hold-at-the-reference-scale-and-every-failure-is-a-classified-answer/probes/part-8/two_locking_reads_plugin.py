"""A pytest plugin that runs the suite's Postgres races over the prototype: two locking reads for the mount lock.

    PYTHONPATH=<this folder> uv run pytest -n 0 -p two_locking_reads_plugin <node>

It is the prototype of what_two_locking_reads_let_through.py. The product and the tests are not changed.
"""

from __future__ import annotations

import os

from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from vfs.paths import Path
from vfs.storage.backends.database import backend, edges, membership, topology, trash
from vfs.storage.backends.database.descent import targets_with_ancestors


async def _nothing(session, lock) -> None:
    return None


async def _lock_reads(session, entry, anchors: set[str], roots: set[str]) -> None:
    roots = roots - {"/"}
    for paths, level in ((anchors - roots, {"read": True, "key_share": True}), (roots, {})):
        if paths:
            live = entry.c.deleted_at.is_(None)
            stmt = select(entry.c.entry_id).where(entry.c.path.in_(sorted(paths)), live).order_by(entry.c.path)
            await session.execute(stmt.with_for_update(**level))


def _above(paths) -> set[str]:
    return targets_with_ancestors([Path(p).parent_dir for p in paths])


def _install() -> None:
    delete, transfer, restore = backend.delete_rows, backend.transfer_rows, backend.restore_rows
    trash.serialize = topology.serialize = _nothing

    async def delete_rows(session, tables, *args, targets, **kw):
        await _lock_reads(session, tables.entry, _above(targets), {str(t) for t in targets})
        return await delete(session, tables, *args, targets=targets, **kw)

    async def transfer_rows(session, tables, *args, op, operations, **kw):
        roots = [p.src for p in operations] if op == "move" else []
        if op == "move" and kw.get("replace"):
            roots += [p.dest for p in operations]
        anchors = _above([*(roots if op == "move" else []), *(p.dest for p in operations)])
        await _lock_reads(session, tables.entry, anchors, {str(s) for s in roots})
        return await transfer(session, tables, *args, op=op, operations=operations, **kw)

    async def restore_rows(session, tables, *args, judge, **kw):
        async def locked(session):
            refusals, plan = await judge(session)
            if plan is not None and plan.judged is not None:
                await _lock_reads(session, tables.entry, _above(c.dest for c in plan.judged.claims), set())
            return refusals, plan

        return await restore(session, tables, *args, judge=locked, **kw)

    def shared(key, keys, columns, profile):
        found = select(*columns).where(membership.membership(key, keys, profile))
        return found.order_by(key).with_for_update(read=True, key_share=True)

    backend.delete_rows, backend.transfer_rows, backend.restore_rows = delete_rows, transfer_rows, restore_rows
    edges.locked_lookup = shared


@event.listens_for(Engine, "connect")
def _bounded(connection, record) -> None:
    """End a wait for a row lock after ten seconds, so a call that waits for its own test fails and says so."""
    if "sqlite" not in type(connection).__module__:
        cursor = connection.cursor()
        cursor.execute("SET lock_timeout = '10s'")
        cursor.close()
        connection.commit()


def pytest_configure(config) -> None:
    """Name each schema a test makes in a file, so that the probe can drop what a stopped test left."""
    from tests.support import server_schemas

    apply = server_schemas._apply

    async def noted(url, schema, *, create):
        with open(os.environ["PART_8_SCHEMAS"], "a") as names:
            names.write(f"{'made' if create else 'dropped'} {schema}\n")
        await apply(url, schema, create=create)

    server_schemas._apply = noted


if os.environ.get("PART_8_PROTOTYPE") == "1":
    _install()
