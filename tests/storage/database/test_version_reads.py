"""Tests for ``DatabaseStorage.read_versions`` and floor-seek ``read(path, version=N)`` edge cases."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, event, select, text, update
from sqlalchemy.dialects import postgresql

from tests.support.database_helpers import _url, writer_engine
from tests.support.integrity_contract import plant_rewrite
from tests.support.statements import is_statistics_statement
from vfs.authority import Authority, Principal
from vfs.models import Entry, content_digest
from vfs.models.rows import vid_at
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import version_reads as version_reads_module
from vfs.storage.backends.database.dialects import profile_for
from vfs.storage.session_changes import VersionReadTarget
from vfs.storage.slicing import ByteRange

if TYPE_CHECKING:
    from pathlib import Path as FsPath

    import pytest

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
SYSTEM = Authority.system()


async def test_floor_seek_across_gaps_damaged_floor_accepted_rows_and_paging(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Floor-seek handles move/chmod/delete-restore gaps, never skips damage, keeps accepted rows, and pages bodies."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    # Empty batch is a clean no-op.
    empty = await storage.read_versions(targets=[], authority=ALICE)
    assert empty.success is True and empty.rows == () and empty.errors == []

    # Write v1 -> move v2 -> chmod v3 -> delete v4 -> restore v5 -> metadata-only overwrite v6.
    assert (await storage.write(entries=[Entry(path=Path("/a.md"), content="alpha-v1")], authority=ALICE)).success
    assert (await storage.move(operations=[ResolvedPair(Path("/a.md"), Path("/a-moved.md"))], authority=ALICE)).success
    assert (await storage.chmod(path=Path("/a-moved.md"), executable=True, authority=ALICE)).success
    assert (await storage.delete(path=Path("/a-moved.md"), authority=ALICE)).success
    assert (await storage.restore(path=Path("/a-moved.md"), authority=ALICE)).success
    assert (
        await storage.write(
            entries=[Entry(path=Path("/a-moved.md"), content="alpha-v1", executable=False)], authority=ALICE
        )
    ).success

    v1_read = await storage.read(path=Path("/a-moved.md"), version=1, authority=ALICE)
    assert v1_read.success is True and v1_read.one().version == 1 and v1_read.one().content == "alpha-v1"
    v1_vid = v1_read.one().vid
    assert v1_vid is not None

    # Every N in 1..6 resolves to stored v1 with v1's version & vid before AND after an overwrite at v7.
    for n in range(1, 7):
        res = await storage.read(path=Path("/a-moved.md"), version=n, authority=ALICE)
        assert res.success is True
        assert (res.one().version, res.one().vid, res.one().content) == (1, v1_vid, "alpha-v1")

    assert (await storage.write(entries=[Entry(path=Path("/a-moved.md"), content="alpha-v7")], authority=BOB)).success
    for n in range(1, 7):
        res = await storage.read(path=Path("/a-moved.md"), version=n, authority=ALICE)
        assert res.success is True
        assert (res.one().version, res.one().vid, res.one().content) == (1, v1_vid, "alpha-v1")
    v7_read = await storage.read(path=Path("/a-moved.md"), version=7, authority=ALICE)
    assert v7_read.success is True and v7_read.one().version == 7 and v7_read.one().content == "alpha-v7"

    # Damaged floor row is never skipped to serve an older healthy version.
    assert (await storage.write(entries=[Entry(path=Path("/dmg.txt"), content="healthy-v1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/dmg.txt"), content="v2-orig")], authority=ALICE)).success
    assert (await storage.chmod(path=Path("/dmg.txt"), executable=True, authority=ALICE)).success  # v3 gap over v2
    assert (await storage.write(entries=[Entry(path=Path("/dmg.txt"), content="v4")], authority=ALICE)).success
    tables = storage._host.tables
    async with writer_engine(storage._host.engine).begin() as conn:
        dmg_eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/dmg.txt"))
        ).scalar_one()
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == dmg_eid, tables.versions.c.version_number == 2)
            .values(content="TAMPERED")
        )
    strict_gap = await storage.read(path=Path("/dmg.txt"), version=3, authority=ALICE)
    assert strict_gap.success is False and strict_gap.rows == ()
    assert strict_gap.errors[0].kind == ErrorKind.integrity and strict_gap.errors[0].data is not None
    assert strict_gap.errors[0].data["reason"] == "mismatch" and strict_gap.errors[0].data["version"] == 2
    assert strict_gap.errors[0].data["vid"] == str(vid_at(storage._host.mint, dmg_eid, 2))

    # Mixed batch with distinct gap versions (N=2 and N=3) resolving to the same damaged floor row (V=2).
    mixed_gap = await storage.read_versions(
        targets=[
            VersionReadTarget(Path("/dmg.txt"), 2, verify=True),
            VersionReadTarget(Path("/dmg.txt"), 3, verify=False),
        ],
        authority=ALICE,
    )
    assert len(mixed_gap.rows) == 1
    assert (mixed_gap.rows[0].version, mixed_gap.rows[0].content) == (2, "TAMPERED")
    assert sorted(e.severity for e in mixed_gap.errors) == [Severity.error, Severity.warning]
    assert all(e.data is not None and e.data["version"] == 2 for e in mixed_gap.errors)

    # accept_body after chmod names archived v1 on the warning, and both v1 and gap v2 salvage v1.
    for path_str, clear_bv in (("/acc_ok.txt", False), ("/acc_null.txt", True)):
        p = Path(path_str)
        assert (await storage.write(entries=[Entry(path=p, content="orig")], authority=ALICE)).success
        assert (await storage.chmod(path=p, executable=True, authority=ALICE)).success
        await plant_rewrite(storage, path_str, "corrupted")
        async with storage._host.session_factory() as s:
            eid = (await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == path_str))).scalar_one()
        if clear_bv:
            async with writer_engine(storage._host.engine).begin() as conn:
                await conn.execute(update(tables.entry).where(tables.entry.c.entry_id == eid).values(body_version=None))
        acc = await storage.accept_body(path=p, authority=SYSTEM)
        assert acc.success is True and acc.one().version == 3
        assert len(acc.errors) == 1 and acc.errors[0].data is not None
        assert acc.errors[0].data["version"] == 1
        assert acc.errors[0].data["vid"] == str(vid_at(storage._host.mint, eid, 1))
        for query_v in (1, 2):
            strict_acc = await storage.read(path=p, version=query_v, authority=ALICE)
            assert strict_acc.success is False and strict_acc.errors[0].kind == ErrorKind.integrity
            salv_acc = await storage.read(path=p, version=query_v, verify=False, authority=ALICE)
            assert salv_acc.success is True
            assert (salv_acc.one().version, salv_acc.one().content) == (1, "corrupted")
            assert salv_acc.errors[0].severity == Severity.warning and salv_acc.errors[0].data is not None
            assert salv_acc.errors[0].data["version"] == 1

    # Out-of-band deleted v1 row yields not_found("no version N").
    assert (await storage.write(entries=[Entry(path=Path("/nov1.txt"), content="gone")], authority=ALICE)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        nov1_eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/nov1.txt"))
        ).scalar_one()
        await conn.execute(delete(tables.versions).where(tables.versions.c.entry_id == nov1_eid))
    no_row = await storage.read(path=Path("/nov1.txt"), version=1, authority=ALICE)
    assert no_row.success is False and no_row.errors[0].kind == ErrorKind.not_found
    assert "no version 1" in no_row.errors[0].message

    # Batch paging respects BLOB_PAGE_BYTES (multiple body pages, serving >= 1 per page).
    paths = [Path(f"/p{i}.txt") for i in range(4)]
    assert (
        await storage.write(
            entries=[Entry(path=p, content=f"payload-{i}-1234567890") for i, p in enumerate(paths)], authority=ALICE
        )
    ).success
    monkeypatch.setattr(version_reads_module, "BLOB_PAGE_BYTES", 15)
    paged = await storage.read_versions(
        targets=[VersionReadTarget(p, 1) for p in paths],
        authority=ALICE,
    )
    assert paged.success is True
    assert [(r.path, r.content) for r in paged.rows] == [(p, f"payload-{i}-1234567890") for i, p in enumerate(paths)]
    await storage.close()


async def test_read_version_handles_diff_row_live_disagreement_and_null_body_version(tmp_path: FsPath) -> None:
    """payload_kind='diff' yields integrity(chain); live hash disagreement and NULL body_version fault accurately."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    assert (await storage.write(entries=[Entry(path=Path("/c.txt"), content="v1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/c.txt"), content="v2")], authority=BOB)).success

    tables = storage._host.tables
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.version_number == 1)
            .values(payload_kind="diff", content=None, version_diff="--- a\n+++ b\n")
        )

    pub = await storage.read(path=Path("/c.txt"), version=1, authority=ALICE)
    assert pub.success is False and pub.rows == ()
    assert pub.errors[0].kind == ErrorKind.integrity and pub.errors[0].data is not None
    assert pub.errors[0].data["reason"] == "chain" and pub.errors[0].retryable is False

    # Post-chmod live head where entry.content_hash disagrees with vrow.content_hash:
    # both matching live body and tampered live body emit ONE warning carrying floor version V=1.
    assert (await storage.write(entries=[Entry(path=Path("/h.txt"), content="ok")], authority=ALICE)).success
    assert (await storage.chmod(path=Path("/h.txt"), executable=True, authority=ALICE)).success  # entry.version == 2
    async with writer_engine(storage._host.engine).begin() as conn:
        eid = (await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/h.txt"))).scalar_one()
        await conn.execute(update(tables.entry).where(tables.entry.c.entry_id == eid).values(content_hash="0" * 64))
    disagree = await storage.read(path=Path("/h.txt"), version=2, authority=ALICE)
    assert disagree.success is False and disagree.rows == ()
    assert disagree.errors[0].kind == ErrorKind.integrity and disagree.errors[0].data is not None
    assert disagree.errors[0].data["reason"] == "mismatch" and disagree.errors[0].data["version"] == 1

    salv_match = await storage.read(path=Path("/h.txt"), version=2, verify=False, authority=ALICE)
    assert salv_match.success is True and (salv_match.one().version, salv_match.one().content) == (1, "ok")
    assert len(salv_match.errors) == 1 and salv_match.errors[0].data is not None
    assert salv_match.errors[0].data["version"] == 1 and salv_match.errors[0].data["vid"] == str(
        vid_at(storage._host.mint, eid, 1)
    )

    # Now tamper the live body too: still ONE warning carrying V=1 (never duplicated on gap N=2).
    await plant_rewrite(storage, "/h.txt", "tampered")
    salv_both = await storage.read(path=Path("/h.txt"), version=2, verify=False, authority=ALICE)
    assert salv_both.success is True and (salv_both.one().version, salv_both.one().content) == (1, "tampered")
    assert len(salv_both.errors) == 1 and salv_both.errors[0].data is not None
    assert salv_both.errors[0].data["version"] == 1

    # Damaged entry.body_version = NULL with payload_kind='live' refuses integrity:missing on both verify modes.
    assert (await storage.write(entries=[Entry(path=Path("/nbv.txt"), content="ok")], authority=ALICE)).success
    assert (await storage.chmod(path=Path("/nbv.txt"), executable=True, authority=ALICE)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        nbv_eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/nbv.txt"))
        ).scalar_one()
        await conn.execute(update(tables.entry).where(tables.entry.c.entry_id == nbv_eid).values(body_version=None))
    for qv in (1, 2):
        for ver_flag in (True, False):
            r = await storage.read(path=Path("/nbv.txt"), version=qv, verify=ver_flag, authority=ALICE)
            assert r.success is False and r.rows == ()
            assert r.errors[0].kind == ErrorKind.integrity and r.errors[0].data is not None
            assert r.errors[0].data["reason"] == "missing" and r.errors[0].data["version"] == 1
            assert r.errors[0].data["vid"] == str(vid_at(storage._host.mint, nbv_eid, 1))

    # Metadata projection keeps path/kind/version/vid and intersects requested historical fields.
    assert (await storage.write(entries=[Entry(path=Path("/proj.txt"), content="hello")], authority=ALICE)).success
    proj = await storage.read_versions(
        targets=[VersionReadTarget(Path("/proj.txt"), 1, frozenset({"size_bytes"}))],
        authority=ALICE,
    )
    assert proj.success is True
    row = proj.one()
    assert row.populated == frozenset({"path", "kind", "version", "vid", "size_bytes"})
    assert row.size_bytes == 5 and row.content is None
    await storage.close()


async def test_read_versions_covers_direct_validation_road_and_non_tuple_in(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise direct invalid versions, road dirs, trash refusal, and or_ fallback on historical snapshot bodies."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await storage.mkdir(path=Path("/road"), authority=SYSTEM)).success
    assert (await storage.mkdir(path=Path("/road/sub"), authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/road/sub/f.txt"), content="v1")], authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/road/sub/f.txt"), content="v2")], authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/road/sub/f.txt"), content="v3")], authority=SYSTEM)).success
    assert (await storage.grant(path=Path("/road/sub"), principal="bob", level="read", authority=SYSTEM)).success

    bad = await storage.read_versions(
        targets=[VersionReadTarget(Path("/road/sub/f.txt"), 0), VersionReadTarget(Path("/road"), 1)],
        authority=BOB,
    )
    assert [e.kind for e in bad.errors] == [ErrorKind.invalid, ErrorKind.wrong_kind]

    # Direct DatabaseStorage.read rejects invalid version combinations.
    for invalid_call in (
        await storage.read(paths=[Path("/road/sub/f.txt")], version=1, authority=BOB),
        await storage.read(path=Path("/road/sub/f.txt"), range=ByteRange(0, 1), version=1, authority=BOB),
        await storage.read(version=1, authority=BOB),
    ):
        assert invalid_call.success is False and invalid_call.errors[0].kind == ErrorKind.invalid

    # Non-tuple_in fallback in pair_select_statements via historical snapshot fetch.
    monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, tuple_in=False))
    both = await storage.read_versions(
        targets=[
            VersionReadTarget(Path("/road/sub/f.txt"), 1),
            VersionReadTarget(Path("/road/sub/f.txt"), 2),
        ],
        authority=BOB,
    )
    assert both.success is True
    assert [(r.version, r.content) for r in both.rows] == [(1, "v1"), (2, "v2")]
    await storage.close()


