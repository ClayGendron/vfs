"""Trial: a family of tables compiled once in a process and sent as one script after that, on both engines."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import event
from sqlalchemy.sql.schema import MetaData
from t_schemas import LIVE

_COMPILED = MetaData.create_all
_SEEN: dict[tuple[Any, ...], tuple[str | None, list[str]]] = {}
COUNTS = {"compiled": 0, "replayed": 0, "declined": 0}


def _shape(metadata: MetaData, driver: str) -> tuple[Any, ...]:
    kept = metadata.info.get("replayed_shape")
    if kept is None:
        kept = metadata.info["replayed_shape"] = tuple(
            (n.rpartition(".")[2], tuple((c.name, repr(c.type), getattr(c.type, "dimension", None), getattr(c.type, "native", None), getattr(c.type, "postgres_operator_class", None), c.nullable) for c in t.columns), tuple(sorted(str(i.name) for i in t.indexes)))
            for n, t in sorted(metadata.tables.items())
        )
    return (driver, kept)


def _run(bind: Any, statements: list[str]) -> None:
    held = bind.connection.dbapi_connection
    if bind.dialect.name == "postgresql":
        script = ";\n".join(statements)
        held.run_async(lambda driver: driver.execute(script))
        return
    if not hasattr(held, "run_async"):
        for s in statements:
            held.execute(s)
        return

    def run(raw: Any) -> None:
        for s in statements:
            raw.execute(s)

    held.run_async(lambda driver: driver._execute(run, driver._conn))


def create_all(self: MetaData, bind: Any, tables: Any = None, checkfirst: Any = True) -> None:
    schemas = {t.schema for t in self.tables.values()}
    schema = next(iter(schemas)) if len(schemas) == 1 else None
    pg = bind.dialect.name == "postgresql"
    fits = tables is None and len(schemas) == 1 and hasattr(bind, "exec_driver_sql")
    fits = fits and (schema is None if not pg else schema in LIVE)
    if fits and pg:
        # The driver's transaction is opened by the pass's own statements; without one the script would commit alone.
        # A role of the test's own may be refused a table, and its refusal is read off the driver's error for one.
        fits = bind.in_transaction() and not str(bind.engine.url.username).startswith("vfs_r")
    if not fits:
        COUNTS["declined"] += 1
        _COMPILED(self, bind, tables=tables, checkfirst=checkfirst)
        return
    key = _shape(self, f"{bind.dialect.name}+{bind.dialect.driver}")
    prefix = f"{schema}." if schema else ""
    if pg:
        q = "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = '%s' AND c.relkind = 'r'" % schema
    else:
        q = "SELECT name FROM sqlite_master WHERE type = 'table'"
    held = {prefix + r[0] for r in bind.exec_driver_sql(q)}
    if held & set(self.tables) or key not in _SEEN:
        sent: list[str] = []

        def keep(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
            if not statement.lstrip().upper().startswith(("PRAGMA", "SELECT")):
                sent.append(statement)

        event.listen(bind, "before_cursor_execute", keep)
        try:
            _COMPILED(self, bind, checkfirst=checkfirst)
        finally:
            event.remove(bind, "before_cursor_execute", keep)
        COUNTS["compiled"] += 1
        if not held & set(self.tables):
            _SEEN[key] = (schema, sent)
        return
    first, statements = _SEEN[key]
    if first != schema:
        statements = [s.replace(first or "", schema or "") for s in statements]
    COUNTS["replayed"] += 1
    _run(bind, statements)


if os.environ.get("T_REPLAY", "1") == "1":
    MetaData.create_all = create_all  # type: ignore[method-assign]


def pytest_terminal_summary(terminalreporter: Any) -> None:
    terminalreporter.write_line(f"create_all in this process: {COUNTS}")
