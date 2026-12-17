"""The storage half of grants — random worlds replayed through the verbs.

Each world from ``tests.support.grant_worlds`` is written into a fresh
SQLite mount through the public verbs, then asked the oracle's question
two ways: through ``glob`` (the whole read path — pushdown, the Python
authority, and the road), and through the compiled clauses alone under
a starved bind budget, so the chunked fan splits every predicate.
"""

from __future__ import annotations

import asyncio
import gc
import pathlib
import random
import shutil
import sqlite3
import threading
import weakref
from contextlib import asynccontextmanager, closing
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal, cast, get_args

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy import and_, delete, event, func, insert, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.support.commit_worlds import clearing, land
from tests.support.database_helpers import _fresh_url, _url, begin_as_writer
from tests.support.grant_worlds import DIRECTORIES, LAYOUTS, PATHS, SUBJECT_SETS, Layout, random_world
from tests.support.oracles import derived
from tests.support.oracles.grants import GrantWorld, everyone_rank, set_rank
from tests.support.server_schemas import DRIVER_LEGS, server_storage
from tests.support.shared_builds import build_once, shared_directory
from tests.support.statements import is_statistics_statement, recorded
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import deadline as deadline_module
from vfs.authority import ANONYMOUS_NAME, EVERYONE_NAME, Authority, Principal, authority_from_token
from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.models import Entry, EntryRow, GrepHit
from vfs.models.rows import build_vfs_tables
from vfs.ops import VERB_RUNGS
from vfs.paths import Path, address_of
from vfs.pattern_matching import ScopeChannel, composed_pattern
from vfs.results import ErrorKind, Outcome, Ranking, ResultError, Rows
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.database import addressing as addressing_module
from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database import descent as descent_module
from vfs.storage.backends.database import listings as listings_module
from vfs.storage.backends.database import reads as reads_module
from vfs.storage.backends.database import rights as rights_module
from vfs.storage.backends.database import rights_history as rights_history_module
from vfs.storage.backends.database import rights_materialization as rights_mat_module
from vfs.storage.backends.database import scoped_gate as scoped_gate_module
from vfs.storage.backends.database.addressing import addressed_by
from vfs.storage.backends.database.cutoffs import as_utc
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.labels import Mark, Relabeller, mark_relabel
from vfs.storage.backends.database.ranges import row_visible, visible_entries
from vfs.storage.backends.database.revision import bump_revision
from vfs.storage.backends.database.rights import (
    JOINED_FOLDERS,
    Resolution,
    RightsCache,
    RightsKey,
    WriteGate,
    grant_rows,
    posture_chain,
    posture_refusals,
    resolve_authority,
    set_posture,
    visibility_clauses,
    weight,
)
from vfs.storage.backends.database.rights_materialization import (
    compile_materialized_rows,
    materialize_caller,
    should_materialize,
    visible_children_select,
)
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import (
    LEVEL_RANK,
    GrantLevel,
    GrantRow,
    OwnerArm,
    Posture,
    Rights,
    cover,
    cover_all,
    resolve,
    subtract,
    union,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping, Sequence

    from sqlalchemy.engine import CursorResult, RowMapping

    from vfs.paths import Address
    from vfs.results import Grant, Grants
    from vfs.storage.backends.database.rights_history import RightsChange

WORLDS = 30
TREE_WORLD_SEED = 2
"""The draw of the tree worlds: one of each layout, chosen so that a road past a depth bound is drawn."""
SYSTEM = Authority.system()
_POSTURES: tuple[Posture, ...] = get_args(Posture)
_GRANTABLE: tuple[GrantLevel, ...] = tuple(level for level in _POSTURES if level != "none")


@pytest.fixture
async def storage() -> AsyncIterator[InMemoryStorage]:
    storage = InMemoryStorage()
    yield storage
    await storage.close()


async def _replay(world: GrantWorld) -> InMemoryStorage:
    """A fresh mount holding *world*'s rows, written as the system actor."""
    storage = InMemoryStorage()
    entries = [Entry(path=Path(path), content=path, owner_id=owner) for path, owner in sorted(world.owners.items())]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    for row in world.grants:
        if row.principal_id == EVERYONE_NAME:
            result = await storage.set_posture(path=Path(row.path_prefix), posture=row.level, authority=SYSTEM)
        else:
            result = await storage.grant(
                path=Path(row.path_prefix), principal=row.principal_id, level=row.level, authority=SYSTEM
            )
        assert result.success is True, result.errors
    for member, groups in world.member_of.items():
        for group in sorted(groups):
            assert (await storage.add_member(group=group, member=member, authority=SYSTEM)).success is True
    return storage


def _authority(subjects: tuple[str, ...]) -> Authority:
    principals = {Principal(sub) for sub in subjects}
    if len(principals) == 1:
        return Authority.of(next(iter(principals)))
    return Authority.on_behalf_of(principals, actor=Principal("agent", kind="service"))


def _expected(world: GrantWorld, subjects: tuple[str, ...], level: GrantLevel) -> set[str]:
    """What glob should name: the rows held at *level*, and the directories on the road to one."""
    need = LEVEL_RANK[level]
    admitted = {path for path in PATHS if set_rank(world, subjects, path) >= need}
    road = {d for d in DIRECTORIES if d not in admitted and any(p.startswith(d + "/") for p in admitted)}
    return admitted | road


# ---------------------------------------------------------------------------
# The whole read path against the oracle
# ---------------------------------------------------------------------------


async def test_glob_names_exactly_the_visible_rows_and_their_road() -> None:
    rng = random.Random(58)
    checked = 0
    for _ in range(WORLDS):
        world = random_world(rng)
        storage = await _replay(world)
        try:
            for subjects in SUBJECT_SETS:
                result = await storage.glob(patterns=("/**",), authority=_authority(subjects))
                assert result.success is True, (subjects, result.errors)
                named = {str(o.path) for o in result.rows} - {"/"}
                visible = _expected(world, subjects, "list")
                assert named == visible, (world, subjects)
                # A row held at list, and a road directory, show bare; a readable row shows whole.
                readable = {p for p in PATHS if set_rank(world, subjects, p) >= LEVEL_RANK["read"]}
                bare = {str(o.path): o.populated for o in result.rows if str(o.path) in visible - readable}
                assert all(populated == frozenset({"path", "kind"}) for populated in bare.values()), (world, subjects)
                for road in sorted(visible - readable):
                    row = (await storage.stat(path=Path(road), authority=_authority(subjects))).one()
                    assert row.populated == frozenset({"path", "kind"})
                    checked += 1
        finally:
            await storage.close()
    assert checked > 0


@pytest.mark.slow
async def test_tree_lists_what_ls_repeated_lists_in_every_world() -> None:
    """``tree /`` equals ``ls`` repeated in random worlds, less the roads that lead only past a depth bound.

    Guards: a row or a field ``tree`` shows that ``ls`` withholds, at nested postures, group
    memberships and owner floors; and the road rule, which must fire in at least one comparison.
    """
    rng = random.Random(TREE_WORLD_SEED)
    compared = dropped = 0
    for layout in LAYOUTS:
        world = random_world(rng, layout)
        storage = await _replay(world)
        try:
            assert (await storage.delete(path=Path(layout.files[1]), authority=SYSTEM)).success is True
            for subjects in (None, *SUBJECT_SETS):
                authority = SYSTEM if subjects is None else _authority(subjects)
                held = _held_in(world, subjects)
                for max_depth, limit in ((None, None), (None, 1), (1, None), (2, None)):
                    rows = await _drained_tree(storage, authority, max_depth, limit)
                    expected = await derived.tree(
                        storage, Path("/"), max_depth=max_depth, limit=limit, authority=authority
                    )
                    kept = derived.without_roads_past_the_bound(list(expected.rows), held, Path("/"), max_depth)
                    assert max_depth is not None or kept == list(expected.rows)
                    assert [row.model_dump() for row in rows] == [row.model_dump() for row in kept], (world, subjects)
                    compared += 1
                    dropped += len(expected.rows) - len(kept)
        finally:
            await storage.close()
    assert compared == 48
    assert dropped > 0


# ---------------------------------------------------------------------------
# The compiled clauses, fanned under a starved budget
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
async def test_the_clauses_admit_exactly_what_the_rights_admit(layout: Layout) -> None:
    rng = random.Random(60)
    for _ in range(WORLDS // 3):
        world = random_world(rng, layout)
        storage = await _replay(world)
        host = storage._host
        entry = host.tables.entry
        try:
            async with host.session_factory() as session:
                judged = select(entry.c.path, entry.c.owner_id, entry.c.everyone_level)
                stored = (await session.execute(judged)).mappings().all()
                for subjects in SUBJECT_SETS:
                    for level in _GRANTABLE:
                        rights = resolve(world.closures(subjects), world.grants, level)
                        wanted = {row["path"] for row in stored if _admits(rights, row)}
                        for parameter_budget in (4, 9, 2_099):
                            clauses = visibility_clauses(entry, rights, host.profile, parameter_budget)
                            if clauses is None:
                                assert wanted == {row["path"] for row in stored}
                                continue
                            got: set[str] = set()
                            for clause in clauses:
                                admitted = await session.execute(select(entry.c.path).where(clause.predicate))
                                got |= set(admitted.scalars())
                            assert got == wanted, (world, subjects, level, parameter_budget)
        finally:
            await storage.close()


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
async def test_the_range_join_admits_exactly_what_the_rights_admit(layout: Layout) -> None:
    # Unlike a verb, the join alone has no row check behind it: an extra row
    # here is a row an aggregate would count. The traps sort beside the prefixes.
    rng = random.Random(72)
    traps = [Entry(path=Path(f"{p}.md"), content=p) for p in layout.traps]
    for _ in range(WORLDS // 3):
        world = random_world(rng, layout)
        storage = await _replay(world)
        assert (await storage.write(entries=traps, authority=SYSTEM)).success is True
        host = storage._host
        entry = host.tables.entry
        assert host.profile.range_source is not None
        try:
            async with host.session_factory() as session:
                judged = select(entry.c.path, entry.c.owner_id, entry.c.everyone_level)
                stored = (await session.execute(judged)).mappings().all()
                for subjects in SUBJECT_SETS:
                    for level in _GRANTABLE:
                        rights = resolve(world.closures(subjects), world.grants, level)
                        wanted = {row["path"] for row in stored if _admits(rights, row)}
                        visible = visible_entries(entry, rights.ranges(), rights.need, host.profile)
                        stmt = select(entry.c.path).join(visible, visible.c.entry_id == entry.c.entry_id)
                        got = list((await session.execute(stmt)).scalars())
                        assert sorted(got) == sorted(wanted), (world, subjects, level)
        finally:
            await storage.close()


def test_the_fan_spends_one_bind_per_exact_path_and_two_per_open_range() -> None:
    # bob reads /a less /a/b, and /v1 beside /v10; ann owns rows under /hr.
    spans = union(subtract(cover("/a"), cover("/a/b")), cover_all(("/v1", "/v10")))
    rights = Rights("read", spans, (OwnerArm("ann", ("/hr",)),), ("/a", "/v1", "/v10"))
    found = rights.ranges()
    assert found.arms.points == ("/a", "/a/b0", "/v1", "/v10")
    assert found.arms.opens == (
        ("/a/", "/a/b"),
        ("/a/b", "/a/b/"),
        ("/a/b0", "/a0"),
        ("/v1/", "/v10"),
        ("/v10/", "/v100"),
    )
    entry = build_vfs_tables().entry
    clauses = visibility_clauses(entry, rights, SQLITE, 2_099)
    assert clauses is not None and len(clauses) == 1
    # The everyone level, then four points and five ranges on path, and
    # ann's unit: her id plus /hr's point and range.
    assert clauses[0].binds == 1 + (4 + 2 * 5) + (1 + (1 + 2))
    sql = str(clauses[0].predicate.compile(compile_kwargs={"literal_binds": True}))
    assert "LIKE" not in sql and "\x00" not in sql and "origin_path" not in sql
    assert sql.startswith(f"vfs_entries.everyone_level >= {LEVEL_RANK['read']} OR ")
    assert (
        sql.count("vfs_entries.path = ") == 5
        and sql.count("vfs_entries.path > ") == 6
        and sql.count("vfs_entries.path < ") == 6
    )
    assert "vfs_entries.owner_id = 'ann'" in sql
    # Starved to one bind per clause, every term is its own statement.
    starved = visibility_clauses(entry, rights, SQLITE, 4)
    expected = [1, *[1] * 4, *[2] * 5, 2, 3]
    assert starved is not None and [clause.binds for clause in starved] == expected


@pytest.mark.parametrize("starved", [False, True], ids=["one clause", "fanned"])
async def test_without_a_range_source_the_arms_answer_as_the_join_did(
    monkeypatch: pytest.MonkeyPatch, starved: bool
) -> None:
    # bob reads twenty separate folders. Without a range source his predicate
    # is a literal OR of pieces — one clause, or under a starved bind budget
    # many — and every verb must answer as the range join did.
    storage = InMemoryStorage()
    try:
        folders = [f"/f{n:02}" for n in range(20)]
        entries = [Entry(path=Path(f"{folder}/doc.md"), content=f"lantern {folder}") for folder in folders]
        entries += [Entry(path=Path(f"/hidden/{n}.md"), content="lantern lantern") for n in range(5)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for folder in folders:
            assert (await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        bob = Authority.of(Principal("bob"))
        joined = await _answers(storage, bob)
        host = storage._host
        unjoined = replace(host.profile, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: unjoined))
        if starved:
            monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: 56))
        rights = (await _resolution(storage, bob)).at("read")
        clauses = visibility_clauses(host.tables.entry, rights, host.profile, host.parameter_budget) or []
        assert (len(clauses) > 1) is starved
        assert await _answers(storage, bob) == joined
    finally:
        await storage.close()


async def test_a_partial_read_issues_the_profiles_range_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    # The settings run once per partial read, in its transaction, spelled so SQLite accepts them.
    storage = InMemoryStorage()
    try:
        entries = [Entry(path=Path(f"/d/{n}.md"), content="lantern") for n in range(3)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/d"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success is True
        host = storage._host
        pinned = replace(host.profile, range_settings=("PRAGMA query_only = 0",))
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: pinned))
        bob = Authority.of(Principal("bob"))
        searched = await storage.search(query="lantern", authority=bob)
        assert searched.success is True and len(searched.rows) == 3
        assert {str(o.path) for o in (await storage.tree(path=Path("/"), authority=bob)).rows} >= {"/d"}
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# The everyone level on every row
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
async def test_every_row_carries_the_oracles_everyone_level_after_every_mutation(layout: Layout) -> None:
    # Every mint, transfer and posture change must leave each live row's
    # label equal to what the oracle computes from the posture rows alone.
    rng = random.Random(61)
    for _ in range(WORLDS // 3):
        world = random_world(rng, layout)
        storage = await _replay(world)
        try:
            await _assert_labels(storage, world)
            first, second = layout.directories[0], layout.directories[1]
            copied = await storage.copy(operations=[ResolvedPair(Path(first), Path("/c1"))], authority=SYSTEM)
            assert copied.success is True, copied.errors
            await _assert_labels(storage, world)
            moved = await storage.move(operations=[ResolvedPair(Path(second), Path("/m1"))], authority=SYSTEM)
            assert moved.success is True, moved.errors
            await _assert_labels(storage, world)
            assert (await storage.mkdir(path=Path("/c1/deep/er"), parents=True, authority=SYSTEM)).success is True
            await _assert_labels(storage, world)
            for _change in range(3):
                target = rng.choice(("/", "/c1", "/m1", "/c1/deep", *layout.paths))
                level = rng.choice(_POSTURES)
                changed = await storage.set_posture(path=Path(target), posture=level, authority=SYSTEM)
                assert changed.success is True, changed.errors
                assert changed.relabel is not None
                assert set(changed.relabel.model_dump()) == {"rows", "statements", "transactions"}
                _set_posture(world, target, level)
                await _assert_labels(storage, world)
            assert (await storage.delete(path=Path("/m1"), authority=SYSTEM)).success is True
            await _assert_labels(storage, world)
            # A posture change while /m1 is deleted reaches its rows where they sit.
            target = rng.choice(("/", "/m1", *layout.paths))
            level = rng.choice(_POSTURES)
            assert (await storage.set_posture(path=Path(target), posture=level, authority=SYSTEM)).success
            _set_posture(world, target, level)
            await _assert_labels(storage, world)
            assert (await storage.restore(path=Path("/m1"), authority=SYSTEM)).success is True
            await _assert_labels(storage, world)
        finally:
            await storage.close()


@pytest.mark.parametrize("layout", LAYOUTS, ids=["base", "siblings"])
async def test_the_trash_view_shows_each_caller_its_own_deleted_rows_against_the_oracle(layout: Layout) -> None:
    # A directory is deleted as the system actor. For every subject set the
    # trash view must name exactly the rows the oracle admits at their own
    # paths (plus the directories on the road to one), and restore and destroy
    # must be allowed exactly when the oracle writes every row of the subtree.
    rng = random.Random(63)
    for _ in range(WORLDS // 3):
        world = random_world(rng, layout)
        storage = await _replay(world)
        try:
            root = rng.choice(layout.directories)
            subtree = [p for p in layout.paths if p == root or p.startswith(root + "/")]
            for subjects in SUBJECT_SETS:
                assert (await storage.delete(path=Path(root), authority=SYSTEM)).success is True
                authority = _authority(subjects)
                globbed = await storage.glob(patterns=("/.vfs/trash/**",), authority=authority)
                assert globbed.success is True, (subjects, globbed.errors)
                named = {address_of(str(o.path)).stored for o in globbed.rows}
                shown = _expected_trash(world, subjects, subtree, layout)
                assert named == shown, (world.grants, subjects, root)
                writable = all(set_rank(world, subjects, t) >= LEVEL_RANK["read_write"] for t in subtree)
                restored = await storage.restore(path=Path(root), authority=authority)
                if writable:
                    assert restored.success is True, (subjects, restored.errors)
                else:
                    # A deleted root the caller sees, or walks through to a row it sees, is denied; else absent.
                    kind = ErrorKind.permission_denied if root in shown else ErrorKind.not_found
                    assert _kind(restored) == kind, (world.grants, subjects, root)
                    # A trash path names the row, so a root shown only on the road is absent there.
                    seen = set_rank(world, subjects, root) >= LEVEL_RANK["list"]
                    destroyed = await storage.destroy(path=Path(f"/.vfs/trash{root}"), authority=authority)
                    expected = ErrorKind.permission_denied if seen else ErrorKind.not_found
                    assert _kind(destroyed) == expected, (world.grants, subjects, root, shown, destroyed.errors)
                    assert (await storage.stat(path=Path(f"/.vfs/trash{root}"), authority=SYSTEM)).success is True
                    assert (await storage.restore(path=Path(root), authority=SYSTEM)).success is True
                await _assert_labels(storage, world)
        finally:
            await storage.close()


async def test_reads_match_the_oracle_while_a_posture_relabel_is_held_midway() -> None:
    # A posture change is written and marked in flight, then held before
    # its labels are rewritten. Every read must already see the new
    # posture — through the in-flight compile — and still match the
    # oracle, whose labels the row store has not yet caught up to.
    rng = random.Random(77)
    for _ in range(WORLDS):
        world = random_world(rng)
        storage = await _replay(world)
        try:
            target = rng.choice(("/", *DIRECTORIES))
            level = rng.choice(_POSTURES)
            await _hold_posture(storage, target, level)
            _set_posture(world, target, level)
            for subjects in SUBJECT_SETS:
                result = await storage.glob(patterns=("/**",), authority=_authority(subjects))
                assert result.success is True, (subjects, result.errors)
                named = {str(o.path) for o in result.rows} - {"/"}
                assert named == _expected(world, subjects, "list"), (world.grants, target, level, subjects)
            await _finish_relabels(storage)
            await _assert_labels(storage, world)
        finally:
            await storage.close()


def test_the_clause_fan_fences_a_hole_out_of_the_everyone_leg() -> None:
    # Without a range source the fan carries the holes as literal negations:
    # the everyone unit becomes the level on each piece of the mount outside
    # the hole, so a stale label inside it never admits through this leg.
    entry = build_vfs_tables().entry
    rows = [GrantRow("*", "/", "none"), GrantRow("*", "/h", "none"), GrantRow("ann", "/g", "read")]
    rights = resolve({"ann": frozenset()}, rows, "read", pending={"/h"})
    assert rights.holes == cover("/h")
    clauses = visibility_clauses(entry, rights, replace(SQLITE, range_source=None), 2_099)
    assert clauses is not None and len(clauses) == 1
    sql = str(clauses[0].predicate.compile(compile_kwargs={"literal_binds": True}))
    # The everyone level rides each piece outside the hole, never the hole itself.
    assert f"everyone_level >= {LEVEL_RANK['read']}" in sql and "'/h'" in sql and "'/h/'" in sql
    assert "\x00" not in sql


async def test_a_failed_relabel_chunk_returns_the_posture_with_its_grant(tmp_path, monkeypatch) -> None:
    # The posture row commits; a later relabel chunk then fails. The verb
    # returns the failure with the grant it wrote, and the mark stands for
    # the next call to finish.
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/fail.sqlite", posture="read_write")
    try:
        entries = [Entry(path=Path(f"/d/{n}.md"), content="x") for n in range(3)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True

        async def boom(self, session):
            raise OperationalError("relabel", {}, Exception("disk full"))

        monkeypatch.setattr(backend_module.Relabeller, "step", boom)
        result = await storage.set_posture(path=Path("/d"), posture="none", authority=SYSTEM)
        assert result.success is False
        assert _granted(result)[0].path_prefix == "/d"
        host = storage._host
        async with host.session_factory() as session:
            pending = (await session.execute(select(host.tables.relabels.c.path_prefix))).scalars().all()
        assert pending == ["/d"]
    finally:
        await storage.close()


@pytest.mark.parametrize("op", ["grant", "set_posture"])
async def test_an_admin_write_decides_after_it_takes_the_lock(tmp_path, op: Literal["grant", "set_posture"]) -> None:
    # The lock-before-decide pin. A rival revoke of ann's right lands in
    # the gap before the admin write takes the lock — staged on the
    # verb's own writer session, the repo's SQLite race idiom, since a
    # genuine second writer cannot coexist under SQLite's write lock. The
    # write bumps the revision, then resolves ann's rights, so it reads
    # the revoke and refuses — before the fix it decided first and lost it.
    url = f"sqlite+aiosqlite:///{tmp_path}/race.sqlite"
    storage = DatabaseStorage(url=url, posture="none")
    try:
        assert (await storage.mkdir(path=Path("/x"), authority=SYSTEM)).success is True
        assert (await storage.grant(path=Path("/x"), principal="ann", level="read_write", authority=SYSTEM)).success
        host = storage._host
        grants, ann = host.tables.grants, Authority.of(Principal("ann"))
        refused = await _locked_admin_write(host, op, ann, revoke_in_gap=grants)
        assert _kind(refused) in (ErrorKind.permission_denied, ErrorKind.not_found)
        rows = {(g.principal_id, g.path_prefix) for g in _granted(await storage.grants(path=Path("/x")))}
        assert ("bob", "/x") not in rows and ("ann", "/x") in rows
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# The rights cache and the resolution budget
# ---------------------------------------------------------------------------


async def test_a_grant_write_invalidates_its_grantees_cached_resolution(storage: InMemoryStorage) -> None:
    ann = Authority.of(Principal("ann"))
    await storage.write(entries=[Entry(path=Path("/d/f.md"), content="x")], parents=True, authority=SYSTEM)
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    assert (await storage.read(path=Path("/d/f.md"), authority=ann)).success is False
    assert (await storage.grant(path=Path("/d"), principal="ann", level="read", authority=SYSTEM)).success is True
    assert (await storage.read(path=Path("/d/f.md"), authority=ann)).success is True


async def test_a_grant_to_one_user_retires_that_users_compile_and_nobody_elses(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Three callers cached by a read each; a grant to ann recompiles ann
    # on her next read and leaves bob's and carol's compiles serving.
    compiled = _recompiles(monkeypatch)
    callers = await _three_cached_callers(storage)
    assert compiled == [("ann",), ("bob",), ("carol",)]
    assert (await storage.grant(path=Path("/d"), principal="ann", level="read", authority=SYSTEM)).success is True
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is (who is callers[0])
    assert compiled[3:] == [("ann",)]
    assert (await storage.revoke(path=Path("/d"), principal="ann", authority=SYSTEM)).success is True
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is False
    assert compiled[4:] == [("ann",)]


async def test_a_grant_to_a_group_retires_its_members_only(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    compiled = _recompiles(monkeypatch)
    assert (await storage.add_member(group="group:g", member="ann", authority=SYSTEM)).success is True
    assert (await storage.add_member(group="group:g", member="bob", authority=SYSTEM)).success is True
    callers = await _three_cached_callers(storage)
    granted = await storage.grant(path=Path("/d"), principal="group:g", level="read", authority=SYSTEM)
    assert granted.success is True
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is (who is not callers[2])
    assert compiled[3:] == [("ann",), ("bob",)]


async def test_a_membership_change_retires_the_member_and_not_its_fellow_members(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ann is in group:g already; adding bob changes bob's closure alone,
    # so ann's compile keeps serving — a nested member would be retired
    # through its own stamp the same way.
    compiled = _recompiles(monkeypatch)
    assert (await storage.add_member(group="group:g", member="ann", authority=SYSTEM)).success is True
    assert (await storage.grant(path=Path("/d"), principal="group:g", level="read", authority=SYSTEM)).success is True
    callers = await _three_cached_callers(storage)
    assert (await storage.add_member(group="group:g", member="bob", authority=SYSTEM)).success is True
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is (who is not callers[2])
    assert compiled[3:] == [("bob",)]
    assert (await storage.remove_member(group="group:g", member="bob", authority=SYSTEM)).success is True
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is (who is callers[0])
    assert compiled[4:] == [("bob",)]


async def test_a_posture_change_retires_no_compile_but_its_window_and_its_settling_do(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    compiled = _recompiles(monkeypatch)
    callers = await _three_cached_callers(storage)
    # A posture change that has settled by the time anyone reads: the
    # labels decide, and every compile made before it serves again.
    assert (await storage.set_posture(path=Path("/d"), posture="read", authority=SYSTEM)).success is True
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is True
    assert compiled[3:] == []
    # A posture row held in flight: every reader compiles the window once.
    await _hold_posture(storage, "/d", "none")
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is False
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is False
    assert compiled[3:] == [("ann",), ("bob",), ("carol",)]
    # The relabel settles: the window's compiles are retired, one more compile each.
    await _finish_relabels(storage)
    for who in callers:
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is False
        assert (await storage.read(path=Path("/d/f.md"), authority=who)).success is False
    assert compiled[6:] == [("ann",), ("bob",), ("carol",)]


async def test_a_posture_change_retires_the_anonymous_compile(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Anonymous holds the posture alone, so the root posture it carries
    # must follow every posture write — through the everyone stamp.
    compiled = _recompiles(monkeypatch)
    anon = Authority.anonymous()
    await storage.write(entries=[Entry(path=Path("/d/f.md"), content="x")], parents=True, authority=SYSTEM)
    assert (await storage.read(path=Path("/d/f.md"), authority=anon)).success is True
    assert (await storage.read(path=Path("/d/f.md"), authority=anon)).success is True
    assert compiled == [(ANONYMOUS_NAME,)]
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    refused = await storage.read(path=Path("/d/f.md"), authority=anon)
    assert _kind(refused) == ErrorKind.unauthenticated
    assert compiled == [(ANONYMOUS_NAME,), (ANONYMOUS_NAME,)]


async def test_a_cached_caller_costs_its_stamps_and_the_marks_per_call(storage: InMemoryStorage) -> None:
    # The hit path: one combined read of the subjects' and groups' stamps
    # plus the relabel marks, then the row read itself — never the closures.
    ann = Authority.of(Principal("ann"))
    await storage.write(entries=[Entry(path=Path("/d/f.md"), content="x")], parents=True, authority=SYSTEM)
    assert (await storage.add_member(group="group:g", member="ann", authority=SYSTEM)).success is True
    assert (await storage.stat(path=Path("/d/f.md"), authority=ann)).success is True
    statements: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        statements.append(statement)

    assert (await storage.stat(path=Path("/d/f.md"), authority=ann)).success is True
    selects = [s for s in statements if s.startswith("SELECT") and not is_statistics_statement(s)]
    tables = storage._host.tables
    assert len(selects) == 2, selects
    assert tables.principal_revisions.name in selects[0] and tables.relabels.name in selects[0]
    assert tables.memberships.name not in "".join(selects)


async def test_a_compile_an_admin_write_landed_inside_is_answered_but_not_remembered(storage: InMemoryStorage) -> None:
    # The mount revision is read first and last around a miss; when the
    # two disagree an admin write committed between the compile's
    # statements, so the compile serves this call and the next one reads
    # settled state instead of a torn entry.
    ann = Authority.of(Principal("ann"))
    await storage.write(entries=[Entry(path=Path("/d/f.md"), content="x")], parents=True, authority=SYSTEM)
    host = storage._host
    cache = RightsCache()
    async with host.session_factory() as session:
        await begin_as_writer(session)
        landed = clearing("rights:after-open", partial(bump_revision, session, host.tables))
        with installed("rights:after-open", landed):
            first = await resolve_authority(session, host.tables, host.profile, host.membership_budget, ann, cache)
        assert isinstance(first, Resolution) and cache.ids(ann.subject_names) is None
    async with host.session_factory() as session:
        second = await resolve_authority(session, host.tables, host.profile, host.membership_budget, ann, cache)
        assert second is not first and cache.ids(ann.subject_names) == ("ann",)
        third = await resolve_authority(session, host.tables, host.profile, host.membership_budget, ann, cache)
        assert third is second


def test_the_rights_cache_evicts_its_least_recent_entry() -> None:
    cache = RightsCache(entries=2)
    value = _nothing()
    cache.put(RightsKey(("a",), 1, ()), ["a"], value)
    cache.put(RightsKey(("b",), 1, ()), ["b"], value)
    assert cache.get(RightsKey(("a",), 1, ())) is value
    cache.put(RightsKey(("c",), 1, ()), ["c"], value)
    assert cache.get(RightsKey(("b",), 1, ())) is None
    assert cache.get(RightsKey(("a",), 1, ())) is value
    assert cache.ids(("a",)) == ("a",) and cache.ids(("b",)) is None
    # A newer stamp, or a mark standing, is another key: the held entry is dropped, not served.
    assert cache.get(RightsKey(("a",), 2, ())) is None
    assert cache.ids(("a",)) is None
    cache.put(RightsKey(("c",), 1, (Mark("/x", 1),)), ["c"], value)
    assert cache.get(RightsKey(("c",), 1, ())) is None


def test_the_rights_cache_evicts_by_bytes_past_its_budget() -> None:
    light = _nothing()
    heavy = _resolution_over([f"/p{n:05d}" for n in range(200)])
    assert 4 * weight(light) < weight(heavy)
    cache = RightsCache(entries=100, budget=2 * weight(heavy) + weight(light))
    cache.put(RightsKey(("a",), 1, ()), ["a"], heavy)
    cache.put(RightsKey(("b",), 1, ()), ["b"], light)
    cache.put(RightsKey(("c",), 1, ()), ["c"], heavy)
    assert cache.held == 2 * weight(heavy) + weight(light)
    assert cache.get(RightsKey(("a",), 1, ())) is heavy
    cache.put(RightsKey(("d",), 1, ()), ["d"], heavy)
    assert cache.ids(("b",)) is None and cache.ids(("c",)) is None
    assert cache.ids(("a",)) == ("a",) and cache.ids(("d",)) == ("d",)
    assert cache.held == 2 * weight(heavy)
    # An entry heavier than the whole budget is held alone: the newest always stays.
    small = RightsCache(entries=100, budget=1)
    small.put(RightsKey(("a",), 1, ()), ["a"], heavy)
    small.put(RightsKey(("b",), 1, ()), ["b"], light)
    assert small.ids(("a",)) is None and small.ids(("b",)) == ("b",) and small.held == weight(light)


def test_weight_counts_the_pieces_a_view_will_hold() -> None:
    narrow = _resolution_over(["/a"])
    wide = _resolution_over([f"/a/{n:04d}" for n in range(50)])
    assert weight(narrow) < weight(wide)
    assert weight(wide) == weight(wide)


async def test_a_cached_resolution_is_sealed_and_joins_without_a_statement(storage: InMemoryStorage) -> None:
    # A keeper seals a compile before it is cached, and a call through a session joins its folder in memory.
    ann = Authority.of(Principal("ann"))
    in_s2 = ann.in_session("/tmp/ann/s2")
    assert (await storage.grant(path=Path("/"), principal="ann", level="read_write", authority=SYSTEM)).success
    host = storage._host
    cache = RightsCache()
    args = (host.tables, host.profile, host.membership_budget)
    async with host.session_factory() as session:
        open_ = await resolve_authority(session, *args, ann, RightsCache())
        assert isinstance(open_, Resolution) and open_.whole
        plain = await resolve_authority(session, *args, ann, cache, keeps_folders=True)
        assert isinstance(plain, Resolution) and not plain.whole
        assert all(rights.sealed == cover("/tmp") for rights in plain.compiled())
        assert not plain.at("read").admits("/tmp/ann/s2/x", "ann", LEVEL_RANK["read_write"])
        statements = recorded(storage)
        assert await resolve_authority(session, *args, ann, cache, keeps_folders=True) is plain
        one_call = len(statements)
        joined = [await resolve_authority(session, *args, in_s2, cache, keeps_folders=True) for _ in range(100)]
        hundred_calls = len(statements) - one_call
        system = await resolve_authority(session, *args, SYSTEM, cache, keeps_folders=True)
    assert one_call > 0
    assert hundred_calls == 100 * one_call, "the join reads nothing from any store"
    first = joined[0]
    assert isinstance(first, Resolution) and all(found is first for found in joined)
    assert first.at("read_write").admits("/tmp/ann/s2/x", None, 0)
    assert not first.at("read_write").admits("/tmp/ann/s2", None, 0), "the folder itself is held up to read"
    assert first.at("read").admits("/tmp/ann/s2", None, 0) and first.at("list").admits("/tmp/ann/s2", None, 0)
    assert not first.at("list").admits("/tmp/ann/s1/x", "ann", LEVEL_RANK["read_write"])
    assert isinstance(system, Resolution) and system.whole, "the system authority is not sealed"


def test_the_memo_holds_eight_folders() -> None:
    assert JOINED_FOLDERS == 8
    sealed = _resolution_over(["/a", "/b"]).sealed_at("/tmp")
    folders = [f"/tmp/a/s{n}" for n in range(JOINED_FOLDERS + 1)]
    joined = [sealed.through(folder) for folder in folders]

    assert sealed.through(folders[-1]) is joined[-1]
    assert sealed.through(folders[1]) is joined[1]
    assert sealed.through(folders[0]) is not joined[0], "the oldest of nine was dropped"
    assert sealed.through(folders[2]) is not joined[2], "and then the next oldest, since the first came back"
    assert sealed.through(folders[1]) is joined[1], "a folder asked again is the newest"


def test_a_join_shares_an_aliased_rungs_pieces_and_the_cache_weighs_the_memo() -> None:
    sealed = _resolution_over([f"/a/{n:04d}" for n in range(50)]).sealed_at("/tmp")
    assert sealed.at("list").spans is sealed.at("read").spans, "an aliased rung stays aliased through the seal"
    cache = RightsCache()
    cache.put(RightsKey(("a",), 1, ()), ["a"], sealed)
    alone = cache.held
    assert alone == weight(sealed)

    joined = sealed.through("/tmp/a/s1")
    cache.weigh_again(("a",))

    assert joined.at("list").spans is joined.at("read").spans
    assert joined.at("add").spans is joined.at("read_write").spans
    assert joined.at("read").spans is not joined.at("add").spans, "the folder itself is a point up to read alone"
    assert cache.held == weight(sealed) > alone
    cache.weigh_again(("nobody",))
    assert cache.held == weight(sealed)


async def test_nesting_past_the_cap_on_read_is_an_authority_budget_refusal(storage: InMemoryStorage) -> None:
    # Rows planted beneath the write-side check: the read walk refuses
    # rather than truncating a closure it cannot finish.
    assert (await storage.first_touch()).success is True
    host = storage._host
    chain = ["ann", *(f"group:g{n}" for n in range(12))]
    async with host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        await session.execute(
            host.tables.memberships.insert(),
            [
                {"principal_id": inner, "group_id": outer, "granted_by": "system", "granted_at": datetime.now(UTC)}
                for inner, outer in pairwise(chain)
            ],
        )
    result = await storage.read(path=Path("/"), authority=Authority.of(Principal("ann")))
    assert result.errors[0].kind == ErrorKind.authority_budget


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _held_in(world: GrantWorld, subjects: tuple[str, ...] | None) -> Callable[[Path], bool]:
    """Whether *subjects* hold ``list`` or more on a path of *world*; the system actor, ``None``, holds every path."""
    if subjects is None:
        return lambda path: True
    return lambda path: set_rank(world, subjects, str(path)) >= LEVEL_RANK["list"]


async def _drained_tree(
    storage: InMemoryStorage, authority: Authority, max_depth: int | None, limit: int | None
) -> list[EntryRow]:
    """``tree /`` asked whole when *limit* is ``None``, else drained page after page by the oracle's drain."""

    def listing(*, after: Path | None = None, limit: int | None = None) -> Awaitable[Rows[EntryRow]]:
        return storage.tree(path=Path("/"), max_depth=max_depth, after=after, limit=limit, authority=authority)

    result = await derived.drain(listing, limit)
    assert result.success is True, result.errors
    return list(result.rows)


async def _answers(storage: InMemoryStorage, authority: Authority) -> list[object]:
    """What every partial read verb answers *authority*, in a comparable shape."""
    listed = await storage.ls(path=Path("/"), authority=authority)
    globbed = await storage.glob(patterns=("/**",), authority=authority)
    walked = await storage.tree(path=Path("/"), authority=authority)
    grepped = await storage.grep(pattern="lantern", output_mode="files", allow_scan=True, authority=authority)
    searched = await storage.search(query="lantern", limit=30, authority=authority)
    read = await storage.read(path=Path("/f03/doc.md"), authority=authority)
    hidden = await storage.stat(path=Path("/hidden/0.md"), authority=authority)
    return [
        sorted(str(o.path) for o in listed.rows),
        sorted(str(o.path) for o in globbed.rows),
        sorted(str(o.path) for o in walked.rows),
        sorted(str(o.path) for o in grepped.rows),
        [(str(o.path), o.score) for o in searched.rows],
        read.one().content,
        [error.kind for error in hidden.errors],
    ]


def _kind(result: Outcome) -> ErrorKind | str | None:
    assert result.success is False, result
    return result.errors[0].kind


def _admits(rights: Rights, row: RowMapping) -> bool:
    return rights.admits(row["path"], row["owner_id"], row["everyone_level"])


def _granted(result: Grants) -> tuple[Grant, ...]:
    rows = result.grants
    assert isinstance(rows, tuple), result
    return rows


async def _hold_posture(storage: InMemoryStorage, path: str, level: GrantLevel) -> None:
    """Write the ``*`` row at *path* and mark its relabel pending, without rewriting a label.

    The revision bumps, so the in-flight compile replaces any cached one;
    the labels beneath stay stale until a :class:`Relabeller` runs.
    """
    host = storage._host
    grants = host.tables.grants
    async with host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        revision = await bump_revision(session, host.tables)
        key = and_(grants.c.principal_id == EVERYONE_NAME, grants.c.path_prefix == path)
        updated = cast(
            "CursorResult[Any]", await session.execute(update(grants).where(key).values(level=level, revision=revision))
        )
        if updated.rowcount == 0:
            await session.execute(
                insert(grants).values(
                    principal_id=EVERYONE_NAME,
                    path_prefix=path,
                    level=level,
                    granted_by="system",
                    granted_at=datetime.now(UTC),
                    revision=revision,
                )
            )
        await mark_relabel(session, host.tables, path, revision)


async def _finish_relabels(storage: InMemoryStorage) -> None:
    """Run every pending relabel to its end, one chunk per transaction."""
    host = storage._host
    relabeller = Relabeller(host.tables, host.profile, host.membership_budget)
    while True:
        async with host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            if await relabeller.step(session) is None:
                return


async def _locked_admin_write(
    host: EngineHost, op: Literal["grant", "set_posture"], authority: Authority, *, revoke_in_gap: object
) -> Grants:
    """One admin write in the backend's order, a revoke of ann staged in the gap before the lock.

    Mirrors ``_grant_write``: take the admin lock, resolve the caller
    uncached under it, build the gate, then write. The staged revoke is
    committed on the verb's own writer session before the lock — SQLite
    permits no second writer — so the resolution under the lock reads it.
    """
    grants = cast("Any", revoke_in_gap)
    tables, profile, budget = host.tables, host.profile, host.membership_budget
    async with host.session_factory() as session:
        await begin_as_writer(session)
        await session.execute(delete(grants).where(grants.c.principal_id == "ann", grants.c.path_prefix == "/x"))
        revision = await bump_revision(session, tables)
        resolution = await resolve_authority(session, tables, profile, budget, authority, None)
        assert isinstance(resolution, Resolution)
        gate = WriteGate(
            resolution, VERB_RUNGS[op], tables, profile, budget, host.parameter_budget, authority=authority
        )
        if op == "grant":
            result = await grant_rows(
                session,
                tables,
                profile,
                budget,
                gate,
                path=Path("/x"),
                principal="bob",
                level="read",
                authority=authority,
                revision=revision,
            )
        else:
            result = await set_posture(
                session,
                tables,
                profile,
                budget,
                gate,
                path=Path("/x"),
                posture="read_write",
                authority=authority,
                revision=revision,
            )
        await session.rollback()
        return result


async def _assert_labels(storage: InMemoryStorage, world: GrantWorld) -> None:
    """Every row's stored label equals the oracle's everyone level at its path — deleted rows included."""
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        stmt = select(entry.c.path, entry.c.everyone_level)
        stored = (await session.execute(stmt)).all()
    assert stored
    wrong = {row.path: (row.everyone_level, everyone_rank(world, row.path)) for row in stored}
    assert {p: pair for p, pair in wrong.items() if pair[0] != pair[1]} == {}, world.grants


def _expected_trash(world: GrantWorld, subjects: tuple[str, ...], subtree: list[str], layout: Layout) -> set[str]:
    """What a glob of the trash view should name: the deleted rows the caller may name and the road to one."""
    admitted = {t for t in subtree if set_rank(world, subjects, t) >= LEVEL_RANK["list"]}
    directories = {t for t in subtree if t in layout.directories}
    road = {d for d in directories if d not in admitted and any(a.startswith(d + "/") for a in admitted)}
    return admitted | road


def _set_posture(world: GrantWorld, path: str, level: GrantLevel) -> None:
    world.grants = [row for row in world.grants if not (row.principal_id == EVERYONE_NAME and row.path_prefix == path)]
    world.grants.append(GrantRow(EVERYONE_NAME, path, level))


def _recompiles(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """The subject sets the resolver compiles from here on, in order — one entry per cache miss."""
    compiled: list[tuple[str, ...]] = []
    real = rights_module.resolve_rungs

    def counting(
        closures: Mapping[str, frozenset[str]], rows: Sequence[GrantRow], **kw: Any
    ) -> dict[GrantLevel, Rights]:
        compiled.append(tuple(sorted(closures)))
        return real(closures, rows, **kw)

    monkeypatch.setattr(rights_module, "resolve_rungs", counting)
    return compiled


async def _three_cached_callers(storage: InMemoryStorage) -> tuple[Authority, Authority, Authority]:
    """ann, bob and carol, each cached by one read of a private mount's ``/d/f.md``."""
    await storage.write(entries=[Entry(path=Path("/d/f.md"), content="x")], parents=True, authority=SYSTEM)
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    callers = (Authority.of(Principal("ann")), Authority.of(Principal("bob")), Authority.of(Principal("carol")))
    for who in callers:
        await storage.read(path=Path("/d/f.md"), authority=who)
    return callers


def _resolution_over(prefixes: list[str]) -> Resolution:
    rows = [GrantRow("a", prefix, "read_write") for prefix in prefixes]
    return Resolution.compile({"a": frozenset()}, rows, owner_floor=True, pending=())


def _nothing() -> Resolution:
    return Resolution({level: Rights.nothing(level) for level in _GRANTABLE})


async def _resolution(storage: InMemoryStorage, authority: Authority) -> Resolution:
    host = storage._host
    async with host.session_factory() as session:
        resolved = await resolve_authority(
            session, host.tables, host.profile, host.membership_budget, authority, RightsCache()
        )
    assert isinstance(resolved, Resolution)
    return resolved


# ---------------------------------------------------------------------------
# The posture gate over a scope — judged where composition judges, off the loop
# ---------------------------------------------------------------------------

_SCOPE_ROOTS = tuple(Path(f"/r{i:03}") for i in range(201))
_WALL_DETAIL = "the anonymous posture check reached the wall-time budget; narrow the roots or the arms, or authenticate"

# The leak worlds' two root sets, each holding a.py and src/c.py and each asked alone:
# plain names, and names holding the pattern language's metacharacters.
_LEAK_ROOTS: dict[str, tuple[Path, ...]] = {
    "plain": _SCOPE_ROOTS,
    "metachar": (Path("/a*"), Path("/[x]"), Path("/{a,b}")),
}
_LEAK_ARM = "src/**"

# Each posture order: what everyone holds at a root, and at its src. The mount root is private.
_LEAK_ORDERS: dict[str, tuple[Posture, Posture]] = {"private-roots": ("none", "read"), "private-src": ("read", "none")}

# The composed prefilter's limit that forces each plan on every side.
_LEAK_PLANS: dict[str, int] = {"composed": 10**9, "fan": 0}


def _leak_world(order: str) -> GrantWorld:
    """The test's own posture table for one order: the mount root private, each root and its src postured apart.

    A root left private is not postured: the mount root's posture covers it.
    """
    root_level, src_level = _LEAK_ORDERS[order]
    world = GrantWorld(grants=[GrantRow(EVERYONE_NAME, "/", "none")])
    for root in (root for roots in _LEAK_ROOTS.values() for root in roots):
        if root_level != "none":
            world.grants.append(GrantRow(EVERYONE_NAME, str(root), root_level))
        world.grants.append(GrantRow(EVERYONE_NAME, f"{root}/src", src_level))
    return world


def _build_leak_worlds(directory: pathlib.Path) -> str:
    """Both posture orders' mounts built into SQLite files under *directory*, on a loop of their own."""
    asyncio.run(_fill_leak_worlds(directory))
    return str(directory)


async def _fill_leak_worlds(directory: pathlib.Path) -> None:
    """One mount per posture order, holding both root sets, postured from the order's own table and closed."""
    roots = [root for roots in _LEAK_ROOTS.values() for root in roots]
    entries = [Entry(path=Path(f"{root}/{name}"), content="needle") for root in roots for name in ("a.py", "src/c.py")]
    for order in _LEAK_ORDERS:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{directory}/{order}.sqlite")
        try:
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            for row in _leak_world(order).grants:
                posted = await storage.set_posture(path=Path(row.path_prefix), posture=row.level, authority=SYSTEM)
                assert posted.success is True
        finally:
            await storage.close()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def leak_worlds(tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[dict[str, DatabaseStorage]]:
    """The leak worlds by posture order, built once per session, opened from copies per module; the rows only read."""
    shared = shared_directory(tmp_path_factory)
    source = pathlib.Path(await asyncio.to_thread(build_once, shared, "scope-leak-worlds", _build_leak_worlds))
    target = tmp_path_factory.mktemp("leak-worlds")
    worlds: dict[str, DatabaseStorage] = {}
    for order in _LEAK_ORDERS:
        for built in source.glob(f"{order}.sqlite*"):
            shutil.copy(built, target / built.name)
        worlds[order] = DatabaseStorage(url=f"sqlite+aiosqlite:///{target}/{order}.sqlite")
    yield worlds
    for storage in worlds.values():
        await storage.close()


async def _ask_scoped(
    storage: DatabaseStorage, verb: str, scope: ScopeChannel, authority: Authority
) -> Rows[EntryRow] | Rows[GrepHit] | Ranking:
    """One scoped call of *verb* with no entry-wide pattern: glob bare, grep and search for ``needle``."""
    if verb == "glob":
        return await storage.glob(patterns=(), scope=scope, authority=authority)
    if verb == "grep":
        return await storage.grep(pattern="needle", scope=scope, authority=authority)
    return await storage.search(query="needle", scope=scope, authority=authority)


class _Spied:
    """A stand-in recording each call's arguments and thread, then calling through."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls: list[tuple[Any, ...]] = []
        self.threads: list[str] = []

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append(args)
        self.threads.append(threading.current_thread().name)
        return self.inner(*args, **kwargs)


class TestPostureGate:
    async def test_an_anonymous_scope_is_judged_where_composition_judges(
        self, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a scoped anonymous call judged at the bare roots, at the root
        for an empty entry-wide channel, or judged inline on the loop; and the
        judged order drifting from entry-wide first, then root order by arm order."""
        chain = _Spied(scoped_gate_module.posture_chain)
        refusals = _Spied(scoped_gate_module.posture_refusals)
        monkeypatch.setattr(scoped_gate_module, "posture_chain", chain)
        monkeypatch.setattr(scoped_gate_module, "posture_refusals", refusals)
        anon = Authority.anonymous()
        arms = ("src/**", "*.py")
        patterns = ("/z/*.md",)
        scope = ScopeChannel(roots=_SCOPE_ROOTS, arms=arms)
        assert (await storage.glob(patterns=patterns, scope=scope, authority=anon)).success is True
        composed = [composed_pattern(root, arm) for root in _SCOPE_ROOTS for arm in arms]
        [call] = refusals.calls
        judged = call[2]
        assert judged == ["/z", *(path for root in _SCOPE_ROOTS for path in (f"{root}/src", str(root)))]
        assert set(judged) == {address_of(path).stored for path in addressed_by(sorted((*patterns, *composed)))}
        assert chain.calls[0][0] == judged
        assert all(name.startswith("vfs-offload") for name in (*chain.threads, *refusals.threads))
        assert (await storage.glob(patterns=(), scope=scope, authority=anon)).success is True
        bare = refusals.calls[1][2]
        assert "/" not in bare
        assert set(bare) == set(judged) - {"/z"}

    async def test_a_named_caller_builds_no_scope_paths(
        self, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: the scope's judged paths built for every caller, as the
        entry-wide addressed paths are, though a named caller is never judged."""
        judged = _Spied(scoped_gate_module.scope_judged)
        addressed = _Spied(backend_module.addressed_by)
        monkeypatch.setattr(scoped_gate_module, "scope_judged", judged)
        monkeypatch.setattr(backend_module, "addressed_by", addressed)
        ann = Authority.of(Principal("ann"))
        scope = ScopeChannel(roots=_SCOPE_ROOTS, arms=("src/**", "*.py"))
        assert (await storage.glob(patterns=("/z/*.md",), scope=scope, authority=ann)).success is True
        assert judged.calls == []
        assert addressed.calls == [(("/z/*.md",),)]

    async def test_a_gate_past_its_wall_refuses_the_call(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: the gate's deadline read dropped, or a gate that reached its
        wall serving part of the call instead of refusing it whole."""
        storage = InMemoryStorage(glob_wall_seconds=WALL_TIME_BUDGET)
        read_body = _Spied(backend_module.glob_rows)
        monkeypatch.setattr(backend_module, "glob_rows", read_body)
        read: list[str] = []
        real = addressing_module.address_of

        # The gate reads each root's stored form once; the clock passes the wall after the first.
        def counted(value: str) -> Address:
            read.append(value)
            return real(value)

        monkeypatch.setattr(addressing_module, "address_of", counted)
        monkeypatch.setattr(deadline_module, "monotonic", lambda: 1e9 if read else 0.0)
        scope = ScopeChannel(roots=_SCOPE_ROOTS, arms=("src/**",))
        result = await storage.glob(patterns=(), scope=scope, authority=Authority.anonymous())
        [error] = result.errors
        assert (error.kind, error.path) == (ErrorKind.unauthenticated, None)
        assert error.message.endswith(_WALL_DETAIL)
        assert result.rows == ()
        assert read_body.calls == []
        assert 1 <= len(read) <= 200
        assert read == [str(root) for root in _SCOPE_ROOTS[: len(read)]]
        await storage.close()

    @pytest.mark.slow
    @pytest.mark.asyncio(loop_scope="module")
    @pytest.mark.parametrize("roots", sorted(_LEAK_ROOTS))
    @pytest.mark.parametrize("order", sorted(_LEAK_ORDERS))
    @pytest.mark.parametrize("plan", sorted(_LEAK_PLANS))
    @pytest.mark.parametrize("verb", ["glob", "grep", "search"])
    async def test_a_scoped_anonymous_call_leaks_nothing_under_either_posture_order(
        self,
        leak_worlds: dict[str, DatabaseStorage],
        monkeypatch: pytest.MonkeyPatch,
        verb: str,
        plan: str,
        order: str,
        roots: str,
    ) -> None:
        """Guards: the gate judging a root at its bare join with the arm, where
        composition judges a root holding a metacharacter at the directory above
        it; and either prefilter serving a row beneath a private directory."""
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", _LEAK_PLANS[plan])
        storage = leak_worlds[order]
        world = _leak_world(order)
        nothing = LEVEL_RANK["none"]
        scope = ScopeChannel(roots=_LEAK_ROOTS[roots], arms=(_LEAK_ARM,))
        composed = [composed_pattern(root, _LEAK_ARM) for root in scope.roots]
        judged = {address_of(path).stored for path in addressed_by(composed)}
        refusals = {path for path in judged if everyone_rank(world, path) == nothing}
        result = await _ask_scoped(storage, verb, scope, Authority.anonymous())
        refused = {str(error.path) for error in result.errors if error.kind is ErrorKind.unauthenticated}
        assert refused == refusals
        reference = await _ask_scoped(storage, verb, scope, SYSTEM)
        readable = [str(o.path) for o in reference.rows if everyone_rank(world, str(o.path)) != nothing]
        served = [str(o.path) for o in result.rows]
        assert served == ([] if refusals else readable)
        assert not any(everyone_rank(world, path) == nothing for path in served)
        # The reference is never vacuous: plain roots refuse one path a root or serve, the others refuse at the root.
        whole = roots == "plain" and order == "private-roots"
        assert (refusals == set(), bool(served)) == (whole, whole)
        assert refusals in (set(), {f"{root}/src" for root in scope.roots}, {"/"})

    @pytest.mark.parametrize("stage", ["posture_rows_for_chunks", "posture_refusals"])
    async def test_a_gate_past_its_wall_at_any_stage_refuses_the_call(
        self, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch, stage: str
    ) -> None:
        """Guards: the read between the hops, or the second hop, reaching the
        wall and serving the call anyway."""
        read_body = _Spied(backend_module.glob_rows)
        monkeypatch.setattr(backend_module, "glob_rows", read_body)
        real = getattr(scoped_gate_module, stage)

        def expired(*args: Any, **kwargs: Any) -> Any:
            return real(*args, **{**kwargs, "deadline": Deadline(at=-1.0)})

        async def expired_read(*args: Any, **kwargs: Any) -> Any:
            return await real(*args, **{**kwargs, "deadline": Deadline(at=-1.0)})

        monkeypatch.setattr(scoped_gate_module, stage, expired_read if stage == "posture_rows_for_chunks" else expired)
        scope = ScopeChannel(roots=_SCOPE_ROOTS, arms=("src/**",))
        for verb in ("glob", "grep", "search"):
            if verb == "glob":
                result = await storage.glob(patterns=(), scope=scope, authority=Authority.anonymous())
            elif verb == "grep":
                result = await storage.grep(pattern="needle", scope=scope, authority=Authority.anonymous())
            else:
                result = await storage.search(query="needle", scope=scope, authority=Authority.anonymous())
            [error] = result.errors
            assert (error.kind, error.message.endswith(_WALL_DETAIL)) == (ErrorKind.unauthenticated, True), verb
        assert read_body.calls == []

    def test_the_pure_steps_read_their_deadline_every_64_paths(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: a pure step that never reads its deadline, or reads it once
        before the first path only."""
        paths = [f"/r{i:03}/src" for i in range(65)]
        anon = Authority.anonymous()
        clock = iter([0.0, 2.0])
        monkeypatch.setattr(deadline_module, "monotonic", lambda: next(clock, 2.0))
        assert posture_chain(paths, 1_000, deadline=Deadline(at=1.0)) is None
        clock = iter([0.0, 2.0])
        assert posture_refusals(anon, {}, paths, "read", deadline=Deadline(at=1.0)) is None
        chunks = posture_chain(paths, 50, deadline=Deadline.never())
        assert chunks is not None and [len(chunk) for chunk in chunks] == [50, 50, 31]
        chain = [path for chunk in chunks for path in chunk]
        assert chain == sorted({"/", *paths, *(path.removesuffix("/src") for path in paths)})


# ---------------------------------------------------------------------------
# A hidden directory's road costs what it returns
# ---------------------------------------------------------------------------

_ANN = Authority.of(Principal("ann"))
_DELETED = 2_000


class TestHiddenRoadCost:
    """A named caller's listing beside a hidden directory reads no deleted row at that directory's path."""

    @pytest.mark.parametrize(
        "engine", ["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)], ids=["sqlite", "postgres"]
    )
    @pytest.mark.parametrize("verb", ["ls", "glob", "tree"])
    async def test_a_listing_beside_a_hidden_directory_reads_none_of_its_deleted_rows(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, engine: str, verb: str
    ) -> None:
        """2,000 deleted rows at the hidden ``/p`` cost the listing no statement, no row returned and no row read.

        Guards a road check that selects the rows at each hidden directory's
        path with no side, which reads each deleted row at that path: about
        four SQLite steps a row, where the pages that hold them add a few.
        """
        costs = []
        for deleted in (0, _DELETED):
            async with _engine_storage(engine, tmp_path / str(deleted)) as storage:
                await _hidden_world(storage, deleted)
                costs.append(await _listing_cost(storage, monkeypatch, verb))
        (answered, statements, returned, steps), (answered_after, statements_after, returned_after, steps_after) = costs
        assert (answered, statements, returned) == (answered_after, statements_after, returned_after)
        assert steps_after - steps < _DELETED // 10

    async def test_road_statement_count_stays_flat_with_many_disjoint_grants(self, tmp_path: pathlib.Path) -> None:
        """150 disjoint file shares and 40 hidden user homes cost O(1) road statements, never ceil(P/50)."""
        async with _engine_storage("sqlite", tmp_path / "flat") as storage:
            entries = [Entry(path=Path(f"/users/u{n:03d}/f.txt"), content="x") for n in range(200)]
            assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            assert (
                await storage.grant(path=Path("/users/u000"), principal="ann", level="read_write", authority=SYSTEM)
            ).success
            for n in range(1, 151):
                assert (
                    await storage.grant(
                        path=Path(f"/users/u{n:03d}/f.txt"), principal="ann", level="read", authority=SYSTEM
                    )
                ).success
            # Warm cache.
            assert (await storage.stat(path=Path("/users/u000/f.txt"), authority=_ANN)).success is True
            stmts = recorded(storage)
            listed = await storage.ls(path=Path("/users"), authority=_ANN)
            assert listed.success is True and len(listed.rows) == 151
            # Revalidation (1) + target lookup (1) + children (1) + existing roots (1) + owned (1) + open (1).
            assert len(stmts.verbs()) <= 7, stmts.verbs()

            # Reading hidden paths with no grant roots beneath skips the grant-roots probe completely.
            stmts_hidden = recorded(storage)
            hidden_targets = [Path(f"/users/u{n:03d}/f.txt") for n in range(160, 180)]
            denied_res = await storage.read(paths=hidden_targets, authority=_ANN)
            assert denied_res.success is False
            assert len(stmts_hidden.verbs()) <= 6, stmts_hidden.verbs()

    async def test_road_dangling_grant_fallback_finds_real_grant(self, tmp_path: pathlib.Path) -> None:
        """When the first probed grant root under a hidden dir is dangling, the fallback finds real deeper grants."""
        async with _engine_storage("sqlite", tmp_path / "dangling") as storage:
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/d/z_real.txt"), content="ok")], parents=True, authority=SYSTEM
                )
            ).success
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            for n in range(35):
                assert (
                    await storage.grant(
                        path=Path(f"/d/a_missing_{n:02d}.txt"), principal="ann", level="read", authority=SYSTEM
                    )
                ).success
            assert (
                await storage.grant(path=Path("/d/z_real.txt"), principal="ann", level="read", authority=SYSTEM)
            ).success
            listed = await storage.ls(path=Path("/"), authority=_ANN)
            assert listed.success is True
            assert [str(row.path) for row in listed.rows] == ["/d"]

    async def test_road_multi_subject_owner_arm_pieces(self, tmp_path: pathlib.Path) -> None:
        """Multi-subject owner arms with many disjoint pieces and sealed-empty pieces derive exact roads."""
        async with _engine_storage("sqlite", tmp_path / "multi_owner") as storage:
            owner_a = Authority.of(Principal("ann"))
            entries = [Entry(path=Path(f"/p/d{n:02d}/f.txt"), content="x") for n in range(15)]
            assert (await storage.write(entries=entries, parents=True, authority=owner_a)).success
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            # Give bob 12 disjoint file grants so /p/dNN dirs are hidden and ann's owner arm has >10 pieces.
            for n in range(12):
                assert (
                    await storage.grant(
                        path=Path(f"/p/d{n:02d}/f.txt"), principal="bob", level="read", authority=SYSTEM
                    )
                ).success
            # Give bob a grant only inside /tmp so a sealed resolution has an empty owner piece set.
            assert (
                await storage.grant(path=Path("/tmp/only"), principal="bob", level="read", authority=SYSTEM)
            ).success
            both = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("ann"))
            listed = await storage.ls(path=Path("/p"), authority=both)
            assert listed.success is True
            assert sorted(str(row.path) for row in listed.rows) == [f"/p/d{n:02d}" for n in range(12)]
            # Exercise empty owner_road_pieces when sealed removes every owner-arm span.
            host = storage._host
            async with host.session_factory() as session:
                empty = await rights_module._owned_beneath(
                    session,
                    host.tables.entry,
                    host.profile,
                    host.membership_budget,
                    "ann",
                    rights_module.Pieces((), ()),
                    {"/p"},
                    trashed=False,
                )
            assert empty == set()


def test_rights_cache_holds_enterprise_user_working_set() -> None:
    """Default RightsCache holds 2,500 ordinary callers without thrashing while respecting its byte budget."""
    cache = RightsCache()
    value = _nothing()
    for i in range(2_500):
        sub = (f"u{i:04d}",)
        cache.put(RightsKey(sub, 1, ()), sub, value)
    assert cache.get(RightsKey(("u0000",), 1, ())) is value
    assert cache.get(RightsKey(("u2499",), 1, ())) is value


async def test_write_overwrite_skips_posture_and_blob_delete_and_create_shares_postures(
    tmp_path: pathlib.Path,
) -> None:
    """Named overwrites skip posture and blob-delete SQL; creates read postures once across gate and labels."""
    async with _engine_storage("sqlite", tmp_path / "rw_ops") as storage:
        assert (
            await storage.write(entries=[Entry(path=Path("/ann/a.txt"), content="v1")], parents=True, authority=SYSTEM)
        ).success
        assert (await storage.mkdir(path=Path("/open_rw"), authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/open_rw"), posture="read_write", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/ann"), principal="ann", level="read_write", authority=SYSTEM)).success
        assert (await storage.stat(path=Path("/ann/a.txt"), authority=_ANN)).success

        # Overwriting an existing text file needs no posture read and no vfs_blobs delete.
        overwrite_stmts = recorded(storage)
        res = await storage.write(entries=[Entry(path=Path("/ann/a.txt"), content="v2")], authority=_ANN)
        assert res.success is True
        assert not any("vfs_grants" in sql for sql in overwrite_stmts), list(overwrite_stmts)
        assert not any("vfs_blobs" in sql for sql in overwrite_stmts), list(overwrite_stmts)

        # Creating under a granted prefix skips gate posture reads; labels_for reads once.
        create_stmts = recorded(storage)
        res2 = await storage.write(entries=[Entry(path=Path("/ann/b.txt"), content="new")], authority=_ANN)
        assert res2.success is True
        grant_reads = [sql for sql in create_stmts if "vfs_grants" in sql]
        assert len(grant_reads) == 1, grant_reads

        # Creating under an open everyone-writable prefix shares one watched posture read across gate and labels.
        open_stmts = recorded(storage)
        res3 = await storage.write(entries=[Entry(path=Path("/open_rw/c.txt"), content="open")], authority=_ANN)
        assert res3.success is True
        open_grant_reads = [sql for sql in open_stmts if "vfs_grants" in sql]
        assert len(open_grant_reads) == 1, open_grant_reads


async def test_hidden_point_read_fetches_no_secret_body_bytes(tmp_path: pathlib.Path) -> None:
    """Point reads guard body LEFT JOINs so hidden files never transfer secret content bytes from storage."""
    async with _engine_storage("sqlite", tmp_path / "hidden_body") as storage:
        secret_body = "TOP_SECRET_PAYLOAD_" * 200
        entries = [
            Entry(path=Path("/pub/open.txt"), content="public-ok"),
            Entry(path=Path("/shared/vis.txt"), content="shared-ok"),
            Entry(path=Path("/priv/secret.txt"), content=secret_body),
            Entry(path=Path("/priv/owned.txt"), content="owned-ok"),
        ]
        assert (await storage.write(entries=entries[:3], parents=True, authority=SYSTEM)).success
        assert (await storage.write(entries=[entries[3]], parents=True, authority=_ANN)).success
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success
        assert (
            await storage.grant(path=Path("/shared/vis.txt"), principal="ann", level="read", authority=SYSTEM)
        ).success
        assert (await storage.stat(path=Path("/shared/vis.txt"), authority=_ANN)).success

        # Inspect SQLite raw cursor rows fetched during a mixed read (shared + public + owned + hidden).
        fetched_payloads: list[object] = []

        @event.listens_for(storage._host.engine.sync_engine, "after_cursor_execute")
        def _tap(_conn: Any, cursor: Any, statement: str, *_rest: Any) -> None:
            if "vfs_content" in statement and hasattr(cursor, "_rows") and cursor._rows:
                for row in cursor._rows:
                    fetched_payloads.extend(row)

        res = await storage.read(
            paths=[
                Path("/pub/open.txt"),
                Path("/shared/vis.txt"),
                Path("/priv/owned.txt"),
                Path("/priv/secret.txt"),
            ],
            authority=_ANN,
        )
        assert res.success is False
        by_path = {str(r.path): r.content for r in res.rows}
        assert by_path == {
            "/pub/open.txt": "public-ok",
            "/shared/vis.txt": "shared-ok",
            "/priv/owned.txt": "owned-ok",
        }
        assert not any(
            isinstance(cell, (str, bytes))
            and ("TOP_SECRET_PAYLOAD_" in cell if isinstance(cell, str) else b"TOP_SECRET_PAYLOAD_" in cell)
            for cell in fetched_payloads
        ), "hidden file body was transferred from database"

        # Hidden binary blobs are also gated out of LEFT OUTER JOIN vfs_blobs.
        assert (
            await storage.write(
                entries=[Entry(path=Path("/priv/secret.bin"), data=b"SECRET_BLOB_" * 100)],
                parents=True,
                authority=SYSTEM,
            )
        ).success
        fetched_payloads.clear()
        bin_res = await storage.read(paths=[Path("/priv/secret.bin")], columns=frozenset({"data"}), authority=_ANN)
        assert bin_res.success is False
        assert not any(isinstance(cell, bytes) and b"SECRET_BLOB_" in cell for cell in fetched_payloads)

        # A named caller holding root read (whole) and a tight membership_budget both skip the guard cleanly.
        assert (await storage.grant(path=Path("/"), principal="bob", level="read", authority=SYSTEM)).success
        whole_res = await storage.read(path=Path("/priv/secret.txt"), authority=Authority.of(Principal("bob")))
        assert whole_res.success is True and whole_res.one().content == secret_body
        host = storage._host
        view = rights_module.Visibility(
            rights_module.Resolution.compile({"ann": frozenset()}, [], owner_floor=True, pending=()),
            "read",
            host.tables,
            host.profile,
            host.membership_budget,
            host.parameter_budget,
        )
        whole_view = rights_module.Visibility(
            rights_module.Resolution.everything(),
            "read",
            host.tables,
            host.profile,
            host.membership_budget,
            host.parameter_budget,
        )
        assert reads_module._read_body_guard(
            host.tables.entry,
            whole_view,
            {"/priv/secret.txt": address_of("/priv/secret.txt")},
            frozenset({"content"}),
            host.profile,
            host.membership_budget,
            1,
        ) == (None, 0)
        guarded = reads_module._read_body_guard(
            host.tables.entry,
            view,
            {"/priv/secret.txt": address_of("/priv/secret.txt")},
            frozenset({"content"}),
            host.profile,
            4,
            10,
        )
        assert guarded == (None, 0)


def test_cached_table_statements_and_aliases_collect_with_table_family() -> None:
    """Statement and alias caches attached to Table.info are garbage-collected when VFSTables is evicted."""
    refs: list[weakref.ReferenceType[Any]] = []
    for i in range(4):
        tables = build_vfs_tables(schema=f"gc_cache_test_{i}")
        rights_module._entry_road_alias(tables.entry)
        descent_module._newest_id(tables.entry, tables.entry.c.path)
        tables.principal_revisions.info[rights_module._REVALIDATE_STMT_KEY] = tables.principal_revisions.select()
        refs.append(weakref.ref(tables.entry))
    del tables
    build_vfs_tables.cache_clear()
    gc.collect()
    gc.collect()
    assert all(ref() is None for ref in refs)


@asynccontextmanager
async def _engine_storage(engine: str, directory: pathlib.Path) -> AsyncGenerator[DatabaseStorage]:
    if engine == "postgres":
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            yield storage
        return
    directory.mkdir()
    storage = DatabaseStorage(url=_url(directory))
    try:
        yield storage
    finally:
        await storage.close()


async def _hidden_world(storage: DatabaseStorage, deleted: int) -> None:
    """*deleted* deleted rows at ``/p``, then a file in ``/p``, ``/p/pub`` and ``/q``; ``/p`` alone is hidden."""
    tables = storage._host.tables
    assert (await storage.mkdir(path=Path("/q"), authority=SYSTEM)).success is True
    if deleted:
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            for _ in range(deleted):
                await land(session, tables, "/p", "alice", "none", deleted=True)
            await session.commit()
    files = ("/p/f.txt", "/p/pub/h.txt", "/q/g.txt")
    entries = [Entry(path=Path(path), content=path) for path in files]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    for path, level in (("/", "list"), ("/p", "none"), ("/p/pub", "list")):
        assert (await storage.set_posture(path=Path(path), posture=level, authority=SYSTEM)).success is True


async def _listing_cost(storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch, verb: str) -> tuple[Any, ...]:
    """ann's *verb* of ``/``: what it answers, its statements, the rows they return, and their SQLite steps in all."""
    statements: list[tuple[str, Any]] = []
    returned: list[int] = []
    engine = storage._host.engine.sync_engine

    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if not is_statistics_statement(statement):
            statements.append((statement, parameters))

    execute = AsyncSession.execute

    async def counted(self: AsyncSession, *args: Any, **kwargs: Any) -> Any:
        result = await execute(self, *args, **kwargs)
        if not getattr(result, "returns_rows", False):
            return result
        frozen = result.freeze()
        returned.append(len(frozen.data))
        return frozen()

    with monkeypatch.context() as patched:
        patched.setattr(AsyncSession, "execute", counted)
        event.listen(engine, "before_cursor_execute", record)
        try:
            if verb == "ls":
                result = await storage.ls(path=Path("/"), authority=_ANN)
            elif verb == "glob":
                result = await storage.glob(patterns=("/*",), authority=_ANN)
            else:
                result = await storage.tree(path=Path("/"), authority=_ANN)
        finally:
            event.remove(engine, "before_cursor_execute", record)
    answered = sorted(str(row.path) for row in result.rows)
    selects = [(sql, tuple(parameters)) for sql, parameters in statements if sql.lstrip().startswith("SELECT")]
    return answered, len(statements), returned, sum(_steps(storage, selects))


def _steps(storage: DatabaseStorage, selects: list[tuple[str, tuple[Any, ...]]]) -> list[int]:
    """The SQLite steps each of *selects* takes on *storage*'s file; empty on a server engine."""
    database = storage._host.engine.url.database
    if storage._host.engine.dialect.name != "sqlite" or database is None:
        return []
    # One connection, its schema and statistics loaded first, so no step counted is the connection's own.
    with closing(sqlite3.connect(database, timeout=30)) as connection:
        connection.execute("SELECT count(*) FROM sqlite_master").fetchall()
        return [_ticks(connection, sql, parameters) for sql, parameters in selects]


def _ticks(connection: sqlite3.Connection, sql: str, parameters: tuple[Any, ...]) -> int:
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    connection.set_progress_handler(tick, 1)
    connection.execute(sql, parameters).fetchall()
    connection.set_progress_handler(None, 0)
    return ticks[0]


# ---------------------------------------------------------------------------
# A verified token's unconsumed claims
# ---------------------------------------------------------------------------


async def _token_authority(token: str) -> Authority:
    verified = await verifier().verify_token(token)
    assert not isinstance(verified, ResultError)
    authority = authority_from_token(verified)
    assert isinstance(authority, Authority)
    return authority


async def _seen(storage: DatabaseStorage, authority: Authority) -> tuple[set[str], list[Any], list[Any], bool]:
    """The rows a listing names, the refusal kinds of the hidden read and of the absent one, and any body seen."""
    listed = {str(o.path) for o in (await storage.glob(patterns=("/**",), authority=authority)).rows}
    hidden = await storage.read(path=Path("/hidden/a.md"), authority=authority)
    absent = await storage.read(path=Path("/hidden/absent.md"), authority=authority)
    bodies = any(o.content is not None for o in (*hidden.rows, *absent.rows))
    return listed, [e.kind for e in hidden.errors], [e.kind for e in absent.errors], bodies


async def test_a_claimed_group_and_a_delegated_actor_disclose_no_hidden_rows(tmp_path: pathlib.Path) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    files = [Entry(path=Path("/hidden/a.md"), content="secret"), Entry(path=Path("/open.md"), content="open")]
    assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    for principal in ("group:private", "worker"):
        granted = await storage.grant(path=Path("/hidden"), principal=principal, level="read", authority=SYSTEM)
        assert granted.success is True
    plain = await _token_authority(sign(lawful_claims()))
    claimed = await _token_authority(
        sign(lawful_claims(groups=["group:private"], act={"sub": "worker", "kind": "service"}))
    )
    assert claimed.actor == Principal("worker", kind="service") and claimed.subject_names == ("member-7",)
    without, with_claims = await _seen(storage, plain), await _seen(storage, claimed)
    listed, hidden_kinds, absent_kinds, bodies = with_claims
    assert with_claims == without
    assert not any(path.startswith("/hidden/") for path in listed) and bodies is False
    assert hidden_kinds == absent_kinds and hidden_kinds != []
    added = await storage.add_member(group="group:private", member="member-7", authority=SYSTEM)
    assert added.success is True
    admitted = await storage.read(path=Path("/hidden/a.md"), authority=claimed)
    assert admitted.success is True and admitted.rows[0].content == "secret"
    await storage.close()


async def test_open_postures_scan_only_everyone_rows(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    storage = DatabaseStorage(url=_url(tmp_path), posture="read")
    assert (await storage.first_touch()).success is True
    assert (
        await storage.write(entries=[Entry(path=Path("/nested/a.md"), content="x")], parents=True, authority=SYSTEM)
    ).success
    assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/nested"), posture="add", authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/contrib"), posture="contribute", authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/rw"), posture="read_write", authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/sealed"), posture="none", authority=SYSTEM)).success
    assert (await storage.grant(path=Path("/named"), principal="alice", level="read_write", authority=SYSTEM)).success
    assert (
        await storage.grant(path=Path("/grouped"), principal="group:eng", level="read_write", authority=SYSTEM)
    ).success

    statements: list[str] = []

    def on_execute(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        if not is_statistics_statement(statement):
            statements.append(statement)

    event.listen(storage.engine.sync_engine, "before_cursor_execute", on_execute)
    try:
        rows = await storage.open_postures()
    finally:
        event.remove(storage.engine.sync_engine, "before_cursor_execute", on_execute)

    assert [(str(prefix), level) for prefix, level in rows] == [
        ("/contrib", "contribute"),
        ("/nested", "add"),
        ("/rw", "read_write"),
    ]
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 1
    assert "vfs_content" not in selects[0] and "vfs_blobs" not in selects[0]
    assert not any(s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for s in statements)

    async def broken_ready() -> ResultError:
        return ResultError(kind=ErrorKind.backend_unavailable, message="provisioning failed")

    monkeypatch.setattr(storage._host, "ensure_ready", broken_ready)
    with pytest.raises(RuntimeError, match="provisioning failed"):
        await storage.open_postures()
    await storage.close()


async def test_a_refused_retention_pass_names_no_row_and_destroys_nothing(tmp_path: pathlib.Path) -> None:
    """A non-system caller on a mount with a posture below open is refused at /.vfs/trash without leaking or purging."""
    storage = DatabaseStorage(url=_url(tmp_path))
    assert (await storage.set_trash_days(0)).success is True
    files = [Entry(path=Path("/secret/a.txt"), content="a"), Entry(path=Path("/open/b.txt"), content="b")]
    assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/secret/a.txt"), authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/open/b.txt"), authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/secret"), posture="none", authority=SYSTEM)).success is True
    refused = await storage.destroy(path=Path("/.vfs/trash"), authority=_ANN)
    assert refused.success is False
    assert [error.kind for error in refused.errors] == [ErrorKind.permission_denied]
    assert refused.rows == ()
    assert all("secret" not in error.message and "a.txt" not in error.message for error in refused.errors)
    assert refused.errors[0].path == "/.vfs/trash"
    # Both trashed entries remain untouched.
    listed = await storage.ls(path=Path("/.vfs/trash"), authority=SYSTEM)
    assert sorted(str(row.path) for row in listed.rows) == ["/.vfs/trash/open/b.txt", "/.vfs/trash/secret/a.txt"]
    await storage.close()


async def test_a_posture_change_between_slices_ends_the_pass_with_what_committed(
    tmp_path: pathlib.Path, monkeypatch
) -> None:
    """Lowering posture between retention slices keeps the committed first slice and refuses the next."""
    storage = DatabaseStorage(url=_url(tmp_path))
    assert (await storage.set_trash_days(0)).success is True
    entries = [Entry(path=Path(f"/f{i:02d}.txt"), content=f"v{i}") for i in range(4)]
    assert (await storage.write(entries=entries, authority=SYSTEM)).success is True
    for entry in entries:
        assert (await storage.delete(path=entry.path, authority=SYSTEM)).success is True
    monkeypatch.setattr(type(storage._host), "membership_budget", property(lambda _self: 2))

    async def narrow_posture() -> None:
        seams.clear("retention:after-slice")
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True

    with seams.installed("retention:after-slice", narrow_posture):
        result = await storage.destroy(path=Path("/.vfs/trash"), authority=_ANN)
    assert result.success is False
    assert [error.kind for error in result.errors] == [ErrorKind.permission_denied]
    assert len(result.rows) == 2
    remaining = await storage.ls(path=Path("/.vfs/trash"), authority=SYSTEM)
    assert len(remaining.rows) == 2
    # System actor resumes and finishes the remaining two roots.
    resumed = await storage.destroy(path=Path("/.vfs/trash"), authority=SYSTEM)
    assert resumed.success is True and len(resumed.rows) == 2
    assert (await storage.ls(path=Path("/.vfs/trash"), authority=SYSTEM)).rows == ()
    await storage.close()


async def test_restore_refuses_bobs_tombstone_behind_alices_colliding_tombstone_at_page_boundary() -> None:
    """Lossless subtree pagination must not skip a second row at the same path on a page boundary."""
    alice = Authority.of(Principal("alice"))
    storage = InMemoryStorage()
    try:
        assert (await storage.mkdir(path=Path("/shared"), authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/alice"), authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/shared/dir"), authority=alice)).success
        # Alice owns 999 files sorting before /shared/dir/target.txt plus an earlier tombstone at target.txt.
        prefix = [Entry(path=Path(f"/shared/dir/a{i:04d}.txt"), content="a") for i in range(999)]
        assert (await storage.write(entries=prefix, authority=alice)).success
        assert (
            await storage.write(entries=[Entry(path=Path("/shared/dir/target.txt"), content="a")], authority=alice)
        ).success
        assert (await storage.delete(path=Path("/shared/dir/target.txt"), authority=alice)).success
        # Bob's file lands at the same path with a higher row id, then posture lowers and the directory is deleted.
        bob_file = Entry(path=Path("/shared/dir/target.txt"), content="bob-secret", owner_id="bob")
        assert (await storage.write(entries=[bob_file], authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/shared/dir"), posture="none", authority=SYSTEM)).success
        assert (await storage.delete(path=Path("/shared/dir"), cascade=True, authority=SYSTEM)).success
        refused = await storage.restore(path=Path("/.vfs/trash/shared/dir"), to=Path("/alice/stolen"), authority=alice)
        assert refused.success is False
        assert [error.kind for error in refused.errors] == [ErrorKind.permission_denied]
        assert (await storage.read(path=Path("/alice/stolen/target.txt"), authority=SYSTEM)).success is False
    finally:
        await storage.close()


async def test_cascade_delete_refuses_bobs_live_file_behind_alices_colliding_tombstone_at_page_boundary() -> None:
    """Cascade delete must not skip a live file sharing a path with an earlier tombstone at row 1,000."""
    alice = Authority.of(Principal("alice"))
    storage = InMemoryStorage()
    try:
        assert (await storage.mkdir(path=Path("/shared"), authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/shared/dir"), authority=alice)).success
        prefix = [Entry(path=Path(f"/shared/dir/a{i:04d}.txt"), content="a") for i in range(999)]
        assert (await storage.write(entries=prefix, authority=alice)).success
        assert (
            await storage.write(entries=[Entry(path=Path("/shared/dir/target.txt"), content="a")], authority=alice)
        ).success
        assert (await storage.delete(path=Path("/shared/dir/target.txt"), authority=alice)).success
        bob_file = Entry(path=Path("/shared/dir/target.txt"), content="bob-secret", owner_id="bob")
        assert (await storage.write(entries=[bob_file], authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/shared/dir"), posture="none", authority=SYSTEM)).success
        refused = await storage.delete(path=Path("/shared/dir"), cascade=True, authority=alice)
        assert refused.success is False
        assert [error.kind for error in refused.errors] == [ErrorKind.permission_denied]
        live = await storage.read(path=Path("/shared/dir/target.txt"), authority=SYSTEM)
        assert live.success is True and live.rows[0].content == "bob-secret"
    finally:
        await storage.close()


async def test_refused_beneath_paginates_colliding_paths_losslessly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Direct pagination pin: ``WriteGate.subtrees`` advances by ``(path, id)`` across colliding rows."""
    alice = Authority.of(Principal("alice"))
    storage = InMemoryStorage()
    try:
        assert (await storage.mkdir(path=Path("/d"), authority=alice)).success
        assert (await storage.write(entries=[Entry(path=Path("/d/a.txt"), content="a")], authority=alice)).success
        assert (await storage.write(entries=[Entry(path=Path("/d/b.txt"), content="a")], authority=alice)).success
        assert (await storage.delete(path=Path("/d/b.txt"), authority=alice)).success
        bob_file = Entry(path=Path("/d/b.txt"), content="bob", owner_id="bob")
        assert (await storage.write(entries=[bob_file], authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/d"), posture="none", authority=SYSTEM)).success
        monkeypatch.setattr(rights_module, "_SUBTREE_PAGE", 2)
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            resolved = await storage._gate(session, alice, VERB_RUNGS["delete"])
            assert not isinstance(resolved, ResultError)
            rung = VERB_RUNGS["delete"].primary
            rights = resolved.resolution.at(rung)
            # Unscoped _refused_beneath sees Alice's tombstone at row 2 and Bob's live file at row 3 on the same path.
            assert await resolved._refused_beneath(session, Path("/d"), rights, entry.c.everyone_level < rights.need)
            # Public subtrees() defaults to live-only scoping and refuses Bob's live file.
            refusals = await resolved.subtrees(session, [Path("/d")], rung)
        assert [error.kind for error in refusals] == [ErrorKind.permission_denied]
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# Rights history — index plan, statement counts, retention, transaction cohesion
# ---------------------------------------------------------------------------


async def test_a_lookup_by_subject_reads_the_index(tmp_path: pathlib.Path) -> None:
    """SQLite query plan for a subject lookup names ix_vfs_rights_history_subjects_principal."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        assert (await storage.grant(path=Path("/eng"), principal="bob", level="read", authority=_ANN)).success is True
        async with storage._host.engine.connect() as conn:
            plan = [
                str(row[-1])
                for row in (
                    await conn.exec_driver_sql(
                        "EXPLAIN QUERY PLAN SELECT revision, ordinal "
                        "FROM vfs_rights_history_subjects WHERE principal_id = ?",
                        ("ann",),
                    )
                ).all()
            ]
        assert any("ix_vfs_rights_history_subjects_principal" in line for line in plan), plan
    finally:
        await storage.close()


async def test_the_closure_holds_exactly_what_the_memberships_reach_after_each_removal(
    storage: InMemoryStorage,
) -> None:
    """Guards a removal that leaves a closure row naming a group the member no longer reaches.

    Reads trust every closure row, so an extra one would keep a group's
    grants on a member it lost; the table is compared whole after each edit.
    """
    edges = [
        ("carol", "group:left"),
        ("group:left", "group:top"),
        ("group:right", "group:top"),
        ("dave", "group:right"),
        ("carol", "group:right"),
        ("group:top", "group:all"),
    ]
    for member, group in edges:
        assert (await storage.add_member(group=group, member=member, authority=SYSTEM)).success is True
    for member, group in [("group:top", "group:all"), ("group:left", "group:top"), ("carol", "group:right")]:
        assert (await storage.remove_member(group=group, member=member, authority=SYSTEM)).success is True
        edges.remove((member, group))
        reach: dict[str, set[str]] = {}
        for principal in {m for m, _ in edges}:
            frontier = {g for m, g in edges if m == principal}
            while frontier - reach.setdefault(principal, set()):
                reach[principal] |= frontier
                frontier = {g for m, g in edges if m in frontier}
        host = storage._host
        async with host.session_factory() as session:
            closure = host.tables.principal_closure
            stored = {tuple(row) for row in await session.execute(select(closure.c.member_id, closure.c.ancestor_id))}
        assert stored == {(m, g) for m, groups in reach.items() for g in groups}, (member, group)


async def test_a_rights_change_adds_a_counted_number_of_statements(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every Cost-table row issues its exact counted statements on SQLite."""
    monkeypatch.setattr(EngineHost, "statistics_enabled", property(lambda _host: False))
    storage = DatabaseStorage(url=_fresh_url(tmp_path))
    pair = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))
    try:
        # Row 6 of Cost table: first_touch writes 1 history row and 0 subject rows.
        sent = recorded(storage)
        assert (await storage.first_touch()).success is True
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 0

        # Grant over no row (system): 1 prior-grant key read, 1 grant insert, 0 grant updates, 1 history, 0 subjects.
        sent.clear()
        assert (await storage.grant(path=Path("/a"), principal="carol", level="read", authority=SYSTEM)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_grants") == 1
        assert _count_matching(sent, "UPDATE", "vfs_grants") == 0
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 0

        # Grant over existing row (system): 1 prior-grant read, 1 grant update, 0 grant inserts, 1 history, 0 subjects.
        sent.clear()
        assert (await storage.grant(path=Path("/a"), principal="carol", level="contribute", authority=SYSTEM)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "UPDATE", "vfs_grants") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_grants") == 0
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 0

        # Grant over no row (multi-subject named): 1 prior read, 1 grant insert, 1 history, 1 subjects batch insert.
        sent.clear()
        assert (await storage.grant(path=Path("/b"), principal="carol", level="read", authority=pair)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_grants") == 1
        assert _count_matching(sent, "UPDATE", "vfs_grants") == 0
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 1

        # Grant over existing row (multi-subject named): 1 prior read, 1 grant update, 1 history, 1 subjects insert.
        sent.clear()
        assert (await storage.grant(path=Path("/b"), principal="carol", level="contribute", authority=pair)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "UPDATE", "vfs_grants") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_grants") == 0
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 1

        # Revoke (system): 1 prior read, 1 grant delete, 1 history, 0 subjects.
        sent.clear()
        assert (await storage.revoke(path=Path("/a"), principal="carol", authority=SYSTEM)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "DELETE FROM", "vfs_grants") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 0

        # Revoke (named multi-subject): 1 prior read, 1 grant delete, 1 history, 1 subjects insert.
        sent.clear()
        assert (await storage.revoke(path=Path("/b"), principal="carol", authority=pair)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "DELETE FROM", "vfs_grants") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 1

        # set_posture over absent row (named multi-subject): 1 prior read, 1 grant insert, 1 history, 1 subjects.
        sent.clear()
        assert (await storage.set_posture(path=Path("/p"), posture="read_write", authority=pair)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_grants") == 1
        assert _count_matching(sent, "UPDATE", "vfs_grants") == 0
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 1

        # set_posture over existing row (system): 1 prior read, 1 grant update, 1 history, 0 subjects.
        sent.clear()
        assert (await storage.set_posture(path=Path("/p"), posture="read_write", authority=SYSTEM)).success
        assert _prior_grant_reads(sent) == 1
        assert _count_matching(sent, "UPDATE", "vfs_grants") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_grants") == 0
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 0

        # add_member and remove_member (system-only): 1 membership write, 1 history insert, 0 subjects.
        sent.clear()
        assert (await storage.add_member(group="group:eng", member="carol", authority=SYSTEM)).success
        assert _count_matching(sent, "INSERT INTO", "vfs_memberships") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 0

        sent.clear()
        assert (await storage.remove_member(group="group:eng", member="carol", authority=SYSTEM)).success
        assert _count_matching(sent, "DELETE FROM", "vfs_memberships") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history (") == 1
        assert _count_matching(sent, "INSERT INTO", "vfs_rights_history_subjects") == 0
        # The closure rows it rebuilds are found by the one delete that clears them.
        assert _count_matching(sent, "DELETE FROM", "vfs_principal_closure") == 1
        assert _count_matching(sent, "SELECT", "vfs_principal_closure") == 0
    finally:
        await storage.close()


async def test_each_rights_verb_records_its_change_through_one_record_change(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a rights verb that builds its history row and subject rows by hand beside the shared recorder.

    Each verb calls ``record_change`` once, and the rows it leaves are the
    ones ``history_row`` and ``subject_rows`` build from what it was handed.
    """
    pair = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))
    handed: list[tuple[RightsChange, Authority, int, datetime]] = []
    real = rights_history_module.record_change

    async def spy(
        session: AsyncSession, tables: Any, change: RightsChange, authority: Authority, revision: int, now: datetime
    ) -> None:
        handed.append((change, authority, revision, now))
        await real(session, tables, change, authority, revision, now)

    monkeypatch.setattr(rights_module, "record_change", spy)
    calls = (
        storage.grant(path=Path("/a"), principal="carol", level="read", authority=pair),
        storage.revoke(path=Path("/a"), principal="carol", authority=pair),
        storage.set_posture(path=Path("/p"), posture="read_write", authority=pair),
        storage.add_member(group="group:eng", member="carol", authority=SYSTEM),
        storage.remove_member(group="group:eng", member="carol", authority=SYSTEM),
    )
    for call in calls:
        assert (await call).success is True
    assert [change.verb for change, *_ in handed] == ["grant", "revoke", "set_posture", "add_member", "remove_member"]
    tables = storage._host.tables
    h, s = tables.rights_history, tables.rights_history_subjects
    async with storage._host.session_factory() as session:
        for change, authority, revision, now in handed:
            row = (await session.execute(select(h).where(h.c.revision == revision))).mappings().one()
            subjects = (await session.execute(select(s).where(s.c.revision == revision))).mappings().all()
            expected = rights_history_module.history_row(change, authority, revision, now)
            assert {key: row[key] for key in expected} == {**expected, "changed_at": row["changed_at"]}
            assert as_utc(row["changed_at"]) == as_utc(now)
            built = rights_history_module.subject_rows(revision, 0, authority)
            assert sorted(map(dict, subjects), key=str) == sorted(built, key=str)


async def test_no_statement_of_vfs_removes_a_history_row(tmp_path: pathlib.Path) -> None:
    """Destroying a granted path, running the retention pass, and rebuilding leave every history row intact."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        assert (await storage.set_trash_days(0)).success is True
        assert (await storage.grant(path=Path("/gone"), principal="bob", level="read", authority=_ANN)).success
        assert (
            await storage.write(
                entries=[
                    Entry(path=Path("/gone/a.txt"), content="hello"),
                    Entry(path=Path("/gone/b.txt"), content="world"),
                ],
                parents=True,
                authority=SYSTEM,
            )
        ).success
        tables = storage._host.tables
        h, s = tables.rights_history, tables.rights_history_subjects
        async with storage._host.session_factory() as session:
            before_h = (await session.execute(select(h).order_by(h.c.revision, h.c.ordinal))).all()
            before_s = (await session.execute(select(s).order_by(s.c.revision, s.c.ordinal, s.c.principal_id))).all()
        assert len(before_h) >= 2 and len(before_s) >= 1

        assert (await storage.delete(path=Path("/gone/a.txt"), authority=SYSTEM)).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/gone/a.txt"), authority=SYSTEM)).success is True
        assert (await storage.delete(path=Path("/gone/b.txt"), authority=SYSTEM)).success is True
        purged = await storage.destroy(path=Path("/.vfs/trash"), authority=SYSTEM)
        assert purged.success is True and len(purged.rows) >= 1
        assert (await storage.rebuild()).success is True

        async with storage._host.session_factory() as session:
            after_h = (await session.execute(select(h).order_by(h.c.revision, h.c.ordinal))).all()
            after_s = (await session.execute(select(s).order_by(s.c.revision, s.c.ordinal, s.c.principal_id))).all()
        assert after_h == before_h
        assert after_s == before_s
    finally:
        await storage.close()


@pytest.mark.timeout(60)
@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *DRIVER_LEGS])
async def test_each_change_records_its_row_inside_its_own_transaction(
    env_var: str | None, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every verb and first_touch write history and subjects inside the exact transaction of the rights write."""
    monkeypatch.setattr(EngineHost, "statistics_enabled", property(lambda _host: False))
    pair = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))
    events: list[tuple[str, str]] = []

    original_copy = asyncpg.Connection.copy_records_to_table

    async def trace_copy(self: Any, table_name: str, *, records: Any, columns: Any, **options: Any) -> Any:
        events.append(("copy", table_name))
        return await original_copy(self, table_name, records=records, columns=columns, **options)

    monkeypatch.setattr(asyncpg.Connection, "copy_records_to_table", trace_copy)

    @asynccontextmanager
    async def _opened() -> AsyncGenerator[DatabaseStorage]:
        if env_var is not None:
            async with server_storage(env_var) as served:
                yield served
            return
        local = DatabaseStorage(url=_fresh_url(tmp_path))
        try:
            yield local
        finally:
            await local.close()

    def attach(storage: DatabaseStorage) -> Callable[[], None]:
        eng = storage._host.engine.sync_engine

        def on_begin(_conn: Any) -> None:
            events.append(("begin", ""))

        def on_commit(_conn: Any) -> None:
            events.append(("commit", ""))

        def on_exec(_conn: Any, _cursor: Any, stmt: str, *_rest: Any) -> None:
            if not is_statistics_statement(stmt):
                events.append(("sql", stmt))

        event.listen(eng, "begin", on_begin)
        event.listen(eng, "commit", on_commit)
        event.listen(eng, "before_cursor_execute", on_exec)

        def detach() -> None:
            event.remove(eng, "begin", on_begin)
            event.remove(eng, "commit", on_commit)
            event.remove(eng, "before_cursor_execute", on_exec)

        return detach

    async with _opened() as storage:
        detach = attach(storage)
        try:
            # First touch: history insert sits inside the provisioning savepoint beside vfs_meta and vfs_grants.
            events.clear()
            assert (await storage.first_touch()).success is True
            _assert_first_touch_window(events)

            # Seed files beneath /p so set_posture runs relabel chunks in later transactions.
            files = [Entry(path=Path(f"/p/f{n}.txt"), content="x") for n in range(3)]
            assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True

            cases: list[tuple[str, Callable[[], Awaitable[Grants]], str, bool]] = [
                (
                    "grant",
                    lambda: storage.grant(path=Path("/p"), principal="carol", level="read", authority=pair),
                    "vfs_grants",
                    True,
                ),
                (
                    "revoke",
                    lambda: storage.revoke(path=Path("/p"), principal="carol", authority=pair),
                    "vfs_grants",
                    True,
                ),
                (
                    "set_posture",
                    lambda: storage.set_posture(path=Path("/p"), posture="read", authority=pair),
                    "vfs_grants",
                    True,
                ),
                (
                    "add_member",
                    lambda: storage.add_member(group="group:eng", member="carol", authority=SYSTEM),
                    "vfs_memberships",
                    False,
                ),
                (
                    "remove_member",
                    lambda: storage.remove_member(group="group:eng", member="carol", authority=SYSTEM),
                    "vfs_memberships",
                    False,
                ),
            ]
            for name, call, target_table, expects_subjects in cases:
                events.clear()
                result = await call()
                assert result.success is True, (name, result.errors)
                _assert_verb_window(events, name, target_table, expects_subjects=expects_subjects)
        finally:
            detach()


def _count_matching(statements: Sequence[str], prefix: str, fragment: str) -> int:
    """Count statements starting with *prefix* (case-insensitive) that mention *fragment*."""
    head = prefix.upper()
    return sum(1 for sql in statements if sql.lstrip().upper().startswith(head) and fragment in sql)


def _prior_grant_reads(statements: Sequence[str]) -> int:
    """Count prior-grant key reads selecting both level and revision from vfs_grants."""
    return sum(
        1
        for sql in statements
        if sql.lstrip().upper().startswith("SELECT")
        and "vfs_grants" in sql
        and "vfs_grants.level" in sql
        and "vfs_grants.revision" in sql
    )


def _is_history_insert(kind: str, payload: str) -> bool:
    return kind == "sql" and payload.lstrip().upper().startswith("INSERT INTO") and "vfs_rights_history (" in payload


def _is_subjects_write(kind: str, payload: str) -> bool:
    if kind == "copy":
        return payload == "vfs_rights_history_subjects"
    return (
        kind == "sql"
        and payload.lstrip().upper().startswith("INSERT INTO")
        and "vfs_rights_history_subjects" in payload
    )


def _assert_first_touch_window(events: Sequence[tuple[str, str]]) -> None:
    hits = [i for i, (k, p) in enumerate(events) if _is_history_insert(k, p)]
    assert len(hits) == 1, events
    idx = hits[0]
    start = max(i for i in range(idx) if events[i][0] == "begin")
    end = min(i for i in range(idx + 1, len(events)) if events[i][0] == "commit")
    window = events[start : end + 1]
    assert any(k == "sql" and "SAVEPOINT" in p.upper() and "RELEASE" not in p.upper() for k, p in window[: idx - start])
    assert any(k == "sql" and "RELEASE SAVEPOINT" in p.upper() for k, p in window[idx - start + 1 :])
    assert any(k == "sql" and p.lstrip().upper().startswith("INSERT INTO") and "vfs_meta" in p for k, p in window)
    assert any(k == "sql" and p.lstrip().upper().startswith("INSERT INTO") and "vfs_grants" in p for k, p in window)


def _assert_verb_window(
    events: Sequence[tuple[str, str]], verb: str, target_table: str, *, expects_subjects: bool
) -> None:
    hits = [i for i, (k, p) in enumerate(events) if _is_history_insert(k, p)]
    assert len(hits) == 1, (verb, events)
    idx = hits[0]
    start = max(i for i in range(idx) if events[i][0] == "begin")
    end = min(i for i in range(idx + 1, len(events)) if events[i][0] == "commit")
    window = events[start : end + 1]
    assert not any(k == "begin" for k, _ in window[1:]), (verb, window)
    assert any(k == "sql" and p.lstrip().upper().startswith("UPDATE") and "vfs_meta" in p for k, p in window), verb
    assert any(
        k == "sql" and p.lstrip().upper().startswith(("INSERT INTO", "UPDATE", "DELETE FROM")) and target_table in p
        for k, p in window
    ), (verb, window)
    subject_writes = [e for e in window if _is_subjects_write(*e)]
    assert bool(subject_writes) is expects_subjects, (verb, window)
    if verb == "set_posture":
        assert any(k == "sql" and "vfs_relabels" in p for k, p in window), window
        after = events[end + 1 :]
        assert not any(_is_history_insert(k, p) or _is_subjects_write(k, p) for k, p in after), after


def test_visibility_row_predicate_branches() -> None:
    """row_predicate returns None for whole views and generic-floor partial views, and a predicate otherwise."""
    tables = build_vfs_tables()
    no_range = replace(SQLITE, range_source=None)
    whole_res = Resolution({"list": Rights("list", cover("/")), "read": Rights("read", cover("/"))})
    whole = rights_module.Visibility(whole_res, "read", tables, SQLITE, 100, 200)
    assert whole.row_predicate() is None

    empty_res = Resolution({"list": Rights("list"), "read": Rights("read")})
    for profile in (SQLITE, no_range):
        empty_view = rights_module.Visibility(empty_res, "read", tables, profile, 100, 200)
        pred = empty_view.row_predicate()
        assert pred is not None and pred[1] > 0

    partial_res = Resolution({"list": Rights("list", cover("/pub")), "read": Rights("read", cover("/pub"))})
    sqlite_partial = rights_module.Visibility(partial_res, "read", tables, SQLITE, 100, 200)
    sqlite_pred = sqlite_partial.row_predicate()
    assert sqlite_pred is not None and sqlite_pred[1] > 0

    generic_partial = rights_module.Visibility(partial_res, "read", tables, no_range, 100, 200)
    assert generic_partial.row_predicate() is None


def _bind_bytes(parameters: Any) -> int:
    """Estimate bound parameter payload bytes across tuple, list, or dict DBAPI arguments."""
    if parameters is None:
        return 0
    if isinstance(parameters, dict):
        return sum(_bind_bytes(v) for v in parameters.values())
    if isinstance(parameters, (list, tuple)):
        return sum(_bind_bytes(item) for item in parameters)
    if isinstance(parameters, str):
        return len(parameters.encode("utf-8"))
    if isinstance(parameters, (bytes, bytearray, memoryview)):
        return len(parameters)
    return 8


def _capture_sql_and_binds(storage: DatabaseStorage) -> tuple[list[tuple[str, int]], Callable[[], None]]:
    """Record non-control, non-statistics SQL statements and their bound payload bytes."""
    records: list[tuple[str, int]] = []
    controls = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK", "SET ")

    def before(_conn: Any, _cursor: Any, statement: str, parameters: Any, _context: Any, _executemany: bool) -> None:
        if is_statistics_statement(statement):
            return
        if statement.lstrip().upper().startswith(controls):
            return
        records.append((statement, _bind_bytes(parameters)))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", before)
    return records, lambda: event.remove(engine, "before_cursor_execute", before)


async def _seed_shared_mount(storage: DatabaseStorage, *, user_dirs: int, shares: int) -> tuple[Authority, list[str]]:
    """Create *user_dirs* private user directories and grant *caller* *shares* mixed file/dir shares."""
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    caller = Authority.of(Principal("alice"))
    entries = [Entry(path=Path("/users/alice/home.txt"), content="own needle")]
    entries.extend(Entry(path=Path(f"/users/u{i:04d}/doc.txt"), content=f"needle {i}") for i in range(user_dirs))
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    # Assign ownership on alice's directory and file so owner skip-scan is exercised alongside grants.
    host = storage._host
    async with host.session_factory() as session, session.begin():
        await session.execute(
            update(host.tables.entry)
            .where(host.tables.entry.c.path.in_(["/users/alice", "/users/alice/home.txt"]))
            .values(owner_id="alice")
        )
    shared_paths: list[str] = []
    # Mix single-file shares and directory shares (using list on half and read on half to span rungs).
    async with host.session_factory() as session, session.begin():
        now = datetime.now(UTC)
        rev = await bump_revision(session, host.tables)
        grant_rows_data: list[dict[str, object]] = []
        for i in range(shares):
            target = f"/users/u{i:04d}/doc.txt" if i % 4 else f"/users/u{i:04d}"
            shared_paths.append(target)
            grant_rows_data.append(
                {
                    "principal_id": "alice",
                    "path_prefix": target,
                    "level": "list" if i % 5 == 0 else "read",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": rev,
                }
            )
        await session.execute(insert(host.tables.grants), grant_rows_data)
        await session.execute(insert(host.tables.principal_revisions).values(principal_id="alice", revision=rev))
    return caller, shared_paths


class TestGrantMaterialization:
    @pytest.mark.parametrize("share_count", [50, 250, 1_000])
    async def test_warm_ls_and_glob_stay_constant_sql_and_sub_1kb_binds_across_share_ladder(
        self, share_count: int
    ) -> None:
        """Warm ls /users and glob /users/* issue <= 3 SQL and < 1 KB binds regardless of share count."""
        storage = InMemoryStorage()
        try:
            user_dirs = max(share_count + 50, 300)
            caller, _ = await _seed_shared_mount(storage, user_dirs=user_dirs, shares=share_count)

            # Warmup runs strictly read-only, then schedules out-of-band materialization.
            warm_records, detach_warm = _capture_sql_and_binds(storage)
            try:
                first_ls = await storage.ls(path=Path("/users"), authority=caller)
            finally:
                detach_warm()
            assert first_ls.success is True
            assert len(first_ls.rows) == share_count + 1
            read_writes = [
                sql for sql, _ in warm_records if sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
            ]
            assert read_writes == [], read_writes

            await storage._host.settle_rights_materialization()

            # Warm materialized ls /users: <= 3 SQL and < 1 KB binds.
            ls_records, detach_ls = _capture_sql_and_binds(storage)
            try:
                second_ls = await storage.ls(path=Path("/users"), authority=caller)
            finally:
                detach_ls()
            assert second_ls.success is True
            assert [str(r.path) for r in second_ls.rows] == [str(r.path) for r in first_ls.rows]
            assert len(ls_records) <= 3, ls_records
            assert sum(b for _, b in ls_records) < 1_024, ls_records

            # Warm materialized glob /users/*: <= 2 SQL and < 1 KB binds.
            glob_records, detach_glob = _capture_sql_and_binds(storage)
            try:
                globbed = await storage.glob(patterns=("/users/*",), authority=caller)
            finally:
                detach_glob()
            assert globbed.success is True
            assert [str(r.path) for r in globbed.rows] == [str(r.path) for r in first_ls.rows]
            assert len(glob_records) <= 2, glob_records
            assert sum(b for _, b in glob_records) < 1_024, glob_records

            # Warm materialized grep and recursive glob reuse vfs_rights_spans (< 1 KB visibility binds).
            grep_records, detach_grep = _capture_sql_and_binds(storage)
            try:
                grepped = await storage.grep(pattern="own needle", authority=caller)
            finally:
                detach_grep()
            assert grepped.success is True
            assert [str(r.path) for r in grepped.rows] == ["/users/alice/home.txt"]
            span_queries = [(sql, b) for sql, b in grep_records if "vfs_rights_spans" in sql]
            assert span_queries and sum(b for _, b in span_queries) < 1_024, grep_records

            rec_records, detach_rec = _capture_sql_and_binds(storage)
            try:
                rec_glob = await storage.glob(patterns=("/users/**/*.txt",), authority=caller)
            finally:
                detach_rec()
            assert rec_glob.success is True and len(rec_glob.rows) == share_count + 1
            assert sum(b for _, b in rec_records) < 1_024, rec_records

            # Cold worker resolve after cache clear hits vfs_rights_span_state in 2 SQL (+ 1 read = <= 3 SQL).
            storage._rights._cached.clear()
            storage._rights._held = 0
            cold_records, detach_cold = _capture_sql_and_binds(storage)
            try:
                cold_read = await storage.read(path=Path("/users/alice/home.txt"), authority=caller)
            finally:
                detach_cold()
            assert cold_read.success is True
            assert len(cold_records) <= 3, cold_records
        finally:
            await storage.close()

    async def test_cold_nested_group_resolution_and_diamond_closure_maintenance(self) -> None:
        """3-level nested groups resolve in <= 2 rights SQL, and diamond DAG removals preserve alternate paths."""
        storage = InMemoryStorage()
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/shared/secret.txt"), content="top")], parents=True, authority=SYSTEM
                )
            ).success is True
            assert (await storage.add_member(group="group:top", member="group:left", authority=SYSTEM)).success is True
            assert (await storage.add_member(group="group:top", member="group:right", authority=SYSTEM)).success is True
            assert (await storage.add_member(group="group:left", member="group:leaf", authority=SYSTEM)).success is True
            assert (
                await storage.add_member(group="group:right", member="group:leaf", authority=SYSTEM)
            ).success is True
            assert (await storage.add_member(group="group:leaf", member="carol", authority=SYSTEM)).success is True
            assert (
                await storage.grant(
                    path=Path("/shared/secret.txt"), principal="group:top", level="read", authority=SYSTEM
                )
            ).success is True

            carol = Authority.of(Principal("carol"))
            storage._rights._cached.clear()
            records, detach = _capture_sql_and_binds(storage)
            try:
                res = await storage.read(path=Path("/shared/secret.txt"), authority=carol)
            finally:
                detach()
            assert res.success is True and res.rows[0].content == "top"
            assert len(records) <= 3, records

            # Remove one side of the diamond: carol still reaches group:top via group:right.
            assert (
                await storage.remove_member(group="group:top", member="group:left", authority=SYSTEM)
            ).success is True
            still_ok = await storage.read(path=Path("/shared/secret.txt"), authority=carol)
            assert still_ok.success is True and still_ok.rows[0].content == "top"

            # Remove the remaining side: carol loses access immediately.
            assert (
                await storage.remove_member(group="group:top", member="group:right", authority=SYSTEM)
            ).success is True
            gone = await storage.read(path=Path("/shared/secret.txt"), authority=carol)
            assert gone.success is False
            assert gone.errors[0].kind is ErrorKind.not_found

            # Exercise the non-upsert GENERIC fallback in _insert_closure_rows (existing + missing rows).
            host = storage._host
            async with host.session_factory() as session, session.begin():
                await begin_as_writer(session)
                await rights_module._insert_closure_rows(
                    session,
                    host.tables,
                    GENERIC,
                    host.membership_budget,
                    [
                        {"member_id": "carol", "ancestor_id": "group:leaf"},
                        {"member_id": "carol", "ancestor_id": "group:extra"},
                    ],
                )
            async with host.session_factory() as session:
                ancs = set(
                    (
                        await session.execute(
                            select(host.tables.principal_closure.c.ancestor_id).where(
                                host.tables.principal_closure.c.member_id == "carol"
                            )
                        )
                    ).scalars()
                )
            assert "group:extra" in ancs
        finally:
            await storage.close()

    async def test_revocation_posture_narrowing_membership_removal_and_sweep(self) -> None:
        """Grant revoke, posture narrowing during/after relabel, and group removal never leak; rebuild sweeps stale."""
        storage = InMemoryStorage()
        try:
            caller, _ = await _seed_shared_mount(storage, user_dirs=45, shares=40)
            assert (await storage.add_member(group="group:g1", member="alice", authority=SYSTEM)).success is True
            assert (
                await storage.grant(
                    path=Path("/users/u0042/doc.txt"), principal="group:g1", level="read", authority=SYSTEM
                )
            ).success is True
            assert (
                await storage.set_posture(path=Path("/users/u0043"), posture="read", authority=SYSTEM)
            ).success is True

            # Trigger materialization and settle.
            before = await storage.ls(path=Path("/users"), authority=caller)
            await storage._host.settle_rights_materialization()
            before_names = {str(r.path) for r in before.rows}
            assert {"/users/u0001", "/users/u0042", "/users/u0043"}.issubset(before_names)

            # 1. Direct grant revocation hides row and road immediately.
            assert (
                await storage.revoke(path=Path("/users/u0001/doc.txt"), principal="alice", authority=SYSTEM)
            ).success
            after_revoke = await storage.ls(path=Path("/users"), authority=caller)
            assert "/users/u0001" not in {str(r.path) for r in after_revoke.rows}
            await storage._host.settle_rights_materialization()

            # 2. Group membership removal hides inherited share and road immediately.
            assert (await storage.remove_member(group="group:g1", member="alice", authority=SYSTEM)).success is True
            after_member = await storage.ls(path=Path("/users"), authority=caller)
            assert "/users/u0042" not in {str(r.path) for r in after_member.rows}
            await storage._host.settle_rights_materialization()

            # 3. Posture narrowing hides row both while relabel is in flight and after settle.
            await _hold_posture(storage, "/users/u0043", "none")  # type: ignore[arg-type]
            during_relabel = await storage.ls(path=Path("/users"), authority=caller)
            assert "/users/u0043" not in {str(r.path) for r in during_relabel.rows}
            await _finish_relabels(storage)
            after_relabel = await storage.ls(path=Path("/users"), authority=caller)
            assert "/users/u0043" not in {str(r.path) for r in after_relabel.rows}

            # 4. rebuild() sweeps stale materialized stamps while leaving the latest stamp intact.
            tables = storage._host.tables
            async with storage._host.session_factory() as session:
                before_states = (
                    await session.execute(select(func.count()).select_from(tables.caller_span_state))
                ).scalar_one()
            assert before_states >= 2
            assert (await storage.rebuild()).success is True
            async with storage._host.session_factory() as session:
                after_states = (
                    await session.execute(select(func.count()).select_from(tables.caller_span_state))
                ).scalar_one()
                spans_cnt = (await session.execute(select(func.count()).select_from(tables.caller_spans))).scalar_one()
                roads_cnt = (await session.execute(select(func.count()).select_from(tables.caller_roads))).scalar_one()
            assert after_states == 1
            assert spans_cnt > 0 and roads_cnt > 0
        finally:
            await storage.close()

    async def test_dangling_sample_root_overflow_fallback_and_keeps_folders_edges(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Dangling sample_root, skip-scan overflow, keeps_folders, and glob guards all preserve exact answers."""
        storage = InMemoryStorage()
        storage._host.keeps_folders = True
        try:
            caller, _ = await _seed_shared_mount(storage, user_dirs=45, shares=40)
            # Add a second share under u0001 and an entry under /tmp to exercise keeps_folders sealing.
            assert (
                await storage.write(
                    entries=[
                        Entry(path=Path("/users/u0001/second.txt"), content="still alive"),
                        Entry(path=Path("/tmp/alice/sess1/f.txt"), content="sealed"),
                    ],
                    parents=True,
                    authority=SYSTEM,
                )
            ).success is True
            assert (
                await storage.grant(
                    path=Path("/users/u0001/second.txt"), principal="alice", level="read", authority=SYSTEM
                )
            ).success is True
            assert (await storage.ls(path=Path("/users"), authority=caller)).success is True
            await storage._host.settle_rights_materialization()

            # ls /users/u0001 directly, then again once a sample_root is deleted.
            assert (await storage.ls(path=Path("/users/u0001"), authority=caller)).success is True
            assert (await storage.delete(path=Path("/users/u0001/doc.txt"), authority=SYSTEM)).success is True
            # /users/u0001 still has second.txt alive, so ls /users, ls /users/u0001, and glob /users/* still show it.
            ls_u = await storage.ls(path=Path("/users"), authority=caller)
            assert "/users/u0001" in {str(r.path) for r in ls_u.rows}
            ls_sub = await storage.ls(path=Path("/users/u0001"), authority=caller)
            assert [str(r.path) for r in ls_sub.rows] == ["/users/u0001/second.txt"]
            glob_u = await storage.glob(patterns=("/users/*",), authority=caller)
            assert "/users/u0001" in {str(r.path) for r in glob_u.rows}

            # Deleting the second share too removes /users/u0001 as a road.
            assert (await storage.delete(path=Path("/users/u0001/second.txt"), authority=SYSTEM)).success is True
            ls_gone = await storage.ls(path=Path("/users"), authority=caller)
            assert "/users/u0001" not in {str(r.path) for r in ls_gone.rows}
            glob_gone = await storage.glob(patterns=("/users/*",), authority=caller)
            assert "/users/u0001" not in {str(r.path) for r in glob_gone.rows}

            # Exercise skip-scan overflow fallback for both ls and glob by lowering skip_cap.
            assert (
                await storage.write(
                    entries=[Entry(path=Path(f"/users/alice_{i}.txt"), content="o") for i in range(3)],
                    authority=SYSTEM,
                )
            ).success
            async with storage._host.session_factory() as session, session.begin():
                await begin_as_writer(session)
                await session.execute(
                    update(storage._host.tables.entry)
                    .where(storage._host.tables.entry.c.path.like("/users/alice_%"))
                    .values(owner_id="alice")
                )
            ls_before_ov = await storage.ls(path=Path("/users"), authority=caller)
            glob_before_ov = await storage.glob(patterns=("/users/*",), authority=caller)
            orig_vcs = rights_mat_module.visible_children_select

            def tiny_cap(*args: Any, **kwargs: Any) -> Any:
                kwargs["skip_cap"] = 1
                return orig_vcs(*args, **kwargs)

            monkeypatch.setattr(listings_module, "visible_children_select", tiny_cap)
            monkeypatch.setattr(reads_module, "visible_children_select", tiny_cap)
            overflow_ls = await storage.ls(path=Path("/users"), authority=caller)
            overflow_glob = await storage.glob(patterns=("/users/*",), authority=caller)
            assert [str(r.path) for r in overflow_ls.rows] == [str(r.path) for r in ls_before_ov.rows]
            assert [str(r.path) for r in overflow_glob.rows] == [str(r.path) for r in glob_before_ov.rows]
            monkeypatch.undo()

            # Exercise _single_dir_glob_parent fallback guards and keeps_folders /tmp sealing.
            assert (await storage.ls(path=Path("/"), authority=caller)).success is True
            assert "/tmp" not in {str(r.path) for r in (await storage.ls(path=Path("/"), authority=caller)).rows}
            assert (await storage.glob(patterns=("/tmp/*",), authority=caller)).rows == ()
            assert (await storage.glob(patterns=("/users/*",), kind="file", authority=caller)).success is True
            assert (
                await storage.glob(patterns=("/users/*",), case_mode="insensitive", authority=caller)
            ).success is True
            assert (await storage.glob(patterns=("/users/**/*.txt",), authority=caller)).success is True
            assert (await storage.glob(patterns=("/users/u0000/*",), authority=caller)).success is True
            assert (await storage.glob(patterns=("/users/u0000/doc.txt",), authority=caller)).success is True
            assert (await storage.glob(patterns=("/users/*", "/users/u0000/*"), authority=caller)).success is True
            assert (await storage.glob(patterns=("/.vfs/trash/*",), authority=caller)).success is True
            # Session folder call bypasses materialized tables cleanly.
            with_folder = caller.in_session("/tmp/alice/sess1")
            assert (await storage.ls(path=Path("/tmp/alice/sess1"), authority=with_folder)).success is True
            assert (await storage.ls(path=Path("/users"), authority=with_folder)).success is True
            # An expired wall-time deadline stops the materialized ls fast path cleanly.
            monkeypatch.setattr(listings_module, "WALL_TIME_BUDGET", -1.0)
            walled_ls = await storage.ls(path=Path("/users"), authority=caller)
            assert walled_ls.rows == () and walled_ls.errors
            monkeypatch.undo()
        finally:
            await storage.close()

    async def test_materialization_unit_edges_postgres_compile_and_host_queue(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Cover should_materialize, compile/idempotency, Postgres SQL compiles, cache LRU, and host queue limits."""
        tables = build_vfs_tables()
        assert should_materialize(Resolution.everything()) is False
        small_res = _resolution_over(["/a"])
        assert should_materialize(small_res) is False

        # Distinct rungs including an empty read_write rung -> stored_rank == 0.
        list_only_rows = [GrantRow("alice", f"/d{i:03d}/f.txt", "list") for i in range(40)]
        list_only_rows.append(GrantRow("alice", "/d000", "read"))
        list_only = Resolution.compile({"alice": frozenset()}, list_only_rows, owner_floor=True, pending=())
        assert should_materialize(list_only) is True
        mat, span_rows, road_rows = compile_materialized_rows("alice", 7, 0, list_only)
        assert mat.rank_for("read_write") == 0
        assert mat.rank_for("list") == LEVEL_RANK["list"]
        assert mat.rank_for("read") == LEVEL_RANK["read"]
        assert span_rows and road_rows

        # Compile Postgres SQL branches for visible_children_select, visible_entries, and row_visible.
        pg_dialect = postgresql.dialect()
        vc_pg = visible_children_select(
            tables.entry,
            tables,
            POSTGRESQL,
            mat,
            parent_path="/",
            parent_id=None,
            wanted_cols=[tables.entry.c.path],
            sided=[],
            list_rank=int(LEVEL_RANK["list"]),
            owner_id=None,
            include_meta=False,
            order_by_path=True,
        )
        compiled_vc = str(vc_pg.compile(dialect=pg_dialect))
        assert "strpos(" in compiled_vc and 'COLLATE "C"' in compiled_vc

        list_rights = list_only.at("list")
        vse_pg = visible_entries(
            tables.entry,
            list_rights.ranges(),
            list_rights.need,
            POSTGRESQL,
            caller_spans=tables.caller_spans,
            materialized=mat,
            level="list",
        )
        assert "vfs_rights_spans" in str(vse_pg.compile(dialect=pg_dialect))
        rv_pred, rv_binds = row_visible(
            tables.entry,
            list_rights.span_pieces(),
            list_rights.owner_road_pieces(),
            list_rights.hole_pieces(),
            list_rights.need,
            POSTGRESQL,
            caller_spans=tables.caller_spans,
            materialized=mat,
            level="list",
        )
        assert rv_binds > 0 and "vfs_rights_spans" in str(rv_pred.compile(dialect=pg_dialect))

        # Idempotent materialize_caller, and a drain stopped mid-way.
        storage = InMemoryStorage()
        try:
            assert (await storage.first_touch()).success is True
            host = storage._host
            first_mat = await materialize_caller(
                host._commit_rights_slice,
                host.tables,
                host.profile,
                host.parameter_budget,
                principal_id="alice",
                stamp=7,
                keeps_folders=False,
                resolution=list_only,
            )
            again_mat = await materialize_caller(
                host._commit_rights_slice,
                host.tables,
                host.profile,
                host.parameter_budget,
                principal_id="alice",
                stamp=7,
                keeps_folders=False,
                resolution=list_only,
            )
            assert again_mat == first_mat

            # Tight membership_budget falls back cleanly from folded queries and _revalidate without overflow.
            for grp_idx in range(3):
                assert (
                    await storage.add_member(group=f"group:b{grp_idx}", member="bob", authority=SYSTEM)
                ).success is True
            async with host.session_factory() as session:
                resolved = await resolve_authority(
                    session,
                    host.tables,
                    host.profile,
                    5,
                    Authority.of(Principal("bob")),
                    storage._rights,
                )
            assert isinstance(resolved, Resolution)
            # Warm hit under tight budget falls back cleanly in _revalidate.
            async with host.session_factory() as session:
                warm_resolved = await resolve_authority(
                    session,
                    host.tables,
                    host.profile,
                    3,
                    Authority.of(Principal("bob")),
                    storage._rights,
                )
            assert isinstance(warm_resolved, Resolution)

            # Stopping cancels a running drain and clears the queue.
            gate = asyncio.Event()
            started = asyncio.Event()

            async def slow_materialize(*_a: Any) -> None:
                started.set()
                await gate.wait()

            monkeypatch.setattr(host, "_materialize_rights", slow_materialize)
            host.request_rights_materialization("p0", keeps_folders=False)
            host.request_rights_materialization("p0", keeps_folders=False)
            host.request_rights_materialization("p1", keeps_folders=False)
            await started.wait()
            await host.stop_rights_materialization()
            assert host._rights_mat_queue == {}
        finally:
            await storage.close()

    async def test_sqlite_wal_snapshot_race_never_loses_shared_rows(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On file-backed SQLite WAL, committing materialization after a read snapshot opens never drops rows."""
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            caller, _ = await _seed_shared_mount(storage, user_dirs=45, shares=40)
            host = storage._host
            # Warm RightsCache while deferring materialization commit.
            queued: list[tuple[Any, ...]] = []
            real_req = host.request_rights_materialization
            monkeypatch.setattr(host, "request_rights_materialization", lambda *a, **kw: queued.append((a, kw)))
            first_ls = await storage.ls(path=Path("/users"), authority=caller)
            assert first_ls.success is True and len(first_ls.rows) == 41
            assert queued
            monkeypatch.undo()

            # Interleave: _revalidate pins WAL read snapshot S1, then writer commits materialization at S2 > S1.
            real_reval = rights_module._revalidate
            fired = [False]

            async def racing_revalidate(*args: Any, **kwargs: Any) -> Any:
                res = await real_reval(*args, **kwargs)
                if not fired[0]:
                    fired[0] = True
                    a, kw = queued[-1]
                    real_req(*a, **kw)
                    await host.settle_rights_materialization()
                return res

            monkeypatch.setattr(rights_module, "_revalidate", racing_revalidate)
            raced_ls = await storage.ls(path=Path("/users"), authority=caller)
            assert raced_ls.success is True and len(raced_ls.rows) == 41
            monkeypatch.undo()

            # Subsequent call opens snapshot S3 > S2 and uses materialized tables cleanly.
            settled_ls = await storage.ls(path=Path("/users"), authority=caller)
            assert settled_ls.success is True and len(settled_ls.rows) == 41
        finally:
            await storage.close()

    async def test_raw_sql_transitive_membership_drift_and_rebuild_depth_guard(self) -> None:
        """Raw-SQL transitive group chains trigger closure drift fallback and authority_budget enforcement."""
        storage = InMemoryStorage()
        try:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
            assert (
                await storage.write(
                    entries=[Entry(path=Path("/shared/secret.txt"), content="top")], parents=True, authority=SYSTEM
                )
            ).success is True
            assert (await storage.add_member(group="group:leaf", member="carol", authority=SYSTEM)).success is True
            assert (await storage.add_member(group="group:other", member="carol", authority=SYSTEM)).success is True
            assert (
                await storage.grant(
                    path=Path("/shared/secret.txt"), principal="group:top", level="read", authority=SYSTEM
                )
            ).success is True

            # Insert a 12-hop chain above group:leaf directly into vfs_memberships without updating closure.
            host = storage._host
            now = datetime.now(UTC)
            chain_rows = [
                {"group_id": "group:g0", "principal_id": "group:leaf", "granted_by": "system", "granted_at": now}
            ]
            chain_rows.extend(
                {
                    "group_id": f"group:g{i + 1}",
                    "principal_id": f"group:g{i}",
                    "granted_by": "system",
                    "granted_at": now,
                }
                for i in range(11)
            )
            chain_rows.append(
                {"group_id": "group:top", "principal_id": "group:g11", "granted_by": "system", "granted_at": now}
            )
            async with host.session_factory() as session, session.begin():
                await begin_as_writer(session)
                await session.execute(insert(host.tables.memberships), chain_rows)

            storage._rights._cached.clear()
            carol = Authority.of(Principal("carol"))
            refused_read = await storage.read(path=Path("/shared/secret.txt"), authority=carol)
            assert refused_read.success is False
            assert refused_read.errors[0].kind is ErrorKind.authority_budget

            # Removing an unrelated membership must not crash _rebuild_member_closures on the drifted chain.
            removed = await storage.remove_member(group="group:other", member="carol", authority=SYSTEM)
            assert removed.success is True
        finally:
            await storage.close()
