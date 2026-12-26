"""Make a family of tables from the text sent the first time a process made it.

Every test's mount makes the same 34 tables, and SQLAlchemy compiles each
of their statements again and sends it alone. Here the first
``create_all`` of a ``MetaData`` is SQLAlchemy's own, and the statements
it sends are kept on that ``MetaData``. A later one sends the kept text in
one trip to the driver: as one script on Postgres, and in one call of
aiosqlite's thread on SQLite. ``tests/conftest.py`` registers this module
as a plugin, which replaces ``MetaData.create_all`` for the process.

    await connection.run_sync(tables.metadata.create_all)   # as every caller writes it

The text is kept with the objects it was made from. A family that gains,
loses or replaces a table, column, type, index, constraint, server default
or DDL event is made by SQLAlchemy again. An object edited in place is seen
by a name, a comment, a column's nullability, a type's length, precision,
scale or collation, an index's ``unique`` and options, and the text of a
check constraint or a server default. Nothing else edited in place is seen,
such as a table's prefixes or what a DDL listener itself holds: a test that
edits that builds a new ``MetaData``.

SQLAlchemy makes the tables itself wherever a test could tell the
difference: on an engine that a test listens to, so its list holds every
statement; where a table of the family stands already; and on Postgres in
a schema that ``server_schemas`` did not make or for a role that does not
own it, where a refusal is read off the statement refused.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import event
from sqlalchemy.engine import Connection
from sqlalchemy.sql.schema import MetaData

from tests.support.server_schemas import OWNERS
from vfs.storage.backends.database import attempts

if TYPE_CHECKING:
    from collections.abc import Iterator

SQLALCHEMYS_OWN: Final = MetaData.create_all
"""``create_all`` as SQLAlchemy ships it."""

_KEPT: Final = "vfs_test_replayed"
"""The key under which a ``MetaData`` holds its own kept texts, so that they are collected with it."""
_TABLES_PRESENT: Final = {
    # A PRAGMA, as SQLAlchemy's own check is: the suite refuses a plain transaction that selects and then writes.
    "sqlite": "PRAGMA main.table_list",
    "postgresql": "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
    " WHERE n.nspname = '{schema}'",
}
"""For each engine, the statement that lists the relations of a schema: the name is the second column."""


_TYPE_FACTS: Final = ("length", "precision", "scale", "collation")
"""What a type is asked for beside itself, since each can be set on a type a column already has."""


class _Kept(NamedTuple):
    """The statements that made one family on one kind of server, and the shape they were compiled from."""

    shape: tuple[Any, ...]
    parts: list[Any]
    """What the shape names by ``id``, held so that no other object can take one of those numbers."""
    statements: list[str]


def pytest_configure() -> None:
    """Replace ``MetaData.create_all`` for the life of the process."""
    MetaData.create_all = _create_all


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _create_all(self: MetaData, bind: Any, tables: Any = None, checkfirst: Any = True) -> None:
    """``MetaData.create_all``: the kept text where it fits, and SQLAlchemy's own everywhere else."""
    schemas = {table.schema for table in self.tables.values()}
    if tables is not None or len(schemas) != 1 or not _fits(bind, schema := schemas.pop()):
        SQLALCHEMYS_OWN(self, bind, tables=tables, checkfirst=checkfirst)
        return
    listed = bind.exec_driver_sql(_TABLES_PRESENT[bind.dialect.name].format(schema=schema))
    if {row[1] for row in listed} & {table.name for table in self.tables.values()}:
        SQLALCHEMYS_OWN(self, bind, checkfirst=checkfirst)
        return
    texts: dict[tuple[Any, ...], _Kept] = self.info.setdefault(_KEPT, {})
    server = (bind.dialect.name, bind.dialect.driver, bind.dialect.server_version_info)
    parts = list(_parts(self))
    shape = tuple(part if isinstance(part, (str, int, bool, type(None))) else id(part) for part in parts)
    kept = texts.get(server)
    if kept is None or kept.shape != shape:
        texts[server] = _Kept(shape, parts, _sent_by_sqlalchemy(self, bind, checkfirst))
        return
    _send(bind, kept.statements)


def _fits(bind: Any, schema: str | None) -> bool:
    """Whether the kept text may be sent on *bind*, where nobody could tell it from SQLAlchemy's own statements."""
    if not isinstance(bind, Connection) or not hasattr(bind.connection.dbapi_connection, "run_async"):
        return False
    if _is_listened_to(bind) or bind.get_execution_options().get("schema_translate_map"):
        return False
    if bind.dialect.name == "sqlite":
        return schema is None
    return schema is not None and bind.in_transaction() and OWNERS.get(schema) == bind.engine.url.username


def _is_listened_to(bind: Connection) -> bool:
    """Whether anything but vfs itself hears the statements of *bind*."""
    own = event.contains(bind.engine, "before_cursor_execute", attempts._before_statement)
    listeners: Any = bind.dispatch
    return len(listeners.before_cursor_execute) + len(listeners.after_cursor_execute) > int(own)


def _parts(metadata: MetaData) -> Iterator[Any]:
    """Everything a family's statements are compiled from, in an order that a change to any of it changes."""
    for table in metadata.tables.values():
        yield from (table, table.name, table.comment, *table.dialect_kwargs.values())
        for column in table.columns:
            yield from (column, column.name, column.type, column.nullable)
            yield from (getattr(column.type, fact, None) for fact in _TYPE_FACTS)
            yield from (column.primary_key, column.autoincrement, column.comment)
            yield column.server_default
            yield from _worded(getattr(column.server_default, "arg", None))
        for held in (table.indexes, table.constraints):
            yield len(held)
            yield from sorted(held, key=id)
        for index in sorted(table.indexes, key=id):
            yield from (index.unique, *index.dialect_kwargs, *index.dialect_kwargs.values())
        for constraint in sorted(table.constraints, key=id):
            yield from _worded(getattr(constraint, "sqltext", None))
    for holder in (metadata, *metadata.tables.values()):
        dispatch: Any = holder.dispatch
        for listeners in (dispatch.before_create, dispatch.after_create):
            yield len(listeners)
            yield from listeners


def _worded(clause: Any) -> tuple[Any, Any]:
    """A clause and the text it holds, which may be edited in place; a plain string is its own text."""
    return clause, getattr(clause, "text", None)


def _sent_by_sqlalchemy(metadata: MetaData, bind: Connection, checkfirst: Any) -> list[str]:
    """Make the tables SQLAlchemy's own way, and answer the statements that made them."""
    sent: list[str] = []

    def keep(_conn: Any, _cursor: Any, statement: str, _parameters: Any, _context: Any, _many: bool) -> None:
        if not statement.lstrip().upper().startswith(("PRAGMA", "SELECT")):
            sent.append(statement)

    event.listen(bind, "before_cursor_execute", keep)
    try:
        SQLALCHEMYS_OWN(metadata, bind, checkfirst=checkfirst)
    finally:
        event.remove(bind, "before_cursor_execute", keep)
    return sent


def _send(bind: Connection, statements: list[str]) -> None:
    """Send *statements* in the transaction *bind* holds, past SQLAlchemy: a failure is the driver's own exception."""
    adapted: Any = bind.connection.dbapi_connection
    if bind.dialect.name == "postgresql":
        adapted.run_async(lambda driver: driver.execute(";\n".join(statements)))
        return

    def run(connection: Any) -> None:
        for statement in statements:
            connection.execute(statement)

    # aiosqlite's own way to its thread: ``executescript`` would commit the open transaction first.
    adapted.run_async(lambda driver: driver._execute(run, driver._conn))
