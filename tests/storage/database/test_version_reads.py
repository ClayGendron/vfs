"""Tests for ``SupportsVersions.read_versions`` (private rewind/replay seam and edge cases)."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from sqlalchemy import event, select, text, update
from sqlalchemy.dialects import postgresql

from tests.support.database_helpers import _url, writer_engine
from tests.support.statements import is_statistics_statement
from vfs.authority import Authority, Principal
from vfs.models import Entry, content_digest
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage import PublicVersionTarget, ResolvedPair, SupportsVersions, VersionTarget
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import version_reads as version_reads_module
from vfs.storage.backends.database.dialects import profile_for
from vfs.storage.slicing import ByteRange

if TYPE_CHECKING:
    from pathlib import Path as FsPath

    import pytest

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
SYSTEM = Authority.system()


async def test_private_read_versions_seam_supports_gaps_tombstones_holding_and_paging(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """VersionTarget floor-seeks across move gaps, reads tombstones, honours holding, rejects foreign vids and pages."""
    storage = DatabaseStorage(url=_url(tmp_path))
    assert isinstance(storage, SupportsVersions)
    await storage.first_touch()

    # Empty batch is a clean no-op.
    empty = await storage.read_versions(targets=[], authority=ALICE)
    assert empty.success is True and empty.rows == () and empty.errors == []

    # Write v1 -> move v2 -> write v3 on /a.md; write v1 -> delete on /gone.md; write /b.md for foreign vid.
    assert (await storage.write(entries=[Entry(path=Path("/a.md"), content="alpha-v1")], authority=ALICE)).success
    assert (await storage.move(operations=[ResolvedPair(Path("/a.md"), Path("/a-moved.md"))], authority=ALICE)).success
    stat_gap = (await storage.stat(path=Path("/a-moved.md"), authority=ALICE)).one()
    assert stat_gap.version == 2 and stat_gap.vid is not None
    assert (await storage.write(entries=[Entry(path=Path("/a-moved.md"), content="alpha-v3")], authority=BOB)).success

    assert (await storage.write(entries=[Entry(path=Path("/gone.md"), content="tomb-body")], authority=ALICE)).success
    stat_gone = (await storage.stat(path=Path("/gone.md"), authority=ALICE)).one()
    assert stat_gone.vid is not None and stat_gone.content_hash is not None
    assert (await storage.delete(path=Path("/gone.md"), authority=ALICE)).success

    assert (await storage.write(entries=[Entry(path=Path("/b.md"), content="beta-v1")], authority=ALICE)).success
    stat_b = (await storage.stat(path=Path("/b.md"), authority=ALICE)).one()
    assert stat_b.vid is not None and stat_b.content_hash is not None

    # 1. Floor-seek across move gap (v2 resolves to v1's "alpha-v1") and read authorized tombstone.
    got = await storage.read_versions(
        targets=[
            VersionTarget(Path("/a-moved.md"), 2, stat_gap.vid),
            VersionTarget(Path("/gone.md"), 1, stat_gone.vid),
        ],
        authority=ALICE,
    )
    assert got.success is True
    assert [(r.path, r.version, r.vid, r.content) for r in got.rows] == [
        (Path("/a-moved.md"), 2, stat_gap.vid, "alpha-v1"),
        (Path("/gone.md"), 1, stat_gone.vid, "tomb-body"),
    ]

    # 2. When holding matches content_hash, skip body fetch and return metadata-only row without content/data.
    stmts: list[str] = []

    def spy(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        if not is_statistics_statement(statement):
            stmts.append(statement)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    held = await storage.read_versions(
        targets=[VersionTarget(Path("/b.md"), 1, stat_b.vid, holding=stat_b.content_hash)],
        authority=ALICE,
    )
    event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    assert held.success is True
    row_held = held.one()
    assert row_held.path == Path("/b.md") and row_held.content_hash == stat_b.content_hash
    assert "content" not in row_held.populated and "data" not in row_held.populated
    assert not any("vfs_content" in s or "vfs_blobs" in s for s in stmts)

    # 3. Foreign vid at a valid path refuses not_found.
    foreign = await storage.read_versions(
        targets=[VersionTarget(Path("/b.md"), 1, stat_gone.vid)],
        authority=ALICE,
    )
    assert foreign.success is False and foreign.rows == () and foreign.errors[0].kind == ErrorKind.not_found

    # 4. Private batch paging respects BLOB_PAGE_BYTES (multiple body pages, serving >= 1 per page).
    paths = [Path(f"/p{i}.txt") for i in range(4)]
    assert (
        await storage.write(
            entries=[Entry(path=p, content=f"payload-{i}-1234567890") for i, p in enumerate(paths)], authority=ALICE
        )
    ).success
    stats = {r.path: r for r in (await storage.stat(paths=paths, authority=ALICE)).rows}
    monkeypatch.setattr(version_reads_module, "BLOB_PAGE_BYTES", 15)
    paged = await storage.read_versions(
        targets=[VersionTarget(p, 1, vid) for p in paths if (vid := stats[p].vid) is not None],
        authority=ALICE,
    )
    assert paged.success is True
    assert [(r.path, r.content) for r in paged.rows] == [(p, f"payload-{i}-1234567890") for i, p in enumerate(paths)]
    await storage.close()


async def test_read_version_handles_diff_row_and_live_hash_disagreement(tmp_path: FsPath) -> None:
    """payload_kind='diff' yields integrity(chain) publicly and not_found privately; live hash mismatch faults."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    assert (await storage.write(entries=[Entry(path=Path("/c.txt"), content="v1")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/c.txt"), content="v2")], authority=BOB)).success
    stat_v1_vid = (await storage.versions(path=Path("/c.txt"), authority=ALICE)).rows[-1].vid
    assert stat_v1_vid is not None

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

    priv = await storage.read_versions(targets=[VersionTarget(Path("/c.txt"), 1, stat_v1_vid)], authority=ALICE)
    assert priv.success is False and priv.rows == ()
    assert priv.errors[0].kind == ErrorKind.not_found and "not stored whole" in priv.errors[0].message

    # Live entry content_hash disagrees with live version row content_hash -> integrity mismatch.
    assert (await storage.write(entries=[Entry(path=Path("/h.txt"), content="ok")], authority=ALICE)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        eid = (await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/h.txt"))).scalar_one()
        await conn.execute(update(tables.entry).where(tables.entry.c.entry_id == eid).values(content_hash="0" * 64))
    disagree = await storage.read(path=Path("/h.txt"), version=1, authority=ALICE)
    assert disagree.success is False and disagree.rows == ()
    assert disagree.errors[0].kind == ErrorKind.integrity and disagree.errors[0].data is not None
    assert disagree.errors[0].data["reason"] == "mismatch"

    # Public metadata projection keeps path/kind/version/vid and intersects requested historical fields.
    assert (await storage.write(entries=[Entry(path=Path("/proj.txt"), content="hello")], authority=ALICE)).success
    proj = await storage.read_versions(
        targets=[PublicVersionTarget(Path("/proj.txt"), 1, frozenset({"size_bytes"}))],
        authority=ALICE,
    )
    assert proj.success is True
    row = proj.one()
    assert row.populated == frozenset({"path", "kind", "version", "vid", "size_bytes"})
    assert row.size_bytes == 5 and row.content is None
    await storage.close()


async def test_read_versions_covers_direct_validation_road_private_rights_waves_and_non_tuple_in(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise direct invalid versions, road dirs, private rights/kind checks, duplicate waves and or_ fallback."""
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
        targets=[PublicVersionTarget(Path("/road/sub/f.txt"), 0), PublicVersionTarget(Path("/road"), 1)],
        authority=BOB,
    )
    assert [e.kind for e in bad.errors] == [ErrorKind.invalid, ErrorKind.wrong_kind]

    dir_stat = (await storage.stat(path=Path("/road/sub"), authority=SYSTEM)).one()
    assert dir_stat.vid is not None and dir_stat.version is not None
    assert (await storage.write(entries=[Entry(path=Path("/secret.txt"), content="s1")], authority=SYSTEM)).success
    sec_vid = (await storage.stat(path=Path("/secret.txt"), authority=SYSTEM)).one().vid
    assert sec_vid is not None
    assert (await storage.mkdir(path=Path("/secret_dir"), authority=SYSTEM)).success
    sec_dir_stat = (await storage.stat(path=Path("/secret_dir"), authority=SYSTEM)).one()
    assert sec_dir_stat.vid is not None and sec_dir_stat.version is not None
    assert (await storage.mkdir(path=Path("/listonly"), authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/listonly/g.txt"), content="g1")], authority=SYSTEM)).success
    lo_vid = (await storage.stat(path=Path("/listonly/g.txt"), authority=SYSTEM)).one().vid
    assert lo_vid is not None
    assert (await storage.grant(path=Path("/listonly"), principal="bob", level="list", authority=SYSTEM)).success

    priv_refused = await storage.read_versions(
        targets=[
            VersionTarget(Path("/road/sub"), dir_stat.version, dir_stat.vid),
            VersionTarget(Path("/secret_dir"), sec_dir_stat.version, sec_dir_stat.vid),
            VersionTarget(Path("/secret.txt"), 1, sec_vid),
            VersionTarget(Path("/listonly/g.txt"), 1, lo_vid),
        ],
        authority=BOB,
    )
    assert [e.kind for e in priv_refused.errors] == [
        ErrorKind.wrong_kind,
        ErrorKind.not_found,
        ErrorKind.not_found,
        ErrorKind.permission_denied,
    ]

    # Direct DatabaseStorage.read rejects invalid version combinations (M1).
    for invalid_call in (
        await storage.read(paths=[Path("/road/sub/f.txt")], version=1, authority=BOB),
        await storage.read(path=Path("/road/sub/f.txt"), range=ByteRange(0, 1), version=1, authority=BOB),
        await storage.read(version=1, authority=BOB),
    ):
        assert invalid_call.success is False and invalid_call.errors[0].kind == ErrorKind.invalid

    hist = await storage.versions(path=Path("/road/sub/f.txt"), authority=BOB)
    v2_vid, v1_vid = hist.rows[1].vid, hist.rows[2].vid
    assert v1_vid is not None and v2_vid is not None
    monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, tuple_in=False))
    both = await storage.read_versions(
        targets=[
            PublicVersionTarget(Path("/road/sub/f.txt"), 1),
            VersionTarget(Path("/road/sub/f.txt"), 2, v2_vid),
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
    # Healthy multi-byte UTF-8 text round-trips cleanly.
    ok_v1 = await storage.read(path=Path("/u.txt"), version=1, authority=ALICE)
    ok_v2 = await storage.read(path=Path("/u.txt"), version=2, authority=ALICE)
    assert ok_v1.one().content == "café-v1" and ok_v2.one().content == "café-v2"

    # Corrupt historical v1 content to non-UTF-8 bytes -> non-retryable integrity mismatch without leaking bytes.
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

    # Restamp v1 hash to match the invalid UTF-8 -> non-retryable unavailable ("not UTF-8"), never leaking bytes.
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            text("UPDATE vfs_versions SET content_hash = :h WHERE version_number = 1"),
            {"h": content_digest(bad_bytes)},
        )
    undecodable = await storage.read(path=Path("/u.txt"), version=1, authority=ALICE)
    assert undecodable.success is False and undecodable.rows == ()
    assert undecodable.errors[0].kind == ErrorKind.unavailable and undecodable.errors[0].retryable is False
    assert "not UTF-8" in undecodable.errors[0].message and "secret_caf" not in undecodable.errors[0].message

    # Corrupt live vfs_content.content to non-UTF-8 bytes -> non-retryable integrity mismatch without leaking bytes.
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(text("UPDATE vfs_content SET content = :raw"), {"raw": bad_bytes})
    live_bad = await storage.read(path=Path("/u.txt"), version=2, authority=ALICE)
    assert live_bad.success is False and live_bad.rows == ()
    assert live_bad.errors[0].kind == ErrorKind.integrity and live_bad.errors[0].retryable is False
    assert live_bad.errors[0].data is not None and live_bad.errors[0].data["reason"] == "mismatch"
    assert "secret_caf" not in live_bad.errors[0].message

    # Live entry content_hash = NULL -> integrity(reason="unhashed") matching unversioned read (L1).
    assert (await storage.write(entries=[Entry(path=Path("/unh.txt"), content="ok")], authority=ALICE)).success
    tables = storage._host.tables
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(tables.entry).where(tables.entry.c.path == "/unh.txt").values(content_hash=None))
    unhashed = await storage.read(path=Path("/unh.txt"), version=1, authority=ALICE)
    assert unhashed.success is False and unhashed.rows == ()
    assert unhashed.errors[0].kind == ErrorKind.integrity and unhashed.errors[0].retryable is False
    assert unhashed.errors[0].data is not None and unhashed.errors[0].data["reason"] == "unhashed"
    assert unhashed.errors[0].data["expected_hash"] is None and unhashed.errors[0].data["actual_hash"] is None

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

    # 3 versions of /dup.txt: v1 and v2 broken chain, v3 healthy.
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

    # Healthy v3 survives alongside broken v1 at the same path.
    mixed = await storage.read_versions(
        targets=[PublicVersionTarget(Path("/dup.txt"), 1), PublicVersionTarget(Path("/dup.txt"), 3)],
        authority=ALICE,
    )
    assert [(r.version, r.content) for r in mixed.rows] == [(3, "d3")]
    assert len(mixed.errors) == 1 and mixed.errors[0].data is not None
    assert mixed.errors[0].data["reason"] == "chain" and mixed.errors[0].data["version"] == 1

    # Two chain faults at the same path both surface (no bare-path collapse).
    two_chains = await storage.read_versions(
        targets=[PublicVersionTarget(Path("/dup.txt"), 1), PublicVersionTarget(Path("/dup.txt"), 2)],
        authority=ALICE,
    )
    assert two_chains.rows == () and len(two_chains.errors) == 2
    assert {e.data["version"] for e in two_chains.errors if e.data is not None} == {1, 2}

    # Chain fault on v1 + body mismatch on live v3 at the same path both surface (no overwrite).
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.content).where(tables.content.c.entry_id == dup_eid).values(content="tampered")
        )
    both_faults = await storage.read_versions(
        targets=[PublicVersionTarget(Path("/dup.txt"), 1), PublicVersionTarget(Path("/dup.txt"), 3)],
        authority=ALICE,
    )
    assert both_faults.rows == () and len(both_faults.errors) == 2
    assert {(e.data["version"], e.data["reason"]) for e in both_faults.errors if e.data is not None} == {
        (1, "chain"),
        (3, "mismatch"),
    }

    # 7 corrupted historical versions of /many.txt confirm in 2 attempts without exhausting with_retry.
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
        targets=[PublicVersionTarget(Path("/many.txt"), i) for i in range(1, 9)],
        authority=ALICE,
    )
    assert [(r.version, r.content) for r in many_res.rows] == [(8, "m8")]
    assert len(many_res.errors) == 7
    assert all(e.kind == ErrorKind.integrity and e.retryable is False for e in many_res.errors)

    # 7 corrupted distinct files + 1 healthy file across 8 BLOB_PAGE_BYTES pages confirm in 2 attempts.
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
        targets=[PublicVersionTarget(Path(f"/pg{i}.txt"), 1) for i in range(8)],
        authority=ALICE,
    )
    assert [(r.path, r.content) for r in paged_res.rows] == [(Path("/pg7.txt"), "body-7")]
    assert len(paged_res.errors) == 7
    assert all(e.kind == ErrorKind.integrity and e.retryable is False for e in paged_res.errors)
    await storage.close()


async def test_fetch_version_meta_batches_queries_and_uses_indexed_plans(tmp_path: FsPath) -> None:
    """Mixed public/private version batches stay O(1) SQL statements, with indexed SQLite and Postgres LATERAL plans."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    paths = [Path(f"/b{i:02d}.txt") for i in range(30)]
    assert (
        await storage.write(entries=[Entry(path=p, content=f"v1-{i}") for i, p in enumerate(paths)], authority=ALICE)
    ).success
    assert (
        await storage.write(entries=[Entry(path=p, content=f"v2-{i}") for i, p in enumerate(paths)], authority=ALICE)
    ).success
    stats = {r.path: r for r in (await storage.stat(paths=paths, authority=ALICE)).rows}

    targets: list[VersionTarget | PublicVersionTarget] = []
    for p in paths:
        vid = stats[p].vid
        assert vid is not None
        targets.append(PublicVersionTarget(p, 2))
        targets.append(PublicVersionTarget(p, 1))
        targets.append(VersionTarget(p, 2, vid))

    captured: list[tuple[str, Any]] = []

    def spy(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: Any) -> None:
        if not is_statistics_statement(statement):
            captured.append((statement, parameters))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    res = await storage.read_versions(targets=targets, authority=ALICE)
    event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    assert res.success is True and len(res.rows) == 90

    version_meta_stmts = [sql for sql, _ in captured if "FROM vfs_versions" in sql or "JOIN vfs_versions" in sql]
    # 1 PK pair fetch (live-head + exact public folded) + 1 private floor-seek + 1 historical body fetch = 3 statements.
    assert len(version_meta_stmts) <= 3

    # Pin SQLite EXPLAIN QUERY PLAN for batch_floor_meta_statement: materialized req + covering index seek.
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

    # 1. Historical mismatched invalid UTF-8 -> U+FFFD text + integrity warning.
    s1 = await storage.read(path=Path("/s.txt"), version=1, verify=False, authority=ALICE)
    assert s1.success is True and s1.one().content == "hist_caf\ufffd"
    assert (s1.errors[0].kind, s1.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    assert s1.errors[0].data is not None and s1.errors[0].data["reason"] == "mismatch"

    # 2. Historical restamped invalid UTF-8 -> U+FFFD text + unavailable warning.
    s2 = await storage.read(path=Path("/s.txt"), version=2, verify=False, authority=ALICE)
    assert s2.success is True and s2.one().content == "hist_caf\ufffd"
    assert (s2.errors[0].kind, s2.errors[0].severity, s2.errors[0].retryable) == (
        ErrorKind.unavailable,
        Severity.warning,
        False,
    )

    # 3. Healthy live head with verify=False -> zero warnings.
    s3 = await storage.read(path=Path("/s.txt"), version=3, verify=False, authority=ALICE)
    assert s3.success is True and s3.one().content == "v3" and s3.errors == []

    # 4. Live head unhashed -> salvaged body + unhashed warning.
    unh = await storage.read(path=Path("/unh.txt"), version=1, verify=False, authority=ALICE)
    assert unh.success is True and unh.one().content == "u1"
    assert (unh.errors[0].kind, unh.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    assert unh.errors[0].data is not None and unh.errors[0].data["reason"] == "unhashed"

    # 5. Live head hash disagreement -> salvaged body + mismatch warning, and missing body still refuses.
    dis = await storage.read(path=Path("/dis.txt"), version=1, verify=False, authority=ALICE)
    assert dis.success is True and dis.one().content == "d1"
    assert (dis.errors[0].kind, dis.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    assert dis.errors[0].data is not None and dis.errors[0].data["reason"] == "mismatch"

    # Live head disagreement where live body matches entry_hash -> salvages with actual_hash == entry_hash.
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

    # Live head disagreement with missing live body -> still refused as missing (Severity.error, no row).
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            text("DELETE FROM vfs_content WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/dis.txt')")
        )
    dis_miss = await storage.read(path=Path("/dis.txt"), version=1, verify=False, authority=ALICE)
    assert dis_miss.success is False and dis_miss.rows == ()
    assert (dis_miss.errors[0].kind, dis_miss.errors[0].severity) == (ErrorKind.integrity, Severity.error)
    assert dis_miss.errors[0].data is not None and dis_miss.errors[0].data["reason"] == "missing"

    # H1 pin: VersionTarget(holding=H) on an unhashed live head refuses unhashed (never bypasses via holding),
    # and strict unhashed live read issues zero live body selects.
    unh_stat = (await storage.stat(path=Path("/unh.txt"), authority=ALICE)).one()
    unh_v1 = (await storage.versions(path=Path("/unh.txt"), authority=ALICE)).rows[0]
    assert unh_stat.vid is not None
    stmts: list[str] = []

    def spy_body(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        if not is_statistics_statement(statement):
            stmts.append(statement)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy_body)
    held_unh = await storage.read_versions(
        targets=[VersionTarget(Path("/unh.txt"), 1, unh_stat.vid, holding=unh_v1.content_hash)],
        authority=ALICE,
    )
    event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy_body)
    assert held_unh.success is False and held_unh.rows == ()
    assert (held_unh.errors[0].kind, held_unh.errors[0].severity) == (ErrorKind.integrity, Severity.error)
    assert held_unh.errors[0].data is not None and held_unh.errors[0].data["reason"] == "unhashed"
    assert not any("vfs_content" in s or "vfs_blobs" in s for s in stmts)

    # Mixed read_versions batch: strict VersionTarget refuses while salvage PublicVersionTarget serves same v1.
    s_v1_vid = (await storage.versions(path=Path("/s.txt"), authority=ALICE)).rows[-1].vid
    assert s_v1_vid is not None
    mixed_batch = await storage.read_versions(
        targets=[
            VersionTarget(Path("/s.txt"), 1, s_v1_vid),
            PublicVersionTarget(Path("/s.txt"), 1, verify=False),
        ],
        authority=ALICE,
    )
    assert len(mixed_batch.rows) == 1 and mixed_batch.rows[0].content == "hist_caf\ufffd"
    assert sorted(e.severity for e in mixed_batch.errors) == [Severity.error, Severity.warning]

    # 6. Historical missing body and broken chain remain refused (Severity.error, no row).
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

    # Postgres LATERAL compilation for multiple tail pairs.
    pairs = [("01ARZ3NDEKTSV4RRFFQ69G5FAV", 2), ("01ARZ3NDEKTSV4RRFFQ69G5FAW", 5), ("01ARZ3NDEKTSV4RRFFQ69G5FAX", 7)]
    pg_stmts = version_reads_module.batch_tail_chains_statements(tables, profile_for("postgresql"), 100, 100, pairs)
    assert len(pg_stmts) == 1
    pg_sql = str(pg_stmts[0].compile(dialect=postgresql.dialect()))
    assert "JOIN LATERAL" in pg_sql and "_target_v" in pg_sql and "LIMIT" in pg_sql

    # SQLite chunking: tight budget yields single-arm selects; roomy budget yields one UNION ALL.
    sq_tight = version_reads_module.batch_tail_chains_statements(tables, profile_for("sqlite"), 10, 10, pairs)
    sq_roomy = version_reads_module.batch_tail_chains_statements(tables, profile_for("sqlite"), 200, 200, pairs)
    assert len(sq_tight) == 3 and len(sq_roomy) == 1

    # _reconstruct_tail_chain edge cases + Postgres str join (content_bytes=False).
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

    # Duplicate tail target in one read_versions call reconstructs once and serves both targets.
    p = Path("/dup.txt")
    assert (await storage.write(entries=[Entry(path=p, content="a")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=p, content="b")], append=True, authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=p, content="c")], append=True, authority=ALICE)).success
    v2 = (await storage.read(path=p, version=2, authority=ALICE)).one()
    assert v2.vid is not None
    dup = await storage.read_versions(
        targets=[VersionTarget(p, 2, v2.vid), VersionTarget(p, 2, v2.vid)],
        authority=ALICE,
    )
    assert dup.success is True and [r.content for r in dup.rows] == ["ab", "ab"]
    await storage.close()
