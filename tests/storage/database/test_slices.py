"""The byte slice of a stored body: each form rendered without a server, then cut by each engine.

The rendering tests pin each tuned dialect's spelling and bind count on
every run. The engine tests seed ``vfs_content`` and ``vfs_blobs`` of a
provisioned storage through Core, so the columns (and on Postgres the
``EXTERNAL`` bytes column) are the schema's own, and compare every slice
with Python's slice of the encoded body.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import LargeBinary, delete, event, func, insert, literal, literal_column, select, union_all, update
from sqlalchemy.dialects import postgresql, sqlite
from ulid import ULID

from tests.support.database_helpers import _fresh_url, begin_as_writer
from tests.support.server_schemas import DRIVER_LEGS, ENGINE_LEGS, server_storage
from vfs import params
from vfs.authority import Authority, Principal
from vfs.models import Change, Entry
from vfs.models.rows import build_vfs_tables
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind, ResultError, Rows, classified
from vfs.storage.backends.database import DatabaseStorage, slices
from vfs.storage.backends.database import retention as retention_module
from vfs.storage.backends.database import trash_history as trash_history_module
from vfs.storage.backends.database.cutoffs import as_utc
from vfs.storage.backends.database.dialects import (
    POSTGRESQL,
    SQLITE,
    StaleSnapshot,
    membership_budget,
    topology_execution_options,
)
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.database.slices import SQL_INT_MAX, content_slice, data_slice

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable

    from sqlalchemy import ColumnElement, Table
    from sqlalchemy.engine import Dialect
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.dialects import BodySlice, DialectProfile

TABLES = build_vfs_tables()
BODY = "aé€😀" * 7 + "z" * 7 + "\n"
RAW = BODY.encode()
SPAN = range(81)
EITHER_ENGINE = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]

# Each tuned profile, the dialect that renders it, the fragments its content slice holds, its content binds.
SPELLINGS: list[tuple[DialectProfile, Dialect, tuple[str, ...], int]] = [
    (SQLITE, sqlite.dialect(), ("substr(CAST(vfs_content.content AS BLOB), ",), 2),
    (POSTGRESQL, postgresql.dialect(), ("substr(convert_to(substr(vfs_content.content, 1, ", "'UTF8')"), 3),
]
SPELLING_IDS = [spelling[0].name for spelling in SPELLINGS]


def _form(profile: DialectProfile) -> BodySlice:
    assert profile.body_slice is not None
    return profile.body_slice


def _python_slice(raw: bytes, offset: int, length: int) -> bytes:
    """The bytes a slice answers: a negative offset or length read as 0, then Python's slice."""
    start = max(offset, 0)
    return raw[start : start + max(length, 0)]


# ---------------------------------------------------------------------------
# Rendered without a server
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("profile", "dialect", "fragments", "binds"), SPELLINGS, ids=SPELLING_IDS)
def test_each_form_renders_its_spelling(
    profile: DialectProfile, dialect: Dialect, fragments: tuple[str, ...], binds: int
) -> None:
    form = _form(profile)
    sql = str(select(content_slice(TABLES.content.c.content, offset=3, length=5, form=form)).compile(dialect=dialect))
    for fragment in fragments:
        assert fragment in sql, sql
    data = str(select(data_slice(TABLES.blobs.c.data, offset=3, length=5, form=form)).compile(dialect=dialect))
    assert "substr(vfs_blobs.data, " in data and "CAST" not in data and "convert_to" not in data, data


@pytest.mark.parametrize(("profile", "dialect", "fragments", "binds"), SPELLINGS, ids=SPELLING_IDS)
def test_the_statement_text_never_changes_with_the_range(
    profile: DialectProfile, dialect: Dialect, fragments: tuple[str, ...], binds: int
) -> None:
    form = _form(profile)
    for build, column, count in (
        (content_slice, TABLES.content.c.content, binds),
        (data_slice, TABLES.blobs.c.data, 2),
    ):
        near = select(build(column, offset=0, length=4, form=form)).compile(dialect=dialect)
        far = select(build(column, offset=1_000_003, length=65_536, form=form)).compile(dialect=dialect)
        assert str(near) == str(far)
        assert (len(near.params), len(far.params)) == (count, count)


def test_the_ceiling_is_the_params_ceiling() -> None:
    assert slices.SQL_INT_MAX == params.INT_CEILING == 2**31 - 1


