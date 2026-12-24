"""Read documented SQL reference pages, compare them against live tables, and execute their fences."""

from __future__ import annotations

import ast
import asyncio
import contextlib
import io
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Final, NamedTuple
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, String, Table, Text, bindparam, text
from ulid import ULID

from vfs import AsyncVirtualFileSystem, VirtualFileSystem
from vfs.models.rows import BytewiseString, ULIDKey

if TYPE_CHECKING:
    from types import CodeType

    from sqlalchemy.ext.asyncio import AsyncConnection
    from sqlalchemy.types import TypeEngine

CODE_WIDTH: Final = 64
"""Maximum character width allowed on any line of a non-``text`` fenced block."""

# Ordered from most specific to most general (BigInteger subclasses Integer; BytewiseString wraps String).
TYPE_WORDS: Final[tuple[tuple[type, str], ...]] = (
    (ULIDKey, "id"),
    (BigInteger, "big integer"),
    (Integer, "integer"),
    (Boolean, "boolean"),
    (DateTime, "time"),
    (BytewiseString, "text"),
    (String, "text"),
    (Text, "text"),
)

_ENGINE_TAGS: Final = frozenset({"Postgres", "SQLite"})


class Fence(NamedTuple):
    """One fenced block on a page: language, body lines, enclosing heading, and skip marker."""

    language: str
    body: str
    heading: str
    skipped: bool


class BindValue(NamedTuple):
    """One SQL bind parameter paired with the SQLAlchemy type that converts it for every engine."""

    value: object
    type_: TypeEngine[Any] | None = None


class SqlResult(NamedTuple):
    """Result captured from executing one SQL fence inside a rolled-back savepoint."""

    columns: tuple[str, ...]
    rows: tuple[tuple[object, ...], ...]
    rowcounts: tuple[int, ...]


SqlCheck = Callable[[SqlResult], bool]


# ---------------------------------------------------------------------------
# Reading Markdown fences and tables
# ---------------------------------------------------------------------------


def fences(page: str) -> list[Fence]:
    """Return every fenced code block on *page* in document order with its enclosing heading."""
    found: list[Fence] = []
    heading = ""
    opened: tuple[str, int, str] | None = None
    lines: list[str] = []
    skip = False
    for line in page.splitlines():
        if opened is None:
            if line.startswith("#"):
                heading = line.lstrip("#").strip()
                skip = False
            elif line.strip() == "<!-- skip: next -->":
                skip = True
            elif (start := _fence_open(line)) is not None:
                opened = start
                lines = []
        elif _fence_close(line, opened[0], opened[1]):
            found.append(Fence(opened[2], "\n".join(lines), heading, skip))
            opened = None
            skip = False
        else:
            lines.append(line)
    return found


def tables_on(page: str) -> dict[str, list[list[str]]]:
    """Return each Markdown table on *page* keyed by its heading, excluding header and rule rows."""
    raw: dict[str, list[list[str]]] = {}
    heading = ""
    opened: tuple[str, int] | None = None
    for line in page.splitlines():
        if opened is not None:
            if _fence_close(line, opened[0], opened[1]):
                opened = None
            continue
        if (start := _fence_open(line)) is not None:
            opened = (start[0], start[1])
            continue
        if line.startswith("#"):
            heading = line.lstrip("#").strip().strip("`")
        elif line.startswith("|"):
            stripped = line.strip()
            if set(stripped) <= set("|-: "):
                continue
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            raw.setdefault(heading, []).append(cells)
    return {name: rows[1:] for name, rows in raw.items()}


def engine_tag(fence: Fence) -> str | None:
    """Return ``'Postgres'`` or ``'SQLite'`` if the first non-blank SQL line names one engine."""
    for line in fence.body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("-- ") and stripped[3:] in _ENGINE_TAGS:
            return stripped[3:]
        return None
    return None


