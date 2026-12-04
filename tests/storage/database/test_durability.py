"""The durability probe over a stub session: what it declares from an answer, and which driver errors it lets through.

The live engines are read in ``test_engine.py``; here a stub session
gives each answer or raise the probe must judge, and counts the
sessions the probe opens.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast, get_args

import pytest
from sqlalchemy.exc import DBAPIError

from tests.support.database_helpers import _SqliteError
from vfs.storage import TRAIT_VALUES
from vfs.storage.backends.database.dialects import SQLITE
from vfs.storage.backends.database.durability import Durability, probe_durability

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


class _Answer:
    def __init__(self, value: object) -> None:
        self._value = value

    def scalar_one_or_none(self) -> object:
        return self._value


class _Sessions:
    """A session factory whose one statement answers *value* or raises *error*, counting sessions and statements."""

    def __init__(self, value: object = None, error: BaseException | None = None) -> None:
        self._value = value
        self._error = error
        self.opened = 0
        self.statements: list[str] = []

    @asynccontextmanager
    async def __call__(self) -> AsyncIterator[_Sessions]:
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
    sessions = _Sessions(answer)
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


@pytest.mark.parametrize("answer", ["7", None], ids=["outside both sets", "no row"])
async def test_an_answer_outside_both_sets_declares_nothing(answer: object) -> None:
    assert await _probe(_Sessions(answer)) is None


async def test_no_probe_opens_no_session() -> None:
    sessions = _Sessions(2)
    assert await _probe(sessions, replace(SQLITE, durability_probe=None)) is None
    assert sessions.opened == 0
