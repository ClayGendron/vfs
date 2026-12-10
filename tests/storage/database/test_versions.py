"""Tests for body-start version attribution, live-body rows, and text diff sizes."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, select, update

from tests.support.database_helpers import _url, writer_engine
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.models.rows import SCHEMA_FORMAT_VERSION
from vfs.models.versioning import SNAPSHOT_INTERVAL
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import versions as versions_module
from vfs.storage.protocol import VersionTarget
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from pathlib import Path as FsPath

    import pytest

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
CAROL = Authority.of(Principal("carol"))
DAVE = Authority.of(Principal("dave"))


async def _version_rows(storage: DatabaseStorage, path: str) -> list[dict[str, Any]]:
    """Every ``vfs_versions`` row for the live entry at *path*, ordered by version, with sorted subjects."""
    tables = storage._host.tables
    entry, versions, subjects = tables.entry, tables.versions, tables.version_subjects
    async with storage._host.session_factory() as session:
        entry_id = (
            await session.execute(select(entry.c.entry_id).where(entry.c.path == path, entry.c.deleted_at.is_(None)))
        ).scalar_one()
        rows = (
            await session.execute(
                select(versions).where(versions.c.entry_id == entry_id).order_by(versions.c.version_number)
            )
        ).mappings()
        out = [dict(row) for row in rows]
        for row in out:
            stmt = select(subjects.c.principal_id).where(
                subjects.c.entry_id == entry_id, subjects.c.version_number == row["version_number"]
            )
            row["subjects"] = sorted((await session.execute(stmt)).scalars())
    return out


async def test_create_copy_and_replace_record_body_start_attribution_and_diff_stats(tmp_path: FsPath) -> None:
    """Create, move, chmod, overwrite, append, copy, bytes and source switches credit each body's actual writer."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    # 1. Create as Alice (v1): live-body row, null payload, lines_added=2, lines_removed=0.
    created = await storage.write(entries=[Entry(path=Path("/a.md"), content="line1\nline2\n")], authority=ALICE)
    assert created.success is True
    [v1] = await _version_rows(storage, "/a.md")
    assert v1["version_number"] == 1
    assert v1["body_is_live"] is True
    assert v1["is_snapshot"] is True
    assert v1["source"] == "text"
    assert v1["content"] is None and v1["data"] is None and v1["version_diff"] is None
    assert v1["actor"] == "alice" and v1["subjects"] == ["alice"]
    assert v1["lines_added"] == 2 and v1["lines_removed"] == 0
    assert v1["content_hash"] == hashlib.sha256(b"line1\nline2\n").hexdigest()
    assert v1["created_at"] is not None

    # 2. Move (v2) and chmod (v3) change no body and mint zero version rows.
    assert (await storage.move(operations=[ResolvedPair(Path("/a.md"), Path("/b.md"))], authority=BOB)).success is True
    assert (await storage.chmod(path=Path("/b.md"), executable=True, authority=BOB)).success is True
    assert [r["version_number"] for r in await _version_rows(storage, "/b.md")] == [1]

    # 3. Overwrite as Bob (v4): v1 completed in place with Alice's attribution and body; v4 opened live for Bob.
    assert (
        await storage.write(entries=[Entry(path=Path("/b.md"), content="line1\nchanged\nline3\n")], authority=BOB)
    ).success is True
    rows = await _version_rows(storage, "/b.md")
    assert [r["version_number"] for r in rows] == [1, 4]
    r1, r4 = rows
    assert r1["body_is_live"] is False and r1["content"] == "line1\nline2\n"
    assert r1["actor"] == "alice" and r1["subjects"] == ["alice"]
    assert r1["lines_added"] == 2 and r1["lines_removed"] == 0
    assert r4["body_is_live"] is True and r4["content"] is None
    assert r4["actor"] == "bob" and r4["subjects"] == ["bob"]
    assert r4["lines_added"] == 2 and r4["lines_removed"] == 1

    # 4. Append as Carol (v5): v4 completed in place; v5 live with Carol and exact append diff stats.
    assert (
        await storage.write(entries=[Entry(path=Path("/b.md"), content="line4\nline5\n")], append=True, authority=CAROL)
    ).success is True
    rows = await _version_rows(storage, "/b.md")
    assert [r["version_number"] for r in rows] == [1, 4, 5]
    assert rows[1]["body_is_live"] is False and rows[1]["content"] == "line1\nchanged\nline3\n"
    assert rows[1]["actor"] == "bob"
    assert rows[2]["body_is_live"] is True and rows[2]["content"] is None
    assert rows[2]["actor"] == "carol" and rows[2]["subjects"] == ["carol"]
    assert rows[2]["lines_added"] == 2 and rows[2]["lines_removed"] == 0

    # 5. Copy as Dave: fresh entry gets v1 live-body row credited to Dave with lines_added=5, lines_removed=0.
    assert (await storage.copy(operations=[ResolvedPair(Path("/b.md"), Path("/c.md"))], authority=DAVE)).success is True
    [copied] = await _version_rows(storage, "/c.md")
    assert copied["version_number"] == 1 and copied["body_is_live"] is True
    assert copied["actor"] == "dave" and copied["subjects"] == ["dave"]
    assert copied["lines_added"] == 5 and copied["lines_removed"] == 0
    assert copied["content"] is None

    # 6. Bytes create, bytes overwrite, and text<->bytes source switch with identical bytes.
    assert (await storage.write(entries=[Entry(path=Path("/raw.bin"), data=b"same")], authority=ALICE)).success is True
    [b1] = await _version_rows(storage, "/raw.bin")
    assert b1["source"] == "bytes" and b1["body_is_live"] is True
    assert b1["lines_added"] is None and b1["lines_removed"] is None

    # Switch bytes -> text with the exact same bytes: must mint a new version (different source).
    assert (await storage.write(entries=[Entry(path=Path("/raw.bin"), content="same")], authority=BOB)).success is True
    b_rows = await _version_rows(storage, "/raw.bin")
    assert [r["version_number"] for r in b_rows] == [1, 2]
    assert b_rows[0]["source"] == "bytes" and b_rows[0]["body_is_live"] is False and b_rows[0]["data"] == b"same"
    assert b_rows[1]["source"] == "text" and b_rows[1]["body_is_live"] is True and b_rows[1]["content"] is None
    assert b_rows[1]["lines_added"] is None and b_rows[1]["lines_removed"] is None

    # 7. Directories (including empty-directory copies) and metadata-only overwrites mint zero version rows.
    assert (await storage.mkdir(path=Path("/dir"), authority=ALICE)).success is True
    assert (await storage.copy(operations=[ResolvedPair(Path("/dir"), Path("/dir2"))], authority=DAVE)).success is True
    assert await _version_rows(storage, "/dir") == []
    assert await _version_rows(storage, "/dir2") == []
    assert (
        await storage.write(entries=[Entry(path=Path("/raw.bin"), content="same", executable=True)], authority=CAROL)
    ).success is True
    assert [r["version_number"] for r in await _version_rows(storage, "/raw.bin")] == [1, 2]
    await storage.close()