def following_text(blocks: Sequence[Fence], index: int, heading: str) -> Fence | None:
    """Return the first ``text`` fence after *index* under the same *heading*, stopping at heading boundaries."""
    for block in blocks[index + 1 :]:
        if block.heading != heading:
            break
        if block.language == "text":
            return block
    return None


# ---------------------------------------------------------------------------
# Comparing documented tables and indexes against live SQLAlchemy metadata
# ---------------------------------------------------------------------------


def type_word(column: Column[Any]) -> str:
    """Map a SQLAlchemy column type to its documented type word (plus ``, key`` on primary keys)."""
    col_type = column.type
    if isinstance(col_type, DateTime):
        if not col_type.timezone:
            return f"a naive DateTime column has no documented word: {col_type!r}"
        return "time" + (", key" if column.primary_key else "")
    for kind, word in TYPE_WORDS:
        if isinstance(col_type, kind):
            return word + (", key" if column.primary_key else "")
    return f"a type the page has no word for: {col_type!r}"


def column_order_disagreements(page: str, live: Sequence[Table]) -> list[str]:
    """Report missing or extra tables, short rows, duplicate/missing/extra columns, and order mismatches."""
    said: list[str] = []
    written = tables_on(page)
    expected_names = {table.name for table in live}
    said.extend(
        f"{name}: the page documents a vfs table not owned by this page"
        for name in sorted(written)
        if name.startswith("vfs_") and name not in expected_names
    )
    for table in live:
        rows = written.get(table.name)
        if rows is None:
            said.append(f"{table.name}: the page has no table of its columns")
            continue
        on_page: list[str] = []
        seen: set[str] = set()
        for idx, row in enumerate(rows, start=1):
            if len(row) < 4:
                said.append(f"{table.name}: row {idx} has {len(row)} cells, expected 4")
                continue
            name = row[0].strip("`")
            if name in seen:
                said.append(f"{table.name}.{name}: listed more than once on the page")
            seen.add(name)
            on_page.append(name)
        in_code = [column.name for column in table.columns]
        said.extend(f"{table.name}.{name}: in the table and not on the page" for name in in_code if name not in seen)
        said.extend(
            f"{table.name}.{name}: on the page and not in the table" for name in on_page if name not in table.columns
        )
        if len(on_page) == len(in_code) and sorted(on_page) == sorted(in_code) and on_page != in_code:
            said.append(f"{table.name}: the page lists the columns in another order")
    return said


def column_metadata_disagreements(page: str, live: Sequence[Table]) -> list[str]:
    """Report every disagreement in column type word, primary-key marker, or null rule."""
    said: list[str] = []
    written = tables_on(page)
    for table in live:
        rows = written.get(table.name)
        if rows is None:
            said.append(f"{table.name}: the page has no table of its columns")
            continue
        for idx, row in enumerate(rows, start=1):
            if len(row) < 4:
                said.append(f"{table.name}: row {idx} has {len(row)} cells, expected 4")
                continue
            name = row[0].strip("`")
            if name not in table.columns:
                continue
            column = table.columns[name]
            expected_type = type_word(column)
            if row[1] != expected_type:
                said.append(f"{table.name}.{name}: the page says {row[1]!r}, the table is {expected_type!r}")
            expected_null = "yes" if column.nullable else "no"
            if row[2] != expected_null:
                said.append(f"{table.name}.{name}: the page says null {row[2]!r}, the table is {expected_null!r}")
    return said


def description_disagreements(page: str, live: Sequence[Table]) -> list[str]:
    """Report any documented column whose description cell is empty or missing."""
    said: list[str] = []
    written = tables_on(page)
    for table in live:
        rows = written.get(table.name)
        if rows is None:
            said.append(f"{table.name}: the page has no table of its columns")
            continue
        for idx, row in enumerate(rows, start=1):
            if len(row) < 4:
                said.append(f"{table.name}: row {idx} has {len(row)} cells, expected 4")
                continue
            name = row[0].strip("`")
            if not row[3].strip():
                said.append(f"{table.name}.{name}: the page says nothing of what it holds")
    return said


