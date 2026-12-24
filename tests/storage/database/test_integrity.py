"""The read's body check alone and on a SQLite file: confirmation, decoding, the cast, a rival and a 10,000-path batch.

The conformance mixin proves the check on every leg; this file holds
what only SQLite can store (text bytes that are not UTF-8), the check's
unit behaviour on plain mappings, and the counted batch.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.dialects.postgresql import asyncpg as pg_asyncpg

from tests.support.database_helpers import _url
from tests.support.integrity_contract import (
    _data,
    plant_blob_rewrite,
    plant_hash,
    plant_null_hash,
    plant_rendering,
    plant_rewrite,
)
from tests.support.statements import recorded
from vfs import offload as offload_module
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.models.rows import build_vfs_tables
from vfs.offload import offload_pool
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.database import acceptance as acceptance_module
from vfs.storage.backends.database import integrity as integrity_module
from vfs.storage.backends.database import versions as versions_module
from vfs.storage.backends.database import write_checks as write_checks_module
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE, StaleSnapshot
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.integrity import BodyCheck
from vfs.storage.backends.database.reads import _entry_projection
from vfs.storage.replace import EditOperation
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
    assert ([row.content for row in result.rows], result.errors) == ([body], [])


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
    result = await storage.read(paths=[Path("/ok.txt"), Path("/bad.txt")])
    (error,) = result.errors
    assert [row.content for row in result.rows] == ["fine"]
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
    assert ([row.content for row in rendered.rows], rendered.errors) == (["x"], [])
    await _plant_text_bytes(storage, "/b.bin", NOT_UTF8)
    result = await storage.read(path=Path("/b.bin"))
    (row,) = result.rows
    (error,) = result.errors
    assert (row.content, error.kind, error.severity, error.retryable) == (
        None,
        ErrorKind.unavailable,
        Severity.warning,
        False,
    )
    both = await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "content", "data"}))
    (row,) = both.rows
    (error,) = both.errors
    assert (row.content, row.data) == (None, b"\x00bytes")
    assert (error.kind, error.severity, error.retryable) == (ErrorKind.unavailable, Severity.warning, False)
    assert (await storage.write(entries=[Entry(path=Path("/ok.txt"), content="fine")])).success is True
    batch = [Path("/ok.txt"), Path("/b.bin")]
    for columns in ({"path"}, {"path", "data"}, {"path", "content"}, {"path", "content", "data"}):
        result = await storage.read(paths=batch, columns=frozenset(columns))
        rows = [(row.path, row.content, row.data) for row in result.rows]
        data = b"\x00bytes" if "data" in columns else None
        assert rows == [("/ok.txt", "fine" if "content" in columns else None, None), ("/b.bin", None, data)]
        assert [error.kind for error in result.errors] == [ErrorKind.unavailable] * ("content" in columns)


async def test_a_large_rendering_takes_no_hash_and_hops_once_a_read(
    storage: DatabaseStorage, hashes: list[int], hops: list[int]
) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00bytes")])).success is True
    await plant_rendering(storage, "/b.bin", "r" * 200_000)
    for columns in (None, frozenset({"path", "content", "data"})):
        (row,) = (await storage.read(path=Path("/b.bin"), columns=columns)).rows
        assert row.content == "r" * 200_000
    assert (len(hashes), len(hops)) == (1, 2)


async def test_many_small_renderings_hop_once_together(
    storage: DatabaseStorage, hashes: list[int], hops: list[int]
) -> None:
    paths = [Path(f"/r{n}.bin") for n in range(3)]
    assert (await storage.write(entries=[Entry(path=path, data=b"\x00bytes") for path in paths])).success is True
    for path in paths:
        await plant_rendering(storage, str(path), "r" * 40_000)
    result = await storage.read(paths=paths)
    assert [row.content for row in result.rows] == ["r" * 40_000] * 3
    assert (len(hashes), len(hops)) == (0, 1)


async def test_a_damaged_bytes_file_is_refused_with_no_word_about_its_rendering(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00bytes")])).success is True
    await plant_rendering(storage, "/b.bin", "x")
    await _plant_text_bytes(storage, "/b.bin", NOT_UTF8)
    await plant_blob_rewrite(storage, "/b.bin", b"\x00rotten")
    result = await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "content", "data"}))
    assert (result.rows, [error.kind for error in result.errors]) == ((), [ErrorKind.integrity])


async def test_a_rival_write_between_the_two_reads_is_served_fresh(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="first")])).success is True
    await plant_rewrite(storage, "/f.txt", "rotten")

    async def rival() -> None:
        seams.clear("read:before-confirm")
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="fresh")])).success is True

    with seams.installed("read:before-confirm", rival):
        result = await storage.read(path=Path("/f.txt"))
    (row,) = result.rows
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
    statements = recorded(storage)
    healthy = await storage.read(paths=paths)
    assert (len(healthy.rows), len(statements.verbs()), len(hops)) == (10_000, 11, 1)
    await plant_rewrite(storage, "/d/04321.txt", "rotten")
    hops.clear()
    statements = recorded(storage)
    damaged = await storage.read(paths=paths)
    assert (len(damaged.rows), len(damaged.errors)) == (9_999, 1)
    assert (len(statements.verbs()), len(hops)) == (22, 2)


async def test_salvage_read_decodes_invalid_utf8_with_replacement_and_leaks_nothing(storage: DatabaseStorage) -> None:
    """Under verify=False on SQLite, invalid UTF-8 decodes with U+FFFD for mismatch, unhashed, and restamped rows."""
    assert (await storage.write(entries=[Entry(path=Path("/m.txt"), content="good")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/u.txt"), content="good")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/r.txt"), content="good")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00good")])).success is True
    await plant_rendering(storage, "/b.bin", "rendered text")

    await _plant_text_bytes(storage, "/m.txt", NOT_UTF8)
    await _plant_text_bytes(storage, "/u.txt", NOT_UTF8)
    await plant_null_hash(storage, "/u.txt")
    await _plant_text_bytes(storage, "/r.txt", NOT_UTF8)
    await plant_hash(storage, "/r.txt", hashlib.sha256(NOT_UTF8).hexdigest())
    await plant_blob_rewrite(storage, "/b.bin", b"\x00bad")

    m_res = await storage.read(path=Path("/m.txt"), verify=False)
    assert m_res.success is True and m_res.one().content == "caf\ufffd"
    (m_err,) = m_res.errors
    assert (m_err.kind, m_err.severity, m_err.retryable) == (ErrorKind.integrity, Severity.warning, False)
    assert m_err.data is not None and m_err.data["reason"] == "mismatch" and "caf" not in m_err.message

    u_res = await storage.read(path=Path("/u.txt"), verify=False)
    assert u_res.success is True and u_res.one().content == "caf\ufffd"
    (u_err,) = u_res.errors
    assert (u_err.kind, u_err.severity, u_err.retryable) == (ErrorKind.integrity, Severity.warning, False)
    assert u_err.data is not None and u_err.data["reason"] == "unhashed" and "caf" not in u_err.message

    statements = recorded(storage)
    r_res = await storage.read(path=Path("/r.txt"), verify=False)
    assert r_res.success is True and r_res.one().content == "caf\ufffd"
    (r_err,) = r_res.errors
    assert (r_err.kind, r_err.severity, r_err.retryable) == (ErrorKind.unavailable, Severity.warning, False)
    assert "not UTF-8" in r_err.message and "caf" not in r_err.message
    # Restamped invalid UTF-8 confirms in one snapshot with zero redrives.
    assert sum(1 for sql in statements if "vfs_content" in sql) == 1

    # Salvaging a bytes row with its rendering projected decodes the rendering cleanly too.
    b_res = await storage.read(path=Path("/b.bin"), columns=frozenset({"path", "content", "data"}), verify=False)
    assert b_res.success is True and b_res.one().content == "rendered text" and b_res.one().data == b"\x00bad"
    (b_err,) = b_res.errors
    assert (b_err.kind, b_err.severity) == (ErrorKind.integrity, Severity.warning)


async def test_salvage_read_discloses_nothing_without_read_permission(
    storage: DatabaseStorage, hashes: list[int]
) -> None:
    """Unauthorized salvage returns the same not_found / permission_denied refusal with zero hashes."""
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=Authority.system())).success is True
    assert (
        await storage.write(entries=[Entry(path=Path("/hidden.txt"), content="ok")], authority=Authority.system())
    ).success
    assert (
        await storage.write(entries=[Entry(path=Path("/listed.txt"), content="ok")], authority=Authority.system())
    ).success
    assert (
        await storage.grant(path=Path("/listed.txt"), principal="bob", level="list", authority=Authority.system())
    ).success
    await plant_rewrite(storage, "/hidden.txt", "rotten")
    await plant_rewrite(storage, "/listed.txt", "rotten")

    bob = Authority.of(Principal("bob"))
    hidden = await storage.read(path=Path("/hidden.txt"), verify=False, authority=bob)
    listed = await storage.read(path=Path("/listed.txt"), verify=False, authority=bob)
    assert hidden.rows == () and hidden.errors[0].kind == ErrorKind.not_found
    assert listed.rows == () and listed.errors[0].kind == ErrorKind.permission_denied
    assert hashes == []


async def test_sqlite_copy_edit_append_and_overwrite_handle_invalid_utf8_cleanly(storage: DatabaseStorage) -> None:
    """SQLite copy preserves raw invalid UTF-8; edit/append refuse restamped invalid UTF-8; overwrite archives it."""
    assert (await storage.write(entries=[Entry(path=Path("/bad.txt"), content="good")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/restamp.txt"), content="good")])).success is True
    await _plant_text_bytes(storage, "/bad.txt", NOT_UTF8)
    await _plant_text_bytes(storage, "/restamp.txt", NOT_UTF8)
    await plant_hash(storage, "/restamp.txt", hashlib.sha256(NOT_UTF8).hexdigest())

    # Local copy preserves raw octets verbatim and copied file fails verified read as mismatch.
    copied = await storage.copy(operations=[ResolvedPair(Path("/bad.txt"), Path("/bad-copy.txt"))])
    assert copied.success is True
    async with storage._host.session_factory() as session:
        raw_copied = (
            await session.execute(
                text(
                    "SELECT CAST(c.content AS BLOB) FROM vfs_content c "
                    "JOIN vfs_entries e ON e.entry_id = c.entry_id WHERE e.path = '/bad-copy.txt'"
                )
            )
        ).scalar_one()
    assert raw_copied == NOT_UTF8
    assert (await storage.read(path=Path("/bad-copy.txt"))).errors[0].kind == ErrorKind.integrity

    # Edit and append refuse restamped invalid UTF-8 as non-retryable unavailable ("not UTF-8").
    e_res = await storage.edit(path=Path("/restamp.txt"), edits=[EditOperation(old="a", new="b")])
    assert e_res.success is False and (e_res.errors[0].kind, e_res.errors[0].retryable) == (
        ErrorKind.unavailable,
        False,
    )
    assert "not UTF-8" in e_res.errors[0].message
    a_res = await storage.write(entries=[Entry(path=Path("/restamp.txt"), content="!")], append=True)
    assert a_res.success is False and (a_res.errors[0].kind, a_res.errors[0].retryable) == (
        ErrorKind.unavailable,
        False,
    )

    # Overwrite over mismatched invalid UTF-8 archives exact raw bytes in vfs_versions and heals live head.
    over = await storage.write(entries=[Entry(path=Path("/bad.txt"), content="healed")])
    assert over.success is True and over.one().version == 2
    assert (over.errors[0].kind, over.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    async with storage._host.session_factory() as session:
        archived_raw = (
            await session.execute(
                text(
                    "SELECT CAST(v.content AS BLOB) FROM vfs_versions v "
                    "JOIN vfs_entries e ON e.entry_id = v.entry_id "
                    "WHERE e.path = '/bad.txt' AND v.version_number = 1"
                )
            )
        ).scalar_one()
    assert archived_raw == NOT_UTF8
    salvaged_v1 = await storage.read(path=Path("/bad.txt"), version=1, verify=False)
    assert salvaged_v1.success is True and salvaged_v1.one().content == "caf\ufffd"


async def test_non_content_bytes_profile_fallback_archival_and_bounded_edit_hashes(
    storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cover non-content_bytes paths, fallback archival, identical-body metadata change, and edit hash bounds."""
    # 1. Empty text overwrite, identical-bytes no-op, and identical-body executable flip (skips new version cleanly).
    assert (await storage.write(entries=[Entry(path=Path("/e.txt"), content="")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/e.txt"), content="now full")])).success is True
    assert (
        await storage.write(entries=[Entry(path=Path("/e.txt"), content="now full", executable=True)])
    ).success is True
    assert (await storage.write(entries=[Entry(path=Path("/ib.bin"), data=b"\x00same")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/ib.bin"), data=b"\x00same")])).one().status == "unchanged"

    # 2. Fallback archival (when vfs_versions live row is absent) on content_bytes=True for text and bytes.
    assert (await storage.write(entries=[Entry(path=Path("/ft.txt"), content="old-t")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/fb.bin"), data=b"\x00old-b")])).success is True
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        await session.execute(delete(tables.versions))
        await session.commit()
    assert (await storage.write(entries=[Entry(path=Path("/ft.txt"), content="new-t")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/fb.bin"), data=b"\x00new-b")])).success is True

    # 3. Repeated edit hashes one base + one final per distinct target and zero in versions mint.
    assert (await storage.write(entries=[Entry(path=Path("/rep.txt"), content="a1")])).success is True
    edit_hashes: list[int] = []
    mint_hashes: list[int] = []
    real_wc_digest = write_checks_module.content_digest
    real_ver_digest = versions_module.content_digest
    monkeypatch.setattr(write_checks_module, "content_digest", lambda b: (edit_hashes.append(1), real_wc_digest(b))[1])
    monkeypatch.setattr(versions_module, "content_digest", lambda b: (mint_hashes.append(1), real_ver_digest(b))[1])
    rep = await storage.edit(
        paths=[Path("/rep.txt"), Path("/rep.txt")],
        edits=[EditOperation(old="1", new="1!")],
    )
    assert rep.success is True and len(edit_hashes) == 1 and mint_hashes == []
    assert (await storage.read(path=Path("/rep.txt"))).one().content == "a1!!"

    # 4. Non-content_bytes profile (Postgres code paths): write/no-op, edit, copy, and fallback archival.
    monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, content_bytes=False))
    assert (await storage.write(entries=[Entry(path=Path("/pg.txt"), content="hello")])).success is True
    assert (await storage.write(entries=[Entry(path=Path("/pg.txt"), content="hello")])).one().status == "unchanged"
    assert (await storage.edit(path=Path("/pg.txt"), edits=[EditOperation(old="hello", new="world")])).success is True
    assert (await storage.copy(operations=[ResolvedPair(Path("/pg.txt"), Path("/pg-copy.txt"))])).success is True
    async with storage._host.session_factory() as session:
        await session.execute(delete(tables.versions))
        await session.commit()
    assert (await storage.write(entries=[Entry(path=Path("/pg.txt"), content="after-fb")])).success is True


async def test_accept_body_sqlite_invalid_utf8_offload_bounds_fallback_and_dialects(
    storage: DatabaseStorage, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cover SQLite invalid UTF-8 refusals, offload/query bounds, fallback row, Postgres paths, and generic floor."""
    system = Authority.system()

    # 1. Invalid UTF-8 text: mismatched -> confirmed integrity(mismatch); restamped -> unavailable("not UTF-8")
    #    in 1 read; unhashed -> confirmed integrity(unhashed). Stored hex bytes never change.
    for name in ("/bad.txt", "/restamp.txt", "/unhashed.txt"):
        assert (await storage.write(entries=[Entry(path=Path(name), content="good")], authority=system)).success
        await _plant_text_bytes(storage, name, NOT_UTF8)
    await plant_hash(storage, "/restamp.txt", hashlib.sha256(NOT_UTF8).hexdigest())
    await plant_null_hash(storage, "/unhashed.txt")

    bad = await storage.accept_body(path=Path("/bad.txt"), authority=system)
    assert bad.success is False and (bad.errors[0].kind, bad.errors[0].retryable, _data(bad.errors[0])["reason"]) == (
        ErrorKind.integrity,
        False,
        "mismatch",
    )
    stmts = recorded(storage)
    restamp = await storage.accept_body(path=Path("/restamp.txt"), authority=system)
    assert restamp.success is False and (restamp.errors[0].kind, restamp.errors[0].retryable) == (
        ErrorKind.unavailable,
        False,
    )
    assert "not UTF-8" in restamp.errors[0].message
    assert sum(1 for sql in stmts if "vfs_content" in sql) == 1

    unh = await storage.accept_body(path=Path("/unhashed.txt"), authority=system)
    assert unh.success is False and _data(unh.errors[0])["reason"] == "unhashed"

    async with storage._host.session_factory() as session:
        for name in ("/bad.txt", "/restamp.txt", "/unhashed.txt"):
            raw = (
                await session.execute(
                    text(
                        "SELECT CAST(c.content AS BLOB) FROM vfs_content c "
                        "JOIN vfs_entries e ON e.entry_id = c.entry_id WHERE e.path = :p"
                    ),
                    {"p": name},
                )
            ).scalar_one()
            assert raw == NOT_UTF8

    # 2. One-file offload & query bounds: small body stays inline (0 hops); >= 100 KB offloads once;
    #    bytes prepare never queries vfs_content.
    hops: list[int] = []
    real_hop = offload_module.call_offloaded

    async def count_hop(executor: Any, fn: Any) -> Any:
        hops.append(1)
        return await real_hop(executor, fn)

    monkeypatch.setattr(offload_module, "call_offloaded", count_hop)

    assert (await storage.write(entries=[Entry(path=Path("/small.txt"), content="a")], authority=system)).success
    await plant_rewrite(storage, "/small.txt", "b")
    assert (await storage.accept_body(path=Path("/small.txt"), authority=system)).success is True
    assert hops == []

    big_body = "x" * 100_005
    assert (await storage.write(entries=[Entry(path=Path("/big.txt"), content="short")], authority=system)).success
    await plant_rewrite(storage, "/big.txt", big_body)
    assert (await storage.accept_body(path=Path("/big.txt"), authority=system)).success is True
    assert len(hops) == 1

    assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00a")], authority=system)).success
    await plant_rendering(storage, "/b.bin", "ignored rendering")
    b_stmts = recorded(storage)
    assert (await storage.accept_body(path=Path("/b.bin"), authority=system)).one().status == "unchanged"
    assert not any("vfs_content" in sql for sql in b_stmts)

    # 3. Fallback archival when no live head row exists in vfs_versions.
    tables = storage._host.tables
    assert (await storage.write(entries=[Entry(path=Path("/fb.txt"), content="v1")], authority=system)).success
    await plant_rewrite(storage, "/fb.txt", "v1-edited")
    async with storage._host.session_factory() as session:
        await session.execute(delete(tables.versions))
        await session.commit()
    fb = await storage.accept_body(path=Path("/fb.txt"), authority=system)
    assert fb.success is True and fb.one().version == 2
    vers = await storage.versions(path=Path("/fb.txt"), authority=system)
    assert [(r.version, r.accepted_as_version) for r in vers.rows] == [(2, None), (1, 2)]

    # 4. Postgres prepare/lock paths: non-content_bytes measurement and convert_to lock SQL compilation.
    monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, content_bytes=False))
    assert (await storage.write(entries=[Entry(path=Path("/pg.txt"), content="v1")], authority=system)).success
    await plant_rewrite(storage, "/pg.txt", "v2")
    pg_ok = await storage.accept_body(path=Path("/pg.txt"), authority=system)
    assert pg_ok.success is True and pg_ok.one().version == 2

    # Compile Postgres convert_to lock statement directly with asyncpg dialect to verify SQL shape.
    compiled_sql: list[str] = []

    class _FakeSession:
        async def execute(self, stmt: Any) -> Any:
            compiled_sql.append(str(stmt.compile(dialect=pg_asyncpg.dialect())))
            return type("_R", (), {"scalar_one_or_none": lambda self: "eid"})()

    cand = acceptance_module._Candidate(
        entry_id="01ARZ3NDEKTSV4RRFFQ69G5FAV",
        path=Path("/pg.txt"),
        version=1,
        body_version=1,
        source="text",
        old_hash="a" * 64,
        raw_bytes=b"v2",
        text="v2",
        metrics=acceptance_module.BodyMetrics("b" * 64, 2, 1),
        kind="file",
        mime_type="text/plain",
        executable=False,
        derived={},
    )
    assert await acceptance_module._lock_body(_FakeSession(), tables, POSTGRESQL, cand) is True  # ty: ignore[invalid-argument-type]
    assert "convert_to(vfs_content.content, 'UTF8')" in compiled_sql[0] and "FOR UPDATE" in compiled_sql[0]

    # 5. Generic floor withholds accept_body from capabilities and refuses direct calls with unsupported.
    monkeypatch.setattr(storage._host, "_profile", GENERIC)
    assert "accept_body" not in storage.capabilities()
    gen = await storage.accept_body(path=Path("/pg.txt"), authority=system)
    assert gen.success is False and [e.kind for e in gen.errors] == [ErrorKind.unsupported]

    # 6. Prepare read error classification (e.g. StaleSnapshot exhausted).
    monkeypatch.setattr(storage._host, "_profile", SQLITE)

    async def boom(_fn: Any) -> Any:
        raise StaleSnapshot("exhausted")

    failed = await acceptance_module.accept_body_row(
        storage._host,
        Path("/pg.txt"),
        run_read=boom,
        run_commit=boom,
    )
    assert failed.success is False and [e.kind for e in failed.errors] == [ErrorKind.conflict]

    # 7. First-touch failure on unreachable DB classifies cleanly.
    bad_store = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/missing/dir/x.sqlite")
    try:
        unreachable = await bad_store.accept_body(path=Path("/a.txt"), authority=system)
        assert unreachable.success is False and unreachable.errors[0].kind == ErrorKind.unavailable
    finally:
        await bad_store.close()

    # 8. SQLite NUL-byte text and BLOB-affinity text are refused so rebuild() is never poisoned.
    for path_str in ("/nul-mis.txt", "/nul-ok.txt", "/blob-mis.txt", "/blob-ok.txt"):
        assert (await storage.write(entries=[Entry(path=Path(path_str), content="ok")], authority=system)).success
    async with storage._host.session_factory() as session:
        for path_str in ("/nul-mis.txt", "/nul-ok.txt"):
            await session.execute(
                text(
                    "UPDATE vfs_content SET content = 'a' || char(0) || 'b' "
                    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = :p)"
                ),
                {"p": path_str},
            )
        for path_str in ("/blob-mis.txt", "/blob-ok.txt"):
            await session.execute(
                text(
                    "UPDATE vfs_content SET content = X'616263' "
                    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = :p)"
                ),
                {"p": path_str},
            )
        await session.commit()
    await plant_hash(storage, "/nul-ok.txt", hashlib.sha256(b"a\x00b").hexdigest())
    await plant_hash(storage, "/blob-ok.txt", hashlib.sha256(b"abc").hexdigest())

    nul_mis = await storage.accept_body(path=Path("/nul-mis.txt"), authority=system)
    assert nul_mis.success is False and nul_mis.errors[0].kind == ErrorKind.integrity
    nul_ok = await storage.accept_body(path=Path("/nul-ok.txt"), authority=system)
    assert nul_ok.success is False and (nul_ok.errors[0].kind, nul_ok.errors[0].retryable) == (
        ErrorKind.unavailable,
        False,
    )
    assert "null bytes" in nul_ok.errors[0].message

    blob_mis = await storage.accept_body(path=Path("/blob-mis.txt"), authority=system)
    assert blob_mis.success is False and blob_mis.errors[0].kind == ErrorKind.integrity
    blob_ok = await storage.accept_body(path=Path("/blob-ok.txt"), authority=system)
    assert blob_ok.success is False and (blob_ok.errors[0].kind, blob_ok.errors[0].retryable) == (
        ErrorKind.unavailable,
        False,
    )
    assert "affinity" in blob_ok.errors[0].message

    # 9. Commit serialization retry redrives only with the original prepared tuple and never re-prepares a rival's body.
    assert (await storage.write(entries=[Entry(path=Path("/retry.txt"), content="v1")], authority=system)).success
    await plant_rewrite(storage, "/retry.txt", "body-A")
    injected = False
    real_with_retry = storage._host.with_retry

    async def retry_with_rival(fn: Any) -> Any:
        attempts_seen = 0

        async def wrapped() -> Any:
            nonlocal attempts_seen
            attempts_seen += 1
            if attempts_seen == 2:
                await plant_rewrite(storage, "/retry.txt", "body-B")
            return await fn()

        return await real_with_retry(wrapped)

    async def inject_stale_once() -> None:
        nonlocal injected
        if not injected:
            injected = True
            raise StaleSnapshot("commit serialization retry")

    monkeypatch.setattr(storage._host, "with_retry", retry_with_rival)
    with seams.installed("accept_body:after-history", inject_stale_once):
        retried = await storage.accept_body(path=Path("/retry.txt"), authority=system)
    assert injected is True and retried.success is False
    assert [(e.kind, e.path) for e in retried.errors] == [(ErrorKind.conflict, Path("/retry.txt"))]
    assert (await storage.stat(path=Path("/retry.txt"))).one().version == 1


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
