"""Database-level tests for ``history.py`` — SQLite range-join plan, Postgres LATERAL compilation, and edge branches."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, event, select
from sqlalchemy.dialects import postgresql

from tests.support.clocks import answers_cut_at_each_read
from tests.support.database_helpers import _url, writer_engine
from tests.support.integrity_contract import plant_rewrite
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.deadline import row_ceiling
from vfs.models import Entry
from vfs.offload import at_the_wall
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.dialects import POSTGRESQL
from vfs.storage.backends.database.history import batch_version_meta_statement
from vfs.storage.backends.database.membership import pair_select_statements
from vfs.storage.backends.database.version_reads import VersionReadTarget

if TYPE_CHECKING:
    from pathlib import Path as FsPath

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
SYSTEM = Authority.system()


async def test_sqlite_batch_query_uses_range_join_and_postgres_compiles_lateral(tmp_path: FsPath) -> None:
    """SQLite batch uses entry-driven COALESCE range-join (not full-history scan); Postgres compiles LATERAL."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    for name in ("/a.md", "/b.md"):
        for n in range(1, 6):
            assert (
                await storage.write(entries=[Entry(path=Path(name), content=f"{name}-v{n}\n")], authority=ALICE)
            ).success

    tables = storage._host.tables
    captured: list[tuple[str, Any]] = []

    def spy(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if "FROM floors" in statement or "AS floors" in statement:
            captured.append((statement, parameters))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    batch = await storage.versions(paths=[Path("/a.md"), Path("/b.md")], limit=2, authority=ALICE)
    event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)

    assert batch.success is True
    assert [(str(r.path), r.version) for r in batch.rows] == [
        ("/a.md", 5),
        ("/a.md", 4),
        ("/b.md", 5),
        ("/b.md", 4),
    ]
    assert set(batch.next_versions) == {Path("/a.md"), Path("/b.md")}
    assert len(captured) == 1
    sql, params = captured[0]
    async with storage._host.engine.connect() as conn:
        raw = await conn.get_raw_connection()
        driver_conn: Any = raw.driver_connection
        plan_rows = await driver_conn.execute_fetchall(f"EXPLAIN QUERY PLAN {sql}", params)
    plan = "\n".join(str(r) for r in plan_rows)
    # Must range-seek vfs_versions on (entry_id=? AND version_number>=?) rather than scanning all versions.
    assert "version_number>?" in plan or "version_number>=?" in plan, plan

    # Postgres LATERAL statement compiles cleanly against postgresql dialect.
    async with storage._host.session_factory() as session:
        eids = [
            row[0]
            for row in await session.execute(
                select(tables.entry.c.entry_id).where(tables.entry.c.kind == "file").order_by(tables.entry.c.path)
            )
        ]
    pg_stmt = batch_version_meta_statement(tables, POSTGRESQL, eids, page_size=2)
    pg_sql = str(pg_stmt.compile(dialect=postgresql.dialect()))
    assert "LATERAL" in pg_sql and "VALUES" in pg_sql

    subj = tables.version_subjects
    subj_cols = (subj.c.entry_id, subj.c.version_number, subj.c.principal_id)
    pg_subj = pair_select_statements(
        subj.c.entry_id,
        subj.c.version_number,
        subj_cols,
        POSTGRESQL,
        32_700,
        32_668,
        [(eids[0], 1)],
        order_by=subj_cols,
    )
    assert len(pg_subj) == 1
    pg_subj_sql = str(pg_subj[0].compile(dialect=postgresql.dialect()))
    assert "VALUES" in pg_subj_sql and "ORDER BY" in pg_subj_sql
    pg_unordered = pair_select_statements(
        subj.c.entry_id,
        subj.c.version_number,
        subj_cols,
        POSTGRESQL,
        32_700,
        32_668,
        [(eids[0], 1)],
    )
    assert "VALUES" in str(pg_unordered[0].compile(dialect=postgresql.dialect()))
    await storage.close()


