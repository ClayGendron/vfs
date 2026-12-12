"""Tests for body-start version attribution, live-body rows, and text diff sizes."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import delete, event, select, update
from sqlalchemy.dialects import postgresql

from tests.support.database_helpers import _ReturningSession, _url, writer_engine
from tests.support.integrity_contract import plant_rewrite
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.models.rows import SCHEMA_FORMAT_VERSION, build_vfs_tables
from vfs.models.versioning import SNAPSHOT_INTERVAL
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import versions as versions_module
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL
from vfs.storage.backends.database.version_reads import VersionReadTarget
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from pathlib import Path as FsPath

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
    assert v1["payload_kind"] == "live"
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
    assert r1["payload_kind"] == "snapshot" and r1["content"] == "line1\nline2\n"
    assert r1["actor"] == "alice" and r1["subjects"] == ["alice"]
    assert r1["lines_added"] == 2 and r1["lines_removed"] == 0
    assert r4["payload_kind"] == "live" and r4["content"] is None
    assert r4["actor"] == "bob" and r4["subjects"] == ["bob"]
    assert r4["lines_added"] == 2 and r4["lines_removed"] == 1

    # 4. Append as Carol (v5): v4 completed in place; v5 live with Carol and exact append diff stats.
    assert (
        await storage.write(entries=[Entry(path=Path("/b.md"), content="line4\nline5\n")], append=True, authority=CAROL)
    ).success is True
    rows = await _version_rows(storage, "/b.md")
    assert [r["version_number"] for r in rows] == [1, 4, 5]
    assert rows[1]["payload_kind"] == "snapshot" and rows[1]["content"] == "line1\nchanged\nline3\n"
    assert rows[1]["actor"] == "bob"
    assert rows[2]["payload_kind"] == "live" and rows[2]["content"] is None
    assert rows[2]["actor"] == "carol" and rows[2]["subjects"] == ["carol"]
    assert rows[2]["lines_added"] == 2 and rows[2]["lines_removed"] == 0

    # 5. Copy as Dave: fresh entry gets v1 live-body row credited to Dave with lines_added=5, lines_removed=0.
    assert (await storage.copy(operations=[ResolvedPair(Path("/b.md"), Path("/c.md"))], authority=DAVE)).success is True
    [copied] = await _version_rows(storage, "/c.md")
    assert copied["version_number"] == 1 and copied["payload_kind"] == "live"
    assert copied["actor"] == "dave" and copied["subjects"] == ["dave"]
    assert copied["lines_added"] == 5 and copied["lines_removed"] == 0
    assert copied["content"] is None

    # 6. Bytes create, bytes overwrite, and text<->bytes source switch with identical bytes.
    assert (await storage.write(entries=[Entry(path=Path("/raw.bin"), data=b"same")], authority=ALICE)).success is True
    [b1] = await _version_rows(storage, "/raw.bin")
    assert b1["source"] == "bytes" and b1["payload_kind"] == "live"
    assert b1["lines_added"] is None and b1["lines_removed"] is None

    # Switch bytes -> text with the exact same bytes: must mint a new version (different source).
    assert (await storage.write(entries=[Entry(path=Path("/raw.bin"), content="same")], authority=BOB)).success is True
    b_rows = await _version_rows(storage, "/raw.bin")
    assert [r["version_number"] for r in b_rows] == [1, 2]
    assert b_rows[0]["source"] == "bytes" and b_rows[0]["payload_kind"] == "snapshot" and b_rows[0]["data"] == b"same"
    assert b_rows[1]["source"] == "text" and b_rows[1]["payload_kind"] == "live" and b_rows[1]["content"] is None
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
    assert v1["payload_kind"] == "snapshot" and v1["content"] == "original\n"
    assert v1["content_hash"] == hashlib.sha256(b"original\n").hexdigest()
    assert v2["payload_kind"] == "live" and v2["content_hash"] == hashlib.sha256(b"updated\n").hexdigest()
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
    assert [r["payload_kind"] for r in rows] == ["snapshot", "live"]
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
    assert [(r["version_number"], r["payload_kind"], r["content"]) for r in t_rows] == [
        (1, "snapshot", "v1\n"),
        (2, "live", None),
    ]
    assert [(r["version_number"], r["payload_kind"], r["data"]) for r in b_rows] == [
        (1, "snapshot", b"\x00\x01\x02"),
        (2, "live", None),
    ]
    await storage.close()


async def test_heavy_diff_batch_offloads_by_utf8_bytes_and_handles_repetitive_lines(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """UTF-8 batches at or above MEASURE_OFFLOAD_BYTES offload via run_in_executor; repetitive lines complete fast."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()

    # Adversarial repetitive lines (11.7 KB) — stays exact and fast.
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
        assert v1["payload_kind"] == "snapshot" and v1["actor"] == "alice" and v1["content"] is not None
        assert (
            v2["payload_kind"] == "live" and v2["actor"] == "bob" and (v2["lines_added"], v2["lines_removed"]) == (2, 1)
        )
    await storage.close()


