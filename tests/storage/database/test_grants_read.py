"""A caller's grants read by the statement itself, through the principal closure, judged on both engines.

A caller whose own rights hold more open ranges than a statement is
sent has them read inside the statement: the caller's rows of
``vfs_grants``, reached through ``vfs_principal_closure``. Three judges
that share nothing with those statements decide every answer here. The
rows' covers, path by path, judge the read of the grants alone. The
pointwise oracle of ``tests.support.oracles.grants`` judges random
worlds, the tree whose names sort around ``/`` among them. The resolved
rights judge each row where a sealed ``/tmp``, a session's folder or a
posture change in flight makes the final rights differ from the rows.
The verbs are judged against the same verbs sent the caller's pieces.
"""

from __future__ import annotations

import asyncio
import json
import random
import sqlite3
from contextlib import asynccontextmanager, closing, contextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import and_, event, func, insert, or_, select, text, update

from tests.support.commit_worlds import clearing
from tests.support.database_helpers import _url, begin_as_writer
from tests.support.grant_worlds import BASE, SIBLINGS, USERS, Layout, random_world
from tests.support.oracles.grants import GrantWorld, set_rank
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement, sqlite_steps
from vfs.authority import EVERYONE_NAME, Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import rights as rights_module
from vfs.storage.backends.database.caller_rights import view_for
from vfs.storage.backends.database.labels import Relabeller, mark_relabel
from vfs.storage.backends.database.ranges import GrantsRead, row_visible, visible_entries_through
from vfs.storage.backends.database.revision import bump_revision, stamp_principals
from vfs.storage.backends.database.rights import resolve_authority
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import GRANTABLE_LEVELS, LEVEL_RANK, GrantLevel, GrantRow, Pieces, covers

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator, Awaitable, Callable, Generator, Iterator, Sequence

    from sqlalchemy import ColumnElement
    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.rights import Visibility

SYSTEM = Authority.system()

EITHER_ENGINE = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]

NO_PIECES = Pieces((), ())

# The rungs a read verb's statements fetch at, and the top one.
READ_RUNGS: tuple[GrantLevel, ...] = ("list", "read", "read_write")

# A tree whose names sort around "/": "-", "." and "!" lie below it, "0" directly above.
TOUCHING = (
    "/a/x",
    "/a/y",
    "/a/x0",
    "/a0/z",
    "/a00",
    "/a-b/q",
    "/a.b/q",
    "/a!/q",
    "/b/c/d/e",
    "/b/c0/f",
    "/b/c-d",
    "/b/k",
    "/top",
)

# Each case: the rows of the caller ``u`` and of the groups ``g`` (``u`` is in it) and ``h`` (``g`` is in it).
Case = tuple[tuple[str, str, GrantLevel], ...]
CASES: dict[str, Case] = {
    "a name and the name with 0 after it, one principal": (("u", "/a", "read"), ("u", "/a0", "read")),
    "a name and the name with 0 after it, two principals": (("u", "/a", "read"), ("g", "/a0", "read")),
    "the two the other way round": (("u", "/a0", "read"), ("h", "/a", "read")),
    "one prefix held through two principals": (("u", "/a", "read"), ("g", "/a", "read_write")),
    "a prefix that is another's subtree bound": (
        ("u", "/b/c", "read"),
        ("g", "/b/c0", "read"),
        ("u", "/a/x", "read"),
    ),
    "a prefix that is another's point, and one beneath it": (
        ("u", "/b", "list"),
        ("h", "/b", "read"),
        ("g", "/b/c", "read"),
    ),
    "the root with a name and its 0 sibling": (("u", "/", "read"), ("u", "/a", "read"), ("u", "/a0", "read")),
    "the root through a group": (("h", "/", "read"), ("u", "/a0", "read_write")),
    "a chain of nested prefixes": (
        ("u", "/b", "read"),
        ("u", "/b/c", "read"),
        ("h", "/b/c/d", "read"),
        ("g", "/b/c", "read"),
    ),
    "names with bytes below the slash": (
        ("u", "/a-b", "read"),
        ("u", "/a.b", "read"),
        ("g", "/a!", "read"),
        ("u", "/a", "read"),
    ),
    "paths that are not live": (("u", "/nope", "read"), ("u", "/a/zz/none", "read"), ("g", "/a0", "read")),
    "a level at every rung": (
        ("u", "/a", "list"),
        ("u", "/a0", "read"),
        ("u", "/b", "read_write"),
        ("g", "/a-b", "contribute"),
    ),
    "no row at all": (),
}

# Subtrees an enumerating statement is narrowed to: none, the root, granted names, their siblings, a missing one.
SCOPES = (None, "/", "/a", "/a0", "/a-b", "/b", "/b/c", "/b/c0", "/nope")

# Random worlds held in one mount, each under a directory of its own.
PLACED = 24

# Rows three callers hold on the same nine live directories: the fewest that are read, and many more.
HOLDINGS = (9, 250, 10_000)

# The patterns every caller globs in the verbs test, one tuple a call.
GLOBS = (("/*",), ("/shares/*",), ("/shares/*/doc.txt",), ("/**/*.txt",), ("/hidden/**",), ("/shares/s00*/**",))

# The organisation tree a plan is read on: projects per team, files per project.
PROJECTS, FILES = 40, 4

# The rows a statement holds beside its grants: the caller itself and its two groups.
PRINCIPALS = 3


