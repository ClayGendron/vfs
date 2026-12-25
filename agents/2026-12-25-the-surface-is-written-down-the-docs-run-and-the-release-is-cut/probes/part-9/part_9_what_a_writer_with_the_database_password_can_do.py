"""Change a SQLite database under vfs with plain SQL, and print what the verbs answer afterwards.

Run: timeout 120 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path as OsPath

from vfs import AsyncVirtualFileSystem, Authority, ByteRange, Principal, SQLiteStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
CHANGED = "changed by SQL"


def shown(answer) -> str:  # noqa: ANN001
    rows = [(str(r.path), r.content) for r in getattr(answer, "rows", [])]
    return f"success={answer.success}, rows={rows}, errors={[str(e.kind) for e in answer.errors]}"


async def sql(file: str, statement: str, values: tuple[object, ...]) -> None:
    """Off the loop, so that a flush of vfs's own that holds the file can end."""

    def run() -> None:
        with closing(sqlite3.connect(file, timeout=20)) as db, db:
            print(f"  (rows changed: {db.execute(statement, values).rowcount})")

    await asyncio.to_thread(run)


BODY = "UPDATE vfs_content SET content=? WHERE entry_id=(SELECT entry_id FROM vfs_entries WHERE path=?)"


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        file = str(OsPath(folder) / "a.db")
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=file))
        print("- a write with no authority on a new file system:", (await fs.write(path="/open.txt", content="x")).success)
        await fs.set_posture("/", "none", authority=SYSTEM)
        for name in ("a", "b"):
            await fs.write(path=f"/{name}.txt", content="the first text", authority=SYSTEM)
            await fs.grant(f"/{name}.txt", "ann", "read", authority=SYSTEM)
        print("- bob reads /b.txt, granted nothing:", shown(await fs.read("/b.txt", authority=BOB)))

        await sql(file, BODY, (CHANGED, "/a.txt"))
        print("- body changed, hash left; read whole:", shown(await fs.read("/a.txt", authority=ANN)))
        print("- the same; read of a byte range:", shown(await fs.read("/a.txt", range=ByteRange(0, 7), authority=ANN)))
        print("- the same; grep for a word of the new text:", shown(await fs.grep("changed", authority=ANN)))
        print("- the same; grep for a word of the old text:", shown(await fs.grep("first", authority=ANN)))

        await sql(file, BODY, (CHANGED, "/b.txt"))
        await sql(
            file, "UPDATE vfs_entries SET content_hash=? WHERE path=?", (hashlib.sha256(CHANGED.encode()).hexdigest(), "/b.txt")
        )
        print("- body and hash changed; read whole:", shown(await fs.read("/b.txt", authority=ANN)))

        await sql(file, "UPDATE vfs_entries SET owner_id=? WHERE path=?", ("bob", "/b.txt"))
        print("- the owner's column changed; bob reads /b.txt:", shown(await fs.read("/b.txt", authority=BOB)))
        await fs.close()


asyncio.run(main())
