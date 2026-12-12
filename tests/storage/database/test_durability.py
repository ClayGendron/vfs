"""The durability probe over a stub session: what an answer row declares, and which driver errors it lets through.

The live engines are read in ``test_engine.py``; here a stub session
gives each answer or raise the probe must judge, and counts the
sessions the probe opens. Postgres's ``fsync`` is pinned here, since a
test may not change a shared server's configuration.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast, get_args

import pytest
from sqlalchemy.exc import DBAPIError

from tests.support.database_helpers import _SqliteError
from vfs.storage import TRAIT_VALUES
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE
from vfs.storage.backends.database.durability import Durability, probe_durability

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


class _Answer:
    def __init__(self, row: tuple[object, ...] | None) -> None:
        self._row = row

    def first(self) -> tuple[object, ...] | None:
        return self._row


class _Sessions:
    """A session factory whose one statement answers the row *value* or raises *error*, counting both."""

    def __init__(self, value: tuple[object, ...] | None = None, error: BaseException | None = None) -> None:
        self._value = value
        self._error = error
        self.opened = 0
        self.statements: list[str] = []

    @asynccontextmanager
    async def __call__(self) -> AsyncGenerator[_Sessions]:
        self.opened += 1
        yield self

    async def connection(self, **_options: Any) -> _Sessions:
        return self

    async def exec_driver_sql(self, statement: str) -> _Answer:
        self.statements.append(statement)
        if self._error is not None:
            raise self._error
        return _Answer(self._value)


async def _probe(sessions: _Sessions, profile=SQLITE) -> Durability | None:
    return await probe_durability(cast("Any", sessions), profile, '"main"')


def test_the_durability_values_are_the_trait_vocabulary() -> None:
    assert frozenset(get_args(Durability)) == TRAIT_VALUES["durability"]


@pytest.mark.parametrize(("answer", "declared"), [(0, "relaxed"), (1, "relaxed"), (2, "full"), (3, "full")])
async def test_an_answer_is_judged_by_the_profiles_two_sets(answer: int, declared: str) -> None:
    sessions = _Sessions((answer,))
    assert await _probe(sessions) == declared
    assert (sessions.opened, sessions.statements) == (1, ['PRAGMA "main".synchronous'])


async def test_a_probe_the_retry_would_restart_propagates() -> None:
    busy = DBAPIError("PRAGMA", None, _SqliteError(5))
    with pytest.raises(DBAPIError) as raised:
        await _probe(_Sessions(error=busy))
    assert raised.value is busy


async def test_a_probe_that_cost_the_connection_propagates() -> None:
    gone = DBAPIError("PRAGMA", None, Exception("connection gone"), connection_invalidated=True)
    with pytest.raises(DBAPIError) as raised:
        await _probe(_Sessions(error=gone))
    assert raised.value is gone


async def test_a_permanent_probe_failure_declares_nothing() -> None:
    assert await _probe(_Sessions(error=DBAPIError("PRAGMA", None, _SqliteError(1)))) is None


@pytest.mark.parametrize("answer", [("7",), None, (), (2, 2)], ids=["outside both sets", "no row", "short", "long"])
async def test_an_answer_outside_both_sets_declares_nothing(answer: tuple[object, ...] | None) -> None:
    assert await _probe(_Sessions(answer)) is None


@pytest.mark.parametrize(
    ("answer", "declared"),
    [
        (("on", "on"), "full"),
        (("remote_apply", "on"), "full"),
        (("remote_write", "on"), "full"),
        (("local", "on"), "full"),
        (("off", "on"), "relaxed"),
        (("on", "off"), "relaxed"),
        (("off", "off"), "relaxed"),
    ],
)
async def test_postgres_is_full_only_when_its_commit_waits_and_fsync_is_on(answer: tuple[str, str], declared) -> None:
    """Guards: a server run with ``fsync = off`` answers ``synchronous_commit = on`` and may lose a returned commit."""
    sessions = _Sessions(answer)
    assert await _probe(sessions, POSTGRESQL) == declared
    assert (sessions.opened, len(sessions.statements)) == (1, 1)


@pytest.mark.parametrize("answer", [("on", "maybe"), ("on",), None], ids=["unknown fsync", "short row", "no row"])
async def test_a_postgres_answer_it_cannot_read_declares_nothing(answer: tuple[str, ...] | None) -> None:
    assert await _probe(_Sessions(answer), POSTGRESQL) is None


async def test_no_probe_opens_no_session() -> None:
    sessions = _Sessions((2,))
    assert await _probe(sessions, replace(SQLITE, durability_probe=None)) is None
    assert sessions.opened == 0
