"""The caller's rights on each row ``ls`` and ``stat`` return: ``can_read`` and ``can_write``.

Each test runs on SQLite in memory and on Postgres (the ``postgres`` leg, deselected where its URL is
unset). The fields are judged in memory from columns the read fetches already, so a page costs the same
statements with them and without them; and each field agrees with what the gate then does: a file's
``can_write`` with an overwrite of it, a directory's with a create of a fresh name directly beneath it.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select, text

from tests.support.database_helpers import begin_as_writer
from tests.support.server_schemas import DRIVER_LEGS, ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.models import Entry, EntryRow
from vfs.paths import Path
from vfs.storage.backends.database.caller_rights import Stamping
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.labels import mark_relabel
from vfs.storage.backends.database.revision import bump_revision
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from vfs.results import Rows
    from vfs.storage.backends.database import DatabaseStorage
    from vfs.storage.grants import GrantLevel

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
ANON = Authority.anonymous()
CALLER = frozenset({"path", "kind", "executable", "can_read", "can_write"})
LEGS = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
LEVELS: tuple[GrantLevel, ...] = ("list", "read", "add", "contribute", "read_write")

# What ann is shown on a file and on a directory granted to her at each level, as (can_read, can_write).
FILE_RIGHTS = {"list": (False, False), "read": (True, False), "add": (True, False)}
FILE_RIGHTS |= {"contribute": (True, True), "read_write": (True, True)}
DIRECTORY_RIGHTS = {"list": (True, False), "read": (True, False), "add": (True, True)}
DIRECTORY_RIGHTS |= {"contribute": (True, True), "read_write": (True, True)}


@asynccontextmanager
async def _leg(env_var: str | None) -> AsyncGenerator[DatabaseStorage]:
    """A fresh storage on SQLite in memory, or on the server *env_var* names."""
    if env_var is not None:
        async with server_storage(env_var) as storage:
            yield storage
        return
    storage = InMemoryStorage()
    try:
        yield storage
    finally:
        await storage.close()


async def _world(storage: DatabaseStorage) -> None:
    """``/p`` holds a file and a directory granted to ann at each level, and a file ann wrote herself."""
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    entries = [Entry(path=Path(f"/p/f-{level}"), content="x") for level in LEVELS]
    entries += [Entry(path=Path(f"/p/d-{level}/kept"), content="x") for level in LEVELS]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    await _grant(storage, "/p", "ann", "list")
    for level in LEVELS:
        await _grant(storage, f"/p/f-{level}", "ann", level)
        await _grant(storage, f"/p/d-{level}", "ann", level)
    await _grant(storage, "/p/mine", "ann", "add")
    assert (await storage.write(entries=[Entry(path=Path("/p/mine"), content="x")], authority=ANN)).success
    await _revoke(storage, "/p/mine", "ann")
    # A directory ann made under an add grant since revoked: the owner floor never opens a create.
    await _grant(storage, "/p/d-own", "ann", "add")
    made = await storage.write(entries=[Entry(path=Path("/p/d-own/kept"), content="x")], parents=True, authority=ANN)
    assert made.success is True, made.errors
    await _revoke(storage, "/p/d-own", "ann")


async def _grant(storage: DatabaseStorage, path: str, principal: str, level: GrantLevel) -> None:
    result = await storage.grant(path=Path(path), principal=principal, level=level, authority=SYSTEM)
    assert result.success is True, result.errors


async def _revoke(storage: DatabaseStorage, path: str, principal: str) -> None:
    result = await storage.revoke(path=Path(path), principal=principal, authority=SYSTEM)
    assert result.success is True, result.errors


def _rights(result: Rows[EntryRow]) -> dict[str, tuple[bool | None, bool | None]]:
    assert result.success is True, result.errors
    return {str(row.path): (row.can_read, row.can_write) for row in result.rows}


async def _planner_settings(storage: DatabaseStorage, *, prepared: bool = False) -> str | tuple[str, ...]:
    """``reset`` where jit and plan_cache_mode hold the server's own values; else their values.

    With *prepared*, read inside a transaction after the profile's range settings, as a partial read sends them;
    that transaction commits, since a rollback would undo a session-scoped setting too and hide the leak.
    """
    host = storage._host
    async with host.session_factory() as session:
        if prepared:
            for statement in host.profile.range_settings:
                await session.execute(text(statement))
        rows = (await session.execute(_PLANNER_SETTINGS)).all()
        await (session.commit() if prepared else session.rollback())
    if all(setting == reset for _name, setting, reset in rows):
        return "reset"
    return tuple(setting for _name, setting, _reset in rows)


_PLANNER_SETTINGS = text(
    "SELECT name, setting, reset_val FROM pg_settings WHERE name IN ('jit', 'plan_cache_mode') ORDER BY name"
)


def _expected() -> dict[str, tuple[bool, bool]]:
    files = {f"/p/f-{level}": FILE_RIGHTS[level] for level in LEVELS}
    directories = {f"/p/d-{level}": DIRECTORY_RIGHTS[level] for level in LEVELS}
    return files | directories | {"/p/mine": (True, True), "/p/d-own": (True, False)}


# ---------------------------------------------------------------------------
# The fields, by rung and by caller
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", LEGS)
async def test_ls_and_stat_show_each_rung_as_the_gate_judges_it(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        await _world(storage)
        listed = await storage.ls(path=Path("/p"), columns=CALLER, authority=ANN)
        assert _rights(listed) == _expected()
        for path, pair in _expected().items():
            assert _rights(await storage.stat(path=Path(path), columns=CALLER, authority=ANN)) == {path: pair}
        # A row shown bare names both fields, as fetched and false.
        bare = next(row for row in listed.rows if str(row.path) == "/p/f-list")
        assert {"can_read", "can_write"} <= bare.populated


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_call_that_does_not_name_the_fields_has_neither(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        await _world(storage)
        for result in [
            await storage.ls(path=Path("/p"), authority=ANN),
            await storage.stat(path=Path("/p/f-read"), authority=ANN),
            await storage.ls(path=Path("/p"), columns=frozenset({"path", "kind"}), authority=ANN),
            await storage.glob(patterns=("/p/*",), columns=CALLER, authority=ANN),
            await storage.tree(path=Path("/p"), columns=CALLER, authority=ANN),
        ]:
            assert result.success is True, result.errors
            for row in result.rows:
                assert not {"can_read", "can_write"} & row.populated, row
                assert (row.can_read, row.can_write) == (None, None)


@pytest.mark.parametrize("env_var", LEGS)
async def test_the_system_actor_and_a_whole_mount_reader_are_judged_per_row(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        await _world(storage)
        everything = _rights(await storage.ls(path=Path("/p"), columns=CALLER, authority=SYSTEM))
        assert set(everything.values()) == {(True, True)}
        # bob reads the whole mount and may write one file of it.
        await _grant(storage, "/", "bob", "read")
        await _grant(storage, "/p/f-add", "bob", "contribute")
        shown = _rights(await storage.ls(path=Path("/p"), columns=CALLER, authority=BOB))
        files = {path: pair for path, pair in shown.items() if "/f-" in path or path == "/p/mine"}
        directories = {path: pair for path, pair in shown.items() if "/d-" in path}
        assert files == {path: (True, path == "/p/f-add") for path in files}
        assert set(directories.values()) == {(True, False)}


@pytest.mark.parametrize("env_var", LEGS)
async def test_anonymous_is_shown_what_the_posture_gives_everyone(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        await _world(storage)
        assert (await storage.set_posture(path=Path("/p"), posture="read", authority=SYSTEM)).success
        shown = _rights(await storage.ls(path=Path("/p"), columns=CALLER, authority=ANON))
        assert {pair for path, pair in shown.items() if "/f-" in path} == {(True, False)}
        assert {pair for path, pair in shown.items() if "/d-" in path} == {(True, False)}


# ---------------------------------------------------------------------------
# The fields agree with the gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", LEGS)
async def test_each_field_agrees_with_what_a_write_then_does(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        await _world(storage)
        shown = _rights(await storage.ls(path=Path("/p"), columns=CALLER, authority=ANN))
        for path, (_, writable) in shown.items():
            is_directory = "/d-" in path
            target = f"{path}/fresh" if is_directory else path
            wrote = await storage.write(entries=[Entry(path=Path(target), content="y")], authority=ANN)
            assert wrote.success is writable, (path, wrote.errors)
        for path, (readable, _) in shown.items():
            if "/f-" in path:
                assert (await storage.read(path=Path(path), authority=ANN)).success is readable, path


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_directory_inside_an_unfinished_lowering_shows_no_w(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="add", authority=SYSTEM)).success is True
        entries = [Entry(path=Path("/q/d/kept"), content="x")]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        await _grant(storage, "/q", "ann", "list")
        before = _rights(await storage.ls(path=Path("/q"), columns=CALLER, authority=ANN))
        assert before == {"/q/d": (True, True)}
        # Everyone's level drops to none at /, committed, and its relabel has not run: the stored
        # label still says add, and the compile's hole says it is not to be trusted.
        host = storage._host
        async with host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            revision = await bump_revision(session, host.tables)
            await session.execute(
                host.tables.grants.update()
                .where(host.tables.grants.c.principal_id == "*", host.tables.grants.c.path_prefix == "/")
                .values(level="none", revision=revision)
            )
            await mark_relabel(session, host.tables, "/", revision)
        async with host.session_factory() as session:
            labels = set((await session.execute(select(host.tables.entry.c.everyone_level))).scalars())
        assert len(labels) == 1 and labels != {0}, "the relabel has not run"
        during = _rights(await storage.ls(path=Path("/q"), columns=CALLER, authority=ANN))
        assert during == {"/q/d": (True, False)}
        created = await storage.write(entries=[Entry(path=Path("/q/d/fresh"), content="y")], authority=ANN)
        assert created.success is False


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_road_directory_shows_no_w_and_a_create_beneath_it_is_refused(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        entries = [Entry(path=Path("/h/deep/under/row"), content="x")]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        await _grant(storage, "/h/deep/under/row", "carol", "contribute")
        carol = Authority.of(Principal("carol"))
        assert _rights(await storage.stat(path=Path("/h/deep"), columns=CALLER, authority=carol)) == {
            "/h/deep": (True, False)
        }
        assert _rights(await storage.ls(path=Path("/h"), columns=CALLER, authority=carol)) == {"/h/deep": (True, False)}
        created = await storage.write(entries=[Entry(path=Path("/h/deep/fresh"), content="y")], authority=carol)
        assert created.success is False


# ---------------------------------------------------------------------------
# What is shown leaks nothing hidden
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_hidden_rows_owner_and_grants_change_nothing_a_list_or_road_caller_sees(env_var: str | None) -> None:
    # A row hidden from a named caller carries everyone's level none, since any higher level names it to
    # every caller; so two worlds differ in the hidden row's owner and in what a third caller holds on it.
    async def shown(owner: Authority, dave: GrantLevel) -> list[list[str]]:
        async with _leg(env_var) as storage:
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            files = [Entry(path=Path("/h/named"), content="x"), Entry(path=Path("/h/deep/under/row"), content="x")]
            assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
            await _grant(storage, "/h/deep/under", "bob", "add")
            hidden = await storage.write(entries=[Entry(path=Path("/h/deep/under/own"), content="x")], authority=owner)
            assert hidden.success is True, hidden.errors
            await _grant(storage, "/h/deep/under/own", "dave", dave)
            await _grant(storage, "/h/named", "ann", "list")
            await _grant(storage, "/h/deep/under/row", "carol", "read")
            seen: list[list[str]] = []
            for who in (ANN, Authority.of(Principal("carol"))):
                results = (
                    await storage.ls(path=Path("/h"), columns=CALLER, authority=who),
                    await storage.stat(path=Path("/h/deep"), columns=CALLER, authority=who),
                    await storage.ls(path=Path("/h/deep"), columns=CALLER, authority=who),
                )
                seen.extend(sorted(row.model_dump_json() for row in result.rows) for result in results)
            return seen

    assert await shown(BOB, "read") == await shown(SYSTEM, "read_write")


# ---------------------------------------------------------------------------
# The cost: no statement more
# ---------------------------------------------------------------------------

PAGE = 1_000


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_thousand_row_page_issues_the_same_statements_with_the_fields(env_var: str | None) -> None:
    async with _leg(env_var) as storage:
        entries = [Entry(path=Path(f"/d/f{i:04d}.txt"), content=f"{i}") for i in range(PAGE)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        grants: list[tuple[str, str, GrantLevel]] = [("/d", "ann", "list"), ("/", "bob", "read")]
        grants += [(f"/d/f{i:04d}.txt", "ann", "read") for i in range(0, PAGE, 10)]
        grants += [(f"/d/f{i:04d}.txt", "bob", "contribute") for i in range(0, PAGE, 10)]
        for path, who, level in grants:
            await _grant(storage, path, who, level)
        plain = frozenset({"path", "kind", "executable"})
        for who in (SYSTEM, ANN, BOB):
            counts = []
            for columns in (plain, CALLER, plain, CALLER):
                statements = recorded(storage)
                result = await storage.ls(path=Path("/d"), limit=PAGE, columns=columns, authority=who)
                assert result.success is True and len(result.rows) == PAGE, result.errors
                counts.append(len(statements))
            # The first pair warms the rights cache; the second is the steady state.
            assert counts[2] == counts[3], (who, counts)


async def test_the_range_settings_run_for_a_partial_view_only_whether_or_not_the_fields_are_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Postgres's ``SET LOCAL jit = off``, spelled so SQLite records it: a whole view builds no range branch.
    async with _leg(None) as storage:
        await _world(storage)
        await _grant(storage, "/", "bob", "read")
        setting = "PRAGMA query_only = 0"
        pinned = replace(storage._host.profile, range_settings=(setting,))
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: pinned))
        plain = frozenset({"path", "kind", "executable"})
        issued: dict[tuple[str, bool], int] = {}
        for name, who in (("ann", ANN), ("bob", BOB), ("system", SYSTEM)):
            for columns in (plain, CALLER):
                statements = recorded(storage)
                assert (await storage.ls(path=Path("/p"), columns=columns, authority=who)).success is True
                issued[name, columns is CALLER] = statements.count(setting)
        assert issued == {
            ("ann", False): 1,
            ("ann", True): 1,
            ("bob", False): 0,
            ("bob", True): 0,
            ("system", False): 0,
            ("system", True): 0,
        }


@pytest.mark.parametrize("env_var", DRIVER_LEGS)
async def test_the_range_settings_hold_in_the_partial_read_and_leave_the_connection_as_found(env_var: str) -> None:
    # One pooled connection, as a transaction-mode pooler hands it on: the next client finds the server's settings.
    async with server_storage(env_var, engine_arguments={"pool_size": 1, "max_overflow": 0}) as storage:
        assert await _planner_settings(storage) == "reset"
        await _world(storage)
        assert await _planner_settings(storage, prepared=True) == ("off", "force_custom_plan")
        assert (await storage.ls(path=Path("/p"), columns=CALLER, authority=ANN)).success is True
        assert await _planner_settings(storage) == "reset"


def test_a_row_the_stamping_view_never_judged_shows_no_w() -> None:
    # Every file under a stamping view is judged as it is read; one that was not shows neither right.
    view = object.__new__(Stamping)
    view._judged = {}
    file = view.stamp(EntryRow(path=Path("/f"), kind="file"))
    directory = view.stamp(EntryRow(path=Path("/d"), kind="directory"))
    assert (file.can_read, file.can_write) == (False, False)
    assert (directory.can_read, directory.can_write) == (True, False)
    assert {"can_read", "can_write"} <= file.populated
