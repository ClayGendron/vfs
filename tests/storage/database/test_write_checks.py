"""Mirrored pins for ``write_checks.py`` and damaged-write archival invariants."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from sqlalchemy import select, text

from tests.support.database_helpers import _url
from tests.support.integrity_contract import _data, plant_hash, plant_rewrite
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from pathlib import Path as FsPath

SYSTEM = Authority.system()
NOT_UTF8 = b"caf\xff"


async def test_archived_version_lines_follow_line_count_with_trailing_newline(tmp_path: FsPath) -> None:
    """Edit, append, and plain overwrite all archive vfs_versions.lines using line_count (counting trailing newline)."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        assert (await storage.write(entries=[Entry(path=Path("/edit.txt"), content="line1\n")])).success
        assert (await storage.write(entries=[Entry(path=Path("/append.txt"), content="line1\n")])).success
        assert (await storage.write(entries=[Entry(path=Path("/over.txt"), content="a\nb\n")])).success

        assert (await storage.edit(path=Path("/edit.txt"), edits=[EditOperation(old="line1", new="line2")])).success
        assert (await storage.write(entries=[Entry(path=Path("/append.txt"), content="line2\n")], append=True)).success
        assert (await storage.write(entries=[Entry(path=Path("/over.txt"), content="replaced\n")])).success

        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            for path, expected_v1_lines in (("/edit.txt", 2), ("/append.txt", 2), ("/over.txt", 3)):
                v1_lines = (
                    await session.execute(
                        select(tables.versions.c.lines)
                        .select_from(
                            tables.versions.join(tables.entry, tables.entry.c.entry_id == tables.versions.c.entry_id)
                        )
                        .where(tables.entry.c.path == path, tables.versions.c.version_number == 1)
                    )
                ).scalar_one()
                assert v1_lines == expected_v1_lines, path
    finally:
        await storage.close()


async def test_damaged_overwrite_after_metadata_gap_warns_with_salvageable_version(tmp_path: FsPath) -> None:
    """After a metadata tick (chmod v1 -> v2), a healing overwrite warns with archived version 1 so salvage works."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="v1-good")])).success
        assert (await storage.chmod(path=Path("/f.txt"), executable=True)).success
        assert (await storage.stat(path=Path("/f.txt"))).one().version == 2

        await plant_rewrite(storage, "/f.txt", "v1-corrupted")
        healed = await storage.write(entries=[Entry(path=Path("/f.txt"), content="v3-healed")])
        assert healed.success is True and healed.one().version == 3
        (warn,) = healed.errors
        assert (warn.kind, warn.severity) == (ErrorKind.integrity, Severity.warning)
        assert _data(warn)["version"] == 1

        salvaged = await storage.read(path=Path("/f.txt"), version=_data(warn)["version"], verify=False)
        assert salvaged.success is True and salvaged.one().content == "v1-corrupted"
        assert salvaged.one().vid == _data(warn)["vid"]
    finally:
        await storage.close()


async def test_edit_preserves_input_order_for_mixed_decode_and_integrity_errors(tmp_path: FsPath) -> None:
    """Mixed restamped invalid UTF-8 and hash-mismatched edit targets report errors in distinct input order."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        assert (await storage.write(entries=[Entry(path=Path("/restamp.txt"), content="good")])).success
        assert (await storage.write(entries=[Entry(path=Path("/dmg.txt"), content="good")])).success
        async with storage._host.session_factory() as session:
            await session.execute(
                text(
                    "UPDATE vfs_content SET content = CAST(:raw AS TEXT) "
                    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/restamp.txt')"
                ),
                {"raw": NOT_UTF8},
            )
            await session.commit()
        await plant_hash(storage, "/restamp.txt", hashlib.sha256(NOT_UTF8).hexdigest())
        await plant_rewrite(storage, "/dmg.txt", "tampered")

        res = await storage.edit(
            paths=[Path("/restamp.txt"), Path("/dmg.txt")],
            edits=[EditOperation(old="good", new="new")],
        )
        assert res.success is False
        assert [(e.path, e.kind) for e in res.errors] == [
            (Path("/restamp.txt"), ErrorKind.unavailable),
            (Path("/dmg.txt"), ErrorKind.integrity),
        ]
    finally:
        await storage.close()
