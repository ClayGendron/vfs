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

import json
import random
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, NamedTuple, cast
from uuid import UUID

import pytest
from sqlalchemy import and_, event, func, insert, or_, select, text, update
from sqlalchemy.dialects import postgresql

from tests.support.commit_worlds import clearing
from tests.support.database_helpers import _url, begin_as_writer
from tests.support.grant_worlds import BASE, SIBLINGS, USERS, Layout, random_world
from tests.support.oracles.grants import GrantWorld, set_rank
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement
from vfs.authority import EVERYONE_NAME, Authority, Principal
from vfs.deadline import row_ceiling
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Edge, Entry
from vfs.models.rows import LIVE_CHILDREN_INDEX, LIVE_NAME_INDEX, build_vfs_tables
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import lexical as lexical_module
from vfs.storage.backends.database import rights as rights_module
from vfs.storage.backends.database.caller_rights import view_for
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE
from vfs.storage.backends.database.labels import Relabeller, mark_relabel
from vfs.storage.backends.database.ranges import GrantsRead, row_visible, visible_entries_through
from vfs.storage.backends.database.reads import LIST_FIELDS
from vfs.storage.backends.database.revision import bump_revision, stamp_principals
from vfs.storage.backends.database.rights import SENT_RANGES, Resolution, Visibility, resolve_authority
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import GRANTABLE_LEVELS, LEVEL_RANK, GrantLevel, GrantRow, Pieces, cover_all, covers, union

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator, Awaitable, Callable, Generator, Iterator, Sequence

    from sqlalchemy import ColumnElement
    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.dialects import DialectProfile

SYSTEM = Authority.system()

EITHER_ENGINE = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]

NO_PIECES = Pieces((), ())