# ---------------------------------------------------------------------------
# The read of the grants alone, judged by the rows' covers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_statement_reads_exactly_what_the_callers_rows_cover(env_var: str | None) -> None:
    """Guards a read of the grants that loses, repeats or invents a path where two rows' ranges meet.

    Every case's rows are stored for a caller of its own. No entry is owned and no label admits, so each
    statement returns the granted paths alone: a filter over every entry, and the visible set under each scope,
    which must also name no path twice. A stranger holds the root and a group nobody is in holds every name.
    """
    async with _engine_leg(env_var) as storage:
        await _write(storage, TOUCHING)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for prefix in ("/", "/a", "/b"):
            for outsider in ("stranger", "group:nobody"):
                await _grant(storage, outsider, prefix, "read_write")
        cases = list(CASES.items())
        for number, (_, rows) in enumerate(cases):
            await _add(storage, f"group:g{number}", f"u{number}")
            await _add(storage, f"group:h{number}", f"group:g{number}")
            for who, prefix, level in rows:
                await _grant(storage, _named(who, number), prefix, level)
        host = storage._host
        entry, tables = host.tables.entry, host.tables
        async with host.session_factory() as session:
            found = (await session.execute(select(entry.c.path, entry.c.everyone_level, entry.c.owner_id))).all()
            assert {row.everyone_level for row in found} == {0} and {row.owner_id for row in found} == {None}
            paths = sorted(row.path for row in found)
            checked = 0
            for number, (name, rows) in enumerate(cases):
                for rung in READ_RUNGS:
                    need = LEVEL_RANK[rung]
                    held = [prefix for _, prefix, level in rows if LEVEL_RANK[level] >= need]
                    granted = [path for path in paths if any(covers(prefix, path) for prefix in held)]
                    levels = tuple(level for level in GRANTABLE_LEVELS if LEVEL_RANK[level] >= need)
                    twice = any(covers(a, b) for i, a in enumerate(held) for j, b in enumerate(held) if i != j)
                    for nested in {True, twice}:
                        read = GrantsRead(tables.grants, tables.principal_closure, f"u{number}", levels, nested=nested)
                        predicate, _ = row_visible(entry, NO_PIECES, (), NO_PIECES, need, host.profile, read=read)
                        passed = await _paths(session, select(entry.c.path).where(predicate))
                        assert passed == granted, (name, rung, nested)
                        for scope in SCOPES:
                            visible = visible_entries_through(entry, read, NO_PIECES, need, host.profile, scope)
                            stmt = select(entry.c.path).join(visible, visible.c.entry_id == entry.c.entry_id)
                            beneath = [p for p in granted if scope is None or (p != scope and covers(scope, p))]
                            assert await _paths(session, stmt) == beneath, (name, rung, nested, scope)
                            checked += 1
        assert checked >= len(cases) * len(READ_RUNGS) * len(SCOPES)