async def test_read_version_non_utf8_text_and_missing_or_unhashed_bodies(tmp_path: FsPath) -> None:
    """Non-UTF-8 stored text never crashes SQLite or leaks bytes; missing and unhashed bodies report integrity."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    assert (await storage.write(entries=[Entry(path=Path("/u.txt"), content="café-v1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/u.txt"), content="café-v2")], authority=ALICE)).success
    ok_v1 = await storage.read(path=Path("/u.txt"), version=1, authority=ALICE)
    ok_v2 = await storage.read(path=Path("/u.txt"), version=2, authority=ALICE)
    assert ok_v1.one().content == "café-v1" and ok_v2.one().content == "café-v2"

    bad_bytes = b"secret_caf\xff"
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            text("UPDATE vfs_versions SET content = :raw WHERE version_number = 1"),
            {"raw": bad_bytes},
        )
    mismatch = await storage.read(path=Path("/u.txt"), version=1, authority=ALICE)
    assert mismatch.success is False and mismatch.rows == ()
    assert mismatch.errors[0].kind == ErrorKind.integrity and mismatch.errors[0].retryable is False
    assert mismatch.errors[0].data is not None and mismatch.errors[0].data["reason"] == "mismatch"
    assert "secret_caf" not in mismatch.errors[0].message

    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            text("UPDATE vfs_versions SET content_hash = :h WHERE version_number = 1"),
            {"h": content_digest(bad_bytes)},
        )
    undecodable = await storage.read(path=Path("/u.txt"), version=1, authority=ALICE)
    assert undecodable.success is False and undecodable.rows == ()
    assert undecodable.errors[0].kind == ErrorKind.unavailable and undecodable.errors[0].retryable is False
    assert "not UTF-8" in undecodable.errors[0].message and "secret_caf" not in undecodable.errors[0].message

    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(text("UPDATE vfs_content SET content = :raw"), {"raw": bad_bytes})
    live_bad = await storage.read(path=Path("/u.txt"), version=2, authority=ALICE)
    assert live_bad.success is False and live_bad.rows == ()
    assert live_bad.errors[0].kind == ErrorKind.integrity and live_bad.errors[0].retryable is False
    assert live_bad.errors[0].data is not None and live_bad.errors[0].data["reason"] == "mismatch"
    assert "secret_caf" not in live_bad.errors[0].message

    # Live entry content_hash = NULL -> integrity(reason="unhashed") with zero live body selects.
    assert (await storage.write(entries=[Entry(path=Path("/unh.txt"), content="ok")], authority=ALICE)).success
    tables = storage._host.tables
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(tables.entry).where(tables.entry.c.path == "/unh.txt").values(content_hash=None))
    stmts: list[str] = []

    def spy_body(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        if not is_statistics_statement(statement):
            stmts.append(statement)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy_body)
    unhashed = await storage.read(path=Path("/unh.txt"), version=1, authority=ALICE)
    event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy_body)
    assert unhashed.success is False and unhashed.rows == ()
    assert unhashed.errors[0].kind == ErrorKind.integrity and unhashed.errors[0].retryable is False
    assert unhashed.errors[0].data is not None and unhashed.errors[0].data["reason"] == "unhashed"
    assert unhashed.errors[0].data["expected_hash"] is None and unhashed.errors[0].data["actual_hash"] is None
    assert not any("vfs_content" in s or "vfs_blobs" in s for s in stmts)

    # Missing historical body (payload_kind='snapshot', content=NULL) -> integrity(reason="missing").
    assert (await storage.write(entries=[Entry(path=Path("/miss.txt"), content="m1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/miss.txt"), content="m2")], authority=ALICE)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/miss.txt"))
        ).scalar_one()
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == eid, tables.versions.c.version_number == 1)
            .values(content=None)
        )
    missing = await storage.read(path=Path("/miss.txt"), version=1, authority=ALICE)
    assert missing.success is False and missing.rows == ()
    assert missing.errors[0].kind == ErrorKind.integrity and missing.errors[0].retryable is False
    assert missing.errors[0].data is not None and missing.errors[0].data["reason"] == "missing"

    # Non-head row corrupted to payload_kind='live' -> integrity(reason="missing") without reading live body.
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == eid, tables.versions.c.version_number == 1)
            .values(payload_kind="live")
        )
    stale_live = await storage.read(path=Path("/miss.txt"), version=1, authority=ALICE)
    assert stale_live.success is False and stale_live.rows == ()
    assert stale_live.errors[0].kind == ErrorKind.integrity and stale_live.errors[0].retryable is False
    assert stale_live.errors[0].data is not None and stale_live.errors[0].data["reason"] == "missing"
    await storage.close()


async def test_read_versions_duplicate_path_faults_and_multi_page_confirmation(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Duplicate-path faults never drop healthy rows or overwrite errors; many corrupted pages confirm in 2 tries."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    tables = storage._host.tables

    for i in range(1, 4):
        assert (await storage.write(entries=[Entry(path=Path("/dup.txt"), content=f"d{i}")], authority=ALICE)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        dup_eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/dup.txt"))
        ).scalar_one()
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == dup_eid, tables.versions.c.version_number.in_([1, 2]))
            .values(payload_kind="diff", content=None, version_diff="diff")
        )

    mixed = await storage.read_versions(
        targets=[VersionReadTarget(Path("/dup.txt"), 1), VersionReadTarget(Path("/dup.txt"), 3)],
        authority=ALICE,
    )
    assert [(r.version, r.content) for r in mixed.rows] == [(3, "d3")]
    assert len(mixed.errors) == 1 and mixed.errors[0].data is not None
    assert mixed.errors[0].data["reason"] == "chain" and mixed.errors[0].data["version"] == 1

    two_chains = await storage.read_versions(
        targets=[VersionReadTarget(Path("/dup.txt"), 1), VersionReadTarget(Path("/dup.txt"), 2)],
        authority=ALICE,
    )
    assert two_chains.rows == () and len(two_chains.errors) == 2
    assert {e.data["version"] for e in two_chains.errors if e.data is not None} == {1, 2}

    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.content).where(tables.content.c.entry_id == dup_eid).values(content="tampered")
        )
    both_faults = await storage.read_versions(
        targets=[VersionReadTarget(Path("/dup.txt"), 1), VersionReadTarget(Path("/dup.txt"), 3)],
        authority=ALICE,
    )
    assert both_faults.rows == () and len(both_faults.errors) == 2
    assert {(e.data["version"], e.data["reason"]) for e in both_faults.errors if e.data is not None} == {
        (1, "chain"),
        (3, "mismatch"),
    }

    for i in range(1, 9):
        assert (await storage.write(entries=[Entry(path=Path("/many.txt"), content=f"m{i}")], authority=ALICE)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        many_eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/many.txt"))
        ).scalar_one()
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == many_eid, tables.versions.c.version_number <= 7)
            .values(content="corrupted")
        )
    many_res = await storage.read_versions(
        targets=[VersionReadTarget(Path("/many.txt"), i) for i in range(1, 9)],
        authority=ALICE,
    )
    assert [(r.version, r.content) for r in many_res.rows] == [(8, "m8")]
    assert len(many_res.errors) == 7
    assert all(e.kind == ErrorKind.integrity and e.retryable is False for e in many_res.errors)

    for i in range(8):
        assert (
            await storage.write(entries=[Entry(path=Path(f"/pg{i}.txt"), content=f"body-{i}")], authority=ALICE)
        ).success
    async with writer_engine(storage._host.engine).begin() as conn:
        bad_eids = [
            row[0]
            for row in (
                await conn.execute(
                    select(tables.entry.c.entry_id).where(tables.entry.c.path.in_([f"/pg{i}.txt" for i in range(7)]))
                )
            ).all()
        ]
        await conn.execute(
            update(tables.content).where(tables.content.c.entry_id.in_(bad_eids)).values(content="corrupted")
        )
    monkeypatch.setattr(version_reads_module, "BLOB_PAGE_BYTES", 1)
    paged_res = await storage.read_versions(
        targets=[VersionReadTarget(Path(f"/pg{i}.txt"), 1) for i in range(8)],
        authority=ALICE,
    )
    assert [(r.path, r.content) for r in paged_res.rows] == [(Path("/pg7.txt"), "body-7")]
    assert len(paged_res.errors) == 7
    assert all(e.kind == ErrorKind.integrity and e.retryable is False for e in paged_res.errors)
    await storage.close()


async def test_fetch_version_meta_batches_queries_and_uses_indexed_plans(tmp_path: FsPath) -> None:
    """Single reads use direct PK seek without CTE; multi-target batches stay O(1) SQL with indexed plans."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    paths = [Path(f"/b{i:02d}.txt") for i in range(30)]
    assert (
        await storage.write(entries=[Entry(path=p, content=f"v1-{i}") for i, p in enumerate(paths)], authority=ALICE)
    ).success
    assert (
        await storage.write(entries=[Entry(path=p, content=f"v2-{i}") for i, p in enumerate(paths)], authority=ALICE)
    ).success

    # 1. Single-target read uses direct PK seek (no CTE, no SCAN).
    single_captured: list[tuple[str, Any]] = []

    def spy_single(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: Any) -> None:
        if not is_statistics_statement(statement):
            single_captured.append((statement, parameters))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy_single)
    single_res = await storage.read(path=paths[0], version=1, authority=ALICE)
    event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy_single)
    assert single_res.success is True and single_res.one().content == "v1-0"
    single_meta = next(
        (sql, params) for sql, params in single_captured if "ORDER BY vfs_versions.version_number DESC" in sql
    )
    assert "MATERIALIZED" not in single_meta[0] and "WITH" not in single_meta[0]
    async with storage._host.engine.connect() as conn:
        raw = await conn.get_raw_connection()
        assert raw.driver_connection is not None
        single_plan = "\n".join(
            str(r)
            for r in await raw.driver_connection.execute_fetchall(
                f"EXPLAIN QUERY PLAN {single_meta[0]}", single_meta[1]
            )
        )
    assert "SEARCH vfs_versions USING INDEX" in single_plan
    assert "SCAN vfs_versions" not in single_plan

    # 2. Multi-target batch: 1 batch floor-seek + 1 historical body fetch = 2 vfs_versions statements for 60 targets.
    targets: list[VersionReadTarget] = []
    for p in paths:
        targets.append(VersionReadTarget(p, 2))
        targets.append(VersionReadTarget(p, 1))

    captured: list[tuple[str, Any]] = []

    def spy(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: Any) -> None:
        if not is_statistics_statement(statement):
            captured.append((statement, parameters))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    res = await storage.read_versions(targets=targets, authority=ALICE)
    event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    assert res.success is True and len(res.rows) == 60

    version_meta_stmts = [sql for sql, _ in captured if "FROM vfs_versions" in sql or "JOIN vfs_versions" in sql]
    assert len(version_meta_stmts) <= 2

    floor_entry = next((sql, params) for sql, params in captured if "MATERIALIZED" in sql and "v_seek" in sql)
    async with storage._host.engine.connect() as conn:
        raw = await conn.get_raw_connection()
        assert raw.driver_connection is not None
        plan_rows = await raw.driver_connection.execute_fetchall(f"EXPLAIN QUERY PLAN {floor_entry[0]}", floor_entry[1])
    plan_text = "\n".join(str(row) for row in plan_rows)
    assert "MATERIALIZE req" in plan_text
    assert "SEARCH v_seek USING COVERING INDEX" in plan_text
    assert "SEARCH vfs_versions USING INDEX" in plan_text
    assert "SCAN vfs_versions" not in plan_text

    # Pin offline Postgres LATERAL compilation of batch_floor_meta_statement.
    pg_stmt = version_reads_module.batch_floor_meta_statement(
        storage._host.tables,
        profile_for("postgresql"),
        [("01ARZ3NDEKTSV4RRFFQ69G5FAV", 2), ("01ARZ3NDEKTSV4RRFFQ69G5FAW", 5)],
    )
    compiled_pg = str(pg_stmt.compile(dialect=postgresql.dialect()))
    assert "JOIN LATERAL" in compiled_pg
    assert "_target_v" in compiled_pg
    assert "LIMIT" in compiled_pg
    await storage.close()


