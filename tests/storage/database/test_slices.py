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
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import LargeBinary, event, func, insert, literal, literal_column, select, union_all
from sqlalchemy.dialects import postgresql, sqlite
from ulid import ULID

from tests.support.database_helpers import _fresh_url
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs import params
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database import DatabaseStorage, slices
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE, membership_budget
from vfs.storage.backends.database.slices import SQL_INT_MAX, content_slice, data_slice

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from sqlalchemy import ColumnElement, Table
    from sqlalchemy.engine import Dialect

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