async def test_null_entry_hash_recomputes_pre_image_hash_on_replace(tmp_path: FsPath) -> None:
    """If a live file somehow has a NULL content_hash, replacing it recomputes the pre-image hash before archiving."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="original\n")], authority=ALICE)).success
    entry = storage._host.tables.entry
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(entry).where(entry.c.path == "/f.txt").values(content_hash=None))

    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="updated\n")], authority=BOB)).success
    v1, v2 = await _version_rows(storage, "/f.txt")
    assert v1["body_is_live"] is False and v1["content"] == "original\n"
    assert v1["content_hash"] == hashlib.sha256(b"original\n").hexdigest()
    assert v2["body_is_live"] is True and v2["content_hash"] == hashlib.sha256(b"updated\n").hexdigest()
    await storage.close()


async def test_missing_body_on_overwrite_clears_prior_live_flag_and_opens_new_live_row(tmp_path: FsPath) -> None:
    """A missing pre-image body never leaves two live-body rows on the same entry."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="one")], authority=ALICE)).success
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(delete(storage._host.tables.content))

    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="two")], authority=BOB)).success
    rows = await _version_rows(storage, "/f.txt")
    assert [r["version_number"] for r in rows] == [1, 2]
    assert [r["body_is_live"] for r in rows] == [False, True]
    assert rows[0]["content"] is None and rows[0]["actor"] == "alice"
    assert rows[1]["content"] is None and rows[1]["actor"] == "bob"
    await storage.close()