async def test_read_version_salvage_serves_damaged_snapshot_and_live_head_with_warning(tmp_path: FsPath) -> None:
    """read(path, version=N, verify=False) salvages mismatch/unhashed/invalid-UTF-8 and refuses missing/chain."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    tables = storage._host.tables

    assert (await storage.write(entries=[Entry(path=Path("/s.txt"), content="v1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/s.txt"), content="v2")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/s.txt"), content="v3")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/unh.txt"), content="u1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/dis.txt"), content="d1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/miss.txt"), content="m1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/miss.txt"), content="m2")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/chain.txt"), content="c1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/chain.txt"), content="c2")], authority=ALICE)).success

    bad_utf8 = b"hist_caf\xff"
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            text(
                "UPDATE vfs_versions SET content = :raw "
                "WHERE version_number = 1 AND entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/s.txt')"
            ),
            {"raw": bad_utf8},
        )
        await conn.execute(
            text(
                "UPDATE vfs_versions SET content = :raw, content_hash = :h "
                "WHERE version_number = 2 AND entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/s.txt')"
            ),
            {"raw": bad_utf8, "h": content_digest(bad_utf8)},
        )
        await conn.execute(update(tables.entry).where(tables.entry.c.path == "/unh.txt").values(content_hash=None))
        await conn.execute(update(tables.entry).where(tables.entry.c.path == "/dis.txt").values(content_hash="0" * 64))
        miss_eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/miss.txt"))
        ).scalar_one()
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == miss_eid, tables.versions.c.version_number == 1)
            .values(content=None)
        )
        chain_eid = (
            await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/chain.txt"))
        ).scalar_one()
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == chain_eid, tables.versions.c.version_number == 1)
            .values(payload_kind="diff", content=None, version_diff="diff")
        )

    s1 = await storage.read(path=Path("/s.txt"), version=1, verify=False, authority=ALICE)
    assert s1.success is True and s1.one().content == "hist_caf\ufffd"
    assert (s1.errors[0].kind, s1.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    assert s1.errors[0].data is not None and s1.errors[0].data["reason"] == "mismatch"

    s2 = await storage.read(path=Path("/s.txt"), version=2, verify=False, authority=ALICE)
    assert s2.success is True and s2.one().content == "hist_caf\ufffd"
    assert (s2.errors[0].kind, s2.errors[0].severity, s2.errors[0].retryable) == (
        ErrorKind.unavailable,
        Severity.warning,
        False,
    )

    s3 = await storage.read(path=Path("/s.txt"), version=3, verify=False, authority=ALICE)
    assert s3.success is True and s3.one().content == "v3" and s3.errors == []

    unh = await storage.read(path=Path("/unh.txt"), version=1, verify=False, authority=ALICE)
    assert unh.success is True and unh.one().content == "u1"
    assert (unh.errors[0].kind, unh.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    assert unh.errors[0].data is not None and unh.errors[0].data["reason"] == "unhashed"

    dis = await storage.read(path=Path("/dis.txt"), version=1, verify=False, authority=ALICE)
    assert dis.success is True and dis.one().content == "d1"
    assert (dis.errors[0].kind, dis.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    assert dis.errors[0].data is not None and dis.errors[0].data["reason"] == "mismatch"

    assert (await storage.write(entries=[Entry(path=Path("/dis2.txt"), content="orig")], authority=ALICE)).success
    evil_hash = content_digest("evil")
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.entry).where(tables.entry.c.path == "/dis2.txt").values(content_hash=evil_hash)
        )
        await conn.execute(
            text(
                "UPDATE vfs_content SET content = 'evil' "
                "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/dis2.txt')"
            )
        )
    dis2 = await storage.read(path=Path("/dis2.txt"), version=1, verify=False, authority=ALICE)
    assert dis2.success is True and dis2.one().content == "evil" and len(dis2.errors) == 1
    assert dis2.errors[0].data is not None and dis2.errors[0].data["actual_hash"] == evil_hash

    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            text("DELETE FROM vfs_content WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/dis.txt')")
        )
    dis_miss = await storage.read(path=Path("/dis.txt"), version=1, verify=False, authority=ALICE)
    assert dis_miss.success is False and dis_miss.rows == ()
    assert (dis_miss.errors[0].kind, dis_miss.errors[0].severity) == (ErrorKind.integrity, Severity.error)
    assert dis_miss.errors[0].data is not None and dis_miss.errors[0].data["reason"] == "missing"

    # Mixed _read_versions batch deduplicating to ONE pair (same path + version, strict vs salvage).
    mixed_batch = await storage.read_versions(
        targets=[
            VersionReadTarget(Path("/s.txt"), 1, verify=True),
            VersionReadTarget(Path("/s.txt"), 1, verify=False),
        ],
        authority=ALICE,
    )
    assert len(mixed_batch.rows) == 1 and mixed_batch.rows[0].content == "hist_caf\ufffd"
    assert sorted(e.severity for e in mixed_batch.errors) == [Severity.error, Severity.warning]

    miss = await storage.read(path=Path("/miss.txt"), version=1, verify=False, authority=ALICE)
    assert miss.success is False and miss.rows == ()
    assert (miss.errors[0].kind, miss.errors[0].severity) == (ErrorKind.integrity, Severity.error)
    assert miss.errors[0].data is not None and miss.errors[0].data["reason"] == "missing"

    chain = await storage.read(path=Path("/chain.txt"), version=1, verify=False, authority=ALICE)
    assert chain.success is False and chain.rows == ()
    assert (chain.errors[0].kind, chain.errors[0].severity) == (ErrorKind.integrity, Severity.error)
    assert chain.errors[0].data is not None and chain.errors[0].data["reason"] == "chain"
    await storage.close()


async def test_tail_chain_statements_and_reconstruct_edges(tmp_path: FsPath) -> None:
    """Cover Postgres LATERAL tail-chain compilation, SQLite single-arm chunks, duplicate targets, and broken chains."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    tables = storage._host.tables

    pairs = [("01ARZ3NDEKTSV4RRFFQ69G5FAV", 2), ("01ARZ3NDEKTSV4RRFFQ69G5FAW", 5), ("01ARZ3NDEKTSV4RRFFQ69G5FAX", 7)]
    pg_stmts = version_reads_module.batch_tail_chains_statements(tables, profile_for("postgresql"), 100, 100, pairs)
    assert len(pg_stmts) == 1
    pg_sql = str(pg_stmts[0].compile(dialect=postgresql.dialect()))
    assert "JOIN LATERAL" in pg_sql and "_target_v" in pg_sql and "LIMIT" in pg_sql

    sq_tight = version_reads_module.batch_tail_chains_statements(tables, profile_for("sqlite"), 10, 10, pairs)
    sq_roomy = version_reads_module.batch_tail_chains_statements(tables, profile_for("sqlite"), 200, 200, pairs)
    assert len(sq_tight) == 3 and len(sq_roomy) == 1

    rec = version_reads_module._reconstruct_tail_chain
    assert rec([], target_vnum=2, target_source="text", content_bytes=False) is None
    assert (
        rec(
            [{"version_number": 1, "source": "text", "payload_kind": "snapshot", "content": "a"}],
            target_vnum=2,
            target_source="text",
            content_bytes=False,
        )
        is None
    )
    assert (
        rec(
            [{"version_number": 2, "source": "bytes", "payload_kind": "snapshot", "content": "a"}],
            target_vnum=2,
            target_source="text",
            content_bytes=False,
        )
        is None
    )
    assert (
        rec(
            [{"version_number": 2, "source": "text", "payload_kind": "diff", "content": "a"}],
            target_vnum=2,
            target_source="text",
            content_bytes=False,
        )
        is None
    )
    assert (
        rec(
            [{"version_number": 2, "source": "text", "payload_kind": "snapshot", "content": None}],
            target_vnum=2,
            target_source="text",
            content_bytes=False,
        )
        is None
    )
    assert (
        rec(
            [
                {"version_number": 2, "source": "text", "payload_kind": "tail", "content": "world"},
                {"version_number": 1, "source": "text", "payload_kind": "snapshot", "content": "hello "},
            ],
            target_vnum=2,
            target_source="text",
            content_bytes=False,
        )
        == "hello world"
    )

    # Duplicate tail target in one _read_versions call reconstructs once and serves both targets.
    p = Path("/dup.txt")
    assert (await storage.write(entries=[Entry(path=p, content="a")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=p, content="b")], append=True, authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=p, content="c")], append=True, authority=ALICE)).success
    dup = await storage.read_versions(
        targets=[VersionReadTarget(p, 2), VersionReadTarget(p, 2)],
        authority=ALICE,
    )
    assert dup.success is True and [r.content for r in dup.rows] == ["ab", "ab"]
    await storage.close()


