"""A ranged read on each engine: the slice it serves, the bytes it moves, its statements, and the hash it skips.

Each test runs on a SQLite file and on the Postgres leg. The bytes a
read moves are counted at the point fetch, the rows ``rows_by_path``
hands back, so a body read whole and cut in Python counts whole.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, select, text, update

from tests.support.database_helpers import _fresh_url
from tests.support.integrity_contract import plant_hash
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from vfs import AsyncVirtualFileSystem, ByteRange
from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import reads as reads_module
from vfs.storage.slicing import RANGE_FIELDS

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

TEXT = "aé€😀" * 7 + "z" * 7
RAW = bytes(range(256)) * 64
EITHER_ENGINE = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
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
async def _mounted(env_var: str | None, tmp_path: Any, *, sliced: bool = True) -> AsyncIterator[AsyncVirtualFileSystem]:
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
async def _storage(env_var: str | None, tmp_path: Any) -> AsyncIterator[DatabaseStorage]:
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


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
@pytest.mark.parametrize("sliced", [True, False], ids=["engine", "generic"])
async def test_a_text_range_serves_the_whole_characters_it_touches(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        for offset, length in CASES:
            result = await root.read("/m/t.txt", range=(offset, length))
            [row] = result.observations
            assert (row.content, row.range_start, row.range_length) == _oracle(offset, length), (offset, length)
            assert {"range_start", "range_length"} <= row.populated
            assert row.size_bytes == len(TEXT.encode())


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
@pytest.mark.parametrize("sliced", [True, False], ids=["engine", "generic"])
async def test_a_data_range_serves_the_raw_bytes(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        for offset, length in [(0, 4096), (1000, 3), (16380, 100), (20000, 5), (5, 0)]:
            [row] = (
                await root.read("/m/b.bin", columns=frozenset({"data"}), range=ByteRange(offset, length))
            ).observations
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


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_the_generic_floor_reads_whole_and_cuts(env_var: str | None, tmp_path, moved: list[int]) -> None:
    async with _mounted(env_var, tmp_path, sliced=False) as root:
        storage = _storage_of(root)
        assert "read_range" not in storage.traits()
        moved.clear()
        [row] = (await root.read("/m/b.bin", columns=frozenset({"data"}), range=(1000, 64))).observations
        assert row.data == RAW[1000:1064] and moved == [len(RAW)]
        direct = await storage.read(path=Path._brand("/b.bin"), columns=frozenset({"data"}), range=ByteRange(1000, 64))
        assert direct.observations[0].data == RAW[1000:1064] and moved == [len(RAW), len(RAW)]


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_an_engine_slice_skips_the_hash_and_a_derived_one_keeps_it(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        storage = _storage_of(root)
        await plant_hash(storage, "/t.txt", "0" * 64)
        whole = await root.read("/m/t.txt")
        assert [error.kind for error in whole.errors] == [ErrorKind.integrity]
        [row] = (await root.read("/m/t.txt", range=(0, 1))).observations
        assert (row.content, row.range_start, row.range_length) == ("a", 0, 1)
        storage._host._profile = replace(storage._host.profile, body_slice=None)
        derived = await root.read("/m/t.txt", range=(0, 1))
        assert derived.observations == [] and [error.kind for error in derived.errors] == [ErrorKind.integrity]


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_range_refuses_what_a_whole_read_refuses(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        assert (await root.mkdir("/m/d")).success
        for path in ("/m/d", "/m/missing.txt"):
            whole, ranged = await root.read(path), await root.read(path, range=(0, 4))
            assert [(e.kind, e.path) for e in ranged.errors] == [(e.kind, e.path) for e in whole.errors]
            assert ranged.observations == []
        empty = await root.write(path="/m/e.txt", content="")
        assert empty.success
        [row] = (await root.read("/m/e.txt", range=(0, 4))).observations
        assert (row.content, row.range_start, row.range_length) == ("", 0, 0)


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_ranged_batch_keeps_the_membership_chunks(env_var: str | None, tmp_path, moved: list[int]) -> None:
    async with _mounted(env_var, tmp_path) as root:
        paths = [f"/m/f{i}.txt" for i in range(7)]
        for path in paths:
            assert (await root.write(path=path, content="héllo")).success
        held = await _stats(root, paths)
        moved.clear()
        batch = await root.read(observations=held, range=(1, 2))
        assert [(row.content, row.range_start) for row in batch.observations] == [("é", 1)] * 7
        assert len(moved) == 1 and moved[0] <= 7 * (2 + 6)


async def _stats(root: AsyncVirtualFileSystem, paths: list[str]) -> list[Any]:
    rows = []
    for path in paths:
        rows.extend((await root.stat(path)).observations)
    return rows


async def test_a_window_that_is_not_utf8_is_refused_for_text_and_warned_for_a_rendering(tmp_path) -> None:
    async with _mounted(None, tmp_path) as root:
        storage = _storage_of(root)
        async with storage._host.session_factory() as session:
            await session.execute(text(_RENDER + " WHERE path = '/b.bin'"))
            await session.execute(text("UPDATE vfs_entries SET render_status = 'ok' WHERE path = '/b.bin'"))
            for path in ("/t.txt", "/b.bin"):
                await session.execute(text(_BYTES), {"data": b"caf\xff", "path": path})
            await session.commit()
        refused = await root.read("/m/t.txt", range=(0, 4))
        assert refused.observations == []
        assert [(e.kind, e.severity, e.retryable) for e in refused.errors] == [
            (ErrorKind.unavailable, Severity.error, False)
        ]
        warned = await root.read("/m/b.bin", range=(0, 4))
        [row] = warned.observations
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
            assert [r.observations for r in (whole, native, derived)] == [[], [], []]


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
@pytest.mark.parametrize("sliced", [True, False], ids=["engine", "generic"])
async def test_ranged_body_masks_and_render_notes(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        storage = _storage_of(root)
        async with storage._host.session_factory() as session:
            await session.execute(_status(storage, "empty"))
            await session.commit()
        for offset in (0, 2):
            [row] = (await root.read("/m/b.bin", range=(offset, 4))).observations
            assert (row.content, row.range_start, row.range_length) == ("", offset, 0)
            assert row.populated >= RANGE_FIELDS
        async with storage._host.session_factory() as session:
            await session.execute(_status(storage, "pending"))
            await session.commit()
        whole, ranged = await root.read("/m/b.bin"), await root.read("/m/b.bin", range=(0, 4))
        assert [(e.kind, e.severity) for e in ranged.errors] == [(e.kind, e.severity) for e in whole.errors]
        [row] = ranged.observations
        assert row.content is None and not RANGE_FIELDS & row.populated
        [text_data] = (await root.read("/m/t.txt", columns=frozenset({"data"}), range=(0, 4))).observations
        assert text_data.data is None and "data" in text_data.populated and not RANGE_FIELDS & text_data.populated
        [plain] = (await root.read("/m/t.txt")).observations
        assert not RANGE_FIELDS & plain.populated


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
@pytest.mark.parametrize("sliced", [True, False], ids=["engine", "generic"])
async def test_a_bad_range_never_touches_the_database(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        storage = _storage_of(root)
        statements = recorded(storage)
        for span in (ByteRange(-5, 10), ByteRange(3, -1), ByteRange(2**40, 4), ByteRange(0, 2**31)):
            result = await storage.read(path=Path._brand("/t.txt"), range=span)
            assert [(e.kind, "read range" in e.message) for e in result.errors] == [(ErrorKind.invalid, True)]
            assert result.observations == []
        assert list(statements) == []


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_direct_generic_ranged_read_refuses_a_damaged_body(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=False) as root:
        storage = _storage_of(root)
        await plant_hash(storage, "/t.txt", "0" * 64)
        result = await storage.read(path=Path._brand("/t.txt"), range=ByteRange(0, 1))
        assert result.observations == [] and [e.kind for e in result.errors] == [ErrorKind.integrity]


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
@pytest.mark.parametrize("sliced", [True, False], ids=["engine", "generic"])
async def test_paging_from_the_served_end_rebuilds_the_source(env_var: str | None, sliced: bool, tmp_path) -> None:
    async with _mounted(env_var, tmp_path, sliced=sliced) as root:
        for length in (1, 5, 64):
            pages, offset, calls = [], 0, 0
            while True:
                calls += 1
                [row] = (await root.read("/m/t.txt", range=(offset, length))).observations
                assert row.range_start is not None and row.range_length is not None and row.content is not None
                pages.append(row.content.encode()[max(0, offset - row.range_start) :])
                offset = row.range_start + row.range_length
                if row.range_length == 0 or offset < row.range_start + length:
                    break
            assert b"".join(pages) == TEXT.encode(), length
            assert calls <= -(-len(TEXT.encode()) // length) + 1


@pytest.mark.parametrize("env_var", EITHER_ENGINE)
async def test_a_reduced_budget_chunks_a_ranged_batch_as_a_whole_read(env_var: str | None, tmp_path) -> None:
    async with _mounted(env_var, tmp_path) as root:
        storage = _storage_of(root)
        paths = [f"/m/f{i:02}.txt" for i in range(25)]
        for path in paths:
            assert (await root.write(path=path, content="héllo")).success
        held = await _stats(root, paths)
        storage._host._profile = replace(storage._host.profile, in_list_budget=10)
        statements = recorded(storage)
        whole = await root.read(observations=held)
        whole_sent = list(statements)
        statements.clear()
        ranged = await root.read(observations=held, range=(1, 2))
        assert whole.success and ranged.success and len(ranged.observations) == 25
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
                assert len(ranged.observations) == len(whole.observations), (who, path)
                for row in ranged.observations:
                    assert (row.content, row.range_start, row.range_length) == ("", 0, 0)
                served[who, path] = len(ranged.observations)
        # The matrix denies: a list grant, no grant and no identity each serve no slice.
        assert [served["bob", path] for path in ("/m/shown.txt", "/m/listed.txt", "/m/hidden.txt")] == [1, 0, 0]
        assert sum(count for (who, _), count in served.items() if who in {"eve", "anonymous"}) == 0
        assert sum(count for (who, _), count in served.items() if who == "system") == 3


def _status(storage: DatabaseStorage, status: str) -> Any:
    entry = storage._host.tables.entry
    return update(entry).where(entry.c.path == "/b.bin").values(render_status=status)


_FORM = {True: "blob_cast", False: "convert_to"}
