"""A working model of the check that holds a reference page to its tables and runs its queries on both engines.

Run from the repository root, with a Postgres server at part 5's URL:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_9_a_page_held_to_its_tables_and_its_queries.py``

The page is ``part_9_stand_in_page.md`` beside this file: two column tables, an index table, four queries and
one fence marked as not run. The tables are stand-ins with the columns the queries use. The probe does four
things and prints what each found:

1. It reads the page's column tables and index table and compares them with the live tables.
2. It makes eight changes to the page or to a table, one at a time, and prints what the comparison says.
3. It fills the tables with the page's short run and runs every ``sql`` fence on SQLite and on Postgres. A
   fence followed by a ``text`` fence must print exactly that; any other must be named with a check here.
4. It makes three changes to a query or its shown result and prints what the runner says.

The clock is read here because this is a probe, and no test asserts on it.
"""

import asyncio
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, ".")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import part_5_what_the_subjects_and_the_lookups_cost as part_5
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Index, Integer, MetaData, String, Table, Text, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from ulid import ULID

from vfs.models.rows import BytewiseString, ULIDKey

PAGE = Path(__file__).with_name("part_9_stand_in_page.md")
CODE_WIDTH = 64

# What the page calls each column type. A type that is not here fails the comparison.
TYPE_WORDS: tuple[tuple[type, str], ...] = (
    (ULIDKey, "id"),
    (BigInteger, "big integer"),
    (Integer, "integer"),
    (Boolean, "boolean"),
    (DateTime, "time"),
    (BytewiseString, "text"),
    (String, "text"),
    (Text, "text"),
)


# ---------------------------------------------------------------------------
# Reading the page
# ---------------------------------------------------------------------------


class Fence(NamedTuple):
    """One fenced block: its language, its lines, the heading it sits under, and whether it is marked as not run."""

    language: str
    body: str
    heading: str
    skipped: bool


def fences(page: str) -> list[Fence]:
    found: list[Fence] = []
    heading, language, lines, skip = "", None, [], False
    for line in page.splitlines():
        if language is None:
            if line.startswith("#"):
                heading = line.lstrip("# ").strip()
            elif line.strip() == "<!-- skip: next -->":
                skip = True
            elif line.startswith("```"):
                language, lines = line[3:].strip(), []
        elif line.startswith("```"):
            found.append(Fence(language, "\n".join(lines), heading, skip))
            language, skip = None, False
        else:
            lines.append(line)
    return found


def tables_on(page: str) -> dict[str, list[list[str]]]:
    """Each Markdown table of the page, by the heading it sits under: its rows of cells, without the header."""
    found: dict[str, list[list[str]]] = {}
    heading, in_fence = "", False
    for line in page.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        elif in_fence:
            continue
        elif line.startswith("#"):
            heading = line.lstrip("# ").strip().strip("`")
        elif line.startswith("|") and not set(line) <= set("|-: "):
            found.setdefault(heading, []).append([cell.strip() for cell in line.strip("|").split("|")])
    return {name: rows[1:] for name, rows in found.items()}


# ---------------------------------------------------------------------------
# Comparing the page with the tables
# ---------------------------------------------------------------------------


def type_word(column: Column) -> str:
    for kind, word in TYPE_WORDS:
        if isinstance(column.type, kind):
            return word + (", key" if column.primary_key else "")
    return f"a type the page has no word for: {column.type!r}"