def index_disagreements(page: str, live: Sequence[Table]) -> list[str]:
    """Report any disagreement between the page's Indexes table and *live* keys and indexes."""
    said: list[str] = []
    written = tables_on(page)
    index_rows = written.get("Indexes")
    if index_rows is None:
        return ["Indexes: the page has no index table"]
    listed: dict[tuple[str, str], list[str]] = {}
    for idx, row in enumerate(index_rows, start=1):
        if len(row) < 3:
            said.append(f"Indexes: row {idx} has {len(row)} cells, expected 3")
            continue
        key = (row[1].strip("`"), row[0].strip("`"))
        columns = [col.strip().strip("`") for col in row[2].split(",") if col.strip()]
        if key in listed:
            said.append(f"{key[0]}: the page lists {key[1]} more than once")
            continue
        listed[key] = columns
    for table in live:
        pk = [column.name for column in table.primary_key.columns]
        if listed.pop((table.name, "the key"), None) != pk:
            said.append(f"{table.name}: the page's key is not {pk}")
        for index in sorted(table.indexes, key=lambda item: str(item.name)):
            columns = [column.name for column in index.columns]
            if listed.pop((table.name, str(index.name)), None) != columns:
                said.append(f"{table.name}: the page does not list {index.name} on {columns}")
    for table_name, index_name in sorted(listed):
        said.append(f"{table_name}: the page lists {index_name}, which the table does not have")
    return said


def disagreements(page: str, live: Sequence[Table]) -> list[str]:
    """Return every column, metadata, description, and index disagreement between *page* and *live*."""
    return [
        *column_order_disagreements(page, live),
        *column_metadata_disagreements(page, live),
        *description_disagreements(page, live),
        *index_disagreements(page, live),
    ]


# ---------------------------------------------------------------------------
# Formatting results and scanning/executing SQL and Python fences
# ---------------------------------------------------------------------------


def ulid_from_raw(value: object) -> str:
    """Normalize a raw database id value (``UUID``, 16-byte buffer, or ``str``) to a 26-char ULID string."""
    if isinstance(value, UUID):
        return str(ULID.from_uuid(value))
    if isinstance(value, (bytes, bytearray, memoryview)):
        return str(ULID.from_bytes(bytes(value)))
    if isinstance(value, str):
        return value
    msg = f"cannot normalize id value of type {type(value).__name__}"
    raise TypeError(msg)


