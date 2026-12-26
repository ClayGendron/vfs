"""A ranged read on each engine: the slice it serves, the bytes it moves, its statements, and the hash it skips.

Each test runs on a SQLite file and on the Postgres leg. The bytes a
read moves are counted at the point fetch, the rows ``rows_by_path``
hands back, so a body read whole and cut in Python counts whole.
"""

from __future__ import annotations

import hashlib
import math
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, event, select, text, update

from tests.support.database_helpers import _fresh_url
from tests.support.integrity_contract import plant_hash
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from vfs import AsyncVirtualFileSystem, ByteRange
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage import slicing
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import integrity as integrity_module
from vfs.storage.backends.database import point_reads as point_reads_module
from vfs.storage.backends.database import reads as reads_module
from vfs.storage.backends.database.descent import targets_with_ancestors
from vfs.storage.slicing import RANGE_FIELDS

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

TEXT = "aé€😀" * 7 + "z" * 7
RAW = bytes(range(256)) * 64
EITHER_ENGINE = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
# What Python does with a body read whole, and what is refused before a statement, turn on no engine.
ON_ONE_ENGINE = EITHER_ENGINE[:1]
SLICED_AND_NOT = [
    pytest.param(None, True, id="sqlite-engine"),
    pytest.param(None, False, id="sqlite-generic"),
    *(pytest.param(*leg.values, True, id=f"{leg.id}-engine", marks=leg.marks) for leg in ENGINE_LEGS),
]
# Every lead, continuation and end case of TEXT: inside each width, across the tail, past the end.
CASES = [(0, 1), (1, 1), (2, 1), (3, 2), (6, 1), (7, 3), (9, 1), (10, 4), (12, 0), (68, 9), (76, 5), (77, 1), (99, 4)]


def _oracle(offset: int, length: int) -> tuple[str, int, int]:
    raw = TEXT.encode()
    if length == 0 or offset >= len(raw):
        return "", offset, 0
    bounds = [len(TEXT[:i].encode()) for i in range(len(TEXT) + 1)]
    start = max(b for b in bounds if b <= offset)
    end = min(b for b in bounds if b >= min(offset + length, len(raw)))
    return raw[start:end].decode(), start, end - start


@asynccontextmanager
async def _mounted(
    env_var: str | None, tmp_path: Any, *, sliced: bool = True
) -> AsyncGenerator[AsyncVirtualFileSystem]:
    """A kernel over one storage holding ``/m/t.txt`` and ``/m/b.bin``; *sliced* False takes the generic floor."""
    async with _storage(env_var, tmp_path) as storage:
        if not sliced:
            storage._host._profile = replace(storage._host.profile, body_slice=None)
        root = AsyncVirtualFileSystem()
        await root.add_mount(storage, "/m")
        assert (await root.write(path="/m/t.txt", content=TEXT)).success
        assert (await root.write(path="/m/b.bin", data=RAW)).success
        yield root


@asynccontextmanager
async def _storage(env_var: str | None, tmp_path: Any) -> AsyncGenerator[DatabaseStorage]:
    if env_var is None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path))
        try:
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var) as served:
        yield served


def _storage_of(root: AsyncVirtualFileSystem) -> DatabaseStorage:
    mount = root._match_mount(Path._brand("/m"))
    assert mount is not None and isinstance(mount.storage, DatabaseStorage)
    return mount.storage


