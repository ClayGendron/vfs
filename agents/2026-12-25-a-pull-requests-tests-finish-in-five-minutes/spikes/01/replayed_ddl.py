"""Send the tables' DDL as recorded text after the first file system of a process, to price what compiling it costs.

A pytest plugin, loaded with ``-p replayed_ddl``: a measurement and not a design. The first ``create_all`` of a
set of tables on SQLite records the statements it sent; a later one on a database with none of those tables sends
the same text. ``REPLAYED_DDL_CHECK=1`` compiles every time and fails where the text would have differed.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import event
from sqlalchemy.sql.schema import MetaData

_COMPILED = MetaData.create_all
_SEEN: dict[tuple[Any, ...], list[str]] = {}
_COUNTS = {"compiled": 0, "replayed": 0}


def _key(metadata: MetaData) -> tuple[Any, ...]:
    return tuple(
        (
            name,
            tuple((c.name, repr(c.type), c.nullable) for c in table.columns),
            tuple(sorted(str(index.name) for index in table.indexes)),
        )
        for name, table in sorted(metadata.tables.items())
    )


def _send(bind: Any, statements: list[str]) -> None:
    """Every statement in one trip to the driver's thread, inside the open transaction."""
    held = bind.connection.dbapi_connection
    if not hasattr(held, "run_async"):
        for statement in statements:
            held.execute(statement)
        return

    def run(raw: Any) -> None:
        for statement in statements:
            raw.execute(statement)

    held.run_async(lambda driver: driver._execute(run, driver._conn))


def _recorded(metadata: MetaData, bind: Any, **options: Any) -> list[str]:
    sent: list[str] = []

    def keep(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if not statement.lstrip().upper().startswith(("PRAGMA", "SELECT")):
            sent.append(statement)

    event.listen(bind, "before_cursor_execute", keep)
    try:
        _COMPILED(metadata, bind, **options)
    finally:
        event.remove(bind, "before_cursor_execute", keep)
    return sent


def create_all(self: MetaData, bind: Any, tables: Any = None, checkfirst: Any = True) -> None:
    if bind.dialect.name != "sqlite" or tables is not None or any(t.schema for t in self.tables.values()):
        _COMPILED(self, bind, tables=tables, checkfirst=checkfirst)
        return
    held = {row[0] for row in bind.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")}
    key = _key(self)
    if held & set(self.tables) or key not in _SEEN or os.environ.get("REPLAYED_DDL_CHECK"):
        sent = _recorded(self, bind, checkfirst=checkfirst)
        _COUNTS["compiled"] += 1
        if not held & set(self.tables):
            assert _SEEN.setdefault(key, sent) == sent, f"one key, two texts: {set(_SEEN[key]) ^ set(sent)}"
        return
    _COUNTS["replayed"] += 1
    _send(bind, _SEEN[key])


MetaData.create_all = create_all  # type: ignore[method-assign]


def pytest_terminal_summary(terminalreporter: Any) -> None:
    terminalreporter.write_line(f"create_all in this process: {_COUNTS}")