@pytest.mark.parametrize(
    ("offset", "length", "bound"),
    [
        (3, 5, (4, 5, 8)),
        (-4, 5, (1, 5, 5)),
        (5, -4, (1, 0, 0)),
        (SQL_INT_MAX, SQL_INT_MAX, (1, 0, 0)),
        (SQL_INT_MAX - 1, 5, (SQL_INT_MAX, 1, SQL_INT_MAX)),
        (0, 2**40, (1, SQL_INT_MAX, SQL_INT_MAX)),
        (2**40, 5, (1, 0, 0)),
        (2**63, 5, (1, 0, 0)),
    ],
)
def test_every_bound_number_fits_a_postgres_integer(offset: int, length: int, bound: tuple[int, ...]) -> None:
    """Guards: a start past 2**31 - 1 refused by the driver, or a negative start read from the end by SQLite."""
    compiled = select(content_slice(TABLES.content.c.content, offset=offset, length=length, form="convert_to")).compile(
        dialect=postgresql.dialect()
    )
    assert tuple(compiled.params.values()) == (bound[2], bound[0], bound[1])


@pytest.mark.parametrize("build", [content_slice, data_slice], ids=["content", "data"])
def test_a_builder_refuses_a_form_it_does_not_know(build: Callable[..., ColumnElement[bytes]]) -> None:
    """Guards: the floor's ``None`` built into SQL that fails only when the engine runs it."""
    unknown = cast("BodySlice", None)
    with pytest.raises(AssertionError):
        build(TABLES.content.c.content, offset=0, length=4, form=unknown)


# ---------------------------------------------------------------------------
# Cut by each engine
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_every_slice_of_a_mixed_body_is_its_exact_bytes(env_var: str | None, tmp_path) -> None:
    async with _provisioned(env_var, tmp_path) as storage:
        key = await _seed(storage, content=BODY, data=RAW)
        form = _form(storage._host.profile)
        content, blobs = _bodies(storage)
        statements = _capture(storage)
        for offset in SPAN:
            columns: list[ColumnElement[bytes]] = []
            for length in SPAN:
                columns.append(content_slice(content.c.content, offset=offset, length=length, form=form))
                columns.append(data_slice(blobs.c.data, offset=offset, length=length, form=form))
            stmt = select(*columns).join_from(content, blobs, blobs.c.entry_id == content.c.entry_id)
            row = await _one(storage, stmt.where(content.c.entry_id == key))
            want = [raw for length in SPAN for raw in [RAW[offset : offset + length]] * 2]
            assert list(row) == want, offset
        assert len([sql for sql, _ in statements if "substr(" in sql]) == len(SPAN)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_an_empty_slice_is_empty_bytes_and_no_body_is_null(env_var: str | None, tmp_path) -> None:
    pairs = [
        (78, 5),
        (500, 5),
        (3, 0),
        (-4, 5),
        (5, -4),
        (SQL_INT_MAX, SQL_INT_MAX),
        (SQL_INT_MAX - 1, 5),
        (2**40, 5),
        (2**63, SQL_INT_MAX),
    ]
    async with _provisioned(env_var, tmp_path) as storage:
        key = await _seed(storage, content=BODY, data=RAW)
        absent = str(ULID())
        form = _form(storage._host.profile)
        content, blobs = _bodies(storage)
        columns = [
            built
            for offset, length in pairs
            for built in (
                content_slice(content.c.content, offset=offset, length=length, form=form),
                data_slice(blobs.c.data, offset=offset, length=length, form=form),
            )
        ]
        rows = await _by_key(storage, columns, [key, absent])
        assert list(rows[key]) == [raw for pair in pairs for raw in [_python_slice(RAW, *pair)] * 2]
        assert list(rows[absent]) == [None] * len(columns)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_present_empty_body_answers_what_its_engine_answers(env_var: str | None, tmp_path) -> None:
    """Each slice of an empty body is what the engine's own ``substr`` of it answers. Presence is the key.

    An older SQLite answers ``NULL`` and a newer one empty bytes, so SQLite's answer is
    asked of the engine and never written here. Postgres answers empty bytes, and that
    answer is written here.
    """
    async with _provisioned(env_var, tmp_path) as storage:
        empty = await _seed(storage, content="", data=b"")
        absent = str(ULID())
        form = _form(storage._host.profile)
        content, blobs = _bodies(storage)
        windows = [(0, 0), (0, 1), (3, 5)]
        columns = [
            built
            for offset, length in windows
            for built in (
                content_slice(content.c.content, offset=offset, length=length, form=form),
                data_slice(blobs.c.data, offset=offset, length=length, form=form),
            )
        ]
        rows = await _by_key(storage, [*columns, content.c.entry_id, blobs.c.entry_id], [empty, absent])
        first_byte = (literal_column("1"), literal_column("1"))
        own = select(func.substr(blobs.c.data, *first_byte, type_=LargeBinary)).where(blobs.c.entry_id == empty)
        answer = await _one(storage, own)
        assert answer in (None, b"")
        if env_var is not None:
            assert answer == b""  # Postgres answers empty bytes, as the slice's docstring says
        assert list(rows[empty]) == [answer] * len(columns) + [empty, empty]
        assert list(rows[absent]) == [None] * (len(columns) + 2)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_full_membership_chunk_has_room_for_the_slice_binds(env_var: str | None, tmp_path) -> None:
    async with _provisioned(env_var, tmp_path) as storage:
        key = await _seed(storage, content=BODY, data=RAW)
        profile = storage._host.profile
        form = _form(profile)
        content, blobs = _bodies(storage)
        budget = storage._host.engine.dialect.insertmanyvalues_max_parameters
        keys = [key, *(str(ULID()) for _ in range(membership_budget(profile, budget) - 1))]
        statements = _capture(storage)
        columns = [
            content_slice(content.c.content, offset=0, length=4, form=form),
            data_slice(blobs.c.data, offset=0, length=4, form=form),
            content_slice(content.c.content, offset=4, length=1, form=form),
            data_slice(blobs.c.data, offset=4, length=1, form=form),
        ]
        stmt = select(*columns).join_from(content, blobs, blobs.c.entry_id == content.c.entry_id)
        row = await _one(storage, stmt.where(content.c.entry_id.in_(keys)))
        assert list(row) == [RAW[:4], RAW[:4], RAW[4:5], RAW[4:5]]
        (parameters,) = [parameters for sql, parameters in statements if "substr(" in sql]
        assert len(parameters) == len(keys) + (8 if env_var is None else 10)