async def test_large_append_keeps_diff_stats_and_huge_rewrite_skips_them(tmp_path: FsPath) -> None:
    """Appending to a 600 KB file still records exact diff stats; a rewrite past DIFF_MAX_EDIT_DISTANCE stores None."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    big_base = "record payload padding text line\n" * 20_000  # ~660 KB
    assert (await storage.write(entries=[Entry(path=Path("/log.txt"), content=big_base)], authority=ALICE)).success
    assert (
        await storage.write(entries=[Entry(path=Path("/log.txt"), content="tail\n")], append=True, authority=BOB)
    ).success
    l1, l2 = await _version_rows(storage, "/log.txt")
    assert l1["lines_added"] == 20_000 and l1["lines_removed"] == 0
    assert l2["lines_added"] == 1 and l2["lines_removed"] == 0

    # Complete rewrite of 2,500 lines -> 2,500 distinct lines (edit distance 5,000 > 4,096 cap).
    old_many = "".join(f"old-{i}\n" for i in range(2_500))
    new_many = "".join(f"new-{i}\n" for i in range(2_500))
    assert (await storage.write(entries=[Entry(path=Path("/big.txt"), content=old_many)], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/big.txt"), content=new_many)], authority=BOB)).success
    v1, v2 = await _version_rows(storage, "/big.txt")
    assert v1["lines_added"] == 2_500 and v1["lines_removed"] == 0
    assert v2["lines_added"] is None and v2["lines_removed"] is None
    await storage.close()


async def test_missing_live_version_row_falls_back_for_text_and_bytes(tmp_path: FsPath) -> None:
    """Deleting a live version row out of band still archives both text and bytes pre-images cleanly."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    assert (
        await storage.write(
            entries=[Entry(path=Path("/t.txt"), content="v1\n"), Entry(path=Path("/b.bin"), data=b"\x00\x01\x02")],
            authority=ALICE,
        )
    ).success
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(delete(storage._host.tables.versions))

    assert (
        await storage.write(
            entries=[Entry(path=Path("/t.txt"), content="v2\n"), Entry(path=Path("/b.bin"), data=b"\x03\x04\x05\x06")],
            authority=BOB,
        )
    ).success
    t_rows = await _version_rows(storage, "/t.txt")
    b_rows = await _version_rows(storage, "/b.bin")
    assert [(r["version_number"], r["body_is_live"], r["content"]) for r in t_rows] == [
        (1, False, "v1\n"),
        (2, True, None),
    ]
    assert [(r["version_number"], r["body_is_live"], r["data"]) for r in b_rows] == [
        (1, False, b"\x00\x01\x02"),
        (2, True, None),
    ]
    await storage.close()