async def test_history_direct_validation_road_empty_page_and_non_tuple_in(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cover direct storage validation, road directories, empty-page subject skip, and tuple_in=False."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await storage.mkdir(path=Path("/road"), authority=SYSTEM)).success
    assert (await storage.mkdir(path=Path("/road/sub"), authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/road/sub/f.md"), content="v1\n")], authority=SYSTEM)).success
    assert (
        await storage.grant(path=Path("/road/sub"), principal="alice", level="read_write", authority=SYSTEM)
    ).success
    assert (await storage.write(entries=[Entry(path=Path("/road/sub/f.md"), content="v2\n")], authority=ALICE)).success
    assert (await storage.grant(path=Path("/road/sub"), principal="bob", level="read", authority=SYSTEM)).success

    # Direct storage validation branches.
    assert (await storage.versions(paths=[Path("/road/sub/f.md")], after=f"1.{'a' * 20}", authority=BOB)).errors[
        0
    ].kind == ErrorKind.invalid
    assert (await storage.versions(path=Path("/road/sub/f.md"), after="bad", authority=BOB)).errors[
        0
    ].kind == ErrorKind.invalid
    assert (await storage.versions(path=Path("/road/sub/f.md"), limit=0, authority=BOB)).errors[
        0
    ].kind == ErrorKind.invalid

    # Road directory returns wrong_kind.
    road = await storage.versions(path=Path("/road"), authority=BOB)
    assert road.success is False and road.errors[0].kind == ErrorKind.wrong_kind

    # Empty page after v1 hits _fetch_subjects([]) cleanly.
    full = await storage.versions(path=Path("/road/sub/f.md"), authority=BOB)
    v1 = full.rows[-1]
    assert v1.version == 1 and v1.vid is not None
    after_v1 = await storage.versions(path=Path("/road/sub/f.md"), after=f"1.{v1.vid}", authority=BOB)
    assert after_v1.success is True and after_v1.rows == () and after_v1.next_versions == {}

    # Non-tuple_in (GENERIC) subjects fallback matches tuple_in=True.
    monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, tuple_in=False))
    fallback = await storage.versions(path=Path("/road/sub/f.md"), authority=BOB)
    assert fallback.success is True
    assert [(r.version, r.subjects) for r in fallback.rows] == [(2, ("alice",)), (1, ())]
    await storage.close()


async def test_versions_surfaces_accepted_as_version_only_on_marked_rows_and_keeps_cli_5_columns(
    tmp_path: FsPath,
) -> None:
    """accepted_as_version populates only marked rows (including across metadata gaps); CLI stays 5 TSV columns."""
    storage = DatabaseStorage(url=_url(tmp_path))
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=SYSTEM)
    try:
        assert (await fs.write(path="/note.txt", content="v1\n", authority=ALICE)).success is True
        # Metadata-only chmod ticks entry version 1 -> 2 while body-start stays at v1.
        assert (await fs.chmod("/note.txt", executable=True, authority=SYSTEM)).success is True
        await plant_rewrite(storage, "/note.txt", "accepted-body\n")
        acc = await fs.accept_body("/note.txt", authority=SYSTEM)
        assert acc.success is True and acc.one().version == 3

        listed = await fs.versions("/note.txt", authority=ALICE)
        assert listed.success is True
        assert [
            (r.version, r.actor, r.accepted_as_version, "accepted_as_version" in r.populated) for r in listed.rows
        ] == [
            (3, "system", None, False),
            (1, "alice", 3, True),
        ]

        # Plan 9 TSV CLI output stays fixed at 5 columns even when accepted_as_version is populated.
        cli_out = await fs.cli("versions /note.txt", authority=ALICE)
        assert cli_out.success is True
        lines = [line for line in cli_out.stdout.splitlines() if line]
        assert len(lines) == 2
        for line in lines:
            assert len(line.split("\t")) == 5
    finally:
        await fs.close()


@pytest.mark.slow
@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_postgres_versions_and_read_versions_handle_past_row_constructor_limit(env_var: str) -> None:
    """versions() serves 7,275 and 10,000 paths and _read_versions() serves 7,300 pairs on Postgres in one statement."""
    async with server_storage(env_var) as storage:
        assert (await storage.mkdir(path=Path("/bulk"), authority=SYSTEM)).success is True
        entries = [Entry(path=Path(f"/bulk/f{n:05}.txt"), content=f"body-{n}\n") for n in range(10_000)]
        assert (await storage.write(entries=entries, authority=ALICE)).success is True
        paths = [entry.path for entry in entries]

        subject_stmts: list[str] = []

        def spy(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
            if "vfs_version_subjects" in statement:
                subject_stmts.append(statement)

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
        try:
            for count in (7_275, 10_000):
                subject_stmts.clear()
                listed = await storage.versions(paths=paths[:count], authority=ALICE)
                assert listed.success is True, listed.errors
                assert len(listed.rows) == count
                assert all(row.version == 1 and row.actor == "alice" for row in listed.rows)
                assert len(subject_stmts) == 1
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)

        # Also exercise the version_reads.py pair lookup sibling past 7,274 historical targets.
        re_entries = [Entry(path=p, content=f"v2-{i}\n") for i, p in enumerate(paths[:7_300])]
        assert (await storage.write(entries=re_entries, authority=ALICE)).success is True
        targets = [VersionReadTarget(path=p, version=1) for p in paths[:7_300]]
        read_res = await storage._read_versions(targets=targets, authority=ALICE)
        assert read_res.success is True, read_res.errors
        assert len(read_res.rows) == 7_300
        assert read_res.rows[0].content == "body-0\n"
        assert read_res.rows[-1].content == "body-7299\n"