async def test_schema_v36_refuses_v35_mount(tmp_path: FsPath) -> None:
    """Opening a format-35 database fails on first touch with vfs.unavailable.schema."""
    assert SCHEMA_FORMAT_VERSION == 37
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    meta = storage._host.tables.meta
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(meta).values(schema_format_version=35))
    await storage.close()

    reopened = DatabaseStorage(url=_url(tmp_path))
    result = await reopened.stat(path=Path("/"))
    assert result.success is False
    assert result.errors[0].kind == ErrorKind.schema_mismatch
    assert result.errors[0].data == {"found": 35, "expected": SCHEMA_FORMAT_VERSION}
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
        archived = [r for r in rows if r["payload_kind"] != "live"]
        live = [r for r in rows if r["payload_kind"] == "live"]
        assert len(archived) == 200 and len(live) == 1
        snapshots = [r for r in archived if r["payload_kind"] == "snapshot"]
        tails = [r for r in archived if r["payload_kind"] == "tail"]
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

    # Read back sampled & boundary versions through read(version=N) and batched _read_versions.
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

    # Batched multi-target _read_versions over tail rows.
    batched = await storage._read_versions(
        targets=[
            VersionReadTarget(path=text_path, version=2),
            VersionReadTarget(path=text_path, version=9),
            VersionReadTarget(path=bin_path, version=15),
        ]
    )
    assert batched.success is True, batched.errors
    assert len(batched.rows) == 3
    assert batched.rows[0].content == text_expected[2]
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
    assert [(r["version_number"], r["payload_kind"]) for r in gap_rows] == [
        (1, "snapshot"),
        (3, "tail"),
        (4, "live"),
    ]
    assert (await storage.read(path=gap_path, version=1)).one().content == "base-"
    assert (await storage.read(path=gap_path, version=2)).one().version == 1
    assert (await storage.read(path=gap_path, version=2)).one().content == "base-"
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
        fb_rows[1]["version_number"] == 2
        and fb_rows[1]["payload_kind"] == "snapshot"
        and fb_rows[1]["content"] == "head-mid-"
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

    # 5. Broken tail chain (deleted snapshot anchor) -> reason="chain" (unsalvageable).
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

    await storage.close()