@pytest.mark.slow
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_slice_of_a_large_body_returns_only_its_bytes(env_var: str | None, tmp_path) -> None:
    text = "aé€😀" * 400_000
    raw = bytes(range(256)) * (4_194_304 // 256)
    async with _provisioned(env_var, tmp_path) as storage:
        key = await _seed(storage, content=text, data=raw)
        form = _form(storage._host.profile)
        content, blobs = _bodies(storage)
        stmt = select(
            content_slice(content.c.content, offset=1_000_003, length=65_536, form=form),
            data_slice(blobs.c.data, offset=1_000_003, length=65_536, form=form),
        ).join_from(content, blobs, blobs.c.entry_id == content.c.entry_id)
        text_cut, data_cut = await _one(storage, stmt.where(content.c.entry_id == key))
        assert (len(text_cut), len(data_cut)) == (65_536, 65_536)
        assert text_cut == text.encode()[1_000_003:1_065_539] and data_cut == raw[1_000_003:1_065_539]


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_a_data_slice_reads_only_the_chunks_it_covers_on_postgres(env_var: str) -> None:
    """Guards: the bytes column losing ``EXTERNAL`` storage, so a slice detoasts the whole value."""
    raw = bytes(range(256)) * (4_194_304 // 256)
    async with server_storage(env_var) as storage:
        assert (await storage.first_touch()).success is True
        key = await _seed(storage, content=None, data=raw)
        blobs = storage._host.tables.blobs
        statements = _capture(storage)
        whole = select(func.md5(blobs.c.data)).where(blobs.c.entry_id == key)
        cut = select(data_slice(blobs.c.data, offset=1_000_003, length=65_536, form="convert_to"))
        assert await _one(storage, whole) is not None
        assert await _one(storage, cut.where(blobs.c.entry_id == key)) is not None
        sent = list(statements)
        whole_blocks, cut_blocks = [await _blocks(storage, sql, parameters) for sql, parameters in sent]
        assert cut_blocks * 10 < whole_blocks, (cut_blocks, whole_blocks)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _bodies(storage: DatabaseStorage) -> tuple[Table, Table]:
    """The storage's own text and bytes body tables."""
    return storage._host.tables.content, storage._host.tables.blobs


@asynccontextmanager
async def _provisioned(env_var: str | None, tmp_path) -> AsyncGenerator[DatabaseStorage]:
    """A provisioned storage: a fresh SQLite file, or a schema of its own on the named server."""
    if env_var is None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        try:
            assert (await storage.first_touch()).success is True
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var) as served:
        assert (await served.first_touch()).success is True
        yield served


async def _seed(storage: DatabaseStorage, *, content: str | None, data: bytes | None) -> str:
    """One key with the bodies given, inserted through Core into the schema's own body tables."""
    key, now = str(ULID()), datetime.now(UTC)
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        if content is not None:
            await session.execute(insert(tables.content).values(entry_id=key, created_at=now, content=content))
        if data is not None:
            await session.execute(insert(tables.blobs).values(entry_id=key, created_at=now, data=data))
        await session.commit()
    return key


def _capture(storage: DatabaseStorage) -> list[tuple[str, Any]]:
    """Every statement and parameter set *storage* sends from now on."""
    sent: list[tuple[str, Any]] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        sent.append((statement, parameters))

    return sent


async def _one(storage: DatabaseStorage, stmt) -> Any:
    async with storage._host.session_factory() as session:
        result = await session.execute(stmt)
        return result.one() if len(stmt.selected_columns) > 1 else result.scalar_one()


async def _by_key(storage: DatabaseStorage, columns: list[ColumnElement[Any]], keys: list[str]) -> dict[str, Any]:
    """*columns* for each of *keys*, driven from the keys so a key with no body still answers a row."""
    content, blobs = _bodies(storage)
    key_type = content.c.entry_id.type
    driving = union_all(*(select(literal(key, type_=key_type).label("k")) for key in keys)).subquery()
    stmt = (
        select(driving.c.k, *columns)
        .select_from(driving)
        .outerjoin(content, content.c.entry_id == driving.c.k)
        .outerjoin(blobs, blobs.c.entry_id == driving.c.k)
    )
    async with storage._host.session_factory() as session:
        rows = (await session.execute(stmt)).all()
    return {row[0]: row[1:] for row in rows}


async def _blocks(storage: DatabaseStorage, sql: str, parameters: Any) -> int:
    """Shared hit plus read blocks of one statement under ``EXPLAIN (ANALYZE, BUFFERS)``: pages, never time."""
    async with storage._host.engine.connect() as conn:
        raw = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, parameters)).scalar_one()
    plan = (raw if isinstance(raw, list) else json.loads(raw))[0]["Plan"]
    return plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0)


