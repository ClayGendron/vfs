"""What an in-place edit leaves when the rename of a file the run made, over a file that exists, is sent
as `copy(replace=True)` then `delete` of the temporary, against `move(replace=True)`.

Run in the vfs project environment:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

`bob` writes `/work/a.txt` with the executable bit and keeps two versions; `alice`, granted read_write at
`/`, edits it by a temporary file. It prints what each call answers and counts rows; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
COLS = frozenset({"path", "executable", "version", "vid", "size_bytes"})
TMP = "/work/.!42!a.txt"


async def setup() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/work", authority=SYSTEM)
    for who in ("alice", "bob"):
        await fs.grant("/", who, "read_write", authority=SYSTEM)
    await fs.write(path="/work/a.txt", content="a TODO\n", executable=True, authority=BOB)
    await fs.write(path="/work/a.txt", content="a TODO\nb\n", authority=BOB)
    return fs


async def vid_of(fs: AsyncVirtualFileSystem, path: str):
    return (await fs.stat(path, columns=COLS, authority=ALICE)).rows[0].vid


async def show(fs: AsyncVirtualFileSystem, label: str) -> None:
    st = await fs.stat("/work/a.txt", columns=COLS, authority=ALICE)
    vs = await fs.versions("/work/a.txt", authority=ALICE)
    trash = await fs.ls("/trash", authority=ALICE)
    work = await fs.ls("/work", authority=ALICE)
    row = st.rows[0] if st.rows else None
    body = await fs.read("/work/a.txt", authority=ALICE)
    print(f"   {label}: executable {getattr(row, 'executable', None)!r} versions {len(vs.rows)}; "
          f"/work {[r.path for r in work.rows]}; /trash {[r.path for r in trash.rows]}; "
          f"body {body.rows[0].content if body.rows else [e.kind.value for e in body.errors]!r}")


def said(result) -> str:
    return f"{result.success} {[e.kind.value for e in result.errors]} rows {[(r.path, getattr(r, 'outcome', None)) for r in result.rows]}"


async def main() -> None:
    fs = await setup()
    print("A. copy over, then delete of the temporary, each guarded")
    seen = await vid_of(fs, "/work/a.txt")
    await fs.write(path=TMP, content="a FIXME\nb\n", if_absent=True, authority=ALICE)
    tmp_vid = await vid_of(fs, TMP)
    copied = await fs.copy(TMP, "/work/a.txt", replace=True, if_vid=tmp_vid, if_dest_vid=seen, authority=ALICE)
    print("   copy:", said(copied))
    print("   the vid the copy's row holds is the file's new vid:",
          getattr(copied.rows[0], "vid", None) == await vid_of(fs, "/work/a.txt") if copied.rows else None)
    gone = await fs.delete(TMP, cascade=False, if_vid=tmp_vid, authority=ALICE)
    print("   delete:", said(gone))
    await show(fs, "after")

    fs = await setup()
    print("B. the same when bob changed a.txt after alice read it")
    seen = await vid_of(fs, "/work/a.txt")
    await fs.write(path=TMP, content="mine\n", if_absent=True, authority=ALICE)
    await fs.write(path="/work/a.txt", content="bob's change\n", authority=BOB)
    tmp_vid = await vid_of(fs, TMP)
    copied = await fs.copy(TMP, "/work/a.txt", replace=True, if_vid=tmp_vid, if_dest_vid=seen, authority=ALICE)
    print("   copy:", said(copied))
    await show(fs, "after")

    fs = await setup()
    print("C. the same with no record of the destination (a program that never read it)")
    await fs.write(path=TMP, content="new\n", if_absent=True, authority=ALICE)
    tmp_vid = await vid_of(fs, TMP)
    copied = await fs.copy(TMP, "/work/a.txt", replace=True, if_vid=tmp_vid, authority=ALICE)
    print("   copy:", said(copied))
    gone = await fs.delete(TMP, cascade=False, if_vid=tmp_vid, authority=ALICE)
    print("   delete:", said(gone))
    await show(fs, "after")

    fs = await setup()
    print("D. the same onto a path that holds nothing")
    await fs.write(path=TMP, content="new\n", if_absent=True, authority=ALICE)
    tmp_vid = await vid_of(fs, TMP)
    copied = await fs.copy(TMP, "/work/b.txt", replace=True, if_vid=tmp_vid, authority=ALICE)
    print("   copy:", said(copied))
    gone = await fs.delete(TMP, cascade=False, if_vid=tmp_vid, authority=ALICE)
    print("   delete:", said(gone))
    work = await fs.ls("/work", authority=ALICE)
    print("   /work", [r.path for r in work.rows])

    fs = await setup()
    print("E. a body the copy leaves unchanged")
    await fs.write(path=TMP, content="a TODO\nb\n", if_absent=True, authority=ALICE)
    tmp_vid = await vid_of(fs, TMP)
    seen = await vid_of(fs, "/work/a.txt")
    copied = await fs.copy(TMP, "/work/a.txt", replace=True, if_vid=tmp_vid, if_dest_vid=seen, authority=ALICE)
    print("   copy:", said(copied), "the file's vid is the one read:", seen == await vid_of(fs, "/work/a.txt"))

    fs = await setup()
    print("F. move over, as mapped before, for comparison")
    seen = await vid_of(fs, "/work/a.txt")
    await fs.write(path=TMP, content="a FIXME\nb\n", if_absent=True, authority=ALICE)
    tmp_vid = await vid_of(fs, TMP)
    moved = await fs.move(TMP, "/work/a.txt", replace=True, if_vid=tmp_vid, if_dest_vid=seen, authority=ALICE)
    print("   move:", said(moved))
    await show(fs, "after")


asyncio.run(main())