# ---------------------------------------------------------------------------
# Random worlds, judged by the pointwise oracle
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", [BASE, SIBLINGS], ids=["base", "siblings"])
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_view_that_reads_grants_admits_what_the_pointwise_oracle_admits(
    env_var: str | None, layout: Layout, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the statements that read the grants admitting a row the rows, the labels and the owners do not.

    Random worlds share one mount, each beneath its own directory with its own principals, so every caller is
    judged beside the rows of the others. Every caller of one subject is made to read its grants, whatever it
    holds. Its filter and its visible set, under each scope, must name exactly the paths the oracle admits.
    """
    monkeypatch.setattr(rights_module, "SENT_RANGES", -1)
    rng = random.Random(4242)
    worlds = {f"/w{n:02d}": _placed(random_world(rng, layout), f"/w{n:02d}", f"w{n:02d}") for n in range(PLACED)}
    async with _engine_leg(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        await _replay(storage, worlds.values())
        host = storage._host
        entry = host.tables.entry
        reading = sent = 0
        for top, world in worlds.items():
            paths = sorted({top, *(top + path for path in layout.paths)})
            inside = or_(entry.c.path == top, and_(entry.c.path > top + "/", entry.c.path < top + "0"))
            for user in USERS:
                subjects = (f"{top[1:]}{user}",)
                for rung in GRANTABLE_LEVELS:
                    admitted = [p for p in paths if set_rank(world, subjects, p) >= LEVEL_RANK[rung]]
                    async with _viewed(storage, Authority.of(Principal(subjects[0])), rung) as (session, view):
                        reading += view.grants_read is not None
                        sent += view.grants_read is None
                        row_filter = view.row_predicate()
                        if row_filter is not None:
                            passed = await _paths(session, select(entry.c.path).where(inside, row_filter[0]))
                            assert passed == admitted, (world.grants, world.member_of, subjects, rung)
                        for scope in (None, top, top + "/a", top + "/a0", top + "/a/b", top + "/e"):
                            visible = view.entries(scope)
                            if visible is None:
                                continue
                            stmt = select(entry.c.path).where(inside)
                            stmt = stmt.join(visible, visible.c.entry_id == entry.c.entry_id)
                            beneath = [p for p in admitted if scope is None or (p != scope and covers(scope, p))]
                            assert await _paths(session, stmt) == beneath, (world.grants, subjects, rung, scope)
        # No world's root row is the mount's, so no caller holds the whole mount and every one reads.
        assert (reading, sent) == (PLACED * len(USERS) * len(GRANTABLE_LEVELS), 0)


# ---------------------------------------------------------------------------
# Final rights that differ from the rows, judged by the resolved rights
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_reading_statement_restates_a_sealed_tmp_a_session_folder_and_a_posture_in_flight(
    env_var: str | None,
) -> None:
    """Guards the differences between the final rights and the rows: sent wrong, or read past their limit.

    ``/tmp`` is sealed and ann calls through a session of her own and through none. Then a posture change on
    ``/open`` is held before its labels are rewritten, which widens two rungs and leaves a hole at the others.
    Then one on ``/big`` is held over six posture rows beneath it: more pieces than a reading statement is sent,
    so those rungs are sent their pieces instead. Every statement names what the resolved rights admit, row by
    row, at each step and again once the labels are rewritten.
    """
    async with _engine_leg(env_var) as storage:
        storage.keep_session_folders()
        folder = "/tmp/ann/s1"
        files = [f"/docs/d{n:02d}/f.txt" for n in range(12)]
        files += ["/open/o1.txt", "/open/sub/o2.txt", "/tmp0/z.txt", "/tmp-x/w.txt", "/tmp/bob/s9/y.txt"]
        files += [f"/big/k{n}/b.txt" for n in range(6)] + ["/big/loose.txt"]
        files += [f"{folder}/t.txt", f"{folder}/deep/u.txt", "/tmp/ann/s2/x.txt"]
        await _write(storage, files)
        owned = {"/mine.txt": "ann", "/theirs.txt": "bob", "/tmp/ann/s2/own.txt": "ann", "/big/k1/own.txt": "ann"}
        await _write(storage, owned, owners=owned)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for n in range(6):
            level = ("none", "list", "read")[n % 3]
            assert (await storage.set_posture(path=Path(f"/big/k{n}"), posture=level, authority=SYSTEM)).success
        await _add(storage, "group:team", "ann")
        for n in range(10):
            await _grant(storage, "ann", f"/docs/d{n:02d}", "read")
        await _grant(storage, "group:team", "/docs/d10", "read_write")
        await _grant(storage, "ann", "/tmp/ann", "read")
        await _grant(storage, "ann", "/open/sub", "list")
        await _grant(storage, "ann", "/big/k0", "read")
        ann = Authority.of(Principal("ann"))
        callers = (ann, ann.in_session(folder))

        at_rest = await _restated(storage, callers)
        assert at_rest == {("list", True), ("read", True), ("read_write", False)}

        await _hold_posture(storage, "/open", "read")
        widened = await _restated(storage, callers)
        assert widened == {("list", True), ("read", True), ("read_write", False)}

        await _hold_posture(storage, "/big", "list")
        past_the_limit = await _restated(storage, callers)
        assert past_the_limit == {("list", False), ("read", True), ("read_write", False)}

        await _finish_relabels(storage)
        assert await _restated(storage, callers) == at_rest


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_folder_joined_outside_every_seal_is_sent_with_the_callers_pieces(env_var: str | None) -> None:
    """Guards the joined leg listed beside a grant leg that already lists its rows: a path returned twice.

    A storage that keeps no session folders seals nothing, so a folder joined to a caller's rights may lie
    inside one of its grants. A reading statement's legs are disjoint only when every joined row is sealed,
    so these rights are sent their pieces, and the visible set names each admitted row once.
    """
    async with _engine_leg(env_var) as storage:
        await _write(storage, [*(f"/docs/d{n:02d}/f.txt" for n in range(12)), "/docs/d03/deep/g.txt"])
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for n in range(10):
            await _grant(storage, "ann", f"/docs/d{n:02d}", "read")
        ann = Authority.of(Principal("ann"))
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            plain = await resolve_authority(
                session, host.tables, host.profile, host.membership_budget, ann, None, keeps_folders=False
            )
            assert isinstance(plain, rights_module.Resolution)
            assert view_for(plain, "read", host, ann, stamps=False).grants_read is not None
            view = view_for(plain.through("/docs/d03"), "read", host, ann, stamps=False)
            assert view.grants_read is None
            await view.prepare(session)
            rows = (await session.execute(select(entry))).mappings().all()
            admitted = sorted(row["path"] for row in rows if view.holds(row, "read"))
            visible = view.entries()
            assert visible is not None
            stmt = select(entry.c.path).join(visible, visible.c.entry_id == entry.c.entry_id)
            assert "/docs/d03/deep/g.txt" in admitted and await _paths(session, stmt) == admitted


# ---------------------------------------------------------------------------
# The verbs, judged by the same verbs sent the caller's pieces
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_every_read_verb_answers_the_same_reading_grants_as_sent_them(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a verb whose answer moves when its statements read the caller's grants instead of being sent them.

    ann holds enough rows to read them. After each rights change and each move, delete and restore, every read
    verb answers once reading her grants and once sent her pieces, and the two answers are the same, in as
    many statements. The statements that read are counted, so the first answer is known to come from them.
    """
    async with _engine_leg(env_var, embedder=HashEmbeddingProvider(16)) as storage:
        await _seed_shares(storage)
        ann = Authority.of(Principal("ann"))
        reads = _reading_statements(storage)

        async def same(step: str) -> None:
            # The rights resolve here, so neither counted pass pays for it.
            await storage.stat(path=Path("/"), authority=ann)
            reads.clear()
            with _sent(storage) as read_through:
                reading = await _answers(storage, ann)
            assert len(reads) >= 8, (step, len(reads))
            with monkeypatch.context() as patched, _sent(storage) as bound:
                patched.setattr(rights_module, "SENT_RANGES", 1_000_000)
                reads.clear()
                sent = await _answers(storage, ann)
                assert reads == [], step
            differing = [key for key in sent if reading[key] != sent[key]]
            assert differing == [], (step, differing[0], reading[differing[0]], sent[differing[0]])
            # A call that reads the grants issues no statement the same call sent its pieces does not.
            assert len(read_through) == len(bound), step

        await same("as seeded")
        root, inner, outer = Path("/shares/s000"), "group:inner", "group:outer"
        steps: list[tuple[str, Callable[[], Awaitable[Any]]]] = [
            ("a grant on a hidden file", lambda: _grant(storage, "ann", "/hidden/h00.txt", "read")),
            ("a revoke of a directory", lambda: storage.revoke(path=root, principal="ann", authority=SYSTEM)),
            ("a grant to the outer group", lambda: _grant(storage, outer, "/hidden/deep", "read")),
            ("the inner group leaves", lambda: storage.remove_member(group=outer, member=inner, authority=SYSTEM)),
            ("a posture opened", lambda: storage.set_posture(path=Path("/hidden"), posture="read", authority=SYSTEM)),
            ("a posture closed", lambda: storage.set_posture(path=Path("/hidden"), posture="none", authority=SYSTEM)),
            ("a granted directory moved", lambda: _moved(storage, "/shares/s003", "/hidden/s003")),
            ("and deleted", lambda: storage.delete(path=Path("/shares/s006"), cascade=True, authority=SYSTEM)),
            ("and restored", lambda: storage.restore(path=Path("/shares/s006"), authority=SYSTEM)),
            ("a granted file deleted", lambda: storage.delete(path=Path("/shares/s009/doc.txt"), authority=SYSTEM)),
            ("and destroyed", lambda: _destroyed(storage, "/.vfs/trash/shares/s009/doc.txt")),
            ("ann leaves the inner group", lambda: storage.remove_member(group=inner, member="ann", authority=SYSTEM)),
        ]
        for step, change in steps:
            done = await change()
            assert done is None or done.success is True, (step, done.errors)
            await same(step)
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await session.execute(update(entry).where(entry.c.path == "/mine/m.txt").values(owner_id="bob"))
            await session.execute(update(entry).where(entry.c.path == "/hidden/h01.txt").values(owner_id="ann"))
        await same("two owners changed")


# ---------------------------------------------------------------------------
# What a reading call is sent, and what the engine does for it
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_reading_call_sends_the_same_statements_and_values_whatever_the_caller_holds(
    env_var: str | None,
) -> None:
    """Guards a statement whose text or bound values grow with the rows a caller holds.

    Three callers hold 9, 250 and 10,000 rows, the first nine of each on the same live directories, so each
    sees the same files. Every statement of every read verb, and every value bound to it, is the same for the
    three once the caller's own name is set aside. Nine rows is the fewest that are read and not sent. A
    listing is left out: its road check is sent the prefixes a caller holds.
    """
    async with _engine_leg(env_var, embedder=HashEmbeddingProvider(16)) as storage:
        files = {f"/shares/s{n:05d}/doc.txt": f"needle shared words {n}" for n in range(HOLDINGS[0])}
        files |= {"/hidden/h.txt": "needle hidden words", "/pub/p.txt": "needle public words"}
        await _write(storage, files)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
        assert (await storage.rebuild()).success is True
        callers = [f"c{held:05d}" for held in HOLDINGS]
        held = dict(zip(callers, HOLDINGS, strict=True))
        await _hold(storage, [(c, f"/shares/s{n:05d}", "read") for c in callers for n in range(held[c])])
        told: dict[str, tuple[object, list[tuple[str, str]]]] = {}
        for caller in callers:
            who = Authority.of(Principal(caller))
            await _read_verbs(storage, who)
            reads = _reading_statements(storage)
            with _sent(storage) as seen:
                answers = await _read_verbs(storage, who)
            assert len(reads) >= 2, (caller, len(reads))
            # The vector leg on Postgres reads no grants yet: it is sent the caller's pieces, a statement a clause.
            kept = [(sql, values) for sql, values in seen if "<=>" not in sql]
            told[caller] = (answers, [(sql, _shown(values).replace(caller, "who")) for sql, values in kept])
        fewest = told[callers[0]]
        for caller in callers[1:]:
            assert told[caller][0] == fewest[0], caller
            assert len(told[caller][1]) == len(fewest[1]), caller
            differing = [pair for pair in zip(told[caller][1], fewest[1], strict=True) if pair[0] != pair[1]]
            assert differing == [], (caller, differing[0])


@pytest.mark.slow
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_postgres_reads_the_grants_once_and_seeks_each_range_whatever_its_statistics_say(env_var: str) -> None:
    """Guards a plan that reads the grants per candidate, or scans the entries, when the statistics mislead.

    The same statements are planned with no statistics, with fresh ones, and with stale ones: gathered while
    every label admitted everyone, before the labels were rewritten and the tree and the grants grew fourfold.
    Each is planned for its values and for none. The properties are the engine's own counts: the grants are
    read through their key once per principal, the closure once, nothing runs per candidate, each range is
    one seek of the path key, and the blocks a candidate costs do not depend on how many rows the caller holds.
    """
    async with server_storage(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        host = storage._host
        entry, grants, closure = host.tables.entry, host.tables.grants, host.tables.principal_closure
        async with host.engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            for table in (entry, grants, closure):
                # The statistics change only when this test says so.
                await conn.exec_driver_sql(f"ALTER TABLE {table.fullname} SET (autovacuum_enabled = false)")
        await _write_org(storage, range(6))
        await _hold(storage, _project_rows("ann", (0, 1)) + _project_rows("group:g1", (2,)))
        await _hold(storage, _project_rows("group:g2", (3,), range(20)) + _project_rows("bob", (4,), range(10)))
        await _hold(storage, [(f"u{n:04d}", f"/org/t{n % 6:02d}/p{n % PROJECTS:03d}", "read") for n in range(1_000)])
        await _add(storage, "group:g1", "ann")
        await _add(storage, "group:g2", "group:g1")
        held = 2 * PROJECTS + PROJECTS + 20

        assert await _statistics(storage) == (0, True)
        await _check_postgres_plans(storage, held)

        await _analyze(storage)
        gathered, unseen = await _statistics(storage)
        assert gathered > 0 and unseen is False
        await _check_postgres_plans(storage, held)

        assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
        await _analyze(storage)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        await _write_org(storage, range(6, 24))
        await _hold(storage, _project_rows("ann", range(6, 10)))
        await _hold(storage, [(f"v{n:04d}", f"/org/t{n % 24:02d}/p{n % PROJECTS:03d}", "read") for n in range(3_000)])
        async with host.session_factory() as session:
            live = (await session.execute(select(func.count()).select_from(entry))).scalar_one()
            believed = (await session.execute(_believed_rows(storage, entry.name))).scalar_one()
            none_below = (await session.execute(select(func.count()).where(entry.c.everyone_level >= 2))).scalar_one()
        assert believed * 3 < live and none_below == 0
        await _check_postgres_plans(storage, held + 4 * PROJECTS)


@pytest.mark.slow
async def test_sqlite_reads_the_grants_once_and_seeks_each_prefix_with_statistics_or_without(
    tmp_path: pathlib.Path,
) -> None:
    """Guards a SQLite plan that changes with the statistics, or a statement whose steps follow the corpus.

    The plans of a filter and of the visible set, unscoped and scoped, are read with no statistics, with fresh
    ones, and again with none once the tree has doubled beneath directories the callers do not hold: the three
    are the same plan, the grants are sought by their key, and every read of the entries is a seek. The steps
    are counted for callers of 10, 140 and 280 rows: a candidate costs the same whatever its caller holds, the
    grants are read once, the visible set costs in proportion to what it returns, and neither follows the tree.
    """
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        await _write_org(storage, range(10))
        await _hold(storage, _project_rows("ann", (0, 1)) + _project_rows("group:g1", (2,)))
        await _hold(storage, _project_rows("group:g2", (3,), range(20)) + _project_rows("bob", (4,), range(10)))
        await _hold(storage, _project_rows("cat", range(7)))
        await _hold(storage, [(f"u{n:04d}", f"/org/t{n % 6:02d}/p{n % PROJECTS:03d}", "read") for n in range(1_000)])
        await _add(storage, "group:g1", "ann")
        await _add(storage, "group:g2", "group:g1")
        database = storage._host.engine.url.database
        assert database is not None
        measured: dict[str, dict[tuple[str, str], tuple[list[str], int, int]]] = {}
        for state in ("none", "analysed", "none, the tree doubled"):
            if state.endswith("doubled"):
                await _write_org(storage, range(10, 20))
            await storage._host.settle_statistics()
            script = "ANALYZE" if state == "analysed" else "DROP TABLE IF EXISTS sqlite_stat1"
            await asyncio.to_thread(_on_file, database, script)
            measured[state] = found = {}
            for name in ("ann", "bob", "cat"):
                for label, (sql, values, rows) in (await _sqlite_statements(storage, name)).items():
                    plan = await asyncio.to_thread(_on_file, database, "EXPLAIN QUERY PLAN " + sql, values)
                    steps = await asyncio.to_thread(sqlite_steps, database, sql, values)
                    found[name, label] = ([str(row[-1]) for row in plan], steps, rows)
        none, analysed, doubled = measured.values()
        for key, (plan, steps, rows) in none.items():
            assert analysed[key][0] == plan and doubled[key][0] == plan, key
            assert analysed[key][2] == rows and doubled[key][2] == rows, key
            # The tree's size moves no count; the statistics table's own reads move one by a few hundred steps.
            assert doubled[key][1] == steps and abs(analysed[key][1] - steps) <= 3, key
            on_grants = [line for line in plan if " vfs_grants " in line]
            assert on_grants and all("USING INDEX uq_vfs_grants_key (principal_id=?" in line for line in on_grants), key
            assert [line for line in plan if " vfs_principal_closure " in line and "(member_id=?)" not in line] == []
            assert [line for line in plan if line.startswith("SCAN vfs_")] == [], key
        # A candidate: two teams against one, for the caller of 280 rows and of 140, each holding every candidate.
        per_candidate = {name: none[name, "filter two"][1] - none[name, "filter one"][1] for name in ("ann", "cat")}
        assert per_candidate["cat"] == per_candidate["ann"]
        # The grants, read once: under 20 steps a row for the 140 rows more, however many candidates there are.
        assert 0 < none["cat", "filter one"][1] - none["ann", "filter one"][1] <= 140 * 20 // 100
        # The visible set: twice the rows held, and returned, is at most a little over twice the steps.
        assert none["cat", "visible"][2] == 2 * none["ann", "visible"][2]
        assert none["cat", "visible"][1] <= 2.2 * none["ann", "visible"][1]
        assert none["bob", "visible"][1] * 5 < none["ann", "visible"][1]
    finally:
        await storage.close()


@pytest.mark.parametrize("verb", ["grep", "search"])
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_revoke_committed_after_the_rights_resolved_leaves_the_call_on_its_snapshot(
    env_var: str | None, verb: str, tmp_path: pathlib.Path
) -> None:
    """Guards a statement that reads grants its call's resolved rights did not, or the other way round.

    ann's call resolves her rights, then a revoke of one of her directories commits before the statements that
    read her grants run. The call answers as its snapshot stood, the revoked directory included and whole: the
    rows a statement admits are the rows the resolved rights admit. The next call names none of it.
    """
    async with _file_leg(env_var, tmp_path, embedder=HashEmbeddingProvider(16)) as storage:
        files = {f"/shares/s{n:02d}/doc{k}.txt": f"needle shared words {n} {k}" for n in range(12) for k in range(3)}
        await _write(storage, files)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.rebuild()).success is True
        for n in range(12):
            await _grant(storage, "ann", f"/shares/s{n:02d}", "read")
        ann = Authority.of(Principal("ann"))

        async def call() -> list[str]:
            if verb == "grep":
                found = await storage.grep(pattern="needle", authority=ann)
            else:
                found = await storage.search(query="needle shared words", limit=50, authority=ann)
            assert found.success is True, found.errors
            return sorted({str(row.path) for row in found.rows})

        reads = _reading_statements(storage)
        before = await call()
        assert before == sorted(files) and reads

        async def revoke() -> None:
            revoked = await storage.revoke(path=Path("/shares/s05"), principal="ann", authority=SYSTEM)
            assert revoked.success is True, revoked.errors

        with installed(f"{verb}:after-pointer-read", clearing(f"{verb}:after-pointer-read", revoke)):
            raced = await call()
        after = await call()
        assert raced == before
        assert after == [path for path in before if not path.startswith("/shares/s05/")]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _engine_leg(env_var: str | None, **options: Any) -> AsyncGenerator[DatabaseStorage]:
    """A fresh storage on SQLite in memory, or on the server *env_var* names."""
    if env_var is not None:
        async with server_storage(env_var, **options) as storage:
            yield storage
        return
    storage = InMemoryStorage(**options)
    try:
        yield storage
    finally:
        await storage.close()


@asynccontextmanager
async def _file_leg(env_var: str | None, tmp_path: pathlib.Path, **options: Any) -> AsyncGenerator[DatabaseStorage]:
    """A fresh storage on a SQLite file, where a second connection commits beside a reader, or on the server."""
    if env_var is not None:
        async with server_storage(env_var, **options) as storage:
            yield storage
        return
    storage = DatabaseStorage(url=_url(tmp_path), **options)
    try:
        yield storage
    finally:
        await storage.close()


@asynccontextmanager
async def _viewed(
    storage: DatabaseStorage, who: Authority, rung: GrantLevel
) -> AsyncGenerator[tuple[AsyncSession, Visibility]]:
    """One read transaction and the view a read verb at *rung* would run its statements under for *who*."""
    host = storage._host
    async with host.session_factory() as session:
        resolution = await resolve_authority(
            session, host.tables, host.profile, host.membership_budget, who, None, keeps_folders=host.keeps_folders
        )
        assert isinstance(resolution, rights_module.Resolution)
        view = view_for(resolution, rung, host, who, stamps=False)
        await view.prepare(session)
        yield session, view


async def _paths(session: AsyncSession, stmt: Any) -> list[str]:
    """The paths *stmt* returns, sorted, each as often as it was returned."""
    return sorted(str(path) for path in (await session.execute(stmt)).scalars())


async def _write(storage: DatabaseStorage, paths: Any, owners: dict[str, str] | None = None) -> None:
    owners = owners or {}
    entries = [Entry(path=Path(path), content=f"needle {path}", owner_id=owners.get(path)) for path in paths]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True


async def _grant(storage: DatabaseStorage, principal: str, prefix: str, level: GrantLevel) -> None:
    granted = await storage.grant(path=Path(prefix), principal=principal, level=level, authority=SYSTEM)
    assert granted.success is True, granted.errors


async def _add(storage: DatabaseStorage, group: str, member: str) -> None:
    assert (await storage.add_member(group=group, member=member, authority=SYSTEM)).success is True


def _named(who: str, number: int) -> str:
    """A case's caller or one of its two groups, by the letter the case names it with."""
    return f"u{number}" if who == "u" else f"group:{who}{number}"


def _placed(world: GrantWorld, top: str, tag: str) -> GrantWorld:
    """*world* moved beneath the directory *top*, its principals renamed with *tag*: its root rows sit at *top*."""

    def at(path: str) -> str:
        return top if path == "/" else top + path

    def who(principal: str) -> str:
        if principal == EVERYONE_NAME:
            return principal
        return f"group:{tag}{principal[6:]}" if principal.startswith("group:") else f"{tag}{principal}"

    grants = [GrantRow(who(row.principal_id), at(row.path_prefix), row.level) for row in world.grants]
    member_of = {who(member): {who(group) for group in groups} for member, groups in world.member_of.items()}
    owners = {at(path): None if owner is None else who(owner) for path, owner in world.owners.items()}
    return GrantWorld(grants=grants, member_of=member_of, owners=owners)


async def _replay(storage: DatabaseStorage, worlds: Any) -> None:
    """Every world's files, postures, grants and memberships, written as the system actor."""
    for world in worlds:
        await _write(storage, sorted(world.owners), owners={p: o for p, o in world.owners.items() if o is not None})
        for row in world.grants:
            if row.principal_id == EVERYONE_NAME:
                done = await storage.set_posture(path=Path(row.path_prefix), posture=row.level, authority=SYSTEM)
                assert done.success is True, done.errors
            else:
                await _grant(storage, row.principal_id, row.path_prefix, row.level)
        for member, groups in world.member_of.items():
            for group in sorted(groups):
                await _add(storage, group, member)


async def _restated(storage: DatabaseStorage, callers: Sequence[Authority]) -> set[tuple[str, bool]]:
    """Each rung with whether its statements read the grants, once every statement matched the resolved rights.

    Per caller and rung: the filter over every row, with and without the hidden directories a road check
    takes, and the visible set under each scope, each against the resolved rights judging the row in Python.
    """
    entry = storage._host.tables.entry
    taken: set[tuple[str, bool]] = set()
    for who in callers:
        for rung in READ_RUNGS:
            async with _viewed(storage, who, rung) as (session, view):
                rows = (await session.execute(select(entry))).mappings().all()
                admitted = sorted(row["path"] for row in rows if view.holds(row, rung))
                directories = sorted({*admitted, *(row["path"] for row in rows if row["kind"] == "directory")})
                assert len(admitted) not in (0, len(rows)), (rung, admitted)
                taken.add((rung, view.grants_read is not None))
                for wanted, folded in ((admitted, False), (directories, True)):
                    row_filter = view.row_predicate(include_directories=folded)
                    assert row_filter is not None
                    assert await _paths(session, select(entry.c.path).where(row_filter[0])) == wanted, (rung, folded)
                    assert _values(storage, row_filter[0]) == row_filter[1]
                for scope in (None, "/", "/tmp", "/tmp/ann", "/tmp/ann/s1", "/docs", "/docs/d03", "/open", "/big"):
                    visible = view.entries(scope)
                    assert visible is not None
                    stmt = select(entry.c.path).join(visible, visible.c.entry_id == entry.c.entry_id)
                    beneath = [p for p in admitted if scope is None or (p != scope and covers(scope, p))]
                    assert await _paths(session, stmt) == beneath, (rung, scope, who.session_folder)
    return taken


def _values(storage: DatabaseStorage, predicate: ColumnElement[bool]) -> int:
    """The values a statement holding *predicate* alone is sent."""
    return len(select(1).where(predicate).compile(dialect=storage._host.engine.dialect).params)


async def _hold_posture(storage: DatabaseStorage, path: str, level: GrantLevel) -> None:
    """Write the posture row at *path* and mark its relabel pending, with no label rewritten yet."""
    host = storage._host
    grants = host.tables.grants
    async with host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        revision = await bump_revision(session, host.tables)
        key = and_(grants.c.principal_id == EVERYONE_NAME, grants.c.path_prefix == path)
        changed = await session.execute(update(grants).where(key).values(level=level, revision=revision))
        if cast("CursorResult[Any]", changed).rowcount == 0:
            row = {"principal_id": EVERYONE_NAME, "path_prefix": path, "level": level, "granted_by": "system"}
            await session.execute(insert(grants).values(**row, granted_at=datetime.now(UTC), revision=revision))
        await mark_relabel(session, host.tables, path, revision)


async def _finish_relabels(storage: DatabaseStorage) -> None:
    """Run every pending relabel to its end, one chunk per transaction."""
    host = storage._host
    relabeller = Relabeller(host.tables, host.profile, host.membership_budget)
    while True:
        async with host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            if await relabeller.step(session) is None:
                return


async def _seed_shares(storage: DatabaseStorage) -> None:
    """Shared directories ann holds some of, directly and through two nested groups; hidden, owned and open files."""
    words = ("alpha", "beta", "gamma", "delta", "omega")
    files = {f"/shares/s{n:03d}/doc.txt": f"needle {words[n % 5]} doc {n}" for n in range(24)}
    files |= {f"/shares/s{n:03d}/sub/x.txt": f"needle sub {words[(n + 2) % 5]} {n}" for n in range(24)}
    files |= {f"/hidden/h{n:02d}.txt": f"needle alpha hidden secret {n}" for n in range(6)}
    files |= {"/mine/m.txt": "needle alpha mine", "/pub/p.txt": "needle beta pub", "/hidden/deep/k.txt": "needle gamma"}
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    owners = {"/mine/m.txt": "ann"}
    entries = [Entry(path=Path(path), content=content, owner_id=owners.get(path)) for path, content in files.items()]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    links = [(f"/shares/s{n:03d}/doc.txt", f"/shares/s{n + 1:03d}/doc.txt") for n in range(20)]
    links += [("/shares/s000/doc.txt", f"/hidden/h{n:02d}.txt") for n in range(3)]
    links += [("/hidden/h00.txt", "/shares/s002/doc.txt")]
    edges = [Edge(source=Path(source), target=Path(target), edge_type="links") for source, target in links]
    assert (await storage.mkedge(edges=edges, authority=SYSTEM)).success is True
    for n in range(16):
        level: GrantLevel = ("read", "list", "read_write")[n % 3]
        await _grant(storage, "ann", f"/shares/s{n:03d}" if n % 3 == 0 else f"/shares/s{n:03d}/doc.txt", level)
    await _add(storage, "group:inner", "ann")
    await _add(storage, "group:outer", "group:inner")
    await _grant(storage, "group:outer", "/shares/s020", "read")
    await _grant(storage, "group:inner", "/shares/s021/doc.txt", "read")
    await _grant(storage, "group:inner", "/shares/s000/sub", "read")
    assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
    assert (await storage.rebuild()).success is True


async def _moved(storage: DatabaseStorage, source: str, target: str) -> Any:
    return await storage.move(operations=[ResolvedPair(Path(source), Path(target))], authority=SYSTEM)


async def _destroyed(storage: DatabaseStorage, path: str) -> Any:
    return await storage.destroy(path=Path(path), authority=SYSTEM)


async def _answers(storage: DatabaseStorage, who: Authority) -> dict[str, object]:
    """What every read verb answers *who*: rows, order where the verb orders, and the kinds of its errors."""
    out: dict[str, object] = {}

    def kinds(result: Any) -> list[str]:
        return sorted(str(error.kind) for error in result.errors)

    points = ("/shares/s000/doc.txt", "/shares/s001", "/shares/s020/sub/x.txt", "/hidden/h00.txt", "/hidden")
    for point in (*points, "/mine/m.txt", "/pub/p.txt", "/shares", "/", "/hidden/deep"):
        stat = await storage.stat(path=Path(point), authority=who)
        out[f"stat {point}"] = (stat.success, [(str(row.path), row.kind) for row in stat.rows], kinds(stat))
        read = await storage.read(path=Path(point), authority=who)
        out[f"read {point}"] = (read.success, [(str(row.path), row.content) for row in read.rows], kinds(read))
    for directory in ("/", "/shares", "/shares/s000", "/shares/s020", "/hidden", "/mine", "/shares/s001/sub"):
        listed = await storage.ls(path=Path(directory), authority=who)
        out[f"ls {directory}"] = (listed.success, [str(row.path) for row in listed.rows], kinds(listed))
        pages, after = [], None
        for _ in range(12):
            page = await storage.ls(path=Path(directory), limit=5, after=after, authority=who)
            pages.append((page.success, [str(row.path) for row in page.rows], kinds(page)))
            if len(page.rows) < 5:
                break
            after = page.rows[-1].path
        out[f"ls in pages {directory}"] = pages
    for patterns in GLOBS:
        globbed = await storage.glob(patterns=patterns, authority=who)
        out[f"glob {patterns}"] = (globbed.success, sorted(str(row.path) for row in globbed.rows), kinds(globbed))
    greps: tuple[tuple[str, dict[str, Any]], ...] = (
        ("needle", {}),
        ("alpha", {"globs": ("/shares/**",)}),
        ("secret", {}),
        ("needle", {"output_mode": "count"}),
    )
    for pattern, options in greps:
        hits = await storage.grep(pattern=pattern, authority=who, **options)
        out[f"grep {pattern} {options}"] = (hits.success, sorted(repr(row) for row in hits.rows), kinds(hits))
    for query in ("needle alpha", "hidden secret", "gamma", "beta"):
        ranked = await storage.search(query=query, limit=15, authority=who)
        scored = [(str(row.path), round(float(row.score or 0), 6)) for row in ranked.rows]
        out[f"search {query}"] = (ranked.success, scored, kinds(ranked))
    for method in ("outbound", "inbound", "neighborhood"):
        walked = await storage.traverse(method=method, path=Path("/shares/s000/doc.txt"), depth=4, authority=who)
        nodes = getattr(walked, "nodes", getattr(walked, "rows", []))
        out[f"traverse {method}"] = (walked.success, sorted(repr(node) for node in nodes), kinds(walked))
    return out


@contextmanager
def _sent(storage: DatabaseStorage) -> Generator[list[tuple[str, Any]]]:
    """A list that fills, inside the block, with each verb statement the storage sends and the values bound to it."""
    seen: list[tuple[str, Any]] = []

    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if not is_statistics_statement(statement):
            seen.append((statement, parameters))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


def _shown(values: Any) -> str:
    """The values bound to one statement as text, a buffer by its bytes."""
    return repr([bytes(value) if isinstance(value, memoryview) else value for value in values])


async def _hold(storage: DatabaseStorage, rows: Sequence[tuple[str, str, GrantLevel]]) -> None:
    """Store *rows* of principal, prefix and level in one transaction, stamped as a grant stamps its grantee."""
    host = storage._host
    now = datetime.now(UTC)
    async with host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        revision = await bump_revision(session, host.tables)
        for start in range(0, len(rows), 2_000):
            values = [
                {"principal_id": who, "path_prefix": prefix, "level": level, "granted_by": "system"}
                for who, prefix, level in rows[start : start + 2_000]
            ]
            stamped = [dict(value, granted_at=now, revision=revision) for value in values]
            await session.execute(insert(host.tables.grants), stamped)
        await stamp_principals(session, host.tables, [who for who, _, _ in rows], revision)


async def _read_verbs(storage: DatabaseStorage, who: Authority) -> dict[str, object]:
    """What one call of each read verb answers *who*, over the shared directories."""
    out: dict[str, object] = {}
    stat = await storage.stat(path=Path("/shares/s00003/doc.txt"), authority=who)
    read = await storage.read(path=Path("/shares/s00004/doc.txt"), authority=who)
    out["stat"], out["read"] = [str(row.path) for row in stat.rows], [row.content for row in read.rows]
    globbed = await storage.glob(patterns=("/**/*.txt",), authority=who)
    out["glob"] = sorted(str(row.path) for row in globbed.rows)
    hits = await storage.grep(pattern="needle", authority=who)
    out["grep"] = sorted(str(row.path) for row in hits.rows)
    ranked = await storage.search(query="needle shared words", limit=20, authority=who)
    out["search"] = [(str(row.path), round(float(row.score or 0), 6)) for row in ranked.rows]
    assert len(out["grep"]) == HOLDINGS[0] + 1 and ranked.success is True, out
    return out


async def _write_org(storage: DatabaseStorage, teams: Sequence[int]) -> None:
    """The files of *teams*: ``/org/tNN/pNNN/fN.txt``, every project of each team."""
    paths = [f"/org/t{t:02d}/p{p:03d}/f{f}.txt" for t in teams for p in range(PROJECTS) for f in range(FILES)]
    entries = [Entry(path=Path(path), content="x") for path in paths]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True


def _project_rows(
    who: str, teams: Sequence[int], projects: Sequence[int] = range(PROJECTS)
) -> list[tuple[str, str, GrantLevel]]:
    """A read row for *who* on each of *projects* in each of *teams*."""
    return [(who, f"/org/t{t:02d}/p{p:03d}", "read") for t in teams for p in projects]


def _team(view: Visibility, entry: Any, first: int, last: int) -> Any:
    """A count of the rows beneath teams *first* to *last* that *view*'s filter passes."""
    row_filter = view.row_predicate()
    assert row_filter is not None
    window = and_(entry.c.path > f"/org/t{first:02d}/", entry.c.path < f"/org/t{last:02d}0")
    return select(func.count()).select_from(entry).where(window, row_filter[0])


def _visible(view: Visibility, scope: str | None = None) -> Any:
    """A count of *view*'s visible set, under *scope* where one is given."""
    visible = view.entries(scope)
    assert visible is not None
    return select(func.count()).select_from(visible)


# -- Postgres: statistics and plans --


async def _analyze(storage: DatabaseStorage) -> None:
    host = storage._host
    async with host.engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        for table in (host.tables.entry, host.tables.grants, host.tables.principal_closure):
            await conn.exec_driver_sql(f"ANALYZE {table.fullname}")


def _believed_rows(storage: DatabaseStorage, table: str) -> Any:
    """The rows the planner believes *table* holds: what its last analysis counted, ``-1`` before any."""
    schema = storage._host.tables.entry.schema
    return text(
        "SELECT c.reltuples FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = :schema AND c.relname = :table"
    ).bindparams(schema=schema, table=table)


async def _statistics(storage: DatabaseStorage) -> tuple[int, bool]:
    """The column statistics gathered for the three tables a reading statement reads, and whether none was ever."""
    host = storage._host
    names = [host.tables.entry.name, host.tables.grants.name, host.tables.principal_closure.name]
    gathered = text("SELECT count(*) FROM pg_stats WHERE schemaname = :schema AND tablename = ANY(:names)")
    async with host.session_factory() as session:
        found = await session.execute(gathered.bindparams(schema=host.tables.entry.schema, names=names))
        believed = [(await session.execute(_believed_rows(storage, name))).scalar_one() for name in names]
    return int(found.scalar_one()), all(rows < 0 for rows in believed)


async def _check_postgres_plans(storage: DatabaseStorage, held: int) -> None:
    """Assert the plan properties of ann's filter and visible sets, planned for their values and for none."""
    ann, bob = Authority.of(Principal("ann")), Authority.of(Principal("bob"))
    for generic in (False, True):
        async with _viewed(storage, ann, "read") as (session, view):
            entry = storage._host.tables.entry
            assert view.grants_read is not None
            filtered = await _plan(session, _team(view, entry, 1, 2), generic=generic)
            read = _read_once(filtered, arms=1)
            everything = await _plan(session, _visible(view), generic=generic)
            _read_once(everything, arms=1)
            _seeks_each_range(everything, ranges=2 * held)
            beneath = await _plan(session, _visible(view, "/org/t02"), generic=generic)
            _read_once(beneath, arms=2)
            _seeks_each_range(beneath, ranges=2 * PROJECTS)
        async with _viewed(storage, bob, "read") as (session, view):
            assert view.grants_read is not None
            fewer = await _plan(session, _team(view, storage._host.tables.entry, 1, 2), generic=generic)
            read_fewer = _read_once(fewer, arms=1, principals=1)
        # The candidates cost the same blocks for a caller of ten rows as for one of hundreds.
        assert _blocks(filtered) - read == _blocks(fewer) - read_fewer, (generic, held)
        assert read - read_fewer <= held // 10, (generic, read, read_fewer)


async def _plan(session: AsyncSession, stmt: Any, *, generic: bool) -> dict[str, Any]:
    """The executed plan of *stmt* as the server prepared it: for its values, or *generic*, for none."""
    conn = await session.connection()
    compiled = stmt.compile(dialect=conn.dialect)
    values = ", ".join(_literal(compiled.params[name]) for name in compiled.positiontup)
    mode = "force_generic_plan" if generic else "force_custom_plan"
    await conn.exec_driver_sql(f"SET LOCAL plan_cache_mode = {mode}")
    await conn.exec_driver_sql(f"PREPARE vfs_plan_pin AS {compiled}")
    try:
        explained = await conn.exec_driver_sql(
            f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) EXECUTE vfs_plan_pin({values})"
        )
        raw = explained.scalar_one()
    finally:
        await conn.exec_driver_sql("DEALLOCATE vfs_plan_pin")
    return (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]


