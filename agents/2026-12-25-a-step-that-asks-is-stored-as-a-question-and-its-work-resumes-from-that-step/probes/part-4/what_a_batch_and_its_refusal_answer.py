"""What a batch that names a missing file, a stale vid or a chain answers today, and what a stat of its paths shows.

Run with: uv run python <this file>. In-memory SQLite; prints facts and counts, never a time.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, EditOperation, Principal

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/w", authority=ANN)
    for name in "abc":
        await fs.write(path=f"/w/{name}", content=name, authority=ANN)
    old = (await fs.stat("/w/a", authority=ANN)).rows[0].vid
    await fs.write(path="/w/a", content="a2", authority=ANN)

    async def told(title, call):
        got = await call
        print(
            f"{title}: success {got.success}; {[(str(e.kind), str(e.path)) for e in got.errors]}; rows {len(got.rows)}"
        )

    await told("a delete of two, one missing", fs.delete(paths=["/w/b", "/w/none"], authority=ANN))
    print("  the other still stands:", (await fs.stat("/w/b", authority=ANN)).success)
    await told(
        "an edit of two, one missing",
        fs.edit(paths=["/w/b", "/w/none"], edits=[EditOperation(old="b", new="B")], authority=ANN),
    )
    await told("a write with a stale vid", fs.write(path="/w/a", content="a3", if_vid=old, authority=ANN))
    await told("an edit with a stale vid and a text not there", fs.edit("/w/a", "zz", "y", if_vid=old, authority=ANN))
    await told(
        "a move whose source an earlier pair makes", fs.move(moves=[("/w/b", "/w/n"), ("/w/n", "/w/m")], authority=ANN)
    )
    await told("a delete of a file and the folder above it", fs.delete(paths=["/w/c", "/w"], authority=ANN))
    await told("a stat of a deleted file, which a restore names", fs.stat("/w/c", authority=ANN))
    await fs.close()


asyncio.run(main())
