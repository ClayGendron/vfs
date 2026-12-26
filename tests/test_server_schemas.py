"""A schema's name is used again and its contents never are: what the engine legs' harness keeps between tests."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import psycopg
import pytest

from tests.support import server_schemas
from tests.support.server_schemas import run_as_owner, server_schema, server_storage, tables_in
from vfs import Authority, Entry, Path
from vfs.authority import Principal

if TYPE_CHECKING:
    from vfs import PostgresStorage

ENV_VAR = "VFS_TEST_POSTGRES_URL"
SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


@pytest.fixture(autouse=True)
def names(monkeypatch: pytest.MonkeyPatch) -> None:
    """This test's own names, so none is taken from or left to the tests around it."""
    monkeypatch.setattr(server_schemas, "_FREE", [])
    monkeypatch.setattr(server_schemas, "_DROPPED", [])


@pytest.mark.postgres
async def test_a_name_used_again_shows_nothing_of_the_test_before() -> None:
    """Guards a schema handed on without its drop: its rows, its grants, its mount and its other tables all stay."""
    url = os.environ[ENV_VAR]
    async with server_storage(ENV_VAR, posture="none") as storage:
        used = _schema_of(storage)
        assert (await storage.write(entries=[Entry(path=Path("/a.md"), content="one")], authority=SYSTEM)).success
        assert await _shown(storage, BOB) == []
        assert (await storage.grant(path=Path("/"), principal="bob", level="read", authority=SYSTEM)).success
        assert await _shown(storage, BOB) == ["/a.md"]
        await run_as_owner(url, f"CREATE TABLE {used}.left_behind (n integer)")
        identity, tables = storage._host.mount_identity, await tables_in(url, used)
    assert await tables_in(url, used) is None
    server_schemas.pytest_runtest_logfinish()
    async with server_storage(ENV_VAR, posture="none") as storage:
        assert _schema_of(storage) == used
        assert await tables_in(url, used) == 0
        assert await _shown(storage, SYSTEM) == []
        assert (await storage.write(entries=[Entry(path=Path("/b.md"), content="two")], authority=SYSTEM)).success
        assert (await _shown(storage, SYSTEM), await _shown(storage, BOB)) == (["/b.md"], [])
        assert storage._host.mount_identity != identity
        assert tables is not None and await tables_in(url, used) == tables - 1


@pytest.mark.postgres
async def test_a_test_that_makes_two_schemas_is_given_two_names() -> None:
    """Guards a name given again while the test that dropped it runs: what it left open would write in the second."""
    async with server_storage(ENV_VAR) as storage:
        first = _schema_of(storage)
    async with server_storage(ENV_VAR) as storage:
        assert _schema_of(storage) != first


@pytest.mark.postgres
def test_a_kept_connection_that_was_lost_is_made_again() -> None:
    """Guards one dead connection failing every later test of the process."""
    url = os.environ[ENV_VAR]
    with server_schema(ENV_VAR):
        kept = server_schemas._CONNECTIONS[url]
    assert kept.info.transaction_status is psycopg.pq.TransactionStatus.IDLE
    kept.close()
    with server_schema(ENV_VAR):
        assert server_schemas._CONNECTIONS[url] is not kept


def test_a_name_whose_drop_failed_is_never_given_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards a schema that still stands, with its rows, passed to the next test as an empty one."""
    monkeypatch.setenv(ENV_VAR, "postgresql+asyncpg://nobody@nowhere/none")
    sent: list[str] = []

    def refuse_the_drop(url: str, statement: str) -> None:
        sent.append(statement.split()[0])
        if statement.startswith("DROP"):
            raise psycopg.OperationalError("the drop did not land")

    monkeypatch.setattr(server_schemas, "_send", refuse_the_drop)
    given: list[str] = []
    for _ in range(2):
        with pytest.raises(psycopg.OperationalError, match="did not land"), server_schema(ENV_VAR) as (_, schema):
            given.append(schema)
        server_schemas.pytest_runtest_logfinish()
    # Compared out here: the failing drop would take the place of an assertion's own error in there.
    assert len(set(given)) == 2
    assert sent == ["CREATE", "DROP", "CREATE", "DROP"]


async def _shown(storage: PostgresStorage, authority: Authority) -> list[str]:
    listed = await storage.ls(path=Path("/"), authority=authority)
    assert listed.success
    return [str(row.path) for row in listed.rows]


def _schema_of(storage: PostgresStorage) -> str:
    schema = storage._host.tables.entry.schema
    assert schema is not None
    return schema
