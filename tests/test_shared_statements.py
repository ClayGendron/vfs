"""Engines share a compiled statement only where they would have compiled it alike."""

from __future__ import annotations

import contextlib
import gc
import weakref
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, event, insert, select

from tests.support import shared_statements
from tests.support.server_schemas import server_storage
from tests.support.shared_statements import SharedStatements
from vfs import Entry
from vfs.authority import Authority
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.core import EngineCore
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from sqlalchemy import Insert, Select
    from sqlalchemy.engine.interfaces import Compiled

    from vfs.storage.backends.database import DatabaseStorage

EVERY_ENGINE = [
    pytest.param(None, id="sqlite"),
    pytest.param("VFS_TEST_POSTGRES_URL", marks=pytest.mark.postgres, id="postgres"),
    pytest.param("VFS_TEST_POSTGRES_PSYCOPG_URL", marks=pytest.mark.postgres_psycopg, id="psycopg"),
]
T = Table("t", MetaData(), Column("id", Integer, primary_key=True))
OPTION_UNREAD = (
    "SQLAlchemy did not read the execution option compiled_cache that tests/support/shared_statements.py sets: "
    "each engine compiles every statement again, so follow the option's new name or drop the module"
)


@pytest.fixture(autouse=True)
def store(monkeypatch: pytest.MonkeyPatch) -> dict[Any, Any]:
    """This test's own store, empty, in place of the one the process shares."""
    held: dict[Any, Any] = {}
    monkeypatch.setattr(shared_statements, "_STORE", held)
    return held


@pytest.fixture
async def core() -> AsyncIterator[Callable[[], EngineCore]]:
    """A maker of engines as vfs makes them, each over a database of its own in memory and closed at teardown."""
    made: list[EngineCore] = []

    def make() -> EngineCore:
        made.append(EngineCore(url="sqlite+aiosqlite://", vector=False))
        return made[-1]

    yield make
    for one in made:
        await one.close()


async def test_two_engines_compile_one_statement_once(core: Callable[[], EngineCore], store: dict[Any, Any]) -> None:
    """Guards a SQLAlchemy that no longer reads the shared store, which makes the suite slower and nothing red."""
    first = await _compiled(core(), select(T))
    assert store, OPTION_UNREAD
    second = await _compiled(core(), select(T))
    assert second is first
    assert len(store) == 1


@pytest.mark.parametrize("env_var", EVERY_ENGINE)
async def test_two_storages_in_use_have_equal_facts(env_var: str | None) -> None:
    """Guards a mark that use leaves on a dialect told as a fact of it: no engine would share a statement again."""
    facts = []
    for _ in range(2):
        async with contextlib.AsyncExitStack() as closing:
            if env_var is None:
                storage: DatabaseStorage = InMemoryStorage()
                closing.push_async_callback(storage.close)
            else:
                storage = await closing.enter_async_context(server_storage(env_var))
            assert (await storage.first_touch()).success
            assert (
                await storage.write(entries=[Entry(path="/a.txt", content="a")], authority=Authority.system())
            ).success
            facts.append(shared_statements.facts_of(storage._host.engine.sync_engine.dialect))
    assert facts[0] == facts[1]


def test_a_key_of_a_new_form_fails_in_words() -> None:
    """Guards a SQLAlchemy whose key no longer leads with the dialect: engines would share what they must not."""
    for key in ((), "a text", (select(T), "the dialect moved")):
        with pytest.raises(RuntimeError, match=r"SQLAlchemy's key.*tests/support/shared_statements\.py"):
            SharedStatements().get(key)


# ---------------------------------------------------------------------------
# What keeps two statements apart
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fact", "value"),
    [
        ("insertmanyvalues_max_parameters", 14),
        ("server_version_info", (3, 45, 1)),
        ("supports_multivalues_insert", False),
        ("update_returning", False),
        ("paramstyle", "named"),
        ("a_fact_of_a_later_release", ["held", "in", "a", "list"]),
        ("_a_private_fact", True),
    ],
)
async def test_engines_whose_facts_differ_share_no_statement(
    core: Callable[[], EngineCore], store: dict[Any, Any], fact: str, value: Any
) -> None:
    """Guards a statement compiled within one engine's budgets sent by an engine that has others."""
    first, alike, other = (core().engine.sync_engine.dialect for _ in range(3))
    setattr(other, fact, value)
    shared = SharedStatements()
    shared[first, "a statement"] = "compiled for the first"
    assert shared.get((alike, "a statement")) == "compiled for the first"
    assert shared.get((other, "a statement")) is None
    shared[other, "a statement"] = "compiled for the other"
    assert shared.get((first, "a statement")) == "compiled for the first"
    assert len(store) == 2