def _literal(value: Any) -> str:
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    if isinstance(value, list | tuple):
        return "ARRAY[" + ", ".join(_literal(item) for item in value) + "]::text[]"
    return str(value)


def _nodes(plan: dict[str, Any], above: tuple[dict[str, Any], ...] = ()) -> Iterator[tuple[dict[str, Any], Any]]:
    """Every node of *plan* with the nodes above it, outermost first."""
    yield plan, above
    for child in plan.get("Plans", []):
        yield from _nodes(child, (*above, plan))


def _blocks(node: dict[str, Any]) -> int:
    return node.get("Shared Hit Blocks", 0) + node.get("Shared Read Blocks", 0)


def _read_once(plan: dict[str, Any], *, arms: int, principals: int = PRINCIPALS) -> int:
    """Assert *plan* reads the grants once per principal through their key; the blocks that read took.

    Every node on the grants or the closure sits in a part of the plan evaluated once, before any candidate.
    The grants are never scanned whole and the closure is read once. Nothing is evaluated per row, and
    nothing spills to disk.
    """
    found = list(_nodes(plan))
    once = [node for node, _ in found if node.get("Parent Relationship") == "InitPlan"]
    assert not [node for node, _ in found if str(node.get("Subplan Name", "")).startswith("SubPlan")]
    assert sum(node.get("Temp Written Blocks", 0) + node.get("Temp Read Blocks", 0) for node, _ in found) == 0
    keyed = closure = 0
    for node, above in found:
        if node.get("Relation Name") not in ("vfs_grants", "vfs_principal_closure"):
            continue
        assert any(up in once for up in (*above, node)), node["Node Type"]
        if node["Relation Name"] == "vfs_principal_closure":
            closure += 1
            assert node["Actual Loops"] == 1
            continue
        keyed += 1
        assert node["Node Type"] != "Seq Scan" and node.get("Index Name") == "uq_vfs_grants_key", node["Node Type"]
        assert "principal_id" in node["Index Cond"] and node["Actual Loops"] == principals, node
    assert (keyed, closure) == (arms, 1)
    assert all(node["Actual Loops"] == 1 for node in once)
    return sum(_blocks(node) for node in once)