async def test_tail_anchor_and_prefix_proof_defensive_branches(tmp_path: FsPath) -> None:
    """Defensive branches of ``_tail_anchor`` and ``_prove_and_slice_tail`` fall back to whole snapshots."""
    base = {"version_number": 1, "has_content": True, "has_data": False, "not_accepted": True}
    assert versions_module._tail_anchor([], "text", 10) is None
    assert (
        versions_module._tail_anchor(
            [{**base, "source": "bytes", "size_bytes": 5, "payload_kind": "snapshot", "content_hash": "a"}],
            "text",
            10,
        )
        is None
    )
    assert (
        versions_module._tail_anchor(
            [{**base, "source": "text", "size_bytes": 20, "payload_kind": "snapshot", "content_hash": "a"}],
            "text",
            10,
        )
        is None
    )
    # Mixed source in ancestor row, diff row in chain, accepted row, missing payload, and no snapshot within interval.
    assert (
        versions_module._tail_anchor(
            [
                {**base, "source": "text", "size_bytes": 5, "payload_kind": "tail", "content_hash": "a"},
                {**base, "source": "bytes", "size_bytes": 2, "payload_kind": "snapshot", "content_hash": "b"},
            ],
            "text",
            10,
        )
        is None
    )
    assert (
        versions_module._tail_anchor(
            [
                {**base, "source": "text", "size_bytes": 5, "payload_kind": "diff", "content_hash": "a"},
                {**base, "source": "text", "size_bytes": 2, "payload_kind": "snapshot", "content_hash": "b"},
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
                    "payload_kind": "snapshot",
                    "content_hash": "a",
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
            [{**base, "source": "text", "size_bytes": 5, "payload_kind": "tail", "content_hash": "a"}],
            "text",
            10,
        )
        is None
    )

    # _prove_and_slice_tail: prev_size > len(occ_bytes), missing payload, and multibyte UTF-8 split boundary.
    assert (
        versions_module._prove_and_slice_tail(
            "abc",
            is_text=True,
            prev_size=10,
            prev_hash="0" * 64,
            chain_steps=[(1, 10)],
            payloads={1: "a" * 10},
            want_bytes=False,
        )
        is None
    )
    assert (
        versions_module._prove_and_slice_tail(
            "abc",
            is_text=True,
            prev_size=2,
            prev_hash=hashlib.sha256(b"ab").hexdigest(),
            chain_steps=[(1, 2)],
            payloads={},
            want_bytes=False,
        )
        is None
    )
    assert (
        versions_module._prove_and_slice_tail(
            "abc",
            is_text=True,
            prev_size=2,
            prev_hash=hashlib.sha256(b"ab").hexdigest(),
            chain_steps=[],
            payloads={},
            want_bytes=False,
        )
        is None
    )
    assert (
        versions_module._prove_and_slice_tail(
            b"abc",
            is_text=False,
            prev_size=2,
            prev_hash=hashlib.sha256(b"ab").hexdigest(),
            chain_steps=[(1, 2)],
            payloads={1: "ab"},
            want_bytes=True,
        )
        is None
    )
    assert (
        versions_module._prove_and_slice_tail(
            "abc",
            is_text=True,
            prev_size=2,
            prev_hash=hashlib.sha256(b"ab").hexdigest(),
            chain_steps=[(1, 2)],
            payloads={1: "way-too-long-corrupt-str"},
            want_bytes=False,
        )
        is None
    )
    # Split inside 3-byte UTF-8 character '漢' (b'\xe6\xbc\xa2'): prefix is first byte b'\xe6'.
    raw_cjk = "漢".encode()
    bad_split = versions_module._prove_and_slice_tail(
        "漢",
        is_text=True,
        prev_size=1,
        prev_hash=hashlib.sha256(raw_cjk[:1]).hexdigest(),
        chain_steps=[(1, 1)],
        payloads={1: raw_cjk[:1]},
        want_bytes=True,
    )
    assert bad_split is None
    # Postgres-style text tail (want_bytes=False) returns str.
    ok_pg = versions_module._prove_and_slice_tail(
        "hello world",
        is_text=True,
        prev_size=6,
        prev_hash=hashlib.sha256(b"hello ").hexdigest(),
        chain_steps=[(1, 6)],
        payloads={1: "hello "},
        want_bytes=False,
    )
    assert ok_pg == ("world", None)

    # Offloaded prefix proof when live body >= MEASURE_OFFLOAD_BYTES, plus SQLite TEXT/INTEGER affinity corruption.
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    big = Path("/big.txt")
    assert (await storage.write(entries=[Entry(path=big, content="x" * 100_000)], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=big, content="y" * 10)], append=True, authority=BOB)).success
    assert (await storage.write(entries=[Entry(path=big, content="z" * 10)], append=True, authority=BOB)).success
    rows = await _version_rows(storage, "/big.txt")
    assert rows[1]["payload_kind"] == "tail" and rows[1]["content"] == "y" * 10
    assert (await storage.read(path=big, version=2)).one().content == "x" * 100_000 + "y" * 10

    # Corrupted SQLite TEXT / INTEGER stored inside vfs_versions.data must fall back to snapshot, never crash.
    for path_str, raw_sql_val in (("/aff_str.bin", "'BASE-'"), ("/aff_int.bin", "12345")):
        p = Path(path_str)
        assert (await storage.write(entries=[Entry(path=p, data=b"BASE-")], authority=ALICE)).success
        assert (await storage.write(entries=[Entry(path=p, data=b"T2-")], append=True, authority=BOB)).success
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.exec_driver_sql(
                f"UPDATE vfs_versions SET data = {raw_sql_val} WHERE version_number = 1 "
                f"AND entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '{path_str}')"
            )
        assert (await storage.write(entries=[Entry(path=p, data=b"T3-")], append=True, authority=BOB)).success
        aff_rows = {r["version_number"]: r for r in await _version_rows(storage, path_str)}
        assert aff_rows[2]["payload_kind"] == "snapshot"
        assert (await storage.read(path=p, version=2)).one().data == b"BASE-T2-"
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
    assert rot_rows[1]["version_number"] == 2 and rot_rows[1]["payload_kind"] == "snapshot"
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
    assert empty_rows[1]["version_number"] == 2 and empty_rows[1]["payload_kind"] == "snapshot"
    v2_empty = await storage.read(path=empty, version=2)
    assert v2_empty.success is True and v2_empty.one().content == "hello"

    await storage.close()


