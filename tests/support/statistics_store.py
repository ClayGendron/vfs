"""The crossing store's entries and a failing ``ANALYZE``, which the statistics and commit tests share.

``plan_shaped_entries`` builds a store of the plan store's shape, and
``CROSSING_ROOTS`` roots of it are enough for a fresh store's first
crossing of the planner-statistics threshold. ``fail_analyze`` makes one
table ``ANALYZE`` fail at the driver, so a pass leaves its advisory.

    failing = fail_analyze(storage._host.engine, ordinal=2)
    await storage.write(entries=plan_shaped_entries(CROSSING_ROOTS), parents=True)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import event

from tests.support.plan_store import PLAN_EXTENSIONS
from vfs.models import Entry
from vfs.paths import Path

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

CROSSING_ROOTS = 115
"""The crossing store: 115 roots of 25 files, 2,875 files, enough for a fresh store's first crossing."""

SCHEMA_RELOAD = 'ANALYZE "main".sqlite_schema'
"""The ``ANALYZE`` that reloads the schema's statistics, which names no table."""

# ---------------------------------------------------------------------------
# Stores and failures
# ---------------------------------------------------------------------------


def plan_shaped_entries(roots: int, prefix: str = "/d") -> list[Entry]:
    """*roots* directories of 25 files over ``a/`` and ``b/`` in five extensions, the plan store's shape."""
    return [
        Entry(path=Path(f"{prefix}{root:05d}/{side}/f{index:02d}.{PLAN_EXTENSIONS[index % 5]}"), content="x")
        for root in range(roots)
        for index in range(25)
        for side in ("a" if index < 13 else "b",)
    ]


def fail_analyze(engine: AsyncEngine, *, ordinal: int) -> dict[str, Any]:
    """Make the *ordinal*-th table ``ANALYZE`` the engine issues while ``armed`` fail at the driver.

    The statement is rewritten to analyze a table that does not exist,
    so the driver itself raises ``sqlite3.OperationalError`` and the
    failure takes the same wrapped road a busy or broken statement would.
    """
    state: dict[str, Any] = {"armed": True, "seen": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute", retval=True)
    def failing(conn, cursor, statement, parameters, context, executemany) -> tuple[str, Any]:
        if state["armed"] and statement.startswith("ANALYZE ") and statement != SCHEMA_RELOAD:
            state["seen"] += 1
            if state["seen"] == ordinal:
                return 'ANALYZE "main"."vfs_no_such_table_for_this_pin"', parameters
        return statement, parameters

    return state