@pytest.mark.parametrize(
    ("place", "values"),
    [
        pytest.param(1, ("one statement", "another"), id="the-statement"),
        pytest.param(2, (("id",), ("id", "name")), id="the-columns"),
        pytest.param(3, (False, True), id="a-schema-is-translated"),
        pytest.param(4, (False, True), id="for-many-rows"),
    ],
)
async def test_keys_that_differ_in_one_part_keep_two_statements(
    core: Callable[[], EngineCore], place: int, values: tuple[Any, Any]
) -> None:
    """Guards a part of SQLAlchemy's key left out of the store's: one statement would answer for both."""
    key: list[Any] = [core().engine.sync_engine.dialect, "one statement", ("id",), False, False]
    keys = [(*key[:place], value, *key[place + 1 :]) for value in values]
    shared = SharedStatements()
    for each in keys:
        shared[each] = f"compiled for {each[place]}"
    assert [shared[each] for each in keys] == [f"compiled for {value}" for value in values]


async def test_a_list_of_facts_is_told_by_what_it_holds(core: Callable[[], EngineCore]) -> None:
    """Guards a fact told by its class alone, where two engines hold two lists that differ."""
    first, other = (core().engine.sync_engine.dialect for _ in range(2))
    shared = SharedStatements()
    for dialect, held in ((first, ["one"]), (other, ["two"])):
        vars(dialect)["a_fact_of_a_later_release"] = held
    shared[first, "a statement"] = "compiled for the first"
    assert shared.get((other, "a statement")) is None


async def test_a_statement_for_one_schema_is_never_served_to_another(core: Callable[[], EngineCore]) -> None:
    """Guards a key that names a table and not its schema: a test would read another test's rows."""
    sent: list[str] = []
    for schema in ("one", "two"):
        entry = build_vfs_tables(schema=schema).entry
        one = core()
        async with one.engine.connect() as connection:
            await connection.exec_driver_sql(f"ATTACH ':memory:' AS {schema}")
            await connection.run_sync(entry.create)
            event.listen(one.engine.sync_engine, "before_cursor_execute", lambda *said: sent.append(said[2]))
            await connection.execute(select(entry.c.id))
    assert [("one.vfs_entries" in sql, "two.vfs_entries" in sql) for sql in sent] == [(True, False), (False, True)]


async def test_a_table_with_one_more_column_is_never_served_the_old_statement(
    core: Callable[[], EngineCore],
) -> None:
    """Guards a statement kept by its table's name: a row would come back without the new column."""
    wide = Table("t", MetaData(), Column("id", Integer, primary_key=True), Column("added", Integer))
    assert "added" not in str(await _compiled(core(), select(T)))
    assert "added" in str(await _compiled(core(), select(wide)))
    assert "added" in str(await _compiled(core(), insert(wide).values(id=1, added=2)))


async def test_an_engine_is_collected_though_its_statement_is_kept(store: dict[Any, Any]) -> None:
    """Guards a store that holds every engine of the run, with the connections of its pool."""
    one = EngineCore(url="sqlite+aiosqlite://", vector=False)
    await _compiled(one, select(T))
    await one.close()
    left = weakref.ref(one.engine.sync_engine)
    del one
    gc.collect()
    assert left() is None
    assert len(store) == 1


@pytest.mark.usefixtures("statements_of_one_engine")
async def test_a_test_may_have_its_engine_keep_its_own_statements(store: dict[Any, Any]) -> None:
    """Guards a count of one engine's statements that reads an empty cache, or every other test's statements."""
    storage = InMemoryStorage()
    assert (await storage.first_touch()).success
    assert store == {}
    kept = storage._host.engine.sync_engine._compiled_cache
    assert kept is not None and len(kept) > 0


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _compiled(core: EngineCore, statement: Select | Insert) -> Compiled:
    """Run *statement* on *core*'s engine beside its table, and answer what was compiled for it or found."""
    found: list[Compiled] = []
    engine = core.engine
    async with engine.connect() as connection:
        await connection.exec_driver_sql("CREATE TABLE t (id INTEGER PRIMARY KEY, added INTEGER)")
        event.listen(engine.sync_engine, "before_cursor_execute", lambda *said: found.append(said[4].compiled))
        await connection.execute(statement)
    assert len(found) == 1
    return found[0]
