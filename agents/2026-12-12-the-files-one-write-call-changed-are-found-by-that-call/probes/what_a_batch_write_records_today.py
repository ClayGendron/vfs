"""What a write of three files in one call records for each file in a SQLite mount today.

Run from the repository root:
``uv run python agents/2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/probes/what_a_batch_write_records_today.py``

After a create of three files, an overwrite of the three and a second write of the same bodies, the probe
prints the count of rows in ``vfs_versions`` and ``vfs_version_subjects``, the columns of ``vfs_versions``,
and whether the rows one call wrote share a ``created_at``.
"""

import asyncio, sqlite3, sys, tempfile
from pathlib import Path as FilePath
sys.path.insert(0, ".")
from tests.support.database_helpers import _url
from vfs import AsyncVirtualFileSystem, Entry
from vfs.authority import Authority, Principal
from vfs.storage.backends.database import DatabaseStorage

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))

async def main():
    with tempfile.TemporaryDirectory() as scratch:
        url = _url(FilePath(scratch))
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=url))
        db = sqlite3.connect(url.split("///", 1)[1])
        def show(label):
            v = db.execute("SELECT count(*), group_concat(DISTINCT actor), group_concat(DISTINCT payload_kind) FROM vfs_versions").fetchone()
            s = db.execute("SELECT count(*), group_concat(DISTINCT principal_id) FROM vfs_version_subjects").fetchone()
            print(f"{label}: versions={v} subjects={s}")
        paths = [f"/etl/f{n}.md" for n in range(3)]
        r = await fs.write(entries=[Entry(path=p, content="one") for p in paths], parents=True, authority=ALICE); assert r.success
        show("alice creates 3 files in one call")
        r = await fs.write(entries=[Entry(path=p, content="two") for p in paths], authority=BOB); assert r.success, r.errors
        show("bob overwrites the 3 in one call")
        r = await fs.write(entries=[Entry(path=p, content="two") for p in paths], authority=BOB); assert r.success, r.errors
        show("bob writes the same bodies again")
        cols = [c[1] for c in db.execute("PRAGMA table_info(vfs_versions)")]
        print(cols)
        for row in db.execute("SELECT version_number, payload_kind, actor, provenance FROM vfs_versions ORDER BY entry_id, version_number LIMIT 4"): print("  ", row)
        print("distinct created_at per call:", db.execute("SELECT actor, count(DISTINCT created_at), count(*) FROM vfs_versions GROUP BY actor").fetchall())
        print("grant_revision:", db.execute("SELECT DISTINCT grant_revision FROM vfs_versions").fetchall())
        await fs.close()
asyncio.run(main())