def as_shown(columns: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """Format *columns* and *rows* as shown in a page's ``text`` result fence."""
    cells = [[_cell(value) for value in row] for row in rows]
    widths = [max([len(name), *(len(row[idx]) for row in cells)]) for idx, name in enumerate(columns)]

    def line(values: Sequence[str]) -> str:
        return " | ".join(value.ljust(width) for value, width in zip(values, widths, strict=True)).rstrip()

    return "\n".join([line(columns), "-+-".join("-" * width for width in widths), *(line(row) for row in cells)])


def split_sql(body: str) -> list[str]:
    """Split *body* into non-empty SQL statements outside string literals and line comments."""
    return _scan_sql(body)[0]


def extract_bind_names(sql: str) -> set[str]:
    """Return every ``:name`` bind parameter outside string literals, comments, and ``::`` casts."""
    return _scan_sql(sql)[1]


async def run_page(
    conn: AsyncConnection,
    page: str,
    binds: Mapping[str, BindValue],
    checks: Mapping[str, SqlCheck],
    not_run: Mapping[str, str],
) -> list[str]:
    """Execute every ``sql`` fence on *page* targeting *conn*'s engine inside rolled-back savepoints."""
    engine = "Postgres" if conn.dialect.name == "postgresql" else "SQLite"
    said: list[str] = []
    blocks = fences(page)

    this_engine_headings: set[str] = set()
    other_engine_headings: set[str] = set()
    for block in blocks:
        if block.language != "sql" or block.skipped:
            continue
        tag = engine_tag(block)
        if tag is None or tag == engine:
            this_engine_headings.add(block.heading)
        else:
            other_engine_headings.add(block.heading)

    other_only = other_engine_headings - this_engine_headings
    unused = {heading for heading in checks if heading not in other_only}
    seen_for_engine: set[str] = set()

    for idx, fence in enumerate(blocks):
        if fence.language != "sql":
            continue
        wide = [line for line in fence.body.splitlines() if len(line) > CODE_WIDTH]
        if wide:
            said.append(f"{fence.heading}: a line of {len(wide[0])} characters exceeds {CODE_WIDTH}")
        if fence.skipped:
            if fence.heading not in not_run or not not_run[fence.heading].strip():
                said.append(f"{fence.heading}: marked as not run, and no reason is given for it")
            continue
        tag = engine_tag(fence)
        if tag is not None and tag != engine:
            continue
        if fence.heading in seen_for_engine:
            said.append(f"{fence.heading}: more than one sql fence targets {engine}")
            continue
        seen_for_engine.add(fence.heading)

        statements, wanted = _scan_sql(fence.body)
        if not statements:
            said.append(f"{fence.heading}: sql fence holds no executable statement")
            continue
        missing = wanted - set(binds)
        if missing:
            said.append(f"{fence.heading}: the run gives no value for {sorted(missing)}")
            continue

        shown = following_text(blocks, idx, fence.heading)

        columns: tuple[str, ...] = ()
        rows: tuple[tuple[object, ...], ...] = ()
        rowcounts: list[int] = []
        try:
            async with conn.begin_nested() as nested:
                for stmt in statements:
                    stmt_wanted = extract_bind_names(stmt)
                    bound = text(stmt)
                    if stmt_wanted:
                        bound = bound.bindparams(
                            *(bindparam(name, value=binds[name].value, type_=binds[name].type_) for name in stmt_wanted)
                        )
                    result = await conn.execute(bound)
                    if result.returns_rows:
                        columns = tuple(map(str, result.keys()))
                        rows = tuple(tuple(row) for row in result.all())
                    else:
                        rowcounts.append(int(result.rowcount))
                await nested.rollback()
        except Exception as failure:
            said.append(f"{fence.heading}: did not run on {engine}: {type(failure).__name__}: {failure}")
            continue

        outcome = SqlResult(columns=columns, rows=rows, rowcounts=tuple(rowcounts))
        if shown is not None:
            if not columns:
                said.append(f"{fence.heading}: shows a text result, but the statement returned no rows")
            else:
                actual = as_shown(columns, rows)
                expected = shown.body.rstrip()
                if actual != expected:
                    said.append(
                        f"{fence.heading}: on {engine} the rows are not the rows the page shows\n"
                        f"expected:\n{expected}\nactual:\n{actual}"
                    )
        elif fence.heading in checks:
            unused.discard(fence.heading)
            if not checks[fence.heading](outcome):
                said.append(f"{fence.heading}: on {engine} the rows are not what the check expects")
        else:
            said.append(f"{fence.heading}: shows no result and no check is named for it")

    said.extend(f"{heading}: a check is named and no fence of that heading ran" for heading in sorted(unused))
    return said


def run_python_fences(page: str, given: Mapping[str, Any] | None = None) -> list[str]:
    """Execute every non-skipped ``python`` fence on *page* in one namespace, as the cells of one notebook.

    A fence may await at its top level. What a fence prints is held to the ``text`` fence
    that comes next. *given* holds the names the page leaves to its reader. Every file
    system the fences made is closed at the end.
    """
    said: list[str] = []
    namespace: dict[str, Any] = dict(given or {})
    opened: dict[int, AsyncVirtualFileSystem | VirtualFileSystem] = {}
    blocks = fences(page)
    with asyncio.Runner() as runner:
        for index, fence in enumerate(blocks):
            if fence.language != "python" or fence.skipped:
                continue
            wide = [line for line in fence.body.splitlines() if len(line) > CODE_WIDTH]
            if wide:
                said.append(f"{fence.heading}: python line of {len(wide[0])} characters exceeds {CODE_WIDTH}")
            printed = io.StringIO()
            try:
                with contextlib.redirect_stdout(printed):
                    awaited = eval(_compiled(fence), namespace)
                    if asyncio.iscoroutine(awaited):
                        runner.run(awaited)
            except Exception as failure:
                said.append(f"{fence.heading}: python fence raised {type(failure).__name__}: {failure}")
            after = blocks[index + 1] if index + 1 < len(blocks) else None
            stated = "print(" in fence.body and after is not None and after.language == "text"
            if after is not None and stated and printed.getvalue().rstrip("\n") != after.body:
                said.append(f"{fence.heading}: printed {printed.getvalue()!r} where the page states {after.body!r}")
            made = (
                value for value in namespace.values() if isinstance(value, AsyncVirtualFileSystem | VirtualFileSystem)
            )
            opened.update((id(value), value) for value in made)
        for made in opened.values():
            if isinstance(made, AsyncVirtualFileSystem):
                runner.run(made.close())
            else:
                made.close()
    return said


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _fence_open(line: str) -> tuple[str, int, str] | None:
    """Return ``(marker, width, language)`` when *line* opens a backtick or tilde fence."""
    stripped = line.lstrip()
    if not stripped or stripped[0] not in ("`", "~"):
        return None
    marker = stripped[0]
    width = len(stripped) - len(stripped.lstrip(marker))
    if width < 3:
        return None
    info = stripped[width:].strip()
    if marker == "`" and "`" in info:
        return None
    return (marker, width, info)


def _fence_close(line: str, marker: str, width: int) -> bool:
    """Return True when *line* closes a fence opened with *marker* of length *width*."""
    stripped = line.strip()
    return len(stripped) >= width and set(stripped) == {marker}


def _compiled(fence: Fence) -> CodeType:
    """The code of a ``python`` *fence*, which may await at its top level and inherits no import of this module."""
    flags = ast.PyCF_ALLOW_TOP_LEVEL_AWAIT
    return compile(fence.body, f"<{fence.heading}>", "exec", flags=flags, dont_inherit=True)


def _cell(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _scan_sql(sql: str) -> tuple[list[str], set[str]]:
    """Scan SQL in one pass over ``'...'`` literals and ``--`` comments, splitting statements and binds."""
    statements: list[str] = []
    binds: set[str] = set()
    buf: list[str] = []
    has_code = False
    i = 0
    length = len(sql)
    while i < length:
        ch = sql[i]
        if ch == "'":
            has_code = True
            buf.append(ch)
            i += 1
            while i < length:
                inner = sql[i]
                buf.append(inner)
                i += 1
                if inner == "'":
                    if i < length and sql[i] == "'":
                        buf.append("'")
                        i += 1
                    else:
                        break
        elif ch == "-" and i + 1 < length and sql[i + 1] == "-":
            while i < length and sql[i] != "\n":
                buf.append(sql[i])
                i += 1
            if i < length:
                buf.append(sql[i])
                i += 1
        elif ch == ";":
            if has_code:
                statements.append("".join(buf).strip())
            buf = []
            has_code = False
            i += 1
        elif ch == ":":
            if i + 1 < length and sql[i + 1] == ":":
                has_code = True
                buf.append("::")
                i += 2
            elif i + 1 < length and (sql[i + 1].isalpha() or sql[i + 1] == "_"):
                has_code = True
                start = i + 1
                end = start + 1
                while end < length and (sql[end].isalnum() or sql[end] == "_"):
                    end += 1
                binds.add(sql[start:end])
                buf.append(sql[i:end])
                i = end
            else:
                has_code = True
                buf.append(ch)
                i += 1
        else:
            if not ch.isspace():
                has_code = True
            buf.append(ch)
            i += 1
    if has_code:
        statements.append("".join(buf).strip())
    return (statements, binds)