# ---------------------------------------------------------------------------
# Trash history expiry slices and window floor
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _history_storage(
    env_var: str | None, tmp_path, *, trash_days: int = 1, history_days: int = 30
) -> AsyncGenerator[DatabaseStorage]:
    """A provisioned storage on SQLite or a Postgres driver leg with chosen trash/history lifetimes."""
    if env_var is None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=trash_days, history_days=history_days)
        try:
            assert (await storage.first_touch()).success is True
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var, trash_days=trash_days, history_days=history_days) as served:
        assert (await served.first_touch()).success is True
        yield served


async def _history_counts(storage: DatabaseStorage) -> tuple[int, int, int]:
    """Row counts of (vfs_trash_history, vfs_trash_history_subjects, vfs_trash_history_entries)."""
    t = storage._host.tables
    async with storage._host.engine.connect() as conn:
        h_n = int((await conn.execute(select(func.count()).select_from(t.trash_history))).scalar_one())
        s_n = int((await conn.execute(select(func.count()).select_from(t.trash_history_subjects))).scalar_one())
        e_n = int((await conn.execute(select(func.count()).select_from(t.trash_history_entries))).scalar_one())
    return h_n, s_n, e_n


async def _assert_no_orphan_history_headers(storage: DatabaseStorage) -> None:
    """Assert zero change rows and zero subject rows stand without a file row in vfs_trash_history_entries."""
    t = storage._host.tables
    h, s, e = t.trash_history, t.trash_history_subjects, t.trash_history_entries
    has_file = select(e.c.change_id).where(e.c.change_id == h.c.change_id).exists()
    sub_has_file = select(e.c.change_id).where(e.c.change_id == s.c.change_id).exists()
    async with storage._host.engine.connect() as conn:
        orphan_h = int((await conn.execute(select(func.count()).select_from(h).where(~has_file))).scalar_one())
        orphan_s = int((await conn.execute(select(func.count()).select_from(s).where(~sub_has_file))).scalar_one())
    assert (orphan_h, orphan_s) == (0, 0)


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *DRIVER_LEGS])
async def test_old_history_is_removed_in_slices_of_a_fixed_size(env_var: str | None, tmp_path) -> None:
    """12,000 old file rows across changes of 1, 100, and 11,899 files expire in 3 bounded slices with zero orphans."""
    pair = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))
    old_base = datetime(2025, 1, 1, tzinfo=UTC)
    young_ts = datetime(2026, 12, 1, tzinfo=UTC)
    instant = datetime(2026, 12, 10, tzinfo=UTC)

    async with _history_storage(env_var, tmp_path, trash_days=1, history_days=30) as storage:
        tables = storage._host.tables
        seeded_cids: list[str] = []
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            for idx, (ts, count) in enumerate(
                (
                    (old_base, 1),
                    (old_base + timedelta(seconds=1), 100),
                    (old_base + timedelta(seconds=2), 11_899),
                    (young_ts, 1),
                )
            ):
                change = trash_history_module.change_row("delete", pair, ts)
                cid = str(change["change_id"])
                seeded_cids.append(cid)
                rows = [
                    {"entry_id": str(ULID()), "kind": "file", "path": f"/c{idx}/f{n:05d}.txt"} for n in range(count)
                ]
                await trash_history_module.record(
                    session,
                    tables,
                    change,
                    trash_history_module.subject_rows(cid, pair),
                    trash_history_module.file_rows(cid, rows),
                )
            await session.commit()

        assert await _history_counts(storage) == (4, 8, 12_001)
        if env_var is not None:
            # Capture the exact statements remove_expired emits over the 12k standing rows and verify Postgres plans.
            captured: list[tuple[str, Any]] = []

            def _capture_explain(_conn: Any, _cur: Any, sql: str, params: Any, *_rest: Any) -> None:
                if "vfs_trash_history" in sql and sql.lstrip().upper().startswith(("SELECT", "DELETE")):
                    captured.append((sql, params))

            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", _capture_explain)
            try:
                async with storage._host.session_factory() as probe_session:
                    await trash_history_module.remove_expired(
                        probe_session, tables, instant - timedelta(days=365), limit=100
                    )
                    await probe_session.rollback()
            finally:
                event.remove(storage._host.engine.sync_engine, "before_cursor_execute", _capture_explain)
            assert len(captured) == 5
            async with storage._host.engine.connect() as conn:
                for sql, bind_params in captured:
                    if "vfs_trash_history_entries" in sql:
                        plan = "\n".join(
                            str(r) for r in (await conn.exec_driver_sql(f"EXPLAIN {sql}", bind_params)).scalars().all()
                        )
                        assert "Seq Scan" not in plan, f"{sql}\n{plan}"

        remaining_after_slice: list[tuple[int, int, int]] = []
        history_sql: list[tuple[str, int]] = []
        inspecting = False

        def spy(_conn: Any, _cur: Any, sql: str, params: Any, *_rest: Any) -> None:
            if not inspecting and "vfs_trash_history" in sql and sql.lstrip().upper().startswith(("SELECT", "DELETE")):
                n = len(params) if isinstance(params, (list, tuple, dict)) else 0
                history_sql.append((sql, n))

        async def after_slice() -> None:
            nonlocal inspecting
            inspecting = True
            try:
                await _assert_no_orphan_history_headers(storage)
                counts = await _history_counts(storage)
                if counts[2] < 12_001 and (not remaining_after_slice or counts != remaining_after_slice[-1]):
                    remaining_after_slice.append(counts)
            finally:
                inspecting = False

        top_options = topology_execution_options(storage._host.profile)
        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
        try:
            with installed("retention:after-slice", after_slice):
                outcome = await retention_module.run_retention(
                    lambda fn: storage._mutate("destroy", fn, top_options, Rows[Change]),
                    tables,
                    storage._host.profile,
                    storage._host.membership_budget,
                    authority=Authority.system(),
                    mint=storage._host.mint,
                    instant=instant,
                )
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)

        assert outcome.result.success is True, outcome.result.errors
        assert outcome.history_removed == 12_000
        # retention:after-slice fires between slices (when has_more is True):
        # slice 1 removes 5,000 -> (2, 4, 7_001); slice 2 removes 5,000 -> (2, 4, 2_001);
        # final slice removes 2,000 -> (1, 2, 1) (young only, zero orphan headers/subjects).
        assert remaining_after_slice == [(2, 4, 7_001), (2, 4, 2_001)]
        await _assert_no_orphan_history_headers(storage)
        assert await _history_counts(storage) == (1, 2, 1)
        assert history_sql and max(n for _, n in history_sql) <= 4, history_sql
        selects = [sql for sql, _ in history_sql if sql.lstrip().upper().startswith("SELECT")]
        deletes = [(sql, n) for sql, n in history_sql if sql.lstrip().upper().startswith("DELETE")]
        assert selects and all("ORDER BY" in sql.upper() for sql in selects), selects
        peeks = [sql for sql in selects if "entry_id" in sql]
        assert peeks and all(">=" in sql and "<" in sql for sql in peeks), peeks
        assert deletes and all(n <= 4 and ">=" in sql and "<" in sql for sql, n in deletes), deletes
        async with storage._host.engine.connect() as conn:
            kept = (await conn.execute(select(tables.trash_history.c.change_id))).scalars().all()
        assert kept == [seeded_cids[-1]]


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *DRIVER_LEGS])
async def test_history_is_kept_while_the_trash_window_runs(env_var: str | None, tmp_path) -> None:
    """When history_days < trash_days, a trashed file keeps its delete history until trash_days passes."""
    alice = Authority.of(Principal("alice@example.com"))
    async with _history_storage(env_var, tmp_path, trash_days=30, history_days=1) as storage:
        assert (await storage.write(entries=[Entry(path=Path("/kept.txt"), content="keep")], authority=alice)).success
        assert (await storage.delete(path=Path("/kept.txt"), authority=alice)).success is True
        tables = storage._host.tables
        h, s, e = tables.trash_history, tables.trash_history_subjects, tables.trash_history_entries

        async def _age_file_and_delete_history(days_ago: int) -> str:
            ts = datetime.now(UTC) - timedelta(days=days_ago)
            new_cid = trash_history_module.change_id_at(ts)
            async with storage._host.session_factory() as session:
                await begin_as_writer(session)
                old_cid = (await session.execute(select(h.c.change_id).where(h.c.verb == "delete"))).scalar_one()
                await session.execute(
                    update(tables.entry).where(tables.entry.c.path == "/kept.txt").values(deleted_at=ts)
                )
                await session.execute(
                    update(h).where(h.c.change_id == old_cid).values(change_id=new_cid, changed_at=ts)
                )
                await session.execute(update(s).where(s.c.change_id == old_cid).values(change_id=new_cid))
                await session.execute(update(e).where(e.c.change_id == old_cid).values(change_id=new_cid))
                await session.commit()
            return new_cid

        # Aged 5 days (> history_days=1, < trash_days=30): neither the trashed file nor its delete history expires.
        await _age_file_and_delete_history(5)
        early = await storage.destroy(path=Path(TRASH_ROOT))
        assert early.success is True and early.rows == ()
        assert len((await storage.ls(path=Path(TRASH_ROOT))).rows) == 1
        assert await _history_counts(storage) == (1, 1, 1)

        # Aged 35 days (> trash_days=30): rebuild destroys the file, writes expire, and removes the old delete row.
        await _age_file_and_delete_history(35)
        rebuilt = await storage.rebuild()
        assert rebuilt.success is True and rebuilt.retention is not None
        assert rebuilt.retention.destroyed == 1
        assert rebuilt.retention.history_removed == 1
        async with storage._host.engine.connect() as conn:
            remaining = (await conn.execute(select(h.c.verb, h.c.changed_at))).all()
        assert len(remaining) == 1 and remaining[0].verb == "expire"
        assert as_utc(remaining[0].changed_at) == as_utc(rebuilt.retention.ran_at)