async def test_heavy_diff_batch_offloads_by_utf8_bytes_and_handles_repetitive_h1(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UTF-8 batches at or above MEASURE_OFFLOAD_BYTES offload via run_in_executor; repetitive H1 completes fast."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    # Adversarial H1 repetitive lines (11.7 KB) — stays exact and fast.
    assert (
        await storage.write(entries=[Entry(path=Path("/rep.txt"), content="line1\nline2\n" * 450)], authority=ALICE)
    ).success
    assert (
        await storage.write(entries=[Entry(path=Path("/rep.txt"), content="line1\nchanged\n" * 450)], authority=BOB)
    ).success
    _, r2 = await _version_rows(storage, "/rep.txt")
    assert (r2["lines_added"], r2["lines_removed"]) == (450, 450)

    # CJK text: 20,000 chars = 60,000 UTF-8 bytes per side -> 120,000 UTF-8 bytes >= 100,000 (offloads!).
    cjk_old = ("漢" * 100 + "\n") * 200
    cjk_new = cjk_old + "新\n"
    assert (await storage.write(entries=[Entry(path=Path("/cjk.txt"), content=cjk_old)], authority=ALICE)).success

    real_call = versions_module.call_offloaded
    offload_calls = 0

    async def spy_call(executor: Any, work: Any) -> Any:
        nonlocal offload_calls
        offload_calls += 1
        return await real_call(executor, work)

    monkeypatch.setattr(versions_module, "call_offloaded", spy_call)
    assert (await storage.write(entries=[Entry(path=Path("/cjk.txt"), content=cjk_new)], authority=BOB)).success
    assert offload_calls == 1
    _, c2 = await _version_rows(storage, "/cjk.txt")
    assert (c2["lines_added"], c2["lines_removed"]) == (1, 0)
    await storage.close()


async def test_edit_pages_in_hand_pre_images_and_text_completions(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In-hand edit batches respect BLOB_PAGE_BYTES and membership_budget when completing live rows."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    paths = [Path(f"/e{i}.txt") for i in range(4)]
    assert (
        await storage.write(
            entries=[Entry(path=p, content=f"hello-{i}\nbody\n") for i, p in enumerate(paths)], authority=ALICE
        )
    ).success
    monkeypatch.setattr(versions_module, "BLOB_PAGE_BYTES", 20)
    edited = await storage.edit(
        paths=paths,
        edits=[EditOperation(old="body", new="updated\nextra")],
        authority=BOB,
    )
    assert edited.success is True
    for p in paths:
        v1, v2 = await _version_rows(storage, str(p))
        assert v1["body_is_live"] is False and v1["actor"] == "alice" and v1["content"] is not None
        assert (
            v2["body_is_live"] is True and v2["actor"] == "bob" and (v2["lines_added"], v2["lines_removed"]) == (2, 1)
        )
    await storage.close()


async def test_schema_v34_refuses_v33_mount(tmp_path: FsPath) -> None:
    """Opening a format-33 database fails on first touch with vfs.unavailable.schema."""
    assert SCHEMA_FORMAT_VERSION == 34
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    meta = storage._host.tables.meta
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(meta).values(schema_format_version=33))
    await storage.close()

    reopened = DatabaseStorage(url=_url(tmp_path))
    result = await reopened.stat(path=Path("/"))
    assert result.success is False
    assert result.errors[0].kind == ErrorKind.schema_mismatch
    assert result.errors[0].data == {"found": 33, "expected": 34}
    await reopened.close()


async def test_appends_keep_their_tails(tmp_path: FsPath) -> None:
    """Appends store only tail bytes within SNAPSHOT_INTERVAL and reconstruct & verify every version."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    # 1. 200 appends of 10 bytes to a 10,001-byte text file, multibyte UTF-8 file, and bytes file.
    text_path = Path("/log.txt")
    utf8_path = Path("/utf8.txt")
    bin_path = Path("/bin.dat")
    text_base = "a" * 10_001
    utf8_base = "漢" * 3_333 + "🚀"  # 10,003 UTF-8 bytes
    bin_base = bytes([0, 255, 17]) * 3_333 + b"\xfe\xed"  # 10,001 bytes

    assert (
        await storage.write(
            entries=[
                Entry(path=text_path, content=text_base),
                Entry(path=utf8_path, content=utf8_base),
                Entry(path=bin_path, data=bin_base),
            ],
            authority=ALICE,
        )
    ).success

    text_expected: dict[int, str] = {1: text_base}
    utf8_expected: dict[int, str] = {1: utf8_base}
    bin_expected: dict[int, bytes] = {1: bin_base}
    for step in range(1, 201):
        t_chunk = f"{step:09d}\n"
        # 10 bytes: two 3-byte CJK + 4-byte emoji = 10 UTF-8 bytes
        u_chunk = "漢語🎉"
        b_chunk = bytes([(step + j) % 256 for j in range(10)])
        assert (
            await storage.write(entries=[Entry(path=text_path, content=t_chunk)], append=True, authority=BOB)
        ).success
        assert (
            await storage.write(entries=[Entry(path=utf8_path, content=u_chunk)], append=True, authority=BOB)
        ).success
        assert (await storage.write(entries=[Entry(path=bin_path, data=b_chunk)], append=True, authority=BOB)).success
        text_expected[step + 1] = text_expected[step] + t_chunk
        utf8_expected[step + 1] = utf8_expected[step] + u_chunk
        bin_expected[step + 1] = bin_expected[step] + b_chunk

    for path, is_bytes in ((text_path, False), (utf8_path, False), (bin_path, True)):
        rows = await _version_rows(storage, str(path))
        assert len(rows) == 201
        archived = [r for r in rows if not r["body_is_live"]]
        live = [r for r in rows if r["body_is_live"]]
        assert len(archived) == 200 and len(live) == 1
        snapshots = [r for r in archived if r["is_snapshot"]]
        tails = [r for r in archived if not r["is_snapshot"]]
        assert len(snapshots) == 200 // SNAPSHOT_INTERVAL  # 20 snapshots (v1, v11, ..., v191)
        assert len(tails) == 200 - len(snapshots)  # 180 tails
        assert all(r["version_diff"] is None for r in archived)
        if is_bytes:
            stored_bytes = sum(len(r["data"]) for r in archived)
            expected_stored = sum(r["size_bytes"] for r in snapshots) + len(tails) * 10
        else:
            stored_bytes = sum(len(r["content"].encode()) for r in archived)
            expected_stored = sum(r["size_bytes"] for r in snapshots) + len(tails) * 10
        assert stored_bytes == expected_stored

    # Read back sampled & boundary versions through read(version=N) and batched read_versions.
    sample_versions = [1, 2, 5, 10, 11, 12, 20, 21, 100, 191, 200, 201]
    for vnum in sample_versions:
        t_res = await storage.read(path=text_path, version=vnum)
        assert t_res.success is True, (vnum, t_res.errors)
        assert t_res.one().content == text_expected[vnum]
        u_res = await storage.read(path=utf8_path, version=vnum)
        assert u_res.success is True, (vnum, u_res.errors)
        assert u_res.one().content == utf8_expected[vnum]
        b_res = await storage.read(path=bin_path, version=vnum)
        assert b_res.success is True, (vnum, b_res.errors)
        assert b_res.one().data == bin_expected[vnum]

    # Batched multi-target read_versions over tail rows (incl. holding hash skip).
    t_v2 = (await storage.read(path=text_path, version=2)).one()
    t_v9 = (await storage.read(path=text_path, version=9)).one()
    b_v15 = (await storage.read(path=bin_path, version=15)).one()
    assert t_v2.vid is not None and t_v9.vid is not None and b_v15.vid is not None
    batched = await storage.read_versions(
        targets=[
            VersionTarget(path=text_path, version=2, vid=t_v2.vid, holding=t_v2.content_hash),
            VersionTarget(path=text_path, version=9, vid=t_v9.vid),
            VersionTarget(path=bin_path, version=15, vid=b_v15.vid),
        ]
    )
    assert batched.success is True, batched.errors
    assert len(batched.rows) == 3
    assert "content" not in batched.rows[0].populated  # holding skip works on tail row
    assert batched.rows[1].content == text_expected[9]
    assert batched.rows[2].data == bin_expected[15]

    # 2. chmod metadata gaps and accept_body interleaved with appends.
    gap_path = Path("/gap.txt")
    assert (await storage.write(entries=[Entry(path=gap_path, content="base-")], authority=ALICE)).success
    assert (await storage.chmod(path=gap_path, executable=True, authority=ALICE)).success  # v2 (gap)
    assert (
        await storage.write(entries=[Entry(path=gap_path, content="t1-")], append=True, authority=BOB)
    ).success  # v3
    assert (
        await storage.write(entries=[Entry(path=gap_path, content="t2-")], append=True, authority=BOB)
    ).success  # v4
    gap_rows = await _version_rows(storage, "/gap.txt")
    assert [(r["version_number"], r["is_snapshot"], r["body_is_live"]) for r in gap_rows] == [
        (1, True, False),
        (3, False, False),
        (4, True, True),
    ]
    assert (await storage.read(path=gap_path, version=1)).one().content == "base-"
    assert (await storage.read(path=gap_path, version=3)).one().content == "base-t1-"
    assert (await storage.read(path=gap_path, version=4)).one().content == "base-t1-t2-"

    # Interleave accept_body on a damaged live body, then append again.
    acc_path = Path("/acc.txt")
    assert (await storage.write(entries=[Entry(path=acc_path, content="one-")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=acc_path, content="two-")], append=True, authority=BOB)).success
    tables = storage._host.tables
    async with storage._host.session_factory() as s:
        acc_eid = (
            await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/acc.txt"))
        ).scalar_one()
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.content).where(tables.content.c.entry_id == acc_eid).values(content="corrupted")
        )
    accepted = await storage.accept_body(path=acc_path, authority=Authority.system())
    assert accepted.success is True, accepted.errors
    assert (await storage.write(entries=[Entry(path=acc_path, content="-more")], append=True, authority=BOB)).success
    assert (await storage.read(path=acc_path, version=3)).one().content == "corrupted"
    assert (await storage.read(path=acc_path, version=4)).one().content == "corrupted-more"

    # 3. Broken prefix hash in previous archived row falls back to whole snapshot on next append.
    fb_path = Path("/fallback.txt")
    assert (await storage.write(entries=[Entry(path=fb_path, content="head-")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=fb_path, content="mid-")], append=True, authority=BOB)).success
    async with storage._host.session_factory() as s:
        fb_eid = (
            await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/fallback.txt"))
        ).scalar_one()
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == fb_eid, tables.versions.c.version_number == 1)
            .values(content_hash="0" * 64)
        )
    assert (await storage.write(entries=[Entry(path=fb_path, content="tail")], append=True, authority=BOB)).success
    fb_rows = await _version_rows(storage, "/fallback.txt")
    # v2 fell back to a whole snapshot because v1's recorded hash did not prove the prefix.
    assert (
        fb_rows[1]["version_number"] == 2 and fb_rows[1]["is_snapshot"] is True and fb_rows[1]["content"] == "head-mid-"
    )

    # 4. Mismatched reconstructed tail body refuses mismatch and salvages with verify=False.
    corrupt_path = Path("/corrupt_tail.txt")
    assert (await storage.write(entries=[Entry(path=corrupt_path, content="hello ")], authority=ALICE)).success
    assert (
        await storage.write(entries=[Entry(path=corrupt_path, content="world")], append=True, authority=BOB)
    ).success
    assert (await storage.write(entries=[Entry(path=corrupt_path, content="!")], append=True, authority=BOB)).success
    async with storage._host.session_factory() as s:
        c_eid = (
            await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/corrupt_tail.txt"))
        ).scalar_one()
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == c_eid, tables.versions.c.version_number == 2)
            .values(content="TAMPERED")
        )
    refused_mm = await storage.read(path=corrupt_path, version=2)
    assert refused_mm.success is False
    assert refused_mm.errors[0].kind == ErrorKind.integrity
    assert refused_mm.errors[0].data is not None and refused_mm.errors[0].data["reason"] == "mismatch"
    salvaged_mm = await storage.read(path=corrupt_path, version=2, verify=False)
    assert salvaged_mm.success is True
    assert salvaged_mm.one().content == "hello TAMPERED"
    assert salvaged_mm.errors[0].kind == ErrorKind.integrity

    # 5. Broken tail chain (deleted snapshot anchor) -> reason="chain" (unsalvageable) & VersionTarget -> not_found.
    v2_vid = salvaged_mm.one().vid
    assert v2_vid is not None
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            delete(tables.versions).where(tables.versions.c.entry_id == c_eid, tables.versions.c.version_number == 1)
        )
    broken_pub = await storage.read(path=corrupt_path, version=2)
    assert broken_pub.success is False
    assert broken_pub.errors[0].kind == ErrorKind.integrity
    assert broken_pub.errors[0].data is not None and broken_pub.errors[0].data["reason"] == "chain"
    broken_salvage = await storage.read(path=corrupt_path, version=2, verify=False)
    assert broken_salvage.success is False
    assert broken_salvage.errors[0].kind == ErrorKind.integrity
    assert broken_salvage.errors[0].data is not None and broken_salvage.errors[0].data["reason"] == "chain"
    broken_priv = await storage.read_versions(targets=[VersionTarget(path=corrupt_path, version=2, vid=v2_vid)])
    assert broken_priv.success is False
    assert broken_priv.errors[0].kind == ErrorKind.not_found

    await storage.close()


async def test_tail_anchor_and_prefix_proof_defensive_branches(tmp_path: FsPath) -> None:
    """Defensive branches of ``_tail_anchor`` and ``_prove_and_slice_tail`` fall back to whole snapshots."""
    base = {"version_number": 1, "has_content": True, "has_data": False, "not_accepted": True}
    assert versions_module._tail_anchor([], "text", 10) is None
    assert (
        versions_module._tail_anchor(
            [{**base, "source": "bytes", "size_bytes": 5, "is_snapshot": True, "content_hash": "a", "no_diff": True}],
            "text",
            10,
        )
        is None
    )
    assert (
        versions_module._tail_anchor(
            [{**base, "source": "text", "size_bytes": 20, "is_snapshot": True, "content_hash": "a", "no_diff": True}],
            "text",
            10,
        )
        is None
    )
    # Mixed source in ancestor row, diff row in chain, accepted row, missing payload, and no snapshot within interval.
    assert (
        versions_module._tail_anchor(
            [
                {**base, "source": "text", "size_bytes": 5, "is_snapshot": False, "content_hash": "a", "no_diff": True},
                {**base, "source": "bytes", "size_bytes": 2, "is_snapshot": True, "content_hash": "b", "no_diff": True},
            ],
            "text",
            10,
        )
        is None
    )
    assert (
        versions_module._tail_anchor(
            [
                {
                    **base,
                    "source": "text",
                    "size_bytes": 5,
                    "is_snapshot": False,
                    "content_hash": "a",
                    "no_diff": False,
                },
                {**base, "source": "text", "size_bytes": 2, "is_snapshot": True, "content_hash": "b", "no_diff": True},
            ],
            "text",
            10,
        )
        is None
    )
    assert (
        versions_module._tail_anchor(
            [
                {
                    **base,
                    "source": "text",
                    "size_bytes": 5,
                    "is_snapshot": True,
                    "content_hash": "a",
                    "no_diff": True,
                    "not_accepted": False,
                }
            ],
            "text",
            10,
        )
        is None
    )
    assert (
        versions_module._tail_anchor(
            [{**base, "source": "text", "size_bytes": 5, "is_snapshot": False, "content_hash": "a", "no_diff": True}],
            "text",
            10,
        )
        is None
    )

    # _prove_and_slice_tail: prev_size > len(occ_bytes) and multibyte UTF-8 split boundary.
    assert (
        versions_module._prove_and_slice_tail("abc", is_text=True, prev_size=10, prev_hash="0" * 64, want_bytes=False)
        is None
    )
    # Split inside 3-byte UTF-8 character '漢' (b'\xe6\xbc\xa2'): prefix is first byte b'\xe6'.
    raw_cjk = "漢".encode()
    bad_split = versions_module._prove_and_slice_tail(
        "漢",
        is_text=True,
        prev_size=1,
        prev_hash=hashlib.sha256(raw_cjk[:1]).hexdigest(),
        want_bytes=False,
    )
    assert bad_split is None
    # Postgres-style text tail (want_bytes=False) returns str.
    ok_pg = versions_module._prove_and_slice_tail(
        "hello world",
        is_text=True,
        prev_size=6,
        prev_hash=hashlib.sha256(b"hello ").hexdigest(),
        want_bytes=False,
    )
    assert ok_pg == ("world", None)

    # Offloaded prefix proof when live body >= MEASURE_OFFLOAD_BYTES, plus _verify_snapshot_anchor missing row.
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    big = Path("/big.txt")
    assert (await storage.write(entries=[Entry(path=big, content="x" * 100_000)], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=big, content="y" * 10)], append=True, authority=BOB)).success
    assert (await storage.write(entries=[Entry(path=big, content="z" * 10)], append=True, authority=BOB)).success
    rows = await _version_rows(storage, "/big.txt")
    assert rows[1]["is_snapshot"] is False and rows[1]["content"] == "y" * 10
    assert (await storage.read(path=big, version=2)).one().content == "x" * 100_000 + "y" * 10
    async with storage._host.session_factory() as s:
        missing_ok = await versions_module._verify_snapshot_anchor(
            s, storage._host.tables, storage._host.profile, "01ARZ3NDEKTSV4RRFFQ69G5FAV", 99, "text", "0" * 64
        )
    assert missing_ok is False
    await storage.close()


async def test_append_never_anchors_on_corrupted_or_missing_payload_snapshot(tmp_path: FsPath) -> None:
    """Regression: appends fall back to whole snapshot when the prior archived row is corrupted or lacks a payload."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    tables = storage._host.tables

    # 1. Bit-rot recovery: v1 bit-rotted -> overwrite with healthy v2 -> append v3 must NOT anchor v2 on v1.
    rot = Path("/rot.txt")
    assert (await storage.write(entries=[Entry(path=rot, content="line1\n")], authority=ALICE)).success
    async with storage._host.session_factory() as s:
        rot_eid = (
            await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/rot.txt"))
        ).scalar_one()
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(tables.content).where(tables.content.c.entry_id == rot_eid).values(content="lineX\n"))
    assert (await storage.write(entries=[Entry(path=rot, content="line1\nline2\n")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=rot, content="line3\n")], append=True, authority=BOB)).success
    rot_rows = await _version_rows(storage, "/rot.txt")
    assert rot_rows[1]["version_number"] == 2 and rot_rows[1]["is_snapshot"] is True
    v2_read = await storage.read(path=rot, version=2)
    assert v2_read.success is True and v2_read.one().content == "line1\nline2\n"

    # 2. Missing-body v1 (empty file whose vfs_content row was deleted) -> overwrite v2 -> append v3.
    empty = Path("/empty_miss.txt")
    assert (await storage.write(entries=[Entry(path=empty, content="")], authority=ALICE)).success
    async with storage._host.session_factory() as s:
        empty_eid = (
            await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/empty_miss.txt"))
        ).scalar_one()
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(delete(tables.content).where(tables.content.c.entry_id == empty_eid))
    assert (await storage.write(entries=[Entry(path=empty, content="hello")], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=empty, content="!")], append=True, authority=BOB)).success
    empty_rows = await _version_rows(storage, "/empty_miss.txt")
    assert empty_rows[1]["version_number"] == 2 and empty_rows[1]["is_snapshot"] is True
    v2_empty = await storage.read(path=empty, version=2)
    assert v2_empty.success is True and v2_empty.one().content == "hello"

    await storage.close()