async def test_a_target_naming_its_entry_reads_a_deleted_file_at_the_version_asked(tmp_path: FsPath) -> None:
    """A target that carries an entry id reads that entry, live or deleted, and is judged as a read of its row."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    tables = storage._host.tables
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    for body in ("one", "two"):
        assert (await storage.write(entries=[Entry(path=Path("/a.md"), content=body)], authority=SYSTEM)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        first = (await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/a.md"))).scalar_one()
    assert (await storage.delete(path=Path("/a.md"), authority=SYSTEM)).success
    # A second entry at the path, deleted after the first, is the one the trash address shows.
    assert (await storage.write(entries=[Entry(path=Path("/a.md"), content="later")], authority=SYSTEM)).success
    assert (await storage.delete(path=Path("/a.md"), authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/live.md"), content="live")], authority=SYSTEM)).success
    assert (await storage.mkdir(path=Path("/d"), authority=SYSTEM)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        standing = select(tables.entry.c.path, tables.entry.c.entry_id).where(tables.entry.c.deleted_at.is_(None))
        ids = {row.path: row.entry_id for row in await conn.execute(standing)}

    at = Path("/a.md")
    read = await storage.read_versions(
        targets=[
            VersionReadTarget(at, 2, entry_id=first),
            VersionReadTarget(at, 1),
            VersionReadTarget(at, 1, entry_id=first),
            VersionReadTarget(Path("/live.md"), 1, entry_id=ids["/live.md"]),
        ],
        authority=SYSTEM,
    )
    assert [(str(row.path), row.version, row.content) for row in read.rows] == [
        ("/a.md", 2, "two"),
        ("/a.md", 1, "one"),
        ("/live.md", 1, "live"),
    ]
    assert [(error.kind, error.path) for error in read.errors] == [(ErrorKind.not_found, "/a.md")]

    refused = await storage.read_versions(
        targets=[
            VersionReadTarget(at, 9, entry_id=first),
            VersionReadTarget(at, 1, entry_id="0" * 26),
            VersionReadTarget(Path("/d"), 1, entry_id=ids["/d"]),
        ],
        authority=SYSTEM,
    )
    assert refused.rows == ()
    assert [error.kind for error in refused.errors] == [ErrorKind.not_found, ErrorKind.not_found, ErrorKind.wrong_kind]

    # A caller who may not read the row is refused it, and one who may not list it is told it is absent.
    hidden = await storage.read_versions(targets=[VersionReadTarget(at, 1, entry_id=first)], authority=BOB)
    assert hidden.rows == () and [error.kind for error in hidden.errors] == [ErrorKind.not_found]
    assert (await storage.grant(path=Path("/"), principal="bob", level="list", authority=SYSTEM)).success
    listed = await storage.read_versions(targets=[VersionReadTarget(at, 1, entry_id=first)], authority=BOB)
    assert listed.rows == () and [error.kind for error in listed.errors] == [ErrorKind.permission_denied]
    assert (await storage.grant(path=Path("/"), principal="bob", level="read", authority=SYSTEM)).success
    allowed = await storage.read_versions(targets=[VersionReadTarget(at, 1, entry_id=first)], authority=BOB)
    assert [row.content for row in allowed.rows] == ["one"]
    await storage.close()