async def test_each_history_slice_probes_from_where_the_slice_before_it_stopped(tmp_path, monkeypatch) -> None:
    """Guards a sweep whose every slice probes from the oldest key, re-walking the index entries it removed.

    Four changes of 2, 2, 2 and 1 file rows expire two rows a slice. The
    second slice is retried once and must probe from the first slice's
    place both times; a change recorded with an older id after the second
    slice commits is left behind the place and swept by the one probe from
    the start that the pass's last bounded slice sends.
    """
    monkeypatch.setattr(retention_module, "HISTORY_SLICE_LIMIT", 2)
    alice = Authority.of(Principal("alice@example.com"))
    base = datetime(2025, 1, 1, tzinfo=UTC)
    instant = datetime(2026, 12, 10, tzinfo=UTC)
    storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=1, history_days=30)
    assert (await storage.first_touch()).success is True
    tables = storage._host.tables

    async def seed(at: datetime, files: int) -> str:
        change = trash_history_module.change_row("delete", alice, at)
        cid = str(change["change_id"])
        rows = [{"entry_id": str(ULID()), "kind": "file", "path": f"/{cid}/{n}.txt"} for n in range(files)]
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            await trash_history_module.record(
                session,
                tables,
                change,
                trash_history_module.subject_rows(cid, alice),
                trash_history_module.file_rows(cid, rows),
            )
            await session.commit()
        return cid

    cids = [await seed(base + timedelta(seconds=n), files) for n, files in enumerate((2, 2, 2, 1))]
    sent = _capture(storage)
    tries: list[list[tuple[str, Any]]] = []
    late: list[str] = []
    top_options = topology_execution_options(storage._host.profile)

    async def runner(fn: Callable[[AsyncSession], Awaitable[Rows[Change]]]) -> Rows[Change]:
        if not isinstance(fn, retention_module._HistorySlice):
            return await storage._mutate("destroy", fn, top_options, Rows[Change])

        async def tracked(session: AsyncSession) -> Rows[Change]:
            before = len(sent)
            result = await fn(session)
            tries.append(sent[before:])
            if len(tries) == 2:
                raise StaleSnapshot("retry the second slice once")
            return result

        result = await storage._mutate("destroy", tracked, top_options, Rows[Change])
        if len(tries) == 3:
            late.append(await seed(base - timedelta(days=1), 1))
        return result

    outcome = await retention_module.run_retention(
        runner,
        tables,
        storage._host.profile,
        storage._host.membership_budget,
        authority=Authority.system(),
        mint=storage._host.mint,
        instant=instant,
    )
    await _assert_no_orphan_history_headers(storage)
    counts = await _history_counts(storage)
    await storage.close()

    def probes(statements: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
        """The ordered oldest-key probes among *statements*: the entries selects that read no entry id."""
        return [
            (sql, params)
            for sql, params in statements
            if sql.lstrip().upper().startswith("SELECT")
            and "FROM vfs_trash_history_entries" in sql
            and "entry_id" not in sql
        ]

    def bounded_from(statements: list[tuple[str, Any]]) -> list[str | None]:
        """For each probe, the change id it is bounded below by, or ``None`` for a probe from the start."""
        found: list[str | None] = []
        for sql, bound in probes(statements):
            keys = [str(ULID.from_bytes(bytes(value))) for value in bound if isinstance(value, memoryview)]
            found.append(keys[0] if ">=" in sql else None)
        return found

    assert (outcome.result.success, outcome.history_removed, counts) == (True, 8, (0, 0, 0))
    assert [bounded_from(statements) for statements in tries] == [
        [None],
        [cids[1]],
        [cids[1]],
        [cids[2]],
        [cids[3], None],
        [None],
    ]
    assert late and late[0] < cids[0]


async def test_trash_history_edge_cases_retries_and_gating(tmp_path) -> None:
    """Direct pins for empty record, invalid limit, monotonic/past ULIDs, exact-boundary slice, retry, and gating."""
    # Same-millisecond monotonicity, non-clamping of synthetic past timestamps, and equal-path destination suppression.
    same_ts = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
    ids = [trash_history_module.change_id_at(same_ts) for _ in range(10)]
    assert ids == sorted(ids) and len(set(ids)) == 10
    past_ts = datetime(2020, 1, 1, 0, 0, 0, tzinfo=UTC)
    assert trash_history_module.change_id_at(past_ts) < trash_history_module.floor_ulid(same_ts)
    sample_eid = str(ULID())
    assert (
        trash_history_module.file_rows(
            ids[0], [{"entry_id": sample_eid, "kind": "file", "path": "/p"}], to={sample_eid: "/p"}
        )[0]["to_path"]
        is None
    )

    storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0, history_days=0)
    assert (await storage.first_touch()).success is True
    tables = storage._host.tables
    alice = Authority.of(Principal("alice@example.com"))

    # Empty files=[] writes zero rows; limit < 1 raises ValueError.
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        change = trash_history_module.change_row("delete", alice, past_ts)
        await trash_history_module.record(session, tables, change, [], [])
        with pytest.raises(ValueError, match="limit"):
            await trash_history_module.remove_expired(session, tables, same_ts, limit=0)
        await session.commit()
    assert await _history_counts(storage) == (0, 0, 0)

    # Exact slice boundary where next_cid != last_cid deletes the completed change's header and subjects immediately.
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        c1 = trash_history_module.change_row("delete", alice, past_ts)
        c2 = trash_history_module.change_row("delete", alice, past_ts + timedelta(seconds=1))
        for cid, prefix in ((str(c1["change_id"]), "a"), (str(c2["change_id"]), "b")):
            rows = [{"entry_id": str(ULID()), "kind": "file", "path": f"/{prefix}/{i}.txt"} for i in range(2)]
            c = c1 if prefix == "a" else c2
            await trash_history_module.record(
                session,
                tables,
                c,
                trash_history_module.subject_rows(cid, alice),
                trash_history_module.file_rows(cid, rows),
            )
        await session.commit()
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        res, exp1 = await retention_module.reclaim_history(
            session, tables, cutoff=same_ts, path=Path(TRASH_ROOT), limit=2, open_only=False
        )
        await session.commit()
    assert res.success is True and exp1 == trash_history_module.ExpiredHistory(2, True, str(c2["change_id"]))
    await _assert_no_orphan_history_headers(storage)
    assert await _history_counts(storage) == (1, 1, 2)

    # A resume point past every standing row probes once from the start and sweeps what stands, rolled back here.
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        past_all = trash_history_module.change_id_at(past_ts + timedelta(days=1))
        swept = await trash_history_module.remove_expired(session, tables, same_ts, limit=5, resume=past_all)
        assert swept == trash_history_module.ExpiredHistory(2, False)
        await session.rollback()
    assert await _history_counts(storage) == (1, 1, 2)

    # Retry inside _HistorySlice resets its counter so history_removed is never double-counted.
    top_options = topology_execution_options(storage._host.profile)
    attempts_seen = 0

    async def flakey_runner(fn: Callable[[AsyncSession], Awaitable[Rows[Change]]]) -> Rows[Change]:
        async def wrapped(session: AsyncSession) -> Rows[Change]:
            nonlocal attempts_seen
            res_inner = await fn(session)
            if isinstance(fn, retention_module._HistorySlice) and attempts_seen == 0 and res_inner.success:
                attempts_seen += 1
                raise StaleSnapshot("force retry")
            return res_inner

        return await storage._mutate("destroy", wrapped, top_options, Rows[Change])

    outcome = await retention_module.run_retention(
        flakey_runner,
        tables,
        storage._host.profile,
        storage._host.membership_budget,
        authority=Authority.system(),
        mint=storage._host.mint,
        instant=same_ts,
    )
    assert outcome.result.success is True and attempts_seen == 1 and outcome.history_removed == 2

    # Threading instant into destroy_expired_roots stamps expire at instant so Phase 5 never deletes Phase 1's row.
    assert (await storage.write(entries=[Entry(path=Path("/future.txt"), content="f")], authority=alice)).success
    assert (await storage.delete(path=Path("/future.txt"), authority=alice)).success is True
    future = datetime.now(UTC) + timedelta(days=10)
    future_outcome = await retention_module.run_retention(
        lambda fn: storage._mutate("destroy", fn, top_options, Rows[Change]),
        tables,
        storage._host.profile,
        storage._host.membership_budget,
        authority=Authority.system(),
        mint=storage._host.mint,
        instant=future,
    )
    assert future_outcome.result.success is True and len(future_outcome.result.rows) == 1
    assert future_outcome.history_removed == 1
    async with storage._host.engine.connect() as conn:
        future_rows = (await conn.execute(select(tables.trash_history.c.verb, tables.trash_history.c.changed_at))).all()
    assert len(future_rows) == 1 and future_rows[0].verb == "expire"
    assert as_utc(future_rows[0].changed_at) == future

    # reclaim_history gate refusal, open_only posture refusal, and missing-meta cutoff refusal.
    async def refusing_gate(_session: AsyncSession) -> list[ResultError]:
        return [classified(ErrorKind.permission_denied, Path(TRASH_ROOT), detail="gate denied")]

    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        gated, g_exp = await retention_module.reclaim_history(
            session, tables, cutoff=same_ts, path=Path(TRASH_ROOT), gate=refusing_gate, open_only=False
        )
        assert gated.success is False and gated.errors[0].kind == ErrorKind.permission_denied
        assert g_exp == trash_history_module.ExpiredHistory(0, False)
        await session.rollback()

    assert (await storage.set_posture(path=Path("/"), posture="read", authority=Authority.system())).success is True
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        closed, c_exp = await retention_module.reclaim_history(
            session, tables, cutoff=same_ts, path=Path(TRASH_ROOT), open_only=True
        )
        assert closed.success is False and closed.errors[0].kind == ErrorKind.permission_denied
        assert c_exp == trash_history_module.ExpiredHistory(0, False)
        await session.rollback()

    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        await session.execute(delete(tables.meta))
        missing_cutoff, m_exp = await retention_module.reclaim_history(
            session,
            tables,
            cutoff=lambda sess: retention_module._stored_history_cutoff(tables, same_ts, sess),
            path=Path(TRASH_ROOT),
            open_only=False,
        )
        assert missing_cutoff.success is False and missing_cutoff.errors[0].kind == ErrorKind.unavailable
        assert m_exp == trash_history_module.ExpiredHistory(0, False)
        await session.rollback()

    await storage.close()