def disagreements(page: str, live: Sequence[Table]) -> list[str]:
    """Every way the page's column tables and index table differ from *live*; empty when they agree."""
    said: list[str] = []
    written = tables_on(page)
    for table in live:
        rows = written.get(table.name)
        if rows is None:
            said.append(f"{table.name}: the page has no table of its columns")
            continue
        on_page = [row[0].strip("`") for row in rows]
        in_code = [column.name for column in table.columns]
        for name in in_code:
            if name not in on_page:
                said.append(f"{table.name}.{name}: in the table and not on the page")
        for name in on_page:
            if name not in in_code:
                said.append(f"{table.name}.{name}: on the page and not in the table")
        if sorted(on_page) == sorted(in_code) and on_page != in_code:
            said.append(f"{table.name}: the page lists the columns in another order")
        for row in rows:
            name = row[0].strip("`")
            if name not in table.columns:
                continue
            column = table.columns[name]
            if row[1] != type_word(column):
                said.append(f"{table.name}.{name}: the page says {row[1]!r}, the table is {type_word(column)!r}")
            null = "yes" if column.nullable else "no"
            if row[2] != null:
                said.append(f"{table.name}.{name}: the page says null {row[2]!r}, the table is {null!r}")
            if not row[3].strip():
                said.append(f"{table.name}.{name}: the page says nothing of what it holds")
    listed = {
        (row[1].strip("`"), row[0].strip("`")): [c.strip().strip("`") for c in row[2].split(",")]
        for row in written.get("Indexes", [])
    }
    for table in live:
        key = [column.name for column in table.primary_key.columns]
        if listed.pop((table.name, "the key"), None) != key:
            said.append(f"{table.name}: the page's key is not {key}")
        for index in sorted(table.indexes, key=lambda i: str(i.name)):
            columns = [column.name for column in index.columns]
            if listed.pop((table.name, str(index.name)), None) != columns:
                said.append(f"{table.name}: the page does not list {index.name} on {columns}")
    said.extend(f"{table}: the page lists {name}, which the table does not have" for table, name in listed)
    return said


# ---------------------------------------------------------------------------
# Running the page's queries
# ---------------------------------------------------------------------------