async def _assert_zero_version_selects(storage: DatabaseStorage) -> None:
    """Assert that overwriting write, edit, replacing copy, and accept_body issue zero SELECTs on vfs_versions."""
    hot = Path("/hot.txt")
    src = Path("/src.txt")
    assert (await storage.write(entries=[Entry(path=src, content="copied-body\n")], authority=ALICE)).success
    for n in range(1, 51):
        assert (await storage.write(entries=[Entry(path=hot, content=f"rev-{n}\n")], authority=ALICE)).success

    version_selects: list[str] = []

    def spy(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        normalized = statement.lstrip().upper()
        if normalized.startswith("SELECT") and "VFS_VERSIONS" in normalized:
            version_selects.append(statement)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    try:
        version_selects.clear()
        assert (await storage.write(entries=[Entry(path=hot, content="rev-51\n")], authority=BOB)).success
        assert version_selects == [], f"overwrite read vfs_versions: {version_selects}"

        version_selects.clear()
        assert (
            await storage.edit(
                edits=[EditOperation(old="rev-51", new="rev-52")],
                path=hot,
                authority=BOB,
            )
        ).success
        assert version_selects == [], f"edit read vfs_versions: {version_selects}"

        version_selects.clear()
        assert (await storage.copy(operations=[ResolvedPair(src=src, dest=hot)], replace=True, authority=BOB)).success
        assert version_selects == [], f"replacing copy read vfs_versions: {version_selects}"

        await plant_rewrite(storage, "/hot.txt", "accepted-rev\n")
        version_selects.clear()
        assert (await storage.accept_body(path=hot, authority=Authority.system())).success
        assert version_selects == [], f"accept_body read vfs_versions: {version_selects}"
    finally:
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)


async def test_replacing_writes_never_select_vfs_versions_sqlite(tmp_path: FsPath) -> None:
    """SQLite: overwrite, edit, replacing copy, and accept_body never SELECT vfs_versions."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await _assert_zero_version_selects(storage)
    finally:
        await storage.close()


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_replacing_writes_never_select_vfs_versions_postgres(env_var: str) -> None:
    """Postgres: overwrite, edit, replacing copy, and accept_body never SELECT vfs_versions."""
    async with server_storage(env_var) as storage:
        await _assert_zero_version_selects(storage)


async def test_body_version_pointer_and_payload_kind_lifecycle(tmp_path: FsPath) -> None:
    """body_version tracks body-start across metadata ticks, no-op overwrites, delete/restore, and directories."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await storage.first_touch()
        tables = storage._host.tables
        assert "body_version" in tables.entry.c
        assert "payload_kind" in tables.versions.c
        assert "body_is_live" not in tables.versions.c
        assert "is_snapshot" not in tables.versions.c

        assert (await storage.mkdir(path=Path("/dir"), authority=ALICE)).success
        assert (await storage.write(entries=[Entry(path=Path("/dir/f.txt"), content="v1\n")], authority=ALICE)).success

        async def _entry_versions(path: str, *, trashed: bool = False) -> tuple[int, int | None]:
            side = tables.entry.c.deleted_at.is_not(None) if trashed else tables.entry.c.deleted_at.is_(None)
            async with storage._host.session_factory() as s:
                row = (
                    await s.execute(
                        select(tables.entry.c.version, tables.entry.c.body_version).where(
                            tables.entry.c.path == path, side
                        )
                    )
                ).one()
                return int(row.version), None if row.body_version is None else int(row.body_version)

        # Directories hold body_version=None; newly created files hold body_version=1.
        assert await _entry_versions("/dir") == (2, None)
        assert await _entry_versions("/dir/f.txt") == (1, 1)

        # Metadata-only overwrite (executable flip, identical healthy body) bumps version but keeps body_version=1.
        assert (
            await storage.write(
                entries=[Entry(path=Path("/dir/f.txt"), content="v1\n", executable=True)], authority=ALICE
            )
        ).success
        assert await _entry_versions("/dir/f.txt") == (2, 1)
        assert (await storage.read(path=Path("/dir/f.txt"), version=2)).one().content == "v1\n"

        # Replacing copy with same body and different mime_type keeps body_version unchanged.
        assert (
            await storage.write(
                entries=[Entry(path=Path("/src_same.md"), content="v1\n", mime_type="text/markdown")], authority=ALICE
            )
        ).success
        assert (
            await storage.copy(
                operations=[ResolvedPair(src=Path("/src_same.md"), dest=Path("/dir/f.txt"))],
                replace=True,
                authority=ALICE,
            )
        ).success
        assert await _entry_versions("/dir/f.txt") == (3, 1)
        assert (await storage.read(path=Path("/dir/f.txt"), version=3)).one().content == "v1\n"

        # Move, chmod, delete, restore preserve body_version while ticking version.
        assert (
            await storage.move(
                operations=[ResolvedPair(src=Path("/dir/f.txt"), dest=Path("/dir/g.txt"))], authority=ALICE
            )
        ).success
        assert await _entry_versions("/dir/g.txt") == (4, 1)
        assert (await storage.chmod(path=Path("/dir/g.txt"), executable=False, authority=ALICE)).success
        assert await _entry_versions("/dir/g.txt") == (5, 1)
        assert (await storage.delete(path=Path("/dir/g.txt"), authority=ALICE)).success
        assert await _entry_versions("/dir/g.txt", trashed=True) == (6, 1)
        assert (await storage.restore(path=Path("/dir/g.txt"), authority=ALICE)).success
        assert await _entry_versions("/dir/g.txt") == (7, 1)

        # Corrupt pre-image with identical incoming body mints a new version and advances body_version.
        await plant_rewrite(storage, "/dir/g.txt", "corrupt\n")
        assert (
            await storage.write(
                entries=[Entry(path=Path("/dir/g.txt"), content="v1\n", executable=True)], authority=BOB
            )
        ).success
        assert await _entry_versions("/dir/g.txt") == (8, 8)
        vrows = await _version_rows(storage, "/dir/g.txt")
        assert [(r["version_number"], r["payload_kind"]) for r in vrows] == [(1, "snapshot"), (8, "live")]

        # Append produces payload_kind='tail' on archived row once anchored.
        assert (await storage.write(entries=[Entry(path=Path("/dir/g.txt"), content="more\n")], append=True)).success
        assert (await storage.write(entries=[Entry(path=Path("/dir/g.txt"), content="end\n")], append=True)).success
        vrows2 = await _version_rows(storage, "/dir/g.txt")
        assert [(r["version_number"], r["payload_kind"]) for r in vrows2] == [
            (1, "snapshot"),
            (8, "snapshot"),
            (9, "tail"),
            (10, "live"),
        ]

        # Replacing copy with identical incoming body over a corrupt pre-image mints and advances body_version.
        assert (await storage.write(entries=[Entry(path=Path("/copy_src.txt"), content="same\n")])).success
        assert (await storage.write(entries=[Entry(path=Path("/copy_dst.txt"), content="same\n")])).success
        await plant_rewrite(storage, "/copy_dst.txt", "tampered\n")
        assert (
            await storage.copy(
                operations=[ResolvedPair(src=Path("/copy_src.txt"), dest=Path("/copy_dst.txt"))],
                replace=True,
                authority=BOB,
            )
        ).success
        assert await _entry_versions("/copy_dst.txt") == (2, 2)
        crows = await _version_rows(storage, "/copy_dst.txt")
        assert [(r["version_number"], r["payload_kind"]) for r in crows] == [(1, "snapshot"), (2, "live")]
    finally:
        await storage.close()


