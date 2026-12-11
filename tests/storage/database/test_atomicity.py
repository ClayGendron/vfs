"""Each mutating seam method commits as ``METHOD_ATOMICITY`` says, counted by the engine's own transactions.

One successful call of a ``whole_batch`` method begins one transaction
and commits it once; one call of a ``resumable`` method commits more
than once. The count is of the ``begin`` and ``commit`` events of the
storage's engine, so a transaction a method opens outside the mutation
runner is counted too. SQLite's planner-statistics analysis is a
transaction of its own that runs after the call returns, so the step is
switched off for the counted call; its own tests pin it.

    counted = _transactions(storage)
    await storage.write(entries=[...])
    assert (counted.begun, counted.committed) == (1, 1)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple

import pytest
from sqlalchemy import event, update

from tests.support.server_schemas import server_storage
from tests.support.statements import recorded
from vfs.authority import Authority
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database.dialects import rows_per_statement
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import METHOD_ATOMICITY, ResolvedPair
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.results import Outcome
    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
A = Path("/d/a.txt")
B = Path("/d/b.txt")
EDGE = Edge(source=A, target=B, edge_type="r")


class Scenario(NamedTuple):
    """What a key's one counted call needs: a preparation, uncounted, and the call itself."""

    prepare: Callable[[DatabaseStorage], Awaitable[object]]
    call: Callable[[DatabaseStorage], Awaitable[Outcome]]
    read_sessions: int = 0


async def _nothing(_storage: DatabaseStorage) -> None:
    return None


async def _rebuilt_then_written(storage: DatabaseStorage) -> None:
    assert (await storage.rebuild()).success is True
    assert (await storage.write(entries=[Entry(path=Path("/d/c.txt"), content="gamma")])).success is True


async def _delete_expired(storage: DatabaseStorage) -> None:
    assert (await storage.set_trash_days(0)).success is True
    assert (await storage.delete(path=A)).success is True


async def _tamper_a(storage: DatabaseStorage) -> None:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        await session.execute(update(entry).where(entry.c.path == str(A)).values(content_hash="0" * 64))
        await session.commit()


SCENARIOS: dict[str, Scenario] = {
    "write": Scenario(_nothing, lambda s: s.write(entries=[Entry(path=Path("/d/c.txt"), content="gamma")])),
    "edit": Scenario(_nothing, lambda s: s.edit(edits=[EditOperation(old="alpha", new="omega")], path=A)),
    "mkdir": Scenario(_nothing, lambda s: s.mkdir(path=Path("/f"))),
    "move": Scenario(_nothing, lambda s: s.move(operations=[ResolvedPair(src=A, dest=Path("/e/a.txt"))])),
    "copy": Scenario(_nothing, lambda s: s.copy(operations=[ResolvedPair(src=A, dest=Path("/e/a.txt"))])),
    "chmod": Scenario(_nothing, lambda s: s.chmod(paths=[A, B], executable=True)),
    "mkedge": Scenario(_nothing, lambda s: s.mkedge(edges=[EDGE])),
    "rmedge": Scenario(lambda s: s.mkedge(edges=[EDGE]), lambda s: s.rmedge(edges=[EDGE])),
    "delete": Scenario(_nothing, lambda s: s.delete(path=A)),
    "restore": Scenario(lambda s: s.delete(path=A), lambda s: s.restore(path=A)),
    "destroy": Scenario(_delete_expired, lambda s: s.destroy(path=Path("/.vfs/trash"))),
    "accept_body": Scenario(_tamper_a, lambda s: s.accept_body(path=A, authority=SYSTEM), read_sessions=1),
    "grant": Scenario(_nothing, lambda s: s.grant(path=Path("/d"), principal="ann", level="read", authority=SYSTEM)),
    "revoke": Scenario(
        lambda s: s.grant(path=Path("/d"), principal="ann", level="read", authority=SYSTEM),
        lambda s: s.revoke(path=Path("/d"), principal="ann", authority=SYSTEM),
    ),
    "add_member": Scenario(_nothing, lambda s: s.add_member(group="group:eng", member="ann", authority=SYSTEM)),
    "remove_member": Scenario(
        lambda s: s.add_member(group="group:eng", member="ann", authority=SYSTEM),
        lambda s: s.remove_member(group="group:eng", member="ann", authority=SYSTEM),
    ),
    "set_posture": Scenario(_nothing, lambda s: s.set_posture(path=Path("/d"), posture="read", authority=SYSTEM)),
    "rebuild": Scenario(_nothing, lambda s: s.rebuild()),
    "refresh": Scenario(_rebuilt_then_written, lambda s: s.refresh()),
}
"""One scenario a key of the table, each on the world ``_world`` writes."""


