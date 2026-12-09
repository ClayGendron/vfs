"""Tests for ``SupportsVersions.read_versions`` (private rewind/replay seam and edge cases)."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from sqlalchemy import event, select, update

from tests.support.database_helpers import _url, writer_engine
from tests.support.statements import is_statistics_statement
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import PublicVersionTarget, ResolvedPair, SupportsVersions, VersionTarget
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import version_reads as version_reads_module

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


async def test_read_version_handles_snapshot_false_and_live_hash_disagreement(tmp_path: FsPath) -> None:
    """is_snapshot=False yields integrity(chain) publicly and not_found privately; live hash mismatch faults."""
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
            .values(is_snapshot=False, content=None, version_diff="--- a\n+++ b\n")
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
    assert (await storage.mkdir(path=Path("/listonly"), authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/listonly/g.txt"), content="g1")], authority=SYSTEM)).success
    lo_vid = (await storage.stat(path=Path("/listonly/g.txt"), authority=SYSTEM)).one().vid
    assert lo_vid is not None
    assert (await storage.grant(path=Path("/listonly"), principal="bob", level="list", authority=SYSTEM)).success

    priv_refused = await storage.read_versions(
        targets=[
            VersionTarget(Path("/road/sub"), dir_stat.version, dir_stat.vid),
            VersionTarget(Path("/secret.txt"), 1, sec_vid),
            VersionTarget(Path("/listonly/g.txt"), 1, lo_vid),
        ],
        authority=BOB,
    )
    assert [e.kind for e in priv_refused.errors] == [
        ErrorKind.wrong_kind,
        ErrorKind.not_found,
        ErrorKind.permission_denied,
    ]

    hist = await storage.versions(path=Path("/road/sub/f.txt"), authority=BOB)
    v2_vid, v1_vid = hist.rows[1].vid, hist.rows[2].vid
    assert v1_vid is not None and v2_vid is not None
    monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, tuple_in=False))
    both = await storage.read_versions(
        targets=[
            VersionTarget(Path("/road/sub/f.txt"), 1, v1_vid),
            VersionTarget(Path("/road/sub/f.txt"), 2, v2_vid),
        ],
        authority=BOB,
    )
    assert both.success is True
    assert [(r.version, r.content) for r in both.rows] == [(1, "v1"), (2, "v2")]
    await storage.close()