async def test_completion_fallback_paths_for_postgres_values_and_sqlite_shortfall(tmp_path: FsPath) -> None:
    """Cover Postgres VALUES completion RETURNING + fallback, SQLite multi-row shortfall, and body_version=None lock."""
    tables = build_vfs_tables()
    now = datetime.now(UTC)
    text_items: list[dict[str, object]] = [
        {
            "b_entry_id": "01ARZ3NDEKTSV4RRFFQ69G5FAV",
            "b_version_number": 1,
            "u_payload_kind": "snapshot",
            "u_content_hash": "a" * 64,
            "u_lines": 1,
            "u_size_bytes": 3,
            "u_content": "abc",
            "u_data": None,
        },
        {
            "b_entry_id": "01ARZ3NDEKTSV4RRFFQ69G5FAW",
            "b_version_number": 1,
            "u_payload_kind": "snapshot",
            "u_content_hash": "b" * 64,
            "u_lines": 1,
            "u_size_bytes": 3,
            "u_content": "def",
            "u_data": None,
        },
    ]
    fake_session = _ReturningSession([{"entry_id": "01ARZ3NDEKTSV4RRFFQ69G5FAV", "version_number": 1}])
    fb_text: list[dict[str, object]] = []
    fb_bin: list[dict[str, object]] = []
    await versions_module._apply_completions(
        fake_session,  # ty: ignore[invalid-argument-type]
        tables,
        POSTGRESQL,
        100,
        text_items,
        [],
        who=ALICE,
        revision=0,
        now=now,
        fallback_texts=fb_text,
        fallback_binaries=fb_bin,
    )
    assert len(fake_session.statements) == 1
    pg_sql = str(fake_session.statements[0].compile(dialect=postgresql.dialect()))
    assert "FROM (VALUES" in pg_sql and "RETURNING vfs_versions.entry_id, vfs_versions.version_number" in pg_sql
    assert len(fb_text) == 1 and fb_text[0]["entry_id"] == "01ARZ3NDEKTSV4RRFFQ69G5FAW"
    assert fb_bin == []

    # SQLite multi-row shortfall: 2 files overwritten in one batch, 1 live head row deleted out of band.
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await storage.first_touch()
        assert (
            await storage.write(
                entries=[Entry(path=Path("/m1.txt"), content="a1"), Entry(path=Path("/m2.txt"), content="a2")],
                authority=ALICE,
            )
        ).success
        live_tables = storage._host.tables
        async with writer_engine(storage._host.engine).begin() as conn:
            m2_eid = (
                await conn.execute(select(live_tables.entry.c.entry_id).where(live_tables.entry.c.path == "/m2.txt"))
            ).scalar_one()
            await conn.execute(delete(live_tables.versions).where(live_tables.versions.c.entry_id == m2_eid))
        assert (
            await storage.write(
                entries=[Entry(path=Path("/m1.txt"), content="b1"), Entry(path=Path("/m2.txt"), content="b2")],
                authority=BOB,
            )
        ).success
        m1_rows = await _version_rows(storage, "/m1.txt")
        m2_rows = await _version_rows(storage, "/m2.txt")
        assert [(r["version_number"], r["payload_kind"], r["content"]) for r in m1_rows] == [
            (1, "snapshot", "a1"),
            (2, "live", None),
        ]
        assert [(r["version_number"], r["payload_kind"], r["content"]) for r in m2_rows] == [
            (1, "snapshot", "a2"),
            (2, "live", None),
        ]

        # accept_body when entry.body_version is NULL (legacy/damaged row) still locks and succeeds.
        assert (await storage.write(entries=[Entry(path=Path("/nullbv.txt"), content="orig")], authority=ALICE)).success
        await plant_rewrite(storage, "/nullbv.txt", "changed")
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(
                update(live_tables.entry).where(live_tables.entry.c.path == "/nullbv.txt").values(body_version=None)
            )
        acc = await storage.accept_body(path=Path("/nullbv.txt"), authority=Authority.system())
        assert acc.success is True and acc.one().version == 2
    finally:
        await storage.close()