def as_shown(columns: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """A result as the page shows it: the names, a rule, and one line a row, padded to the widest cell."""
    cells = [[_cell(value) for value in row] for row in rows]
    widths = [max(len(name), *(len(row[n]) for row in cells)) for n, name in enumerate(columns)]

    def line(values: Sequence[str]) -> str:
        return " | ".join(value.ljust(width) for value, width in zip(values, widths, strict=True)).rstrip()

    return "\n".join([line(columns), "-+-".join("-" * width for width in widths), *(line(row) for row in cells)])


def _cell(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


Check = Callable[[Sequence[Sequence[object]]], bool]


async def run_page(
    conn: AsyncConnection, page: str, binds: Mapping[str, object], checks: Mapping[str, Check], not_run: Sequence[str]
) -> list[str]:
    """Run every ``sql`` fence of *page* that is for this engine; every way a fence fails, empty when none does."""
    engine = "Postgres" if conn.dialect.name == "postgresql" else "SQLite"
    said: list[str] = []
    blocks = fences(page)
    unused = set(checks)
    for n, fence in enumerate(blocks):
        if fence.language != "sql":
            continue
        wide = [line for line in fence.body.splitlines() if len(line) > CODE_WIDTH]
        if wide:
            said.append(f"{fence.heading}: a line of {len(wide[0])} characters")
        if fence.skipped:
            if fence.heading not in not_run:
                said.append(f"{fence.heading}: marked as not run, and no reason is given for it")
            continue
        first = fence.body.splitlines()[0].strip()
        if first.startswith("-- ") and first[3:] in ("Postgres", "SQLite") and first[3:] != engine:
            continue
        shown = next((b for b in blocks[n + 1 :] if b.heading == fence.heading and b.language == "text"), None)
        wanted = {name for name in re.findall(r"(?<!:):([a-z_]+)", fence.body)}
        missing = wanted - set(binds)
        if missing:
            said.append(f"{fence.heading}: the run gives no value for {sorted(missing)}")
            continue
        try:
            async with conn.begin_nested():
                result = await conn.execute(text(fence.body.rstrip().rstrip(";")), {k: binds[k] for k in wanted})
                rows = [tuple(row) for row in result.all()]
                columns = list(result.keys())
        except Exception as failure:  # a probe: the failure is what is reported
            said.append(f"{fence.heading}: did not run on {engine}: {type(failure).__name__}")
            continue
        if shown is not None:
            if as_shown(columns, rows) != shown.body.rstrip():
                said.append(f"{fence.heading}: on {engine} the rows are not the rows the page shows")
        elif fence.heading in checks:
            unused.discard(fence.heading)
            if not checks[fence.heading](rows):
                said.append(f"{fence.heading}: on {engine} the rows are not what the check expects")
        else:
            said.append(f"{fence.heading}: shows no result and no check is named for it")
    said.extend(f"{heading}: a check is named and no fence of that heading ran" for heading in sorted(unused))
    return said


# ---------------------------------------------------------------------------
# The stand-in tables and the page's short run
# ---------------------------------------------------------------------------


def stand_ins(schema: str | None) -> tuple[MetaData, Table, Table, Table, Table]:
    metadata = MetaData(schema=schema)
    calls = Table(
        "probe_calls",
        metadata,
        Column("call_id", ULIDKey(), primary_key=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("elapsed_ns", BigInteger),
        Column("verb", String(32), nullable=False),
        Column("status", String(16), nullable=False),
        Column("actor", BytewiseString(255), nullable=False),
        Column("path", BytewiseString(1024)),
        Column("clipped", Boolean, nullable=False),
        Index("ix_probe_calls_started_at", "started_at"),
        Index("ix_probe_calls_actor", "actor", "started_at"),
    )
    subjects = Table(
        "probe_call_subjects",
        metadata,
        Column("call_id", ULIDKey(), primary_key=True),
        Column("principal_id", BytewiseString(255), primary_key=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Index("ix_probe_call_subjects_principal", "principal_id", "started_at"),
    )
    writers = Table(
        "probe_call_writers",
        metadata,
        Column("writer", ULIDKey(), primary_key=True),
        Column("complete_through", DateTime(timezone=True), nullable=False),
        Column("ended_at", DateTime(timezone=True)),
    )
    losses = Table(
        "probe_call_losses",
        metadata,
        Column("writer", ULIDKey(), primary_key=True),
        Column("episode", Integer, primary_key=True),
        Column("reason", String(16), nullable=False),
        Column("rows", Integer, nullable=False),
        Column("first_started_at", DateTime(timezone=True), nullable=False),
        Column("last_started_at", DateTime(timezone=True), nullable=False),
    )
    return metadata, calls, subjects, writers, losses


def at(day: int, minute: int) -> datetime:
    return datetime(2026, 12, day, 9, minute, tzinfo=UTC)


async def the_run(
    conn: AsyncConnection, calls: Table, subjects: Table, writers: Table, losses: Table
) -> dict[str, object]:
    """The page's short run, written as rows; the values a query's parameters take."""
    made = [
        (at(1, 0), "write", "alice@example.com", "/reports/q3.md", "alice@example.com"),
        (at(1, 1), "read", "alice@example.com", "/reports/q3.md", "alice@example.com"),
        (at(1, 5), "grep", "agent-7", "/reports", "alice@example.com"),
        (at(1, 6), "grep", "agent-7", "/reports", "alice@example.com"),
        (at(1, 7), "write", "agent-7", "/reports/notes.md", "alice@example.com"),
        (at(2, 0), "read", "bob@example.com", "/reports/q3.md", "bob@example.com"),
    ]
    for started, verb, actor, path, subject in made:
        call_id = str(ULID.from_datetime(started))
        row = {"call_id": call_id, "started_at": started, "elapsed_ns": 1_000_000, "verb": verb, "status": "ok"}
        await conn.execute(calls.insert(), {**row, "actor": actor, "path": path, "clipped": False})
        await conn.execute(subjects.insert(), {"call_id": call_id, "principal_id": subject, "started_at": started})
    writer = str(ULID.from_datetime(at(1, 0)))
    await conn.execute(writers.insert(), {"writer": writer, "complete_through": at(2, 0), "ended_at": at(2, 1)})
    lost = {"writer": writer, "episode": 1, "reason": "bound", "rows": 3}
    await conn.execute(losses.insert(), {**lost, "first_started_at": at(1, 30), "last_started_at": at(1, 31)})
    return {"since": at(1, 0), "until": at(1, 59)}


# ---------------------------------------------------------------------------
# The four parts
# ---------------------------------------------------------------------------

PAGE_CHANGES: tuple[tuple[str, str, str], ...] = (
    ("a column's row is taken off the page", "| `elapsed_ns` | big integer | yes | How long it ran. |\n", ""),
    ("a column is renamed on the page", "| `verb` | text | no |", "| `op` | text | no |"),
    ("a type is changed on the page", "| `elapsed_ns` | big integer |", "| `elapsed_ns` | integer |"),
    ("a null rule is changed on the page", "| `path` | text | yes |", "| `path` | text | no |"),
    ("a key is dropped from the page", "| `principal_id` | text, key |", "| `principal_id` | text |"),
    (
        "an index's columns are changed on the page",
        "| `probe_calls` | `actor`, `started_at` |",
        "| `probe_calls` | `actor` |",
    ),
    (
        "a description is left empty",
        "| `clipped` | boolean | no | Whether text was cut. |",
        "| `clipped` | boolean | no | |",
    ),
)

QUERY_CHANGES: tuple[tuple[str, str, str], ...] = (
    ("a shown row is changed", "read  | /reports/q3.md | ok", "read  | /reports/q4.md | ok"),
    ("a query names a column that is gone", "SELECT verb, path, status", "SELECT verb, path, outcome"),
    (
        "a query's order is reversed",
        " WHERE actor = 'alice@example.com'\n ORDER BY started_at;",
        " WHERE actor = 'alice@example.com'\n ORDER BY started_at DESC;",
    ),
)


def complete_check(rows: Sequence[Sequence[object]]) -> bool:
    return len(rows) == 1 and rows[0][0] == "lost" and rows[0][2] == 3 and rows[0][3] == "bound"


async def on_engine(engine: AsyncEngine, schema: str | None, page: str) -> None:
    metadata, calls, subjects, writers, losses = stand_ins(schema)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    checks = {"Whether a window is complete": complete_check}
    not_run = ("The slowest verbs, by percentile",)
    began = time.perf_counter()
    async with engine.connect() as conn:
        if schema is not None:
            await conn.execute(text(f"SET search_path TO {schema}"))
        binds = await the_run(conn, calls, subjects, writers, losses)
        ran = sum(1 for f in fences(page) if f.language == "sql" and not f.skipped)
        said = await run_page(conn, page, binds, checks, not_run)
        elapsed = (time.perf_counter() - began) * 1000
        print(f"- The page as written: {len(said)} failures of {ran} fences, {elapsed:.0f} ms with the run.")
        for line in said:
            print(f"  - {line}")
        for name, old, new in QUERY_CHANGES:
            assert page.count(old) == 1, name
            said = await run_page(conn, page.replace(old, new), binds, checks, not_run)
            print(f"- When {name}: {'; '.join(said) or 'nothing is said'}")
        said = await run_page(conn, page, binds, {}, ())
        print(f"- With no check and no reason named: {'; '.join(said)}")
        await conn.rollback()
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)


async def main() -> None:
    page = PAGE.read_text()
    _, calls, subjects, _, _ = stand_ins(None)
    print("## The page's tables against the live tables\n")
    said = disagreements(page, [calls, subjects])
    print(
        f"- The page as written: {len(said)} disagreements over {len(calls.columns) + len(subjects.columns)} columns and 5 indexes."
    )
    for name, old, new in PAGE_CHANGES:
        assert page.count(old) == 1, name
        print(
            f"- When {name}: {'; '.join(disagreements(page.replace(old, new), [calls, subjects])) or 'nothing is said'}"
        )
    metadata, calls, subjects, _, _ = stand_ins(None)
    calls.append_column(Column("job_id", BytewiseString(32)))
    print(f"- When a column is added to the table: {'; '.join(disagreements(page, [calls, subjects]))}")
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
        engine = create_async_engine(f"sqlite+aiosqlite:///{scratch}/page.sqlite")
        print("\n## The page's queries on SQLite\n")
        await on_engine(engine, None, page)
        await engine.dispose()
    schema = f"probe_{ULID()!s}".lower()
    engine = create_async_engine(part_5.POSTGRES_URL)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    print("\n## The page's queries on Postgres\n")
    try:
        await on_engine(engine, schema, page)
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
