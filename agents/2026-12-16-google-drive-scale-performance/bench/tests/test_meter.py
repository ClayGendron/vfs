"""The statement listener tells the statistics task's statements apart, on an engine that never connects."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast

from sqlalchemy import create_engine

from vfs.storage.backends.database.engine import STATISTICS_NAME

from ..meter import Statements


def _listener() -> Statements:
    # The engine is never connected; the test calls the listener's hooks directly.
    storage = SimpleNamespace(engine=SimpleNamespace(sync_engine=create_engine("sqlite://")))
    return Statements(cast("Any", storage))


async def _issue(listener: Statements) -> None:
    listener._before(None, None, "ANALYZE t", (), None, False)
    listener._control(None)


async def _in_tasks(listener: Statements) -> None:
    await asyncio.create_task(_issue(listener), name="caller")
    await asyncio.create_task(_issue(listener), name=STATISTICS_NAME)
    await asyncio.create_task(_issue(listener), name=f"{STATISTICS_NAME}-pass")


def test_statements_of_the_statistics_task_are_counted_apart_and_within_the_total() -> None:
    listener = _listener()
    asyncio.run(_in_tasks(listener))
    assert listener.counts["statements"] == 6
    assert listener.counts["statistics_statements"] == 4


def test_a_statement_outside_any_task_is_the_caller_s() -> None:
    listener = _listener()
    listener._before(None, None, "SELECT 1", (), None, False)
    assert listener.counts["statistics_statements"] == 0
    listener.reset()
    assert listener.counts == {"statements": 0, "bind_bytes": 0, "fetched_bytes": 0, "statistics_statements": 0}