@pytest.fixture
def moved(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The body bytes each point fetch hands back, summed per fetch."""
    counted: list[int] = []
    real = reads_module.rows_by_path

    async def counting(*args: Any, **kwargs: Any) -> Any:
        rows = await real(*args, **kwargs)
        total = 0
        for row in rows.values():
            for field in ("content", "data"):
                body = row.get(field)
                total += len(body.encode() if isinstance(body, str) else body) if body is not None else 0
        counted.append(total)
        return rows

    monkeypatch.setattr(reads_module, "rows_by_path", counting)
    return counted


@pytest.mark.parametrize(("env_var", "sliced"), SLICED_AND_NOT)
async def test_a_text_range_serves_the_whole_characters_it_touches(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        for offset, length in CASES:
            result = await root.read("/m/t.txt", range=(offset, length))
            [row] = result.rows
            assert (row.content, row.range_start, row.range_length) == _oracle(offset, length), (offset, length)
            assert {"range_start", "range_length"} <= row.populated
            assert row.size_bytes == len(TEXT.encode())


@pytest.mark.parametrize(("env_var", "sliced"), SLICED_AND_NOT)
async def test_a_data_range_serves_the_raw_bytes(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        for offset, length in [(0, 4096), (1000, 3), (16380, 100), (20000, 5), (5, 0)]:
            [row] = (await root.read("/m/b.bin", columns=frozenset({"data"}), range=ByteRange(offset, length))).rows
            expected = RAW[offset : offset + length]
            assert (row.data, row.range_start, row.range_length) == (expected, offset, len(expected))


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_an_engine_range_moves_only_its_window_in_the_same_statements(
    env_var: str | None, tmp_path, moved: list[int]
) -> None:
    async with _mounted(env_var, tmp_path) as root:
        storage = _storage_of(root)
        assert storage.traits()["read_range"] == "engine"
        await root.read("/m/t.txt")
        statements = recorded(storage)
        moved.clear()
        await root.read("/m/b.bin", columns=frozenset({"data"}))
        whole = list(statements)
        statements.clear()
        await root.read("/m/b.bin", columns=frozenset({"data"}), range=(1000, 64))
        ranged = list(statements)
        statements.clear()
        await root.read("/m/t.txt", range=(10, 8))
        assert moved == [len(RAW), 64, 8 + 6]
        assert len(ranged) == len(whole) and len(statements) == len(whole)
        assert not any("substr" in sql for sql in whole) and any("substr" in sql for sql in ranged)


@pytest.mark.parametrize("env_var", ON_ONE_ENGINE)
async def test_the_generic_floor_reads_whole_and_cuts(env_var: str | None, tmp_path, moved: list[int]) -> None:
    async with _mounted(env_var, tmp_path, sliced=False) as root:
        storage = _storage_of(root)
        assert "read_range" not in storage.traits()
        moved.clear()
        [row] = (await root.read("/m/b.bin", columns=frozenset({"data"}), range=(1000, 64))).rows
        assert row.data == RAW[1000:1064] and moved == [len(RAW)]
        direct = await storage.read(path=Path._brand("/b.bin"), columns=frozenset({"data"}), range=ByteRange(1000, 64))
        assert direct.rows[0].data == RAW[1000:1064] and moved == [len(RAW), len(RAW)]


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_an_engine_slice_skips_the_hash_and_a_derived_one_keeps_it(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        storage = _storage_of(root)
        await plant_hash(storage, "/t.txt", "0" * 64)
        whole = await root.read("/m/t.txt")
        assert [error.kind for error in whole.errors] == [ErrorKind.integrity]
        # Proper partial window on a damaged file skips the hash and reports range_verified=False.
        [row] = (await root.read("/m/t.txt", range=(0, 1))).rows
        assert (row.content, row.range_start, row.range_length, row.range_verified) == ("a", 0, 1, False)
        # Complete window covering the whole body checks the hash and refuses mismatch.
        complete = await root.read("/m/t.txt", range=(0, len(TEXT.encode())))
        assert complete.rows == () and [error.kind for error in complete.errors] == [ErrorKind.integrity]
        storage._host._profile = replace(storage._host.profile, body_slice=None)
        derived = await root.read("/m/t.txt", range=(0, 1))
        assert derived.rows == () and [error.kind for error in derived.errors] == [ErrorKind.integrity]


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_range_refuses_what_a_whole_read_refuses(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        assert (await root.mkdir("/m/d")).success
        for path in ("/m/d", "/m/missing.txt"):
            whole, ranged = await root.read(path), await root.read(path, range=(0, 4))
            assert [(e.kind, e.path) for e in ranged.errors] == [(e.kind, e.path) for e in whole.errors]
            assert ranged.rows == ()
        empty = await root.write(path="/m/e.txt", content="")
        assert empty.success
        [row] = (await root.read("/m/e.txt", range=(0, 4))).rows
        assert (row.content, row.range_start, row.range_length, row.range_verified) == ("", 0, 0, True)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_ranged_batch_keeps_the_membership_chunks(env_var: str | None, tmp_path, moved: list[int]) -> None:
    async with _mounted(env_var, tmp_path) as root:
        paths = [f"/m/f{i}.txt" for i in range(7)]
        for path in paths:
            assert (await root.write(path=path, content="héllo")).success
        moved.clear()
        batch = await root.read(paths=paths, range=(1, 2))
        assert [(row.content, row.range_start) for row in batch.rows] == [("é", 1)] * 7
        assert len(moved) == 1 and moved[0] <= 7 * (2 + 6)


async def test_a_window_that_is_not_utf8_is_refused_for_text_and_warned_for_a_rendering(tmp_path) -> None:
    async with _mounted(None, tmp_path) as root:
        storage = _storage_of(root)
        async with storage._host.session_factory() as session:
            await session.execute(text(_RENDER + " WHERE path = '/b.bin'"))
            await session.execute(text("UPDATE vfs_entries SET render_status = 'ok' WHERE path = '/b.bin'"))
            # Pad past 7 bytes so range=(0, 4) (window=(0, 7)) is a proper partial window on /t.txt.
            for path in ("/t.txt", "/b.bin"):
                await session.execute(text(_BYTES), {"data": b"caf\xff_padding_bytes", "path": path})
            await session.commit()
        refused = await root.read("/m/t.txt", range=(0, 4))
        assert refused.rows == ()
        assert [(e.kind, e.severity, e.retryable) for e in refused.errors] == [
            (ErrorKind.unavailable, Severity.error, False)
        ]
        warned = await root.read("/m/b.bin", range=(0, 4))
        [row] = warned.rows
        assert (row.content, row.range_start) == (None, None) and "range_start" not in row.populated
        assert [(e.kind, e.severity) for e in warned.errors] == [(ErrorKind.unavailable, Severity.warning)]


async def test_a_direct_range_beside_both_bodies_is_invalid(tmp_path) -> None:
    async with _mounted(None, tmp_path) as root:
        both = frozenset({"content", "data"})
        result = await _storage_of(root).read(path=Path._brand("/t.txt"), columns=both, range=ByteRange(0, 1))
        assert [error.kind for error in result.errors] == [ErrorKind.invalid]


_RENDER = "INSERT INTO vfs_content (entry_id, created_at, content) SELECT entry_id, created_at, 'x' FROM vfs_entries"
_BYTES = (
    "UPDATE vfs_content SET content = CAST(:data AS TEXT) "
    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = :path)"
)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_missing_body_is_refused_alike_on_every_path(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        storage = _storage_of(root)
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            for table, path in ((tables.content, "/t.txt"), (tables.blobs, "/b.bin")):
                key = select(tables.entry.c.entry_id).where(tables.entry.c.path == path).scalar_subquery()
                await session.execute(delete(table).where(table.c.entry_id == key))
            await session.commit()
        for path, columns in (("/m/t.txt", None), ("/m/b.bin", frozenset({"data"}))):
            whole = await root.read(path, columns=columns)
            native = await root.read(path, columns=columns, range=(0, 3))
            storage._host._profile = replace(storage._host.profile, body_slice=None)
            derived = await root.read(path, columns=columns, range=(0, 3))
            storage._host._profile = replace(storage._host.profile, body_slice=_FORM[env_var is None])
            answers = [
                [(e.kind, e.path, "the body is missing" in e.message) for e in r.errors]
                for r in (whole, native, derived)
            ]
            assert answers == [[(ErrorKind.integrity, path, True)]] * 3, path
            assert [r.rows for r in (whole, native, derived)] == [(), (), ()]


@pytest.mark.parametrize(("env_var", "sliced"), SLICED_AND_NOT)
async def test_ranged_body_masks_and_render_notes(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        storage = _storage_of(root)
        async with storage._host.session_factory() as session:
            await session.execute(_status(storage, "empty"))
            await session.commit()
        for offset in (0, 2):
            [row] = (await root.read("/m/b.bin", range=(offset, 4))).rows
            assert (row.content, row.range_start, row.range_length) == ("", offset, 0)
            assert row.populated >= RANGE_FIELDS
        async with storage._host.session_factory() as session:
            await session.execute(_status(storage, "pending"))
            await session.commit()
        whole, ranged = await root.read("/m/b.bin"), await root.read("/m/b.bin", range=(0, 4))
        assert [(e.kind, e.severity) for e in ranged.errors] == [(e.kind, e.severity) for e in whole.errors]
        [row] = ranged.rows
        assert row.content is None and not RANGE_FIELDS & row.populated
        [text_data] = (await root.read("/m/t.txt", columns=frozenset({"data"}), range=(0, 4))).rows
        assert text_data.data is None and "data" in text_data.populated and not RANGE_FIELDS & text_data.populated
        [plain] = (await root.read("/m/t.txt")).rows
        assert not RANGE_FIELDS & plain.populated


@pytest.mark.parametrize("env_var", ON_ONE_ENGINE)
@pytest.mark.parametrize("sliced", [True, False], ids=["engine", "generic"])
async def test_a_bad_range_never_touches_the_database(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        storage = _storage_of(root)
        statements = recorded(storage)
        for span in (ByteRange(-5, 10), ByteRange(3, -1), ByteRange(2**40, 4), ByteRange(0, 2**31)):
            result = await storage.read(path=Path._brand("/t.txt"), range=span)
            assert [(e.kind, "read range" in e.message) for e in result.errors] == [(ErrorKind.invalid, True)]
            assert result.rows == ()
        assert list(statements) == []


@pytest.mark.parametrize("env_var", ON_ONE_ENGINE)
async def test_a_direct_generic_ranged_read_refuses_a_damaged_body(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=False) as root:
        storage = _storage_of(root)
        await plant_hash(storage, "/t.txt", "0" * 64)
        result = await storage.read(path=Path._brand("/t.txt"), range=ByteRange(0, 1))
        assert result.rows == () and [e.kind for e in result.errors] == [ErrorKind.integrity]


@pytest.mark.parametrize(("env_var", "sliced"), SLICED_AND_NOT)
async def test_paging_from_the_served_end_rebuilds_the_source(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        for length in (1, 5, 64):
            pages, offset, calls = [], 0, 0
            while True:
                calls += 1
                [row] = (await root.read("/m/t.txt", range=(offset, length))).rows
                assert row.range_start is not None and row.range_length is not None and row.content is not None
                pages.append(row.content.encode()[max(0, offset - row.range_start) :])
                offset = row.range_start + row.range_length
                if row.range_length == 0 or offset < row.range_start + length:
                    break
            assert b"".join(pages) == TEXT.encode(), length
            assert calls <= -(-len(TEXT.encode()) // length) + 1


@pytest.mark.parametrize("env_var", ON_ONE_ENGINE)
async def test_a_reduced_budget_chunks_a_ranged_batch_as_a_whole_read(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        storage = _storage_of(root)
        paths = [f"/m/f{i:02}.txt" for i in range(25)]
        for path in paths:
            assert (await root.write(path=path, content="héllo")).success
        storage._host._profile = replace(storage._host.profile, in_list_budget=10)
        statements = recorded(storage)
        whole = await root.read(paths=paths)
        whole_sent = list(statements)
        statements.clear()
        ranged = await root.read(paths=paths, range=(1, 2))
        assert whole.success and ranged.success and len(ranged.rows) == 25
        sliced = [sql for sql in statements if "substr" in sql]
        assert len(sliced) == -(-27 // storage._host.membership_budget) and len(list(statements)) == len(whole_sent)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_range_exposes_only_what_a_whole_read_exposes(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        for path in ("/m/shown.txt", "/m/listed.txt", "/m/hidden.txt"):
            assert (await root.write(path=path, content="secret")).success
        assert (await root.grant("/m/shown.txt", "bob", "read")).success
        assert (await root.grant("/m/listed.txt", "bob", "list")).success
        # Everyone holds nothing, so only a grant lets a caller in.
        assert (await root.set_posture("/m", "none")).success
        bob, eve = Authority.of(Principal("bob")), Authority.of(Principal("eve"))
        callers = {"system": Authority.system(), "bob": bob, "eve": eve, "anonymous": Authority.anonymous()}
        served: dict[tuple[str, str], int] = {}
        for who, caller in callers.items():
            for path in ("/m/shown.txt", "/m/listed.txt", "/m/hidden.txt", "/m/absent.txt"):
                whole = await root.read(path, authority=caller)
                ranged = await root.read(path, authority=caller, range=(0, 0))
                assert [(e.kind, e.path) for e in ranged.errors] == [(e.kind, e.path) for e in whole.errors]
                assert len(ranged.rows) == len(whole.rows), (who, path)
                for row in ranged.rows:
                    assert (row.content, row.range_start, row.range_length) == ("", 0, 0)
                served[who, path] = len(ranged.rows)
        # The matrix denies: a list grant, no grant and no identity each serve no slice.
        assert [served["bob", path] for path in ("/m/shown.txt", "/m/listed.txt", "/m/hidden.txt")] == [1, 0, 0]
        assert sum(count for (who, _), count in served.items() if who in {"eve", "anonymous"}) == 0
        assert sum(count for (who, _), count in served.items() if who == "system") == 3


def _status(storage: DatabaseStorage, status: str) -> Any:
    entry = storage._host.tables.entry
    return update(entry).where(entry.c.path == "/b.bin").values(render_status=status)


_FORM = {True: "blob_cast", False: "convert_to"}


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_ranged_window_accounting_dedups_paths_and_separates_trash(
    env_var: str | None, tmp_path, monkeypatch: pytest.MonkeyPatch, moved: list[int]
) -> None:
    """served_window counts pre-cut bytes once per distinct row, splits live+trash, and skips empty renderings."""
    async with _mounted(env_var, tmp_path) as root:
        storage = _storage_of(root)
        # Seed a trashed copy at /m/t.txt alongside live /m/t.txt, and an empty rendering on /m/b.bin.
        assert (await root.delete("/m/t.txt")).success
        assert (await root.write(path="/m/t.txt", content=TEXT)).success
        async with storage._host.engine.begin() as conn:
            await conn.execute(_status(storage, "empty"))

        seen: list[bytes] = []
        real = slicing.served_window

        def spy(body: bytes) -> bytes:
            seen.append(body)
            return real(body)

        monkeypatch.setattr(slicing, "served_window", spy)

        # Duplicate live path counts once and matches driver-returned body bytes.
        moved.clear()
        dup = await root.read(paths=["/m/t.txt", "/m/t.txt"], range=(5, 4))
        assert dup.success and len(dup.rows) == 2
        assert len(seen) == 1 and len(seen[0]) <= 4 + 6 and sum(len(w) for w in seen) == sum(moved)

        # Raw bytes read matches driver-returned body bytes exactly.
        seen.clear()
        moved.clear()
        raw_res = await root.read("/m/b.bin", columns=frozenset({"data"}), range=(10, 16))
        assert raw_res.success and len(seen) == 1 and len(seen[0]) == 16 and sum(moved) == 16

        # Live + trashed at same stored path count as two distinct rows and match driver bytes.
        seen.clear()
        moved.clear()
        both = await root.read(paths=["/m/t.txt", "/trash/m/t.txt"], range=(5, 4))
        assert both.success and len(both.rows) == 2
        assert len(seen) == 2 and all(len(w) <= 4 + 6 for w in seen) and sum(len(w) for w in seen) == sum(moved)

        # Native empty rendering (no vfs_content row) records zero served_window calls.
        seen.clear()
        emp = await root.read("/m/b.bin", range=(0, 10))
        assert emp.success and emp.one().content == "" and emp.one().range_length == 0
        assert seen == []

        # Generic floor deduplicates duplicate paths through slice_rows and also skips synthesized empty renderings.
        storage._host._profile = replace(storage._host.profile, body_slice=None)
        seen.clear()
        gen_dup = await root.read(paths=["/m/t.txt", "/m/t.txt"], range=(0, 4))
        assert gen_dup.success and len(gen_dup.rows) == 2
        assert len(seen) == 1 and seen[0] == TEXT.encode()

        seen.clear()
        gen_emp = await root.read("/m/b.bin", range=(0, 10))
        assert gen_emp.success and gen_emp.one().content == "" and gen_emp.one().range_length == 0
        assert seen == []


@pytest.mark.slow
@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_ten_thousand_ranged_paths_keep_the_membership_budget(
    env_var: str | None, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 10,000-path ranged batch stays within membership/parameter budgets and moves bounded window bytes."""
    async with _storage(env_var, tmp_path) as storage:
        root = AsyncVirtualFileSystem()
        await root.add_mount(storage, "/m")
        count = 10_000
        text_paths = [Path(f"/m/d/f{i:05d}.txt") for i in range(count)]
        bin_paths = [Path(f"/m/b/f{i:05d}.bin") for i in range(count)]
        assert (
            await root.write(entries=[Entry(path=p, content="héllo world!" * 20) for p in text_paths], parents=True)
        ).success
        assert (
            await root.write(entries=[Entry(path=p, data=b"0123456789abcdef" * 16) for p in bin_paths], parents=True)
        ).success

        seen_bytes = 0
        real = slicing.served_window

        def count_bytes(body: bytes) -> bytes:
            nonlocal seen_bytes
            seen_bytes += len(body)
            return real(body)

        monkeypatch.setattr(slicing, "served_window", count_bytes)

        max_params = 0

        def track_params(conn: Any, cursor: Any, stmt: str, parameters: Any, context: Any, executemany: bool) -> None:
            nonlocal max_params
            if not executemany and hasattr(parameters, "__len__"):
                max_params = max(max_params, len(parameters))

        rel_text = {Path(f"/d/f{i:05d}.txt") for i in range(count)}
        expected_k = len(targets_with_ancestors(rel_text))
        assert expected_k == 10_002

        sync_engine = storage._host.engine.sync_engine
        event.listen(sync_engine, "before_cursor_execute", track_params)
        try:
            for reduced in (False, True):
                if reduced:
                    storage._host._profile = replace(storage._host.profile, in_list_budget=1_000)
                budget = storage._host.membership_budget
                expected_chunks = math.ceil(expected_k / budget)
                stmts = recorded(storage)
                seen_bytes = 0
                max_params = 0
                t_res = await root.read(paths=text_paths, range=(1, 16))
                assert t_res.success and len(t_res.rows) == count
                sliced_sql = [s for s in stmts if "substr" in s]
                assert len(sliced_sql) == expected_chunks
                assert max_params <= storage._host.parameter_budget
                assert seen_bytes <= count * (16 + 6)

                stmts.clear()
                seen_bytes = 0
                max_params = 0
                b_res = await root.read(paths=bin_paths, columns=frozenset({"data"}), range=(4, 16))
                assert b_res.success and len(b_res.rows) == count
                sliced_bin = [s for s in stmts if "substr" in s]
                assert len(sliced_bin) == expected_chunks
                assert max_params <= storage._host.parameter_budget
                assert seen_bytes <= count * 16
        finally:
            event.remove(sync_engine, "before_cursor_execute", track_params)


async def test_malformed_ranged_salvage_uses_the_whole_text_representation(tmp_path) -> None:
    """Malformed UTF-8 ranged reads refuse under verify=True and salvage in replacement UTF-8 coords."""
    async with _mounted(None, tmp_path) as root:
        storage = _storage_of(root)
        # Seed 4 malformed SQLite text files:
        # 1. partial_hashed: > 7 bytes, invalid UTF-8 at byte 3, hash mismatches stored bytes.
        # 2. partial_unhashed: > 7 bytes, invalid UTF-8 at byte 3, content_hash is NULL.
        # 3. complete_bad: 5 bytes (in text_window(0, 2) = [0, 5)), ASCII prefix 'ab', bad byte 2, matching hash.
        # 4. complete_mismatch: 5 bytes, invalid UTF-8 at byte 2, mismatched hash.
        for name in ("/m/p_hash.txt", "/m/p_unh.txt", "/m/c_match.txt", "/m/c_mm.txt", "/m/good.txt"):
            assert (await root.write(path=name, content="seed text content")).success
        assert (await root.write(path="/m/rend.bin", data=b"\x01\x02")).success
        p_raw = b"caf\xff_tail_padding"
        c_raw = b"ab\xffde"
        c_match_hash = hashlib.sha256(c_raw).hexdigest()
        async with storage._host.session_factory() as session:
            await session.execute(text(_RENDER + " WHERE path = '/rend.bin'"))
            await session.execute(text("UPDATE vfs_entries SET render_status = 'ok' WHERE path = '/rend.bin'"))
            await session.execute(text(_BYTES), {"data": p_raw, "path": "/p_hash.txt"})
            await session.execute(text(_BYTES), {"data": p_raw, "path": "/p_unh.txt"})
            await session.execute(text("UPDATE vfs_entries SET content_hash = NULL WHERE path = '/p_unh.txt'"))
            await session.execute(text(_BYTES), {"data": c_raw, "path": "/c_match.txt"})
            await session.execute(
                text("UPDATE vfs_entries SET content_hash = :h WHERE path = '/c_match.txt'"), {"h": c_match_hash}
            )
            await session.execute(text(_BYTES), {"data": c_raw, "path": "/c_mm.txt"})
            await session.execute(text(_BYTES), {"data": p_raw, "path": "/rend.bin"})
            await session.commit()

        # 1. Proper partial hashed: verify=True refuses unavailable (nonretryable); verify=False fetches full body,
        #    emits single mismatch warning (no duplicate decode warning), and slices replacement text.
        ref_p = await root.read("/m/p_hash.txt", range=(0, 4))
        assert ref_p.rows == () and [(e.kind, e.retryable) for e in ref_p.errors] == [(ErrorKind.unavailable, False)]
        stmts = recorded(storage)
        salv_p = await root.read("/m/p_hash.txt", range=(0, 4), verify=False)
        assert salv_p.success and len(salv_p.rows) == 1
        # Replacement text is 'caf\ufffd_tail_padding': byte 3 is U+FFFD (3 bytes, [3, 6)), so (0, 4) snaps to [0, 6).
        row_p = salv_p.one()
        assert (row_p.content, row_p.range_start, row_p.range_length, row_p.range_verified) == (
            "caf\ufffd",
            0,
            6,
            False,
        )
        assert [(e.kind, e.severity) for e in salv_p.errors] == [(ErrorKind.integrity, Severity.warning)]
        assert any("FROM vfs_content" in s and "WHERE vfs_content.entry_id" in s for s in stmts)

        # 2. Proper partial unhashed: verify=True refuses unhashed (zero decode error, zero full fetch);
        #    verify=False fetches full body, emits single unhashed warning, slices replacement text.
        stmts.clear()
        ref_u = await root.read("/m/p_unh.txt", range=(0, 4))
        assert ref_u.rows == () and [(e.kind, e.data["reason"]) for e in ref_u.errors if e.data] == [
            (ErrorKind.integrity, "unhashed")
        ]
        assert not any("FROM vfs_content" in s and "WHERE vfs_content.entry_id" in s for s in stmts)
        salv_u = await root.read("/m/p_unh.txt", range=(0, 4), verify=False)
        assert salv_u.success and salv_u.one().content == "caf\ufffd" and salv_u.one().range_verified is False
        assert [(e.kind, e.severity) for e in salv_u.errors] == [(ErrorKind.integrity, Severity.warning)]

        # 3. Complete source with matching hash & invalid UTF-8 (even when requested sub-range (0, 2) is pure ASCII):
        #    verify=True refuses unavailable; verify=False serves replacement slice with unavailable warning.
        ref_cm = await root.read("/m/c_match.txt", range=(0, 2))
        assert ref_cm.rows == () and [(e.kind, e.retryable) for e in ref_cm.errors] == [(ErrorKind.unavailable, False)]
        salv_cm = await root.read("/m/c_match.txt", range=(0, 2), verify=False)
        assert salv_cm.success and (salv_cm.one().content, salv_cm.one().range_verified) == ("ab", False)
        assert [(e.kind, e.severity, e.retryable) for e in salv_cm.errors] == [
            (ErrorKind.unavailable, Severity.warning, False)
        ]

        # 4. Complete source with mismatch & invalid UTF-8: verify=True refuses integrity mismatch;
        #    verify=False serves replacement slice with single integrity warning, zero extra full fetch.
        stmts.clear()
        ref_cmm = await root.read("/m/c_mm.txt", range=(0, 3))
        assert ref_cmm.rows == () and [(e.kind, e.data["reason"]) for e in ref_cmm.errors if e.data] == [
            (ErrorKind.integrity, "mismatch")
        ]
        salv_cmm = await root.read("/m/c_mm.txt", range=(0, 3), verify=False)
        assert salv_cmm.success and salv_cmm.one().content == "ab\ufffd" and salv_cmm.one().range_verified is False
        assert [(e.kind, e.severity) for e in salv_cmm.errors] == [(ErrorKind.integrity, Severity.warning)]
        assert not any("FROM vfs_content" in s and "WHERE vfs_content.entry_id" in s for s in stmts)

        # 5. Complete unhashed invalid UTF-8: verify=False salvages in replacement coords with zero extra fetch.
        assert (await root.write(path="/m/c_unh.txt", content="seed text content")).success
        async with storage._host.session_factory() as session:
            await session.execute(text(_BYTES), {"data": c_raw, "path": "/c_unh.txt"})
            await session.execute(text("UPDATE vfs_entries SET content_hash = NULL WHERE path = '/c_unh.txt'"))
            await session.commit()
        stmts.clear()
        salv_cu = await root.read("/m/c_unh.txt", range=(0, 3), verify=False)
        assert salv_cu.success and salv_cu.one().content == "ab\ufffd" and salv_cu.one().range_verified is False
        assert [(e.kind, e.severity) for e in salv_cu.errors] == [(ErrorKind.integrity, Severity.warning)]
        assert not any("FROM vfs_content" in s and "WHERE vfs_content.entry_id" in s for s in stmts)

        # 6. Zero extra source fetches for renderings and valid intervals even under verify=False.
        stmts.clear()
        rend_res = await root.read(paths=["/m/rend.bin", "/m/good.txt"], range=(0, 4), verify=False)
        assert rend_res.success and len(rend_res.rows) == 2
        assert not any("FROM vfs_content" in s and "WHERE vfs_content.entry_id" in s for s in stmts)


async def test_ranged_salvage_missing_full_fetch_and_unchecked_read_rows(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Missing rows from content_for_entries refuse as missing; unchecked read_rows stamps range_verified=False."""
    async with _mounted(None, tmp_path) as root:
        storage = _storage_of(root)
        for name in ("/m/p_hash.txt", "/m/p_unh.txt", "/m/good.txt"):
            assert (await root.write(path=name, content="seed text content")).success
        p_raw = b"caf\xff_tail_padding"
        async with storage._host.session_factory() as session:
            await session.execute(text(_BYTES), {"data": p_raw, "path": "/p_hash.txt"})
            await session.execute(text(_BYTES), {"data": p_raw, "path": "/p_unh.txt"})
            await session.execute(text("UPDATE vfs_entries SET content_hash = NULL WHERE path = '/p_unh.txt'"))
            await session.commit()

        async def _empty_bodies(*_args: Any, **_kwargs: Any) -> dict[Any, Any]:
            return {}

        monkeypatch.setattr(integrity_module, "content_for_entries", _empty_bodies)
        gone = await root.read(paths=["/m/p_hash.txt", "/m/p_unh.txt"], range=(0, 4), verify=False)
        assert gone.rows == ()
        assert [(e.kind, e.data["reason"]) for e in gone.errors if e.data] == [
            (ErrorKind.integrity, "missing"),
            (ErrorKind.integrity, "missing"),
        ]

        # Direct unchecked point_reads.read_rows (check=None) stamps range_verified=False and refuses bad text.
        async with storage._host.session_factory() as session:
            unchecked = await point_reads_module.read_rows(
                session,
                storage._host.tables,
                storage._host.profile,
                storage._host.membership_budget,
                [Path._brand("/good.txt"), Path._brand("/p_hash.txt")],
                None,
                mint=storage._host.mint,
                check=None,
                span=ByteRange(0, 4),
            )
        assert len(unchecked.rows) == 1 and unchecked.rows[0].range_verified is False
        assert [(e.kind, e.severity) for e in unchecked.errors] == [(ErrorKind.unavailable, Severity.error)]

        # Concurrent valid full body matching recorded hash on malformed_hashed decodes cleanly and verifies.
        async def _healed_body(*_args: Any, **_kwargs: Any) -> dict[Any, Any]:
            async with storage._host.session_factory() as s:
                tables = storage._host.tables
                row_id = (
                    await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/p_hash.txt"))
                ).scalar_one()
            return {row_id: "seed text content"}

        monkeypatch.setattr(integrity_module, "content_for_entries", _healed_body)
        fixed = await root.read("/m/p_hash.txt", range=(0, 4), verify=False)
        assert fixed.success and fixed.errors == []
        assert (fixed.one().content, fixed.one().range_verified) == ("seed", True)