def _seeks_each_range(plan: dict[str, Any], *, ranges: int) -> None:
    """Assert the grant leg of *plan* unpacks its ranges once and seeks the path key once per range."""
    unpacked = [(node, above) for node, above in _nodes(plan) if node.get("Alias") == "granted"]
    assert len(unpacked) == 1
    node, above = unpacked[0]
    assert (node["Node Type"], node["Actual Loops"], node["Actual Rows"]) == ("Function Scan", 1, ranges)
    leg = [inner for inner, _ in _nodes(above[-1])]
    seeks = [inner for inner in leg if "lower(granted.r)" in str(inner.get("Index Cond", ""))]
    assert len(seeks) == 1 and seeks[0]["Actual Loops"] == ranges, [inner["Node Type"] for inner in leg]
    assert "everyone_level" not in seeks[0]["Index Cond"], seeks[0]["Index Cond"]
    whole = [inner for inner in leg if inner["Node Type"] == "Seq Scan" and inner["Relation Name"] == "vfs_entries"]
    assert whole == []


# -- SQLite: plans and steps --


def _on_file(database: str, sql: str, values: Any = ()) -> list[Any]:
    """Run *sql* on a connection of its own to the file *database*; its rows."""
    with closing(sqlite3.connect(database, timeout=30)) as connection, connection:
        return connection.execute(sql, values).fetchall()


async def _sqlite_statements(storage: DatabaseStorage, name: str) -> dict[str, tuple[str, tuple[Any, ...], int]]:
    """The statements a call of *name* would send, as the driver was sent them, with the rows each counted."""
    out: dict[str, tuple[str, tuple[Any, ...], int]] = {}
    async with _viewed(storage, Authority.of(Principal(name)), "read") as (session, view):
        assert view.grants_read is not None
        entry = storage._host.tables.entry
        statements = {
            "filter one": _team(view, entry, 0, 0),
            "filter two": _team(view, entry, 0, 1),
            "visible": _visible(view),
            "visible beneath a team": _visible(view, "/org/t00"),
        }
        for label, stmt in statements.items():
            with _sent(storage) as seen:
                rows = (await session.execute(stmt)).scalar_one()
            sql, values = seen[-1]
            out[label] = (sql, tuple(values), int(rows))
    return out


def _reading_statements(storage: DatabaseStorage) -> list[str]:
    """A list that fills with each statement that reads the entries and a caller's grants through the closure."""
    reading: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if "vfs_principal_closure" in statement and "vfs_entries" in statement:
            reading.append(statement)

    return reading