@dataclass
class Transactions:
    """The transactions the storage's engine began and committed since :func:`_transactions` was called."""

    begun: int = 0
    committed: int = 0


# ---------------------------------------------------------------------------
# The count, on SQLite and on the Postgres leg
# ---------------------------------------------------------------------------


def test_every_method_of_the_table_has_a_scenario() -> None:
    assert set(SCENARIOS) == set(METHOD_ATOMICITY)


@pytest.mark.parametrize("key", sorted(METHOD_ATOMICITY))
async def test_a_method_commits_as_its_model_says(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    try:
        await _assert_commits_as_declared(storage, key, monkeypatch)
    finally:
        await storage.close()


@pytest.mark.postgres
@pytest.mark.parametrize("key", sorted(METHOD_ATOMICITY))
async def test_a_method_commits_as_its_model_says_on_postgres(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await _assert_commits_as_declared(storage, key, monkeypatch)


async def test_a_write_past_one_insert_chunk_is_still_one_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    try:
        await _assert_a_chunked_write_is_one_transaction(storage, monkeypatch)
    finally:
        await storage.close()


@pytest.mark.postgres
async def test_a_write_past_one_insert_chunk_is_still_one_transaction_on_postgres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await _assert_a_chunked_write_is_one_transaction(storage, monkeypatch)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _assert_commits_as_declared(storage: DatabaseStorage, key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    await _world(storage)
    scenario = SCENARIOS[key]
    await scenario.prepare(storage)
    await storage._host.settle_statistics()
    monkeypatch.setattr(EngineHost, "statistics_enabled", property(lambda _host: False))
    counted = _transactions(storage)
    result = await scenario.call(storage)
    assert result.success is True, result.errors
    if METHOD_ATOMICITY[key] == "whole_batch":
        assert (counted.begun, counted.committed) == (1 + scenario.read_sessions, 1)
    else:
        assert counted.committed > 1


async def _assert_a_chunked_write_is_one_transaction(storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    await _world(storage)
    sent = recorded(storage)
    assert (await storage.write(entries=[Entry(path=Path("/d/width.txt"), content="w")])).success is True
    [probe] = _entry_inserts(sent)
    columns = probe[probe.index("(") + 1 : probe.index(")")].count(",") + 1
    # One file past what one insert of this width carries under the budget the builder reads.
    files = rows_per_statement(storage._host.parameter_budget, [dict.fromkeys(map(str, range(columns)))]) + 1
    await storage._host.settle_statistics()
    monkeypatch.setattr(EngineHost, "statistics_enabled", property(lambda _host: False))
    sent.clear()
    counted = _transactions(storage)
    entries = [Entry(path=Path(f"/d/{index}.txt"), content="x") for index in range(files)]
    assert (await storage.write(entries=entries)).success is True
    assert len(_entry_inserts(sent)) > 1, "the batch fits one insert, so it proves nothing about chunks"
    assert (counted.begun, counted.committed) == (1, 1)


def _entry_inserts(sent: list[str]) -> list[str]:
    return [sql for sql in sent if sql.startswith("INSERT INTO") and "vfs_entries (" in sql]


async def _world(storage: DatabaseStorage) -> None:
    entries = [Entry(path=A, content="alpha"), Entry(path=B, content="beta")]
    assert (await storage.write(entries=entries, parents=True)).success is True
    assert (await storage.mkdir(path=Path("/e"))).success is True


def _transactions(storage: DatabaseStorage) -> Transactions:
    counted = Transactions()

    def begun(_connection: object) -> None:
        counted.begun += 1

    def committed(_connection: object) -> None:
        counted.committed += 1

    event.listen(storage._host.engine.sync_engine, "begin", begun)
    event.listen(storage._host.engine.sync_engine, "commit", committed)
    return counted