async def _with_histories(storage: DatabaseStorage, names: list[str], versions: int) -> None:
    """Each of *names* written *versions* times by alice, so each has that many versions."""
    for number in range(1, versions + 1):
        entries = [Entry(path=Path(name), content=f"{name}-v{number}\n") for name in names]
        assert (await storage.write(entries=entries, authority=ALICE)).success is True


async def test_a_row_ceiling_below_the_page_cuts_one_files_history_and_gives_the_key_to_go_on(
    tmp_path: FsPath,
) -> None:
    """Guards the single-file bound: a ceiling that cut the page unsaid, or a cut that left no key to go on from."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    await _with_histories(storage, ["/a.md"], 5)
    seen: list[int] = []
    after: str | None = None
    with row_ceiling(2):
        for expected in ([5, 4], [3, 2]):
            page = await storage.versions(path=Path("/a.md"), after=after, authority=ALICE)
            assert [row.version for row in page.rows] == expected
            assert [(error.kind, error.severity, error.message) for error in page.errors] == [
                (
                    ErrorKind.truncated,
                    Severity.warning,
                    "Truncated: versions reached the 2-row ceiling; narrow paths or limit",
                )
            ]
            seen += expected
            after = page.next_versions[Path("/a.md")]
        last = await storage.versions(path=Path("/a.md"), after=after, authority=ALICE)
    assert seen + [row.version for row in last.rows] == [5, 4, 3, 2, 1]
    assert (list(last.errors), last.next_versions) == ([], {})
    await storage.close()


async def test_a_file_with_no_version_row_is_passed_over_in_a_batch(tmp_path: FsPath) -> None:
    """Guards the batch's regrouping: a live file whose version rows are gone must cost the others nothing."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    names = ["/a.md", "/b.md", "/c.md"]
    await _with_histories(storage, names, 2)
    tables = storage._host.tables
    async with writer_engine(storage._host.engine).begin() as conn:
        bare = (await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/b.md"))).scalar_one()
        await conn.execute(delete(tables.versions).where(tables.versions.c.entry_id == bare))
    batch = await storage.versions(paths=[Path(name) for name in names], limit=2, authority=ALICE)
    assert batch.success is True
    assert [(str(row.path), row.version) for row in batch.rows] == [
        ("/a.md", 2),
        ("/a.md", 1),
        ("/c.md", 2),
        ("/c.md", 1),
    ]
    assert batch.next_versions == {}
    await storage.close()


@pytest.mark.parametrize("batch", [False, True], ids=["one file", "a batch read in several chunks"])
async def test_a_history_the_wall_ends_part_way_keeps_what_it_read_and_says_it_was_cut(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch, batch: bool
) -> None:
    """Guards every read of the deadline in ``versions``: a cut that raises, invents a row, or goes unsaid.

    The clock goes late at each read in turn. Six files of one version under a ceiling of six
    rows are read three files to a chunk, so the batch is cut before its first chunk and between the two.
    """
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    names = [f"/f{number}.md" for number in range(6)]
    await _with_histories(storage, names, 1)

    async def listed() -> Any:
        with row_ceiling(len(names)):
            if batch:
                return await storage.versions(paths=[Path(name) for name in names], limit=1, authority=ALICE)
            return await storage.versions(path=Path(names[0]), authority=ALICE)

    monkeypatch.setattr("vfs.deadline.monotonic", lambda: 0.0)
    whole = [str(row.path) for row in (await listed()).rows]
    assert whole == (names if batch else names[:1])
    cuts = await answers_cut_at_each_read(monkeypatch, listed)
    assert sorted({len(cut.rows) for cut in cuts}) == ([0, 3] if batch else [0])
    for cut in cuts:
        assert cut.success is True
        assert [str(row.path) for row in cut.rows] == whole[: len(cut.rows)]
        walls = [error for error in cut.errors if at_the_wall(error)]
        assert [wall.severity for wall in walls] == [Severity.warning]
        assert walls[0].message.endswith("narrow paths or limit")
    await storage.close()
