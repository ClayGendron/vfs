"""Hold the three SQL reference pages to their live tables, indexes, Python examples, and SQL queries."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Final, NamedTuple

import pytest
from sqlalchemy import Table, text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support.kernel_store import BOTH_ENGINES
from tests.support.pages import (
    Fence,
    SqlResult,
    column_metadata_disagreements,
    column_order_disagreements,
    description_disagreements,
    engine_tag,
    fences,
    following_text,
    index_disagreements,
    run_page,
    run_python_fences,
    tables_on,
    ulid_from_raw,
)
from tests.support.records_run import BuiltRun, build_records_run
from tests.support.server_schemas import server_schema
from vfs.models.kernel_rows import build_kernel_tables
from vfs.models.rows import build_vfs_tables

REPO: Final = Path(__file__).resolve().parents[2]
REF_DIR: Final = REPO / "documentation" / "reference"

_SERVER_URLS: Final[dict[str, str]] = {
    "postgres": "VFS_TEST_POSTGRES_URL",
    "postgres_psycopg": "VFS_TEST_POSTGRES_PSYCOPG_URL",
}

RunCheck = Callable[[SqlResult, BuiltRun], bool]


class PageSpec(NamedTuple):
    """One SQL reference page bound to its live tables and per-page query verification rules."""

    name: str
    path: Path
    tables: tuple[Table, ...]
    checks: Mapping[str, RunCheck]
    single_engine_reasons: Mapping[str, str]
    not_run: Mapping[str, str]


def _as_number(value: object) -> float:
    assert isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
    return float(value)


def _check_slowest_mean_and_max(outcome: SqlResult, run: BuiltRun) -> bool:
    if not outcome.rows:
        return False
    verbs = {str(row[0]) for row in outcome.rows}
    if verbs != set(run.logged_verbs):
        return False
    prev_max: float | None = None
    for row in outcome.rows:
        count = int(row[1])  # ty: ignore[invalid-argument-type]
        mean_ns = _as_number(row[2])
        max_ns = _as_number(row[3])
        if count < 1 or mean_ns < 0 or max_ns < mean_ns:
            return False
        if prev_max is not None and max_ns > prev_max:
            return False
        prev_max = max_ns
    return True


def _check_slowest_percentile(outcome: SqlResult, run: BuiltRun) -> bool:
    if not outcome.rows:
        return False
    verbs = {str(row[0]) for row in outcome.rows}
    if verbs != set(run.logged_verbs):
        return False
    prev_p95: float | None = None
    for row in outcome.rows:
        p95_ns = _as_number(row[1])
        if p95_ns < 0:
            return False
        if prev_p95 is not None and p95_ns > prev_p95:
            return False
        prev_p95 = p95_ns
    return True


def _check_window_complete(outcome: SqlResult, run: BuiltRun) -> bool:
    by_state: dict[str, list[tuple[object, ...]]] = {}
    for row in outcome.rows:
        by_state.setdefault(str(row[0]), []).append(row)
    lost = by_state.get("lost", [])
    unknown = by_state.get("unknown", [])
    if len(outcome.rows) != 2 or len(lost) != 1 or len(unknown) != 1:
        return False
    lost_row = lost[0]
    unknown_row = unknown[0]
    return (
        ulid_from_raw(lost_row[1]) == run.primary_writer
        and int(lost_row[7]) == 1  # ty: ignore[invalid-argument-type]
        and str(lost_row[8]) == "never_lands"
        and ulid_from_raw(unknown_row[1]) == run.crashed_writer
        and unknown_row[6] is None
    )


def _check_end_writer(outcome: SqlResult, _run: BuiltRun) -> bool:
    return outcome.rowcounts == (1,)


def _check_claims_in_doubt(outcome: SqlResult, _run: BuiltRun) -> bool:
    return outcome.rows == ()


def _check_remove_by_hand(outcome: SqlResult, run: BuiltRun) -> bool:
    return outcome.rowcounts == (0, run.primary_subject_count, run.primary_call_count, 1, 1)


def _record_pages() -> tuple[PageSpec, ...]:
    kernel = build_kernel_tables()
    mount = build_vfs_tables()
    return (
        PageSpec(
            name="call-log",
            path=REF_DIR / "call-log.md",
            tables=(
                kernel.calls,
                kernel.call_claims,
                kernel.call_subjects,
                kernel.call_writers,
                kernel.call_losses,
            ),
            checks={
                "The slowest verbs, by mean and by longest": _check_slowest_mean_and_max,
                "The slowest verbs, by percentile": _check_slowest_percentile,
                "Whether a window is complete": _check_window_complete,
                "Calls to connected servers still in doubt": _check_claims_in_doubt,
                "Ending a writer known to be gone": _check_end_writer,
                "Removing rows by hand": _check_remove_by_hand,
            },
            single_engine_reasons={
                "The slowest verbs, by percentile": "SQLite has no percentile_cont aggregate function",
            },
            not_run={},
        ),
        PageSpec(
            name="rights-history",
            path=REF_DIR / "rights-history.md",
            tables=(mount.rights_history, mount.rights_history_subjects),
            checks={},
            single_engine_reasons={},
            not_run={},
        ),
        PageSpec(
            name="trash-history",
            path=REF_DIR / "trash-history.md",
            tables=(mount.trash_history, mount.trash_history_subjects, mount.trash_history_entries),
            checks={},
            single_engine_reasons={},
            not_run={},
        ),
    )


RECORD_PAGES: Final[tuple[PageSpec, ...]] = _record_pages()
PAGE_PARAMS: Final = [pytest.param(spec, id=spec.name) for spec in RECORD_PAGES]


@pytest.fixture(scope="session", params=BOTH_ENGINES)
def built_run(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Iterator[BuiltRun]:
    """Build the shared scripted run once per engine for the whole test session."""
    kind = request.param
    if kind == "file":
        db_path = tmp_path_factory.mktemp("records_run") / "records.db"
        url = f"sqlite+aiosqlite:///{db_path}"
        yield asyncio.run(build_records_run(url, sqlite_path=str(db_path)))
        return
    with server_schema(_SERVER_URLS[kind]) as (url, schema):
        yield asyncio.run(build_records_run(url, schema=schema))


@pytest.mark.parametrize("spec", PAGE_PARAMS)
def test_every_table_of_the_page_has_its_columns_in_order(spec: PageSpec) -> None:
    """Every table on the page lists all live columns with no omissions, extras, duplicates, or reordering."""
    page = spec.path.read_text(encoding="utf-8")
    assert column_order_disagreements(page, spec.tables) == []


@pytest.mark.parametrize("spec", PAGE_PARAMS)
def test_every_columns_type_key_and_null_rule_are_the_tables(spec: PageSpec) -> None:
    """Every documented column matches its live type word, primary-key marker, and null rule."""
    page = spec.path.read_text(encoding="utf-8")
    assert column_metadata_disagreements(page, spec.tables) == []


@pytest.mark.parametrize("spec", PAGE_PARAMS)
def test_no_column_is_left_undescribed(spec: PageSpec) -> None:
    """Every documented column carries a non-empty prose description."""
    page = spec.path.read_text(encoding="utf-8")
    assert description_disagreements(page, spec.tables) == []


@pytest.mark.parametrize("spec", PAGE_PARAMS)
def test_the_pages_indexes_are_the_tables(spec: PageSpec) -> None:
    """The page's Indexes table lists every table's primary key and secondary indexes and nothing else."""
    page = spec.path.read_text(encoding="utf-8")
    assert index_disagreements(page, spec.tables) == []


@pytest.mark.parametrize("spec", PAGE_PARAMS)
async def test_every_sql_fence_runs_and_answers_as_shown_or_as_checked(spec: PageSpec, built_run: BuiltRun) -> None:
    """Every SQL query on the page executes on SQLite and Postgres and matches its shown rows or check."""
    page = spec.path.read_text(encoding="utf-8")
    bound_checks = {
        heading: (lambda outcome, fn=check_fn: fn(outcome, built_run)) for heading, check_fn in spec.checks.items()
    }
    engine = create_async_engine(built_run.url)
    try:
        async with engine.connect() as conn:
            if built_run.schema is not None:
                await conn.execute(text(f"SET search_path TO {built_run.schema}"))
            failures = await run_page(conn, page, built_run.binds, bound_checks, spec.not_run)
            assert failures == [], "\n".join(failures)
    finally:
        await engine.dispose()


@pytest.mark.parametrize("spec", PAGE_PARAMS)
def test_every_python_fence_runs(spec: PageSpec) -> None:
    """Every non-skipped Python fence on the page executes cleanly in one shared namespace."""
    page = spec.path.read_text(encoding="utf-8")
    python_blocks = [block for block in fences(page) if block.language == "python" and not block.skipped]
    assert python_blocks, f"{spec.name} has no runnable python fence"
    assert run_python_fences(page) == []


def test_every_table_of_the_three_records_is_on_one_page() -> None:
    """Every vfs_call*, vfs_rights_history*, and vfs_trash_history* table lives on exactly one page."""
    kernel = build_kernel_tables()
    mount = build_vfs_tables()
    expected = {
        *(name for name in kernel.metadata.tables if name.startswith("vfs_call")),
        *(name for name in mount.metadata.tables if name.startswith(("vfs_rights_history", "vfs_trash_history"))),
    }
    registered: dict[str, list[str]] = {}
    documented: dict[str, list[str]] = {}
    for spec in RECORD_PAGES:
        for table in spec.tables:
            registered.setdefault(table.name, []).append(spec.name)
        page_tables = {name for name in tables_on(spec.path.read_text(encoding="utf-8")) if name.startswith("vfs_")}
        assert page_tables == {table.name for table in spec.tables}
        for name in page_tables:
            documented.setdefault(name, []).append(spec.name)
    assert {name: pages for name, pages in registered.items() if len(pages) > 1} == {}
    assert {name: pages for name, pages in documented.items() if len(pages) > 1} == {}
    assert set(registered) == expected
    assert set(documented) == expected


def test_every_check_and_every_reason_names_a_fence_that_exists() -> None:
    """Every entry in checks, not_run, and single_engine_reasons matches an existing SQL fence with the right role."""
    problems: list[str] = []
    for spec in RECORD_PAGES:
        blocks = fences(spec.path.read_text(encoding="utf-8"))
        sql_by_heading: dict[str, list[tuple[int, Fence]]] = {}
        for idx, block in enumerate(blocks):
            if block.language == "sql":
                sql_by_heading.setdefault(block.heading, []).append((idx, block))

        for heading in spec.checks:
            entries = sql_by_heading.get(heading, [])
            active = [(idx, blk) for idx, blk in entries if not blk.skipped]
            if not active:
                problems.append(f"{spec.name}: check {heading!r} names no runnable sql fence")
                continue
            if any(following_text(blocks, idx, heading) is not None for idx, _ in active):
                problems.append(f"{spec.name}: check {heading!r} also has a text shown result")

        for heading in spec.not_run:
            entries = sql_by_heading.get(heading, [])
            if not any(blk.skipped for _, blk in entries):
                problems.append(f"{spec.name}: not_run {heading!r} names no skipped sql fence")

        for heading in spec.single_engine_reasons:
            entries = sql_by_heading.get(heading, [])
            tags = {engine_tag(blk) for _, blk in entries if not blk.skipped}
            if tags not in ({"Postgres"}, {"SQLite"}):
                problems.append(f"{spec.name}: single_engine_reason {heading!r} does not name a single-engine fence")
    assert problems == [], "\n".join(problems)


def test_a_fence_for_one_engine_has_its_twin_or_a_reason() -> None:
    """Any engine-tagged SQL fence has a twin or a documented reason and never mixes with untagged fences."""
    problems: list[str] = []
    for spec in RECORD_PAGES:
        blocks = fences(spec.path.read_text(encoding="utf-8"))
        tags_by_heading: dict[str, list[str | None]] = {}
        for block in blocks:
            if block.language == "sql" and not block.skipped:
                tags_by_heading.setdefault(block.heading, []).append(engine_tag(block))

        for heading, tags in tags_by_heading.items():
            tag_set = set(tags)
            if None in tag_set and len(tag_set) > 1:
                problems.append(f"{spec.name}: {heading!r} mixes untagged and engine-tagged sql fences")
                continue
            if tag_set == {None} or tag_set == {"Postgres", "SQLite"}:
                continue
            if heading not in spec.single_engine_reasons or not spec.single_engine_reasons[heading].strip():
                named_tags = sorted(tag for tag in tag_set if tag is not None)
                problems.append(f"{spec.name}: single-engine fence {heading!r} ({named_tags}) has no twin or reason")
    assert problems == [], "\n".join(problems)
