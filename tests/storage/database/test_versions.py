"""Tests for body-start version attribution, live-body rows, and text diff sizes."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, select, update

from tests.support.database_helpers import _url, writer_engine
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.models.rows import SCHEMA_FORMAT_VERSION
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import versions as versions_module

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

    # 7. Directories mint zero version rows.
    assert (await storage.mkdir(path=Path("/dir"), authority=ALICE)).success is True
    assert await _version_rows(storage, "/dir") == []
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


async def test_oversized_text_overwrite_skips_diff_stats(tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch) -> None:
    """When old + new UTF-8 bytes exceed DIFF_STATS_MAX_BYTES, diff stats stay None instead of stalling."""
    monkeypatch.setattr(versions_module, "DIFF_STATS_MAX_BYTES", 20)
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    assert (await storage.write(entries=[Entry(path=Path("/big.txt"), content="a" * 15)], authority=ALICE)).success
    assert (await storage.write(entries=[Entry(path=Path("/big.txt"), content="b" * 15)], authority=BOB)).success
    v1, v2 = await _version_rows(storage, "/big.txt")
    assert v1["lines_added"] == 1 and v1["lines_removed"] == 0
    assert v2["lines_added"] is None and v2["lines_removed"] is None
    await storage.close()


async def test_schema_v33_refuses_v32_mount(tmp_path: FsPath) -> None:
    """Opening a format-32 database fails on first touch with vfs.unavailable.schema."""
    assert SCHEMA_FORMAT_VERSION == 33
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.first_touch()
    meta = storage._host.tables.meta
    async with writer_engine(storage._host.engine).begin() as conn:
        await conn.execute(update(meta).values(schema_format_version=32))
    await storage.close()

    reopened = DatabaseStorage(url=_url(tmp_path))
    result = await reopened.stat(path=Path("/"))
    assert result.success is False
    assert result.errors[0].kind == ErrorKind.schema_mismatch
    assert result.errors[0].data == {"found": 32, "expected": 33}
    await reopened.close()
