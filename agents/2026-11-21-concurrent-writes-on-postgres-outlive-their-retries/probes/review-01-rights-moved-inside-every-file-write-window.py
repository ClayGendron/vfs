"""Rights changes committed inside each file-write verb's window on Postgres: a revoke, a posture tightening, a membership removal.

For every file-write verb, a rival admin write commits at the seam inside the call's window; the call must answer as a
call made after the rival does, and leave nothing written.

Run from the repository root: VFS_TEST_POSTGRES_URL=... PYTHONPATH=. uv run pytest <this file> -n 2 -p no:cacheprovider
--rootdir=. -c pyproject.toml --timeout 60. Printed on 2026-12-04 against PostgreSQL 19 at 96a97b49: see the code review.
"""

from __future__ import annotations

from functools import partial
from typing import Any

import pytest
from tests.support.commit_worlds import ANONYMOUS, BOB, grant_world
from tests.support.server_schemas import server_storage

from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database import seams
from vfs.storage.replace import EditOperation

ENV = "VFS_TEST_POSTGRES_URL"


def _self_clearing(name: str, call):
    results: list[Any] = []

    async def handler() -> None:
        seams.clear(name)
        results.append(await call())

    return handler, results


async def _rows(storage) -> dict[str, tuple[bool, int, str | None]]:
    from sqlalchemy import select

    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        found = await session.execute(select(entry.c.path, entry.c.deleted_at, entry.c.version, entry.c.content_hash))
        return {r.path: (r.deleted_at is None, r.version, r.content_hash) for r in found}


async def _edges(storage) -> set[tuple[str, str]]:
    from sqlalchemy import select

    edges = storage._host.tables.edges
    async with storage._host.session_factory() as session:
        return {tuple(map(str, r)) for r in await session.execute(select(edges.c.source_id, edges.c.target_id))}


def _calls(storage, who):
    edge = Edge(source=Path("/g/d/f.txt"), target=Path("/g/d/sub/g.txt"), edge_type="ref2")
    old = Edge(source=Path("/g/d/sub/g.txt"), target=Path("/g/d/f.txt"), edge_type="ref")
    return {
        "write": (
            "write:before-apply",
            partial(storage.write, entries=[Entry(path=Path("/g/new.txt"), content="n")], authority=who),
        ),
        "edit": (
            "write:before-apply",
            partial(storage.edit, path=Path("/g/d/f.txt"), edits=[EditOperation("alpha", "ALPHA")], authority=who),
        ),
        "mkdir": ("write:before-apply", partial(storage.mkdir, path=Path("/g/nd"), authority=who)),
        "mkedge": ("mkedge:before-insert", partial(storage.mkedge, edges=[edge], authority=who)),
        "rmedge": ("rmedge:before-resolve", partial(storage.rmedge, edges=[old], authority=who)),
    }


RIVALS = {
    "revoke": lambda s: s.revoke(path=Path("/g"), principal="bob"),
}


@pytest.mark.parametrize("verb", ["write", "edit", "mkdir", "mkedge", "rmedge"])
async def test_revoke_inside_window(verb: str) -> None:
    async with server_storage(ENV, posture="none") as storage:
        await grant_world(storage)
        before, edges_before = await _rows(storage), await _edges(storage)
        seam_name, call = _calls(storage, BOB)[verb]
        handler, rivals = _self_clearing(seam_name, lambda: storage.revoke(path=Path("/g"), principal="bob"))
        with seams.installed(seam_name, handler):
            result = await call()
        print(
            verb,
            "rival",
            rivals and rivals[0].success,
            "result",
            result.success,
            [(e.kind, e.path) for e in result.errors],
        )
        assert rivals and rivals[0].success is True, f"{verb}: the rival never ran at {seam_name}"
        again = await call()
        assert result.success is False, f"{verb}: landed after a revoke committed inside its window"
        assert [(e.kind, e.path) for e in result.errors] == [(e.kind, e.path) for e in again.errors]
        assert await _rows(storage) == before and await _edges(storage) == edges_before


@pytest.mark.parametrize("verb", ["write", "edit", "mkdir", "mkedge", "rmedge"])
async def test_posture_tightening_inside_window_anonymous(verb: str) -> None:
    # mkedge holds its endpoints' locks at its insert seam, which a posture write waits behind in one task.
    async with server_storage(ENV, posture="none") as storage:
        await grant_world(storage)
        assert (await storage.set_posture(path=Path("/g"), posture="read_write")).success
        before, edges_before = await _rows(storage), await _edges(storage)
        seam_name, call = _calls(storage, ANONYMOUS)[verb]
        seam_name = "mkedge:before-resolve" if verb == "mkedge" else seam_name
        handler, rivals = _self_clearing(seam_name, lambda: storage.set_posture(path=Path("/g"), posture="read"))
        with seams.installed(seam_name, handler):
            result = await call()
        print(
            verb,
            "rival",
            rivals and rivals[0].success,
            "result",
            result.success,
            [(e.kind, e.path) for e in result.errors],
        )
        assert rivals and rivals[0].success is True, f"{verb}: the rival never ran at {seam_name}"
        assert result.success is False, f"{verb}: landed after a posture tightening committed inside its window"
        assert await _rows(storage) == before and await _edges(storage) == edges_before


@pytest.mark.parametrize("verb", ["write", "edit", "mkdir", "mkedge", "rmedge"])
async def test_membership_removal_inside_window(verb: str) -> None:
    async with server_storage(ENV, posture="none") as storage:
        await grant_world(storage)
        assert (await storage.revoke(path=Path("/g"), principal="bob")).success
        assert (await storage.grant(path=Path("/g"), principal="group:team", level="read_write")).success
        assert (await storage.add_member(group="group:team", member="bob")).success
        before, edges_before = await _rows(storage), await _edges(storage)
        seam_name, call = _calls(storage, BOB)[verb]
        handler, rivals = _self_clearing(seam_name, lambda: storage.remove_member(group="group:team", member="bob"))
        with seams.installed(seam_name, handler):
            result = await call()
        print(
            verb,
            "rival",
            rivals and rivals[0].success,
            "result",
            result.success,
            [(e.kind, e.path) for e in result.errors],
        )
        assert rivals and rivals[0].success is True, f"{verb}: the rival never ran at {seam_name}"
        assert result.success is False, f"{verb}: landed after a membership removal committed inside its window"
        assert await _rows(storage) == before and await _edges(storage) == edges_before