async def test_null_body_version_healing_generic_rowcount_and_batched_repair(
    tmp_path: FsPath,
) -> None:
    """Regressions: NULL body_version heals on same-body/post-chmod writes, generic rowcount works, repair batches."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await storage.first_touch()
        tables = storage._host.tables

        # Finding 1: same-body metadata overwrite and replacing copy with body_version=NULL mint and heal.
        assert (await storage.write(entries=[Entry(path=Path("/h1.txt"), content="hello")], authority=ALICE)).success
        assert (
            await storage.write(entries=[Entry(path=Path("/h1_src.md"), content="hello", mime_type="text/markdown")])
        ).success
        assert (await storage.write(entries=[Entry(path=Path("/h1_dst.txt"), content="hello")])).success
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(
                update(tables.entry)
                .where(tables.entry.c.path.in_(["/h1.txt", "/h1_dst.txt"]))
                .values(body_version=None)
            )
        assert (
            await storage.write(entries=[Entry(path=Path("/h1.txt"), content="hello", executable=True)], authority=BOB)
        ).success
        assert (await storage.read(path=Path("/h1.txt"), version=2)).one().content == "hello"
        assert [(r["version_number"], r["payload_kind"]) for r in await _version_rows(storage, "/h1.txt")] == [
            (1, "snapshot"),
            (2, "live"),
        ]
        assert (
            await storage.copy(
                operations=[ResolvedPair(src=Path("/h1_src.md"), dest=Path("/h1_dst.txt"))],
                replace=True,
                authority=BOB,
            )
        ).success
        assert (await storage.read(path=Path("/h1_dst.txt"), version=2)).one().content == "hello"
        assert [(r["version_number"], r["payload_kind"]) for r in await _version_rows(storage, "/h1_dst.txt")] == [
            (1, "snapshot"),
            (2, "live"),
        ]

        # Finding 4: body_version=NULL after chmod completes existing v1 live row instead of orphaning it.
        for name in ("/h4_write.txt", "/h4_copy.txt", "/h4_acc.txt"):
            assert (await storage.write(entries=[Entry(path=Path(name), content="v1")], authority=ALICE)).success
            assert (await storage.chmod(path=Path(name), executable=True, authority=ALICE)).success
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(
                update(tables.entry)
                .where(tables.entry.c.path.in_(["/h4_write.txt", "/h4_copy.txt", "/h4_acc.txt"]))
                .values(body_version=None)
            )
        assert (await storage.write(entries=[Entry(path=Path("/h4_write.txt"), content="v3")], authority=BOB)).success
        assert [(r["version_number"], r["payload_kind"]) for r in await _version_rows(storage, "/h4_write.txt")] == [
            (1, "snapshot"),
            (3, "live"),
        ]
        assert (await storage.read(path=Path("/h4_write.txt"), version=1)).one().content == "v1"

        assert (
            await storage.copy(
                operations=[ResolvedPair(src=Path("/h1_src.md"), dest=Path("/h4_copy.txt"))],
                replace=True,
                authority=BOB,
            )
        ).success
        assert [(r["version_number"], r["payload_kind"]) for r in await _version_rows(storage, "/h4_copy.txt")] == [
            (1, "snapshot"),
            (3, "live"),
        ]
        assert (await storage.read(path=Path("/h4_copy.txt"), version=1)).one().content == "v1"

        await plant_rewrite(storage, "/h4_acc.txt", "tampered")
        assert (await storage.accept_body(path=Path("/h4_acc.txt"), authority=Authority.system())).success
        assert [(r["version_number"], r["payload_kind"]) for r in await _version_rows(storage, "/h4_acc.txt")] == [
            (1, "snapshot"),
            (3, "live"),
        ]

        # Finding 3: batch same-body corrupt pre-images repair body_version in a single set-based UPDATE.
        corrupt_paths = [Path(f"/rep_{i}.txt") for i in range(6)]
        assert (
            await storage.write(entries=[Entry(path=p, content="same") for p in corrupt_paths], authority=ALICE)
        ).success
        for p in corrupt_paths:
            await plant_rewrite(storage, str(p), "corrupt")
        entry_updates: list[str] = []

        def spy_updates(conn: Any, cursor: Any, sql: str, *rest: Any) -> None:
            if sql.lstrip().upper().startswith("UPDATE VFS_ENTRIES"):
                entry_updates.append(sql)

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy_updates)
        try:
            assert (
                await storage.write(
                    entries=[Entry(path=p, content="same", executable=True) for p in corrupt_paths], authority=BOB
                )
            ).success
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy_updates)
        # 1 guarded executemany UPDATE + 1 set-based repair UPDATE = 2 (never 1 + 6).
        assert len(entry_updates) == 2, entry_updates

        # Finding 2: non-sane multi_rowcount executes per-row; non-sane single rowcount probes without PK crash.
        item1: dict[str, object] = {
            "b_entry_id": "01ARZ3NDEKTSV4RRFFQ69G5FAV",
            "b_version_number": 1,
            "u_payload_kind": "snapshot",
            "u_content_hash": "a" * 64,
            "u_lines": 1,
            "u_size_bytes": 1,
            "u_content": "a",
            "u_data": None,
        }
        item2: dict[str, object] = {**item1, "b_entry_id": "01ARZ3NDEKTSV4RRFFQ69G5FAW"}

        class _FakeDialect:
            insertmanyvalues_max_parameters = 100
            update_returning = False
            update_returning_multifrom = False
            supports_sane_rowcount = True
            supports_sane_multi_rowcount = False

        class _PerRowSession:
            def __init__(self, rowcounts: list[int], dialect: Any) -> None:
                self._rowcounts = list(rowcounts)
                self._dialect = dialect
                self.calls: list[Any] = []

            def get_bind(self) -> SimpleNamespace:
                return SimpleNamespace(dialect=self._dialect)

            async def execute(self, stmt: Any, params: Any = None) -> Any:
                self.calls.append((stmt, params))
                if params is None:
                    return [SimpleNamespace(entry_id="01ARZ3NDEKTSV4RRFFQ69G5FAV", version_number=1)]
                return SimpleNamespace(rowcount=self._rowcounts.pop(0))

        # Per-row sane rowcount: item1 hits (rc=1), item2 misses (rc=0) -> only item2 queued as fallback.
        s_per_row = _PerRowSession([1, 0], _FakeDialect())
        fb_t: list[dict[str, object]] = []
        await versions_module._apply_completions(
            s_per_row,  # ty: ignore[invalid-argument-type]
            tables,
            GENERIC,
            100,
            [item1, item2],
            [],
            who=ALICE,
            revision=0,
            now=datetime.now(UTC),
            fallback_texts=fb_t,
            fallback_binaries=[],
        )
        assert len(s_per_row.calls) == 2
        assert [row["entry_id"] for row in fb_t] == ["01ARZ3NDEKTSV4RRFFQ69G5FAW"]

        # Unreliable rowcount (-1) on 1-row batch: must probe instead of blindly inserting fallback.
        bad_dialect = _FakeDialect()
        bad_dialect.supports_sane_rowcount = False
        s_unsane = _PerRowSession([-1], bad_dialect)
        fb_u: list[dict[str, object]] = []
        await versions_module._apply_completions(
            s_unsane,  # ty: ignore[invalid-argument-type]
            tables,
            GENERIC,
            100,
            [item1],
            [],
            who=ALICE,
            revision=0,
            now=datetime.now(UTC),
            fallback_texts=fb_u,
            fallback_binaries=[],
        )
        assert fb_u == []
    finally:
        await storage.close()


async def _assert_cb1_damaged_chain_falls_back_to_snapshot(storage: DatabaseStorage) -> None:
    """Appending above a damaged tail row or a damaged anchor with tails above stores a readable snapshot."""
    tables = storage._host.tables

    # 1. Damage a mid-chain tail row (v4) and append through v12 -> v5..v12 must all remain readable!
    tail_dmg = Path("/cb1_tail.txt")
    assert (await storage.write(entries=[Entry(path=tail_dmg, content="base-")], authority=ALICE)).success
    for step in range(2, 6):
        assert (
            await storage.write(entries=[Entry(path=tail_dmg, content=f"t{step}-")], append=True, authority=BOB)
        ).success
    # Currently v1=snapshot, v2..v4=tail, v5=live. Corrupt v4's tail payload in place.
    async with storage._host.session_factory() as s:
        t_eid = (
            await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == str(tail_dmg)))
        ).scalar_one()
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == t_eid, tables.versions.c.version_number == 4)
            .values(content="XXXX")
        )
    # Next append archives v5; because v4 in the chain below is damaged, v5 must be stored as a snapshot.
    for step in range(6, 9):
        assert (
            await storage.write(entries=[Entry(path=tail_dmg, content=f"t{step}-")], append=True, authority=BOB)
        ).success
    rows = await _version_rows(storage, str(tail_dmg))
    by_v = {r["version_number"]: r for r in rows}
    assert by_v[5]["payload_kind"] == "snapshot"
    assert by_v[6]["payload_kind"] == "tail"  # new chain anchors cleanly on healthy v5!
    assert (await storage.read(path=tail_dmg, version=4)).errors[0].kind == ErrorKind.integrity
    expected = "base-t2-t3-t4-t5-"
    assert (await storage.read(path=tail_dmg, version=5)).one().content == expected
    assert (await storage.read(path=tail_dmg, version=6)).one().content == expected + "t6-"
    assert (await storage.read(path=tail_dmg, version=7)).one().content == expected + "t6-t7-"
    assert (await storage.read(path=tail_dmg, version=8)).one().content == expected + "t6-t7-t8-"

    # 2. Damage the snapshot anchor (v1) AFTER tails (v2, v3) exist above it -> next append archives v4 as snapshot.
    anc_dmg = Path("/cb1_anchor.bin")
    assert (await storage.write(entries=[Entry(path=anc_dmg, data=b"BASE-")], authority=ALICE)).success
    for step in range(2, 5):
        assert (
            await storage.write(entries=[Entry(path=anc_dmg, data=f"B{step}-".encode())], append=True, authority=BOB)
        ).success
    async with storage._host.session_factory() as s:
        a_eid = (
            await s.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == str(anc_dmg)))
        ).scalar_one()
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(
            update(tables.versions)
            .where(tables.versions.c.entry_id == a_eid, tables.versions.c.version_number == 1)
            .values(data=b"ROTT!")
        )
    assert (await storage.write(entries=[Entry(path=anc_dmg, data=b"B5-")], append=True, authority=BOB)).success
    assert (await storage.write(entries=[Entry(path=anc_dmg, data=b"B6-")], append=True, authority=BOB)).success
    arows = {r["version_number"]: r for r in await _version_rows(storage, str(anc_dmg))}
    assert arows[4]["payload_kind"] == "snapshot"
    assert arows[5]["payload_kind"] == "tail"
    assert (await storage.read(path=anc_dmg, version=1)).errors[0].kind == ErrorKind.integrity
    assert (await storage.read(path=anc_dmg, version=4)).one().data == b"BASE-B2-B3-B4-"
    assert (await storage.read(path=anc_dmg, version=5)).one().data == b"BASE-B2-B3-B4-B5-"
    assert (await storage.read(path=anc_dmg, version=6)).one().data == b"BASE-B2-B3-B4-B5-B6-"


async def test_cb1_append_above_damaged_chain_falls_back_to_snapshot_sqlite(tmp_path: FsPath) -> None:
    """SQLite: appending above a damaged tail or anchor stores a full snapshot so new versions stay readable."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await storage.first_touch()
        await _assert_cb1_damaged_chain_falls_back_to_snapshot(storage)
    finally:
        await storage.close()


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_cb1_append_above_damaged_chain_falls_back_to_snapshot_postgres(env_var: str) -> None:
    """Postgres: appending above a damaged tail or anchor stores a full snapshot so new versions stay readable."""
    async with server_storage(env_var) as storage:
        await _assert_cb1_damaged_chain_falls_back_to_snapshot(storage)
