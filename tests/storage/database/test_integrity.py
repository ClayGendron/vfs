"""The read's body check alone and on a SQLite file: confirmation, decoding, the cast, a rival and a 10,000-path batch.

The conformance mixin proves the check on every leg; this file holds
what only SQLite can store (text bytes that are not UTF-8), the check's
unit behaviour on plain mappings, and the counted batch.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.dialects import postgresql, sqlite

from tests.support.database_helpers import _url
from tests.support.integrity_contract import _data, plant_blob_rewrite, plant_hash, plant_rendering, plant_rewrite
from tests.support.statements import recorded
from vfs import offload as offload_module
from vfs.models import Entry, Observation
from vfs.models.rows import build_vfs_tables
from vfs.offload import offload_pool
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.database import integrity as integrity_module
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE, StaleSnapshot
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.integrity import BodyCheck
from vfs.storage.backends.database.reads import _entry_projection
from vfs.vid import VidMint

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncIterator

NOT_UTF8 = b"caf\xff"
MINT = VidMint("mount")


@pytest.fixture
async def storage(tmp_path: pathlib.Path) -> AsyncIterator[DatabaseStorage]:
    storage = DatabaseStorage(url=_url(tmp_path))
    yield storage
    await storage.close()


@pytest.fixture
def hashes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    counted: list[int] = []
    real = integrity_module.content_digest

    def hashed(body: str | bytes) -> str:
        counted.append(1)
        return real(body)

    monkeypatch.setattr(integrity_module, "content_digest", hashed)
    return counted


@pytest.fixture
def hops(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    counted: list[int] = []
    real = offload_module.call_offloaded

    async def hopped(executor: Any, work: Any) -> Any:
        counted.append(1)
        return await real(executor, work)

    monkeypatch.setattr(offload_module, "call_offloaded", hopped)
    return counted


class TestBodyCheck:
    async def test_a_fault_is_reported_only_on_its_second_sighting(self) -> None:
        check = BodyCheck(offload_pool())
        damaged = _mapping(1, "rotten", recorded="good")
        with pytest.raises(StaleSnapshot):
            await check.screen([("/f.txt", damaged)], MINT)
        refused, errors, _served = await check.screen([("/f.txt", damaged)], MINT)
        assert (refused, [_data(error)["reason"] for error in errors]) == ({"/f.txt"}, ["mismatch"])
        fresh = BodyCheck(offload_pool())
        with pytest.raises(StaleSnapshot):
            await fresh.screen([("/f.txt", damaged)], MINT)
        refused, errors, served = await fresh.screen([("/f.txt", _mapping(2, "good", recorded="good"))], MINT)
        assert (refused, errors, served["/f.txt"]["content"]) == (frozenset(), [], "good")

    async def test_a_changed_finding_is_new_and_a_repeated_target_is_hashed_once(self, hashes: list[int]) -> None:
        check = BodyCheck(offload_pool())
        with pytest.raises(StaleSnapshot):
            await check.screen([("/f.txt", _mapping(1, "rotten", recorded="good"))] * 3, MINT)
        assert len(hashes) == 1
        with pytest.raises(StaleSnapshot):
            await check.screen([("/f.txt", _mapping(1, "rotten again", recorded="good"))], MINT)


def test_the_text_body_is_fetched_as_bytes_only_where_the_profile_declares_it() -> None:
    tables = build_vfs_tables()
    fetched = frozenset({"path", "kind", "version", "vid", "content"})
    compiled = {}
    for profile, dialect in ((SQLITE, sqlite.dialect()), (POSTGRESQL, postgresql.dialect())):
        columns, source = _entry_projection(tables, fetched, with_entry_id=False, checked=profile)
        statement = _select(columns, source)
        compiled[profile.name] = str(statement.compile(dialect=dialect))
    assert "CAST(vfs_content.content AS BLOB)" in compiled[SQLITE.name]
    assert "CAST" not in compiled[POSTGRESQL.name] and "vfs_entries.content_hash" in compiled[POSTGRESQL.name]


async def test_a_healthy_multibyte_body_reads_back_equal(storage: DatabaseStorage) -> None:
    body = "café ☃ \U0001f600"
    assert (await storage.write(entries=[Entry(path=Path("/m.txt"), content=body)])).success is True
    result = await storage.read(path=Path("/m.txt"))
    assert ([row.content for row in result.observations], result.errors) == ([body], [])


async def test_a_body_that_is_not_utf8_is_a_mismatch_never_a_driver_error(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="cafe")])).success is True
    await _plant_text_bytes(storage, "/f.txt", NOT_UTF8)
    (error,) = (await storage.read(path=Path("/f.txt"))).errors
    assert (error.kind, error.retryable, _data(error)["reason"]) == (ErrorKind.integrity, False, "mismatch")
    assert _data(error)["actual_hash"] == hashlib.sha256(NOT_UTF8).hexdigest()


async def test_a_restamped_body_that_is_not_utf8_is_unavailable_and_never_retried(storage: DatabaseStorage) -> None:
    entries = [Entry(path=Path("/ok.txt"), content="fine"), Entry(path=Path("/bad.txt"), content="cafe")]
    assert (await storage.write(entries=entries)).success is True
    await _plant_text_bytes(storage, "/bad.txt", NOT_UTF8)
    await plant_hash(storage, "/bad.txt", hashlib.sha256(NOT_UTF8).hexdigest())
    statements = recorded(storage)
    result = await storage.read(observations=[Observation(path=Path("/ok.txt")), Observation(path=Path("/bad.txt"))])
    (error,) = result.errors
    assert [row.content for row in result.observations] == ["fine"]
    assert (error.kind, error.path, error.retryable) == (ErrorKind.unavailable, "/bad.txt", False)
    assert "the stored text is not UTF-8" in error.message
    assert sum(1 for sql in statements if sql.startswith("SELECT") and "vfs_content" in sql) == 1


async def test_a_rendering_that_is_not_utf8_is_served_without_its_text(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00bytes")])).success is True
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        rendering = (
            "INSERT INTO vfs_content (entry_id, created_at, content) SELECT entry_id, created_at, 'x' FROM vfs_entries"
        )
        await session.execute(text(rendering + " WHERE path = '/b.bin'"))
        await session.execute(update(tables.entry).where(tables.entry.c.path == "/b.bin").values(render_status="ok"))
        await session.commit()
    rendered = await storage.read(path=Path("/b.bin"))
    assert ([row.content for row in rendered.observations], rendered.errors) == (["x"], [])
    await _plant_text_bytes(storage, "/b.bin", NOT_UTF8)
    result = await storage.read(path=Path("/b.bin"))
    (row,) = result.observations
    (error,) = result.errors
    assert (row.content, error.kind, error.severity, error.retryable) == (
        None,
        ErrorKind.unavailable,
        Severity.warning,
        False,
    )
    both = await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "content", "data"}))
    (row,) = both.observations
    (error,) = both.errors
    assert (row.content, row.data) == (None, b"\x00bytes")
    assert (error.kind, error.severity, error.retryable) == (ErrorKind.unavailable, Severity.warning, False)
    assert (await storage.write(entries=[Entry(path=Path("/ok.txt"), content="fine")])).success is True
    batch = [Observation(path=Path("/ok.txt")), Observation(path=Path("/b.bin"))]
    for columns in ({"path"}, {"path", "data"}, {"path", "content"}, {"path", "content", "data"}):
        result = await storage.read(observations=batch, columns=frozenset(columns))
        rows = [(row.path, row.content, row.data) for row in result.observations]
        data = b"\x00bytes" if "data" in columns else None
        assert rows == [("/ok.txt", "fine" if "content" in columns else None, None), ("/b.bin", None, data)]
        assert [error.kind for error in result.errors] == [ErrorKind.unavailable] * ("content" in columns)


async def test_a_large_rendering_takes_no_hash_and_hops_once_a_read(
    storage: DatabaseStorage, hashes: list[int], hops: list[int]
) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00bytes")])).success is True
    await plant_rendering(storage, "/b.bin", "r" * 200_000)
    for columns in (None, frozenset({"path", "content", "data"})):
        (row,) = (await storage.read(path=Path("/b.bin"), columns=columns)).observations
        assert row.content == "r" * 200_000
    assert (len(hashes), len(hops)) == (1, 2)


async def test_many_small_renderings_hop_once_together(
    storage: DatabaseStorage, hashes: list[int], hops: list[int]
) -> None:
    paths = [Path(f"/r{n}.bin") for n in range(3)]
    assert (await storage.write(entries=[Entry(path=path, data=b"\x00bytes") for path in paths])).success is True
    for path in paths:
        await plant_rendering(storage, str(path), "r" * 40_000)
    result = await storage.read(observations=[Observation(path=path) for path in paths])
    assert [row.content for row in result.observations] == ["r" * 40_000] * 3
    assert (len(hashes), len(hops)) == (0, 1)


async def test_a_damaged_bytes_file_is_refused_with_no_word_about_its_rendering(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00bytes")])).success is True
    await plant_rendering(storage, "/b.bin", "x")
    await _plant_text_bytes(storage, "/b.bin", NOT_UTF8)
    await plant_blob_rewrite(storage, "/b.bin", b"\x00rotten")
    result = await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "content", "data"}))
    assert (result.observations, [error.kind for error in result.errors]) == ([], [ErrorKind.integrity])


async def test_a_rival_write_between_the_two_reads_is_served_fresh(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="first")])).success is True
    await plant_rewrite(storage, "/f.txt", "rotten")

    async def rival() -> None:
        seams.clear("read:before-confirm")
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="fresh")])).success is True

    with seams.installed("read:before-confirm", rival):
        result = await storage.read(path=Path("/f.txt"))
    (row,) = result.observations
    assert (row.content, row.version, result.errors) == ("fresh", 2, [])


@pytest.mark.slow
async def test_a_ten_thousand_path_read_adds_no_statement_and_one_hop(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [Path(f"/d/{n:05}.txt") for n in range(10_000)]
    entries = [Entry(path=path, content=f"body {n:011}") for n, path in enumerate(paths)]
    assert (await storage.write(entries=entries, parents=True)).success is True
    hops: list[int] = []
    real = offload_module.call_offloaded

    async def counted(executor: Any, work: Any) -> Any:
        hops.append(1)
        return await real(executor, work)

    monkeypatch.setattr(offload_module, "call_offloaded", counted)
    monkeypatch.setattr(offload_module, "MEASURE_OFFLOAD_BYTES", 100_000)
    monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: 1_000))
    targets = [Observation(path=path) for path in paths]
    statements = recorded(storage)
    healthy = await storage.read(observations=targets)
    assert (len(healthy.observations), len(statements.verbs()), len(hops)) == (10_000, 11, 1)
    await plant_rewrite(storage, "/d/04321.txt", "rotten")
    hops.clear()
    statements = recorded(storage)
    damaged = await storage.read(observations=targets)
    assert (len(damaged.observations), len(damaged.errors)) == (9_999, 1)
    assert (len(statements.verbs()), len(hops)) == (22, 2)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _mapping(version: int, body: str, *, recorded: str) -> Any:
    return {
        "path": "/f.txt",
        "kind": "file",
        "version": version,
        "entry_key": bytes(16),
        "source": "text",
        "content": body.encode(),
        "content_hash": hashlib.sha256(recorded.encode()).hexdigest(),
    }


def _select(columns: Any, source: Any) -> Any:
    statement = select(*columns)
    return statement if source is None else statement.select_from(source)


async def _plant_text_bytes(storage: DatabaseStorage, path: str, data: bytes) -> None:
    """Store *data* as the text body of *path*, bytes the text column would never hold through vfs."""
    statement = text(
        "UPDATE vfs_content SET content = CAST(:data AS TEXT) "
        "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = :path)"
    )
    async with storage._host.session_factory() as session:
        await session.execute(statement, {"data": data, "path": path})
        await session.commit()