# One mount's tables, for the views and statements built with no storage.
TABLES = build_vfs_tables()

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
    A server's statements read the rows themselves; the statements a view builds are judged on both engines,
    where these few rows are sent as pieces.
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
        checked = read_through = 0
        for number, (name, rows) in enumerate(cases):
            for rung in READ_RUNGS:
                need = LEVEL_RANK[rung]
                held = [prefix for _, prefix, level in rows if LEVEL_RANK[level] >= need]
                granted = [path for path in paths if any(covers(prefix, path) for prefix in held)]
                levels = tuple(level for level in GRANTABLE_LEVELS if LEVEL_RANK[level] >= need)
                async with _viewed(storage, Authority.of(Principal(f"u{number}")), rung) as (session, view):
                    statements: list[tuple[Any, list[str]]] = []
                    row_filter = view.row_predicate()
                    if row_filter is not None:
                        statements.append((select(entry.c.path).where(row_filter[0]), granted))
                    read = GrantsRead(tables.grants, tables.principal_closure, f"u{number}", levels)
                    if env_var is not None:
                        predicate, _ = row_visible(entry, NO_PIECES, (), NO_PIECES, need, host.profile, read=read)
                        statements.append((select(entry.c.path).where(predicate), granted))
                    for scope in SCOPES:
                        beneath = [p for p in granted if scope is None or (p != scope and covers(scope, p))]
                        sets = [view.entries(scope)]
                        if env_var is not None:
                            sets.append(visible_entries_through(entry, read, NO_PIECES, need, host.profile, scope))
                            read_through += 1
                        for visible in sets:
                            if visible is not None:
                                joined = select(entry.c.path).join(visible, visible.c.entry_id == entry.c.entry_id)
                                statements.append((joined, beneath))
                                checked += 1
                    for stmt, expected in statements:
                        assert await _paths(session, stmt) == expected, (name, rung, str(stmt)[:200])
        assert checked >= len(cases) * len(READ_RUNGS) * len(SCOPES) // 2
        assert read_through == (0 if env_var is None else len(cases) * len(READ_RUNGS) * len(SCOPES))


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
    judged beside the rows of the others. On a server every caller of one subject is made to read its grants,
    whatever it holds; on SQLite every caller is sent its pieces. Its filter and its visible set, under each
    scope, must name exactly the paths the oracle admits.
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
        # No world's root row is the mount's, so no caller holds the whole mount: a server reads for every one.
        views = PLACED * len(USERS) * len(GRANTABLE_LEVELS)
        assert (reading, sent) == ((0, views) if env_var is None else (views, 0))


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
        assert at_rest == _taken(env_var, {("list", True), ("read", True), ("read_write", False)})

        await _hold_posture(storage, "/open", "read")
        widened = await _restated(storage, callers)
        assert widened == _taken(env_var, {("list", True), ("read", True), ("read_write", False)})

        await _hold_posture(storage, "/big", "list")
        past_the_limit = await _restated(storage, callers)
        assert past_the_limit == _taken(env_var, {("list", False), ("read", True), ("read_write", False)})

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
            reads = view_for(plain, "read", host, ann, stamps=False).grants_read is not None
            assert reads == (env_var is not None)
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
    verb answers once reading her grants and once sent her pieces, and the two answers are the same, in no
    more statements. The statements that read are counted, so the first answer is known to come from them.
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
            assert len(reads) >= 8 if env_var is not None else reads == [], (step, len(reads))
            with monkeypatch.context() as patched, _sent(storage) as bound:
                patched.setattr(rights_module, "SENT_RANGES", 1_000_000)
                patched.setattr(Visibility, "listing_read", lambda self, directory: None)
                reads.clear()
                sent = await _answers(storage, ann)
                assert reads == [], step
            differing = [key for key in sent if reading[key] != sent[key]]
            assert differing == [], (step, differing[0], reading[differing[0]], sent[differing[0]])
            # A call that reads the grants issues no statement the same call sent its pieces does not.
            assert len(read_through) <= len(bound), step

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


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_search_scores_the_same_restating_a_seal_a_session_folder_and_a_posture_in_flight_as_sent_them(
    env_var: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the lexical read of a caller whose statement restates its spans from the grants.

    ann searches the index's base epoch through no session and through one of her own, with ``/tmp`` sealed,
    then with a posture change on ``/open`` held before its labels are rewritten, then with one file of the
    epoch rewritten after it was built, and once the labels are rewritten. At each step her ranked rows and
    their scores, under the whole index's statistics, are the ones the same search sent her pieces answers,
    and the first answer came from the statement that restates her spans.
    """
    async with _engine_leg(env_var) as storage:
        storage.keep_session_folders()
        folder = "/tmp/ann/s1"
        files = [f"/docs/d{n:02d}/f.txt" for n in range(12)] + ["/open/o1.txt", "/open/sub/o2.txt"]
        files += ["/tmp0/z.txt", "/tmp/bob/s9/y.txt", f"{folder}/t.txt", f"{folder}/deep/u.txt", "/tmp/ann/s2/x.txt"]
        await _write(storage, files)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for n in range(10):
            await _grant(storage, "ann", f"/docs/d{n:02d}", "read")
        await _grant(storage, "ann", "/tmp/ann", "read")
        await _grant(storage, "ann", "/open/sub", "list")
        assert (await storage.rebuild()).success is True
        ann = Authority.of(Principal("ann"))

        async def same(step: str) -> None:
            for who in (ann, ann.in_session(folder)):
                with _sent(storage) as read_through:
                    reading = await _ranked(storage, who)
                assert any("AS restated" in sql for sql, _ in read_through), (step, who.session_folder)
                with monkeypatch.context() as patched, _sent(storage) as bound:
                    patched.setattr(rights_module, "SENT_RANGES", 1_000_000)
                    pieces = await _ranked(storage, who)
                assert not any("AS restated" in sql for sql, _ in bound), step
                assert reading == pieces, (step, who.session_folder)

        await same("at rest")
        await _hold_posture(storage, "/open", "read")
        await same("a posture in flight")
        rewritten = Entry(path=Path("/docs/d01/f.txt"), content="needle needle rewritten")
        assert (await storage.write(entries=[rewritten], authority=SYSTEM)).success is True
        assert (await storage.refresh()).success is True
        await same("a file of the epoch rewritten")
        await _finish_relabels(storage)
        await same("the labels rewritten")


# ---------------------------------------------------------------------------
# What a reading call is sent, and what the engine does for it
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_reading_call_sends_the_same_statements_and_values_whatever_the_caller_holds(env_var: str) -> None:
    """Guards a statement whose text or bound values grow with the rows a caller holds.

    Three callers hold 9, 250 and 10,000 rows, the first nine of each on the same live directories, so each
    sees the same files. Every statement of every read verb, and every value bound to it, is the same for the
    three once the caller's own name is set aside. Nine rows is the fewest that are read and not sent. A
    listing is left out: its road check is sent the prefixes a caller holds.
    """
    async with _engine_leg(env_var, embedder=HashEmbeddingProvider(16)) as storage:
        callers = await _seed_holdings(storage)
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
async def test_sqlite_is_sent_a_callers_pieces_and_reads_no_grant_outside_the_resolver() -> None:
    """Guards a SQLite statement that reads a caller's grants itself, where being sent them costs it fewer steps.

    Nothing crosses a network on SQLite, so the pieces a statement is sent cost it nothing and a read of the
    grants costs it steps on every candidate. Callers of 9, 250 and 10,000 rows take the statements that are
    sent their pieces: once the rights are resolved, no statement of a read verb names the closure and none
    reads the grants beside the entries, the pieces ride as bound values, and the three send the same text.
    """
    async with _engine_leg(None, embedder=HashEmbeddingProvider(16)) as storage:
        callers = await _seed_holdings(storage)
        texts: dict[str, list[str]] = {}
        for caller in callers:
            who = Authority.of(Principal(caller))
            await _read_verbs(storage, who)
            with _sent(storage) as seen:
                await _read_verbs(storage, who)
            texts[caller] = [sql for sql, _ in seen]
            assert [sql for sql in texts[caller] if "vfs_principal_closure" in sql] == [], caller
            # The reach reads everyone's posture rows beside the entries, and never one of the caller's rows.
            beside = [params for sql, params in seen if "vfs_grants" in sql and "vfs_entries" in sql]
            assert all(caller not in repr(params) for params in beside), caller
            assert sum("json_each" in sql for sql in texts[caller]) >= 2, caller
            for rung in READ_RUNGS:
                async with _viewed(storage, who, rung) as (_, view):
                    assert view.grants_read is None, (caller, rung)
        assert texts[callers[1]] == texts[callers[0]] and texts[callers[2]] == texts[callers[0]]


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
        assert before == sorted(files) and bool(reads) == (env_var is not None)

        async def revoke() -> None:
            revoked = await storage.revoke(path=Path("/shares/s05"), principal="ann", authority=SYSTEM)
            assert revoked.success is True, revoked.errors

        with installed(f"{verb}:after-pointer-read", clearing(f"{verb}:after-pointer-read", revoke)):
            raced = await call()
        after = await call()
        assert raced == before
        assert after == [path for path in before if not path.startswith("/shares/s05/")]


# ---------------------------------------------------------------------------
# A listing's roads, settled in the statement that reads the children
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("layout", [BASE, SIBLINGS], ids=["base", "siblings"])
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_listing_names_the_children_and_the_roads_the_pointwise_oracle_names(
    env_var: str | None, layout: Layout
) -> None:
    """Guards a listing that shows a hidden directory no row leads through, or drops one a row does.

    Random worlds share one mount, each beneath its own directory, with every everyone level, owners of
    their own, of others and of nobody, and in one layout names whose bytes sort around ``/``. A third of
    them lose a directory and what lies beneath it and a third a file: the rows stay as trash, and a grant
    there names no live path. Every caller lists every live directory of its world and the mount's root.
    On a server a listing in a world that lost nothing sends no statement after the one that reads the
    children: only a trashed row standing first beneath a hidden directory leaves its road to a later one.
    In one world in four, some of each kind, every directory is listed again two rows a page, which names
    the same children in the same order.
    """
    rng = random.Random(1717)
    worlds = {f"/w{n:02d}": _placed(random_world(rng, layout), f"/w{n:02d}", f"w{n:02d}") for n in range(PLACED)}
    async with _engine_leg(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        await _replay(storage, worlds.values())
        live = {top: {top, *(top + path for path in layout.paths)} for top in worlds}
        folders = {top: {top, *(top + path for path in layout.directories)} for top in worlds}
        for number, top in enumerate(worlds):
            lost = (None, rng.choice(layout.directories), rng.choice(layout.files))[number % 3]
            if lost is not None:
                assert (await storage.delete(path=Path(top + lost), authority=SYSTEM)).success is True
                live[top] = {path for path in live[top] if not covers(top + lost, path)}
        listings = settled = 0
        for number, (top, world) in enumerate(worlds.items()):
            for user in USERS:
                subject = f"{top[1:]}{user}"
                who = Authority.of(Principal(subject))
                for directory in sorted(folders[top] & live[top]):
                    expected = _listing_of(world, subject, live[top], folders[top], directory)
                    with _sent(storage) as sent:
                        listed = await storage.ls(path=Path(directory), authority=who)
                    context = (world.grants, world.member_of, world.owners, subject, directory)
                    if expected is None:
                        assert listed.success is False, context
                        continue
                    assert [(str(row.path), row.populated == LIST_FIELDS) for row in listed.rows] == expected, context
                    listings += 1
                    if env_var is not None and number % 3 == 0:
                        assert _sent_after_the_children(sent) == 0, context
                        settled += len(_listing_statements(sent))
                    if number % 4 == 0:
                        paged = await _pages(storage, directory, who, limit=2)
                        named = [(str(row.path), row.populated == LIST_FIELDS) for row in paged.rows]
                        assert named == expected, context
                        assert paged.road_checks == 0 or env_var is None or number % 3 != 0, context
            # The mount's root holds every world: a caller sees its own top and the tops everyone may list.
            subject = f"{top[1:]}{USERS[0]}"
            shown = await storage.ls(path=Path("/"), authority=Authority.of(Principal(subject)))
            everything = set().union(*live.values())
            mount = GrantWorld(grants=[row for w in worlds.values() for row in w.grants], member_of=world.member_of)
            mount.grants.append(GrantRow(EVERYONE_NAME, "/", "none"))
            mount.owners = {path: owner for w in worlds.values() for path, owner in w.owners.items()}
            tops = _listing_of(mount, subject, {"/", *everything}, {"/", *set().union(*folders.values())}, "/")
            assert [(str(row.path), row.populated == LIST_FIELDS) for row in shown.rows] == tops, (subject, top)
            if number % 4 == 0:
                paged = await _pages(storage, "/", Authority.of(Principal(subject)), limit=5)
                assert [(str(row.path), row.populated == LIST_FIELDS) for row in paged.rows] == tops, (subject, top)
        assert listings > PLACED and (settled > PLACED // 3) == (env_var is not None)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_listing_settles_each_kind_of_road_and_each_kind_of_dead_end(env_var: str | None) -> None:
    """Guards the three sources of a road, each beside the dead end that looks like it.

    A grant the caller or one of its groups holds on a live path beneath the child, against a grant on a
    path that is trash; a row the caller owns, against another's, nobody's and a trashed one; a row at each
    everyone level, against none; and each beneath a name whose sibling differs by a trailing ``0`` or by a
    byte below ``/``. A directory with many children the walks would find and few hidden ones is listed the
    same: the walks stop at the number hidden and each directory past them is probed alone. Where a trashed
    row stands first beneath such a directory the probe settles nothing, and that directory alone is left
    to a later statement. Each directory lists the same a page at a time, at one row a page, at four and at
    more than it holds, and under a row ceiling as far as the ceiling: every read of the children settles
    the roads of the rows it read, a page that starts past the first child included.
    """
    async with _engine_leg(env_var) as storage:
        roads = await _seed_roads(storage)
        ann = Authority.of(Principal("ann"))
        for directory, expected in roads.items():
            with _sent(storage) as sent:
                listed = await storage.ls(path=Path(directory), authority=ann)
            assert listed.success is True, listed.errors
            assert [(row.path.name, row.populated == LIST_FIELDS) for row in listed.rows] == expected, directory
            if env_var is not None:
                assert (_sent_after_the_children(sent) == 0) == (directory != UNSETTLED), directory
                assert len(_listing_statements(sent)) == 1, directory
            for limit in (1, 4, 100):
                paged = await _pages(storage, directory, ann, limit=limit)
                names = [(row.path.name, row.populated == LIST_FIELDS) for row in paged.rows]
                assert names == expected, (directory, limit)
                if env_var is not None:
                    # A short page walks few steps, so a trashed row standing first is met more often than whole.
                    assert paged.road_checks == 0 or directory in TRASH_BENEATH, (directory, limit)
                    assert _listing_statements(paged.reads) == paged.reads, (directory, limit)
            with row_ceiling(2), _sent(storage) as sent:
                capped = await storage.ls(path=Path(directory), authority=ann)
            assert [(row.path.name, row.populated == LIST_FIELDS) for row in capped.rows] == expected[:2], directory
            if env_var is not None:
                assert _sent_after_the_children(sent) == 0 or directory == UNSETTLED, directory
                assert len(_listing_statements(sent)) == len(_children_reads(sent)), directory
            # Seventy dead ends sort before the first road: a ceiling of two reads past the first sixty-four.
            assert len(_children_reads(sent)) == (2 if directory == "/wide" else 1), directory


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_walk_stopped_inside_a_later_siblings_subtree_leaves_the_hidden_child_before_it_unsettled(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a hidden child taken as settled because its own path sorts before the point a walk stopped.

    Everything beneath ``a`` sorts after its siblings ``a!``, ``a-`` and ``a.b`` and all beneath them,
    since each of those bytes sorts below ``/``. Here the siblings use up a walk's steps, the owner's in
    one pair of directories and the levels' in the other, and the walk stops among them before it reaches
    anything beneath ``a``: a hidden child is settled by that walk only once its whole subtree lies before
    the stop. Each directory lists, whole and at one, two and seven rows a page, as it does when the
    listing reads no grants and asks the road check for every hidden child.
    """
    async with _engine_leg(env_var) as storage:
        expected = await _seed_interleaved(storage)
        ann = Authority.of(Principal("ann"))
        for directory, names in expected.items():
            with monkeypatch.context() as patched:
                patched.setattr(Visibility, "listing_read", lambda self, directory: None)
                bound = await storage.ls(path=Path(directory), authority=ann)
            oracle = [(str(row.path), row.populated == LIST_FIELDS) for row in bound.rows]
            assert [path.rsplit("/", 1)[1] for path, _ in oracle] == names, directory
            with _sent(storage) as sent:
                listed = await storage.ls(path=Path(directory), authority=ann)
            assert [(str(row.path), row.populated == LIST_FIELDS) for row in listed.rows] == oracle, directory
            assert len(_listing_statements(sent)) == (env_var is not None), directory
            for limit in (1, 2, 7):
                paged = await _pages(storage, directory, ann, limit=limit)
                assert [(str(row.path), row.populated == LIST_FIELDS) for row in paged.rows] == oracle, limit


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_listing_leaves_a_road_the_rows_do_not_decide_to_the_resolved_rights(
    env_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a road settled from the rows where a seal, a joined folder or a posture in flight overrules them.

    ann owns a row inside the sealed ``/tmp``, which the rows alone would make a road. A posture change that
    opens ``/top/open`` is held before its labels are rewritten, so the rows show no road through ``/top``
    and the rights do; one that closes ``/low/pub`` is held the same way, so the rows show a road through
    ``/low`` and the rights none. At each step the root lists the same for ann, in a session of hers and in
    none, as it does when the listing is sent her pieces, and by name as the rights at that step say.
    """
    async with _engine_leg(env_var) as storage:
        storage.keep_session_folders()
        folder = "/tmp/ann/s1"
        owned = {"/tmp/bob/s9/hers.txt": "ann", "/plain/own/hers.txt": "ann"}
        files = ["/top/open/f.txt", "/low/pub/f.txt", f"{folder}/t.txt", "/shown/f.txt", "/dead/end/f.txt"]
        await _write(storage, [*files, *owned], owners=owned)
        for path, level in (("/", "none"), ("/shown", "list"), ("/low/pub", "read")):
            assert (await storage.set_posture(path=Path(path), posture=level, authority=SYSTEM)).success is True
        ann = Authority.of(Principal("ann"))

        async def listed(expected: set[str]) -> None:
            for who in (ann, ann.in_session(folder)):
                with _sent(storage) as sent:
                    reading = await storage.ls(path=Path("/"), authority=who)
                assert bool(_listing_statements(sent)) == (env_var is not None)
                with monkeypatch.context() as patched:
                    patched.setattr(Visibility, "listing_read", lambda self, directory: None)
                    bound = await storage.ls(path=Path("/"), authority=who)
                names = [(row.path.name, row.populated == LIST_FIELDS) for row in reading.rows]
                assert names == [(row.path.name, row.populated == LIST_FIELDS) for row in bound.rows]
                assert {name for name, _ in names} - {"tmp"} == expected, who

        await listed({"low", "plain", "shown"})
        await _hold_posture(storage, "/top/open", "read")
        await _hold_posture(storage, "/low/pub", "none")
        await listed({"top", "plain", "shown"})
        await _finish_relabels(storage)
        await listed({"top", "plain", "shown"})
        out_of_session = await storage.ls(path=Path("/"), authority=ann)
        assert "tmp" not in {row.path.name for row in out_of_session.rows}


@pytest.mark.slow
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_postgres_settles_a_listings_roads_in_work_that_follows_the_hidden_directories(env_var: str) -> None:
    """Guards a listing whose roads cost the directory's size, the caller's rows or the planner's luck.

    The listing statements are planned with no statistics, with fresh ones and with stale ones, each for
    its values and for none. The counts are the engine's own: a directory with nothing hidden runs the
    read of its children and nothing else; the grants are read through their key once per principal; the
    walks of the owner and the level indexes stop at the number of hidden directories, however many
    children hold a row they would find; and every read of the entries is a seek of the one index its
    shape fits, the same seeks as often whatever the statistics say. A page from the first child and a
    page from the middle are held to the same, by the rows the page read. The index of names is made
    last, because the engine breaks a tie of cost by the order the indexes were made in, and SQLAlchemy
    makes a table's indexes in no fixed order. It is made before the first row, since an index made
    over rows leaves the planner a count of them on PostgreSQL 15 to 17, and the first plans want none.
    """
    async with server_storage(env_var) as storage:
        await _make_last(storage, LIVE_NAME_INDEX)
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        host = storage._host
        async with host.engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            for table in (host.tables.entry, host.tables.grants, host.tables.principal_closure):
                await conn.exec_driver_sql(f"ALTER TABLE {table.fullname} SET (autovacuum_enabled = false)")
        await _seed_roads(storage)
        await _write(storage, [f"/bulk/b{n:04d}/f.txt" for n in range(1_000)])
        await _hold(storage, [(f"u{n:04d}", f"/bulk/b{n:04d}", "read") for n in range(1_000)])
        assert await _statistics(storage) == (0, True)
        unseen = await _check_listing_plans(storage)
        await _analyze(storage)
        gathered, never = await _statistics(storage)
        assert gathered > 0 and never is False
        assert await _check_listing_plans(storage) == unseen
        # Stale: the statistics were gathered before the mount grew fourfold beside the listed directories.
        await _write(storage, [f"/grown/g{n:04d}/f.txt" for n in range(3_000)])
        await _hold(storage, [(f"v{n:04d}", f"/grown/g{n:04d}", "read") for n in range(3_000)])
        assert await _check_listing_plans(storage) == unseen


# ---------------------------------------------------------------------------
# Who reads its grants, decided on every leg, the ones with no server included
# ---------------------------------------------------------------------------


def test_a_range_engine_reads_the_grants_of_one_named_caller_of_many_ranges_and_sends_every_other_its_pieces() -> None:
    """Guards the choice of the caller whose statements read its grants, and what they are told to restate.

    The rights are compiled from rows with no storage and viewed as PostgreSQL views them. One caller
    named alone, owner by the plain rule, holding more ranges than a statement is sent, reads: at the
    levels at or above the rung, restating the sealed region, a folder joined inside it and what a
    relabel in flight widens. Sent its pieces: a caller of few ranges, of every row, of no single name
    or without the owner rule; a folder joined outside every seal; more restated ranges than a statement
    spells; and every caller on SQLite. A reading view's statements bind the caller and none of its rows.
    """
    many = [GrantRow("ann", f"/docs/d{n:02d}", "read") for n in range(SENT_RANGES + 1)]
    reading = _view_of(many).grants_read
    assert reading is not None and reading.levels == ("read", "add", "contribute", "read_write")
    assert (reading.subject, reading.widened, reading.sealed, reading.joined) == (
        "ann",
        NO_PIECES,
        NO_PIECES,
        NO_PIECES,
    )
    at_list = _view_of(many, rung="list").grants_read
    assert at_list is not None and at_list.levels == GRANTABLE_LEVELS
    sent = [_view_of(many[:-1]), _view_of([*many, GrantRow("ann", "/", "read")]), _view_of(many, subject=None)]
    sent += [_view_of(many, owner_floor=False), _view_of(many, profile=SQLITE)]
    sent += [_view_of(many, restated=lambda rights: rights.through("/docs/d03"))]
    sent += [_view_of(many, restated=lambda rights: _sealed(rights, [f"/t{n}" for n in range(SENT_RANGES + 1)]))]
    assert [view.grants_read for view in sent] == [None] * len(sent)
    in_session = _view_of(many, restated=lambda rights: rights.sealed_at("/tmp").through("/tmp/ann/s1")).grants_read
    assert in_session is not None and in_session.sealed == Pieces(("/tmp",), (("/tmp/", "/tmp0"),))
    assert in_session.joined == Pieces(("/tmp/ann/s1",), (("/tmp/ann/s1/", "/tmp/ann/s10"),))
    opened = [GrantRow(EVERYONE_NAME, "/", "none"), GrantRow(EVERYONE_NAME, "/open", "read")]
    in_flight = _view_of([*many, *opened], pending=("/open",)).grants_read
    assert in_flight is not None and in_flight.widened == Pieces(("/open",), (("/open/", "/open0"),))
    view = _view_of(many)
    visible, row_filter = view.entries("/docs"), view.row_predicate()
    assert visible is not None and row_filter is not None
    scoped = select(visible.c.entry_id).compile(dialect=postgresql.dialect())
    assert "vfs_principal_closure" in str(scoped)
    assert [value for value in scoped.params.values() if isinstance(value, list)] == [["/docs", "/"]]
    assert {value for value in scoped.params.values() if not isinstance(value, list)} == {2, "ann", "/docs/", "/docs0"}
    filtered = select(TABLES.entry.c.path).where(row_filter[0]).compile(dialect=postgresql.dialect())
    assert "vfs_principal_closure" in str(filtered) and len(filtered.params) == row_filter[1]
    assert set(filtered.params.values()) == {2, "ann"}


def test_a_reading_callers_lexical_statement_seeks_the_spans_it_restates_and_is_sent_none_of_them() -> None:
    """Guards the lexical read of a caller whose grants its statement reads: what it seeks, and what rides in.

    The rows' covers and what a relabel in flight widens, less the sealed region, and then a folder joined
    inside it, are one multirange of the type the mount's schema holds, restated once exactly, each path sought
    at its own entry and each range at its first and its last; and once as hulls, each sought at the stale rows
    inside it, however many deltas are live. None of
    ann's prefixes is sent, an entry is read only where a stale row names it, and her own files are read beside
    the spans and never twice. A caller sent its pieces reads no grant and restates nothing.
    """
    many = [GrantRow("ann", f"/docs/d{n:02d}", "read") for n in range(SENT_RANGES + 1)]
    opened = [GrantRow(EVERYONE_NAME, "/", "none"), GrantRow(EVERYONE_NAME, "/open", "read")]
    in_session = _view_of(
        [*many, *opened], pending=("/open",), restated=lambda rights: rights.sealed_at("/tmp").through("/tmp/ann/s1")
    )
    read = in_session.grants_read
    assert read is not None and read.widened.points and read.sealed.points and read.joined.points
    mount = build_vfs_tables(schema="mount")
    in_mount = Visibility(in_session.resolution, "read", mount, POSTGRESQL, 900, 900, owner="ann")
    for tables, view, owner in ((TABLES, in_session, ""), (mount, in_mount, "mount.")):
        compiled = lexical_module._reach_stmt(tables, POSTGRESQL, (1,), view).compile(dialect=postgresql.dialect())
        text, values = str(compiled), list(compiled.params.values())
        # Twice, hulls and exact pieces: the empty multirange a caller of no rows starts from, then the three.
        assert text.count(f"{owner}vfs_path_multirange(") == 8
        assert "AS restated(r))" in text and "AS exact(r))" in text
        # The stale rows sought from the hulls; the base's numbers from the exact pieces, a path or a range.
        assert text.count("FROM spans JOIN LATERAL") == 1 and text.count(f"FROM {owner}vfs_lex_drift") == 1
        assert "lower(exact.r) = upper(exact.r)) AS exact_points JOIN LATERAL" in text
        assert "lower(exact.r) != upper(exact.r)) AS exact_ranged JOIN LATERAL" in text
        assert (
            text.count(f") - {owner}vfs_path_multirange(") == 2 and text.count(f") + {owner}vfs_path_multirange(") == 4
        )
        assert text.count("lower_inc(spans.r)") == 1 and text.count("upper_inc(spans.r)") == 1
        assert text.count("lower_inc(exact_ranged.r)") == 2 and text.count("upper_inc(exact_ranged.r)") == 2
        assert f"FROM {owner}vfs_principal_closure" in text
        assert not any("/docs/d" in str(value) for value in values), values
        assert "/tmp/ann/s1/" in values and "/open/" in values and "/tmp/" in values
        on_stale = f"WHERE {owner}vfs_entries.entry_id = read_stale.stale_id"
        assert text.count(f"FROM {owner}vfs_entries") == 1 and text.count(on_stale) == 1
        beside = lexical_module._beside_spans_stmt(tables, POSTGRESQL, (1,), view, Pieces((), ()))
        assert beside is not None
        owned = beside.compile(dialect=postgresql.dialect())
        assert f"FROM {owner}vfs_principal_closure" in str(owned) and "owner_id" in str(owned)
        assert not any("/docs/d" in str(value) for value in owned.params.values())
        # With a delta live, the spans are sought no more: the stale rows lead to the delta's numbers.
        delta = lexical_module._reach_stmt(tables, POSTGRESQL, (1, 2), view).compile(dialect=postgresql.dialect())
        assert str(delta).count("FROM spans JOIN LATERAL") == 1 and str(delta).count(f"FROM {owner}vfs_lex_drift") == 1
    sent = _view_of(many[:-1])
    assert sent.grants_read is None
    text = str(lexical_module._reach_stmt(TABLES, POSTGRESQL, (1,), sent).compile(dialect=postgresql.dialect()))
    assert "restated" not in text and "vfs_principal_closure" not in text


async def test_a_statement_that_reads_the_grants_is_told_of_the_callers_home() -> None:
    """Guards a home, which no stored row holds, left out of the statement that reads the stored rows.

    Resolved over a real store and viewed as PostgreSQL views it: the stored rows' covers and what the view
    says is widened are the caller's own spans, and a listing's verdict at the home and above it is not taken
    from the rows alone. The home is named at every rung a read verb fetches at.
    """
    async with _engine_leg(None) as storage:
        storage.keep_homes()
        held = [f"/docs/d{n:02d}" for n in range(SENT_RANGES + 1)]
        await _write(storage, [*(f"{prefix}/f.txt" for prefix in held), "/home/ann/kept.txt"])
        await _hold(storage, [("ann", prefix, "read_write") for prefix in held])
        host = storage._host
        async with host.session_factory() as session:
            resolution = await resolve_authority(
                session,
                host.tables,
                host.profile,
                host.membership_budget,
                Authority.of(Principal("ann")),
                None,
                keeps_homes=True,
            )
    assert isinstance(resolution, rights_module.Resolution)
    for rung in READ_RUNGS:
        view = Visibility(resolution, rung, TABLES, POSTGRESQL, 900, 900, owner="ann")
        read = view.grants_read
        assert read is not None and read.widened == Pieces(("/home/ann",), (("/home/ann/", "/home/ann0"),)), rung
        assert union(cover_all(held), resolution.at(rung).widened) == resolution.at(rung).spans
        assert resolution.at(rung).judged_by_rows(["/docs", "/home", "/home/ann", "/other"]) == {"/docs", "/other"}


def test_an_enumerating_statement_told_of_a_home_reads_the_grants_once() -> None:
    """Guards a leg for the widened pieces that reads the caller's grants again to leave out what they cover."""
    read = GrantsRead(TABLES.grants, TABLES.principal_closure, "ann", ("read",))
    home = Pieces(("/home/ann",), (("/home/ann/", "/home/ann0"),))
    for told in (read, read._replace(widened=home)):
        for scope in (None, "/home"):
            visible = visible_entries_through(TABLES.entry, told, NO_PIECES, LEVEL_RANK["read"], POSTGRESQL, scope)
            sql = str(select(visible.c.entry_id).compile(dialect=postgresql.dialect()))
            assert sql.count("range_agg(") == 2, (scope, sql)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_caller_of_many_grants_keeps_its_home_in_every_read_as_it_leaves_and_joins_a_group(
    env_var: str | None,
) -> None:
    """Guards a home missing from the statements that read the grants, and a membership removal that takes it along.

    ann holds more rows than a statement is sent, and the files in ann's home are nobody's: only the home, which
    no row of the grants holds, admits them. A server's reads go through the grants, and every read names the
    home's files, and what the group gives while ann is in it, before a rebuild and after.
    """
    async with _engine_leg(env_var) as storage:
        storage.keep_homes()
        storage.keep_tools()
        held = [f"/docs/d{n:02d}" for n in range(SENT_RANGES + 1)]
        homes = ["/home/ann/deep/k.txt", "/home/ann/kept.txt"]
        await _write(storage, [*(f"{prefix}/f.txt" for prefix in held), *homes, "/home/bob/b.txt", "/team/t.txt"])
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for prefix in held:
            await _grant(storage, "ann", prefix, "read")
        await _grant(storage, "group:team", "/team", "read")
        ann = Authority.of(Principal("ann"))
        reads = _reading_statements(storage)

        async def shown(team: bool, step: str) -> None:
            await storage.stat(path=Path("/"), authority=ann)
            reads.clear()
            files = sorted([*(f"{prefix}/f.txt" for prefix in held), *homes, *(["/team/t.txt"] if team else [])])
            globbed = await storage.glob(patterns=("/**/*.txt",), authority=ann)
            assert sorted(str(row.path) for row in globbed.rows) == files, step
            grepped = await storage.grep(pattern="needle", authority=ann)
            assert sorted({str(row.path) for row in grepped.rows}) == files, step
            searched = await storage.search(query="needle", limit=50, authority=ann)
            assert sorted({str(row.path) for row in searched.rows}) == files, step
            top = ["/docs", "/home", *(["/team"] if team else [])]
            for directory, names in {
                "/": top,
                "/home": ["/home/ann"],
                "/home/ann": ["/home/ann/deep", "/home/ann/kept.txt"],
            }.items():
                listed = await storage.ls(path=Path(directory), authority=ann)
                assert sorted(str(row.path) for row in listed.rows) == names, (step, directory)
            assert (len(reads) >= 3) == (env_var is not None), (step, len(reads))

        await shown(False, "in no group")
        await _add(storage, "group:team", "ann")
        await shown(True, "in the group")
        assert (await storage.rebuild()).success is True
        await shown(True, "after a rebuild")
        assert (await storage.remove_member(group="group:team", member="ann", authority=SYSTEM)).success is True
        await shown(False, "out of the group")
        await _add(storage, "group:team", "ann")
        await shown(True, "in the group again")


def test_a_listing_settles_its_roads_for_one_named_caller_wherever_its_grants_leave_a_child_hidden() -> None:
    """Guards the choice of the listing that settles its roads in the statement that reads the children.

    One named caller who owns by the plain rule, on PostgreSQL, however few grants it holds and whatever
    the rung of the view, is given the read for a directory its grants do not cover whole. It is told the
    caller and every level a row is named at, and no piece: the listing judges the pieces afterwards. No
    read where its grants cover the directory and all beneath it, for a caller that derives no road, of
    every row, of no single name or without the owner rule, and on SQLite, which keeps the road check.
    """
    many = [GrantRow("ann", f"/docs/d{n:02d}", "read") for n in range(SENT_RANGES + 1)]
    for view in (_view_of(many), _view_of(many[:1], rung="list"), _view_of(many, rung="read_write")):
        for directory in ("/", "/docs", "/other", "/other/deep"):
            read = view.listing_read(directory)
            assert read is not None and (read.subject, read.levels) == ("ann", GRANTABLE_LEVELS), directory
            assert (read.widened, read.sealed, read.joined) == (NO_PIECES, NO_PIECES, NO_PIECES)
        assert [view.listing_read(directory) for directory in ("/docs/d00", "/docs/d00/deep")] == [None, None]
    without = [
        _view_of(many, road=False),
        _view_of([*many, GrantRow("ann", "/", "list")]),
        _view_of(many, subject=None),
    ]
    without += [_view_of(many, owner_floor=False), _view_of(many, profile=SQLITE)]
    assert [view.listing_read("/") for view in without] == [None] * len(without)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _view_of(
    rows: Sequence[GrantRow],
    *,
    rung: GrantLevel = "read",
    profile: DialectProfile = POSTGRESQL,
    subject: str | None = "ann",
    owner_floor: bool = True,
    pending: Sequence[str] = (),
    road: bool = True,
    restated: Callable[[Resolution], Resolution] = lambda rights: rights,
) -> Visibility:
    """The view at *rung* of ann's rights compiled from *rows* with no storage, as *profile* views them."""
    closures = {"ann": frozenset({"group:g"})}
    compiled = Resolution.compile(closures, rows, owner_floor=owner_floor, pending=pending, subject=subject)
    return Visibility(restated(compiled), rung, TABLES, profile, 900, 900, road=road, owner="ann")


def _sealed(rights: Resolution, prefixes: Sequence[str]) -> Resolution:
    """*rights* with each of *prefixes* sealed in turn."""
    for prefix in prefixes:
        rights = rights.sealed_at(prefix)
    return rights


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


async def _ranked(storage: DatabaseStorage, who: Authority) -> list[tuple[str, float]]:
    """What a lexical search of the shared word ranks for *who*: each path with its score."""
    ranked = await storage.search(query="needle", limit=50, authority=who)
    assert ranked.success is True and ranked.rows, ranked.errors
    return [(str(row.path), round(float(row.score or 0), 9)) for row in ranked.rows]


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


def _taken(env_var: str | None, on_a_server: set[tuple[str, bool]]) -> set[tuple[str, bool]]:
    """Which rungs read the grants: *on_a_server* as written, and none of them on SQLite."""
    return on_a_server if env_var is not None else {(rung, False) for rung, _ in on_a_server}


async def _seed_holdings(storage: DatabaseStorage) -> list[str]:
    """Shared, hidden and public files, indexed, and one caller per size of :data:`HOLDINGS`; the callers' names.

    Each caller holds the first rows of the largest, so the first nine of each lie on the same live directories.
    """
    files = {f"/shares/s{n:05d}/doc.txt": f"needle shared words {n}" for n in range(HOLDINGS[0])}
    files |= {"/hidden/h.txt": "needle hidden words", "/pub/p.txt": "needle public words"}
    await _write(storage, files)
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success is True
    assert (await storage.rebuild()).success is True
    callers = [f"c{held:05d}" for held in HOLDINGS]
    held = dict(zip(callers, HOLDINGS, strict=True))
    await _hold(storage, [(c, f"/shares/s{n:05d}", "read") for c in callers for n in range(held[c])])
    return callers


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


async def _make_last(storage: DatabaseStorage, name: str) -> None:
    """Make an untouched storage's tables, then its index *name* again, so it is the newest and counts no row."""
    schema = storage._host.tables.entry.schema
    spelled = text("SELECT indexdef FROM pg_indexes WHERE schemaname = :schema AND indexname = :name")
    async with storage._host.engine.begin() as conn:
        await conn.run_sync(storage._host.tables.metadata.create_all, checkfirst=True)
        made = (await conn.execute(spelled.bindparams(schema=schema, name=name))).scalar_one()
        await conn.exec_driver_sql(f'DROP INDEX "{schema}"."{name}"')
        await conn.exec_driver_sql(made)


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
            _read_once(beneath, arms=2, points=3)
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
    values = [compiled.params[name] for name in compiled.positiontup]
    return await _explained(conn, str(compiled), values, generic=generic)


def _literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, str | UUID):
        return "'" + str(value).replace("'", "''") + "'"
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


def _read_once(plan: dict[str, Any], *, arms: int, principals: int = PRINCIPALS, points: int = 0) -> int:
    """Assert *plan* reads the grants once per principal through their key; the blocks that read took.

    Every node on the grants or the closure sits in a part of the plan evaluated once, before any candidate.
    The grants are never scanned whole and the closure is read once: each principal reads one range of the
    key, and under a scope one point of it for each of the *points* the scope and its ancestors make.
    Nothing is evaluated per candidate row, and nothing spills to disk. Which scan of the key the planner
    picks is its own: an index scan, or a bitmap heap scan over a bitmap index scan of it.
    """
    found = list(_nodes(plan))
    once = [node for node, _ in found if node.get("Parent Relationship") == "InitPlan"]
    per_row = [node for node, above in found if str(node.get("Subplan Name", "")).startswith("SubPlan")]
    assert all(any(up in once for up in above) for node, above in found if node in per_row)
    assert sum(node.get("Temp Written Blocks", 0) + node.get("Temp Read Blocks", 0) for node, _ in found) == 0
    loops: list[int] = []
    closure = 0
    for node, above in found:
        if node.get("Relation Name") not in ("vfs_grants", "vfs_principal_closure"):
            continue
        assert any(up in once for up in (*above, node)), node["Node Type"]
        if node["Relation Name"] == "vfs_principal_closure":
            closure += 1
            assert node["Actual Loops"] == 1
            continue
        for seek in _key_reads(node):
            assert seek.get("Index Name") == "uq_vfs_grants_key", (node["Node Type"], seek["Node Type"])
            assert "principal_id" in seek["Index Cond"] and seek["Actual Loops"] == node["Actual Loops"], seek
        loops.append(node["Actual Loops"])
    assert (sorted(loops), closure) == (sorted([principals, principals * points][:arms]), 1)
    assert all(node["Actual Loops"] == 1 for node in once)
    return sum(_blocks(node) for node in once)


def _key_reads(node: dict[str, Any]) -> list[dict[str, Any]]:
    """The index reads of a plan node on a table: the node itself, or the bitmap index scans a bitmap heap scan reads.

    A sequential scan, or a bitmap heap scan over anything but bitmap index scans, reads no index here.
    """
    assert node["Node Type"] != "Seq Scan", node["Node Type"]
    if node["Node Type"] != "Bitmap Heap Scan":
        return [node]
    beneath = [inner for inner, _ in _nodes(node) if inner is not node]
    assert beneath and all(inner["Node Type"] == "Bitmap Index Scan" for inner in beneath), node
    return beneath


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


def _reading_statements(storage: DatabaseStorage) -> list[str]:
    """A list that fills with each statement that reads the entries and a caller's grants through the closure."""
    reading: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if "vfs_principal_closure" in statement and "vfs_entries" in statement:
            reading.append(statement)

    return reading


# -- Listings --


def _listing_of(
    world: GrantWorld, subject: str, live: set[str], folders: set[str], directory: str
) -> list[tuple[str, bool]] | None:
    """What *subject* is shown listing *directory*: each child's path and whether it shows bare; ``None`` when refused.

    A child shows when the subject holds ``list`` on it, bare below ``read``; a directory it does not hold
    shows bare when a live row it holds ``list`` on lies beneath it. The mount's root lists for everyone.
    """
    need = LEVEL_RANK["list"]

    def rank(path: str) -> int:
        return set_rank(world, (subject,), path)

    def road(path: str) -> bool:
        return path in folders and any(rank(other) >= need for other in live if other != path and covers(path, other))

    if directory != "/" and rank(directory) < need and not road(directory):
        return None
    children = sorted(path for path in live if path != "/" and (path.rsplit("/", 1)[0] or "/") == directory)
    shown = [(path, rank(path) < LEVEL_RANK["read"]) for path in children if rank(path) >= need]
    return sorted(shown + [(path, True) for path in children if rank(path) < need and road(path)])


def _listing_statements(sent: Sequence[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """The statements among *sent* that read a directory's children and the caller's closure together."""
    return [(sql, values) for sql, values in sent if "parent_id" in sql and "vfs_principal_closure" in sql]


def _children_reads(sent: Sequence[tuple[str, Any]]) -> list[int]:
    """The positions among *sent* of the statements that read a directory's children."""
    return [number for number, (sql, _) in enumerate(sent) if "parent_id" in sql]


def _sent_after_the_children(sent: Sequence[tuple[str, Any]]) -> int:
    """How many statements of one call follow its first read of the children and read none: its road checks."""
    reads = _children_reads(sent)
    return len(sent) - reads[0] - len(reads) if reads else 0


class _Paged(NamedTuple):
    """A listing read a page at a time: its rows, its reads of the children, and the road checks between them."""

    rows: list[Any]
    reads: list[tuple[str, Any]]
    road_checks: int


async def _pages(storage: DatabaseStorage, directory: str, who: Authority, *, limit: int) -> _Paged:
    """*who*'s listing of *directory*, read *limit* rows a page from the first page to the last."""
    paged = _Paged([], [], 0)
    after: Path | None = None
    while True:
        with _sent(storage) as sent:
            page = await storage.ls(path=Path(directory), after=after, limit=limit, authority=who)
        assert page.success is True, (directory, after, page.errors)
        assert len(page.rows) <= limit
        reads = [sent[number] for number in _children_reads(sent)]
        checks = paged.road_checks + _sent_after_the_children(sent)
        paged = _Paged([*paged.rows, *page.rows], [*paged.reads, *reads], checks)
        if page.next_after is None:
            return paged
        after = Path(page.next_after)


# The hidden children of ``/d`` that are on the road to a row ann may name, and the children shown bare.
ROADS = ("a", "b0", "both", "c0", "granted", "group", "later", "owned", *(f"lvl-{level}" for level in GRANTABLE_LEVELS))
DEAD_ENDS = ("a!", "a-b", "a.c", "a0", "b", "c", "dangling", "direct0", "foreign", "lvl-none", "nobody", "plain")
SHOWN_BARE = ("direct", "note.txt")
SHOWN_WHOLE = ("mine.txt", "pub")

# Children of ``/cap`` that hold a row both walks find, twelve against the four hidden.
CAP_SHOWN = tuple(f"s{n:02d}" for n in range(12))

# The directory whose walks stop before its five hidden children, two of them with a trashed row standing first.
UNSETTLED = "/tomb"
# The rows of a page whose plan is read.
PAGE = 6
# The directories with a trashed row beneath a hidden child, which a probe may meet first.
TRASH_BENEATH = ("/d", UNSETTLED)
TOMB_SHOWN = tuple(f"t{n:02d}" for n in range(8))


async def _seed_roads(storage: DatabaseStorage) -> dict[str, list[tuple[str, bool]]]:
    """Three directories everyone may list, each child hidden unless named shown; what ann lists in each, by name.

    ann is in ``group:g``, which is in ``group:h``. ``/d`` holds one child per kind of road and of dead end,
    a trashed row of each kind, and in ``later`` a live row of ann's behind a trashed one. ``/cap`` holds
    twelve shown children with a row of ann's beneath each, and four hidden ones: ``a`` sorts before them
    and ``x``, ``y`` and ``z`` after. ``/tomb`` holds eight shown children and five hidden after them. A
    trashed row of ann's stands first beneath ``x``, with a live one behind it, and beneath ``y`` and ``z``,
    with none; a trashed row everyone could read stands alone beneath ``w``. ``z`` holds a row everyone may
    read and ``zz`` a live row of ann's. ``/wide`` is itself hidden and on the road: seventy dead ends
    sort before the three children that hold a row of ann's.
    """
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    owned = {"/d/mine.txt": "ann", "/d/owned/deep/mine.txt": "ann", "/d/foreign/deep/theirs.txt": "bob"}
    owned |= {"/d/a/x.txt": "ann", "/d/b0/x.txt": "ann", "/d/trash/was.txt": "ann", "/d/trash/sub/was.txt": "ann"}
    owned |= {f"/cap/{name}/mine.txt": "ann" for name in (*CAP_SHOWN, "a")} | {"/cap/y/deep/mine.txt": "ann"}
    owned |= {f"/tomb/{name}/mine.txt": "ann" for name in TOMB_SHOWN} | {"/tomb/zz/m.txt": "ann"}
    owned |= {f"/tomb/{name}/a.txt": "ann" for name in "xyz"} | {"/tomb/x/b.txt": "ann"}
    owned |= {"/d/later/a.txt": "ann", "/d/later/b.txt": "ann"}
    plain = ["/d/pub/p.txt", "/d/note.txt", "/d/plain/f.txt", "/d/granted/in/f.txt", "/d/group/in/f.txt"]
    plain += ["/d/dangling/gone/f.txt", "/d/both/gone/f.txt", "/d/both/here.txt", "/d/nobody/deep/f.txt"]
    plain += ["/d/a0/f.txt", "/d/a-b/f.txt", "/d/a.c/f.txt", "/d/a!/f.txt", "/d/b/f.txt", "/d/c/f.txt"]
    plain += ["/d/c0/in/f.txt", "/d/direct/f.txt", "/d/direct0/f.txt", "/d/trash/pub/f.txt", "/d/secret.txt"]
    plain += [f"/d/lvl-{level}/pub/f.txt" for level in LEVEL_RANK]
    plain += ["/cap/x/f.txt", "/cap/z/pub/f.txt", "/tomb/w/pub/f.txt", "/tomb/y/k.txt", "/tomb/z/pub/f.txt"]
    owned |= {f"/wide/r{n}/mine.txt": "ann" for n in range(3)}
    plain += [f"/wide/h{n:02d}/f.txt" for n in range(70)]
    await _write(storage, [*plain, *owned], owners=owned)
    hidden = [f"/d/{name}" for name in (*ROADS, *DEAD_ENDS, "direct", "trash", "secret.txt")]
    hidden += [f"/cap/{name}" for name in ("a", "x", "y", "z")] + [
        f"/tomb/{name}" for name in ("w", "x", "y", "z", "zz")
    ]
    postures: list[tuple[str, GrantLevel]] = [("/d", "list"), ("/cap", "list"), ("/tomb", "list"), ("/d/pub", "read")]
    postures += [(path, "none") for path in hidden]
    postures += [(f"/d/lvl-{level}/pub", level) for level in LEVEL_RANK]
    postures += [("/d/trash/pub", "read"), ("/cap/z/pub", "read"), ("/tomb/w/pub", "read"), ("/tomb/z/pub", "read")]
    for path, level in postures:
        assert (await storage.set_posture(path=Path(path), posture=level, authority=SYSTEM)).success is True
    await _add(storage, "group:g", "ann")
    await _add(storage, "group:h", "group:g")
    await _grant(storage, "ann", "/d/granted/in", "read")
    await _grant(storage, "group:h", "/d/group/in/f.txt", "list")
    await _grant(storage, "ann", "/d/dangling/gone", "read")
    await _grant(storage, "ann", "/d/both/gone", "read")
    await _grant(storage, "group:g", "/d/both/here.txt", "read")
    await _grant(storage, "ann", "/d/c0/in", "list")
    await _grant(storage, "ann", "/d/direct", "list")
    gone = ["/d/dangling/gone", "/d/both/gone", "/d/trash/was.txt", "/d/trash/sub", "/d/trash/pub"]
    gone += ["/d/later/a.txt", "/tomb/w/pub", *(f"/tomb/{name}/a.txt" for name in "xyz")]
    for path in gone:
        assert (await storage.delete(path=Path(path), authority=SYSTEM)).success is True
    d = dict.fromkeys((*ROADS, *SHOWN_BARE), True) | dict.fromkeys(SHOWN_WHOLE, False)
    cap = dict.fromkeys(CAP_SHOWN, True) | {"a": True, "y": True, "z": True}
    tomb = dict.fromkeys((*TOMB_SHOWN, "x", "z", "zz"), True)
    listed = {"/d": sorted(d.items()), "/cap": sorted(cap.items()), UNSETTLED: sorted(tomb.items())}
    return listed | {"/cap/s00": [("mine.txt", False)], "/wide": [(f"r{n}", True) for n in range(3)]}


async def _seed_interleaved(storage: DatabaseStorage) -> dict[str, list[str]]:
    """Four directories everyone may list whose siblings' subtrees sort between a hidden child and its own.

    In ``/o1`` and ``/o2`` ann owns a row beneath each hidden road and owns the shown siblings ``a!``,
    ``a-`` and ``a.b`` (``a-!`` and ``a-.`` in ``/o2``); in ``/e1`` and ``/e2`` a directory beneath each
    hidden road and each shown sibling is open to everyone at ``read``, with a row beneath it. ``a0`` is a
    hidden dead end in each. ann holds one grant, outside them all. What ann lists in each, by name.
    """
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    owned = dict.fromkeys(("/o1/a/sub/f.txt", "/o1/a!", "/o1/a-", "/o1/a.b"), "ann")
    owned |= dict.fromkeys(("/o2/a/sub/f.txt", "/o2/a-/sub/f.txt", "/o2/a!", "/o2/a-!", "/o2/a-."), "ann")
    opened = ["/e1/a/sub", "/e1/a!", "/e1/a-", "/e1/a.b", "/e2/a/sub", "/e2/a-/sub", "/e2/a!", "/e2/a-!", "/e2/a.b"]
    dead = [f"/{top}/a0/f.txt" for top in ("o1", "o2", "e1", "e2")]
    await _write(storage, [*owned, *dead, *(f"{path}/f.txt" for path in opened), "/elsewhere/x.txt"], owners=owned)
    hidden = [f"/{top}/{name}" for top in ("o1", "o2", "e1", "e2") for name in ("a", "a0")] + ["/o2/a-", "/e2/a-"]
    postures: list[tuple[str, GrantLevel]] = [(f"/{top}", "list") for top in ("o1", "o2", "e1", "e2")]
    postures += [(path, "none") for path in hidden] + [(path, "read") for path in opened]
    for path, level in postures:
        assert (await storage.set_posture(path=Path(path), posture=level, authority=SYSTEM)).success is True
    await _grant(storage, "ann", "/elsewhere/x.txt", "read")
    return {
        "/o1": ["a", "a!", "a-", "a.b"],
        "/o2": ["a", "a!", "a-", "a-!", "a-."],
        "/e1": ["a", "a!", "a-", "a.b"],
        "/e2": ["a", "a!", "a-", "a-!", "a.b"],
    }


async def _check_listing_plans(storage: DatabaseStorage) -> list[list[tuple[str, str, int]]]:
    """Assert the plan properties of ann's listings, for their values and for none; the seeks each one made.

    The seeks are each index read of the entries and the grants with the times it ran: the work, whatever
    blocks the pages' own state made it cost.
    """
    ann = Authority.of(Principal("ann"))
    host = storage._host
    entry, grants, closure = host.tables.entry.name, host.tables.grants.name, host.tables.principal_closure.name
    walked = ("ix_vfs_entries_owner_id", "ix_vfs_entries_everyone_path")
    seeks: list[list[tuple[str, str, int]]] = []
    whole: list[tuple[str, int, Path | None, int | None]] = [("/d", len(ROADS) + len(DEAD_ENDS) + 2, None, None)]
    whole += [("/cap", 4, None, None), (UNSETTLED, 5, None, None), ("/cap/s00", 0, None, None)]
    # A page reads one row past its limit, and its walks are held to the rows it read.
    pages = [("/d", PAGE + 1, None, PAGE), ("/d", PAGE + 1, Path("/d/c"), PAGE)]
    for directory, hidden, after, limit in whole + pages:
        with _sent(storage) as sent:
            assert (await storage.ls(path=Path(directory), after=after, limit=limit, authority=ann)).success is True
        assert limit is not None or len(_listing_statements(sent)) == 1, directory
        sql, values = _listing_statements(sent)[0]
        made: list[tuple[int, list[tuple[str, str, int]]]] = []
        for generic in (False, True):
            async with host.session_factory() as session:
                plan = await _explained(await session.connection(), sql, values, generic=generic)
            ran = [node for node, _ in _nodes(plan) if node.get("Relation Name") and node["Actual Loops"] > 0]
            scans = [node["Relation Name"] for node in ran if node["Node Type"] == "Seq Scan"]
            # The closure of a caller in two groups is a table of two rows: reading it whole, once, is its seek.
            assert set(scans) <= {closure}, (directory, generic, scans)
            assert all(node["Actual Loops"] == 1 for node in ran if node["Relation Name"] == closure)
            entries = [node for node in ran if node["Relation Name"] == entry]
            held = [node for node in ran if node["Relation Name"] == grants]
            assert {node["Node Type"] for node in entries} <= {"Index Scan", "Index Only Scan"}, (directory, generic)
            if hidden == 0:
                assert [node["Index Name"] for node in entries] == [LIVE_CHILDREN_INDEX] and not held, directory
                assert not [node for node in ran if node["Relation Name"] == closure]
            else:
                fitted = {LIVE_CHILDREN_INDEX, *walked, "uq_vfs_entries_path_generation"}
                assert {node["Index Name"] for node in entries} <= fitted, (directory, generic)
                keyed = [read for node in held for read in _key_reads(node)]
                assert [read["Index Name"] for read in keyed] == ["uq_vfs_grants_key"], (directory, generic)
                assert keyed[0]["Actual Loops"] == PRINCIPALS, (directory, generic)
                for index, walks in zip(walked, (1, len(GRANTABLE_LEVELS)), strict=True):
                    steps = sum(node["Actual Loops"] for node in entries if node["Index Name"] == index)
                    # A walk's steps and then its probes: each bounded by the hidden directories, not the children.
                    assert 0 < steps <= walks * (2 * hidden + 1), (directory, generic, index, steps)
            work = sorted((node["Relation Name"], node["Index Name"], node["Actual Loops"]) for node in entries + held)
            made.append((_blocks(plan), work))
        assert made[0] == made[1], directory
        seeks.append(made[0][1])
    return seeks


async def _explained(conn: Any, sql: str, values: Sequence[Any], *, generic: bool) -> dict[str, Any]:
    """The executed plan of the sent statement *sql* as the server prepared it: for *values*, or *generic*, for none.

    The statement runs twice and the second run is the one returned, so its blocks are the statement's own
    and not the catalog pages a connection reads the first time it meets a type or an operator.
    """
    mode = "force_generic_plan" if generic else "force_custom_plan"
    await conn.exec_driver_sql(f"SET LOCAL plan_cache_mode = {mode}")
    await conn.exec_driver_sql(f"PREPARE vfs_plan_pin AS {sql}")
    try:
        arguments = f"({', '.join(_literal(value) for value in values)})" if values else ""
        explain = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) EXECUTE vfs_plan_pin{arguments}"
        await conn.exec_driver_sql(explain)
        raw = (await conn.exec_driver_sql(explain)).scalar_one()
    finally:
        await conn.exec_driver_sql("DEALLOCATE vfs_plan_pin")
    return (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]
