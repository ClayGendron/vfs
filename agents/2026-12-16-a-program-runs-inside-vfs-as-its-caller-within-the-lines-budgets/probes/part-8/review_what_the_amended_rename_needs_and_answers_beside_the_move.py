"""Review probe for part 8 and part 4's amended decision 16: what the copy-and-delete rename needs and answers
beside the one move, for rights, a hidden occupant, a mount that masks delete, a directory, and a new path.

Run in the vfs project environment:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It counts and prints answers; it times nothing. Each case starts a fresh file system in memory.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
COLS = frozenset({"path", "vid", "executable"})
TMP = "/work/.!42!a.txt"


def said(result) -> str:  # noqa: ANN001
    return f"{result.success} {[e.kind.value for e in result.errors]}"


async def fresh(rung: str, deny: tuple = ()) -> AsyncVirtualFileSystem:  # noqa: ANN001
    fs = AsyncVirtualFileSystem(deny_ops=deny)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.mkdir("/work", authority=SYSTEM)
    await fs.grant("/", "bob", "read_write", authority=SYSTEM)
    await fs.grant("/work", "alice", rung, authority=SYSTEM)
    await fs.write(path="/work/a.txt", content="a TODO\n", executable=True, authority=BOB)
    return fs


async def vid(fs: AsyncVirtualFileSystem, path: str, who: Authority = ALICE):  # noqa: ANN201
    st = await fs.stat(path, columns=COLS, authority=who)
    return st.rows[0].vid if st.rows else None


async def ls(fs: AsyncVirtualFileSystem) -> list[str]:
    return [r.path for r in (await fs.ls("/work", authority=SYSTEM)).rows]


async def main() -> None:
    for rung in ("add", "contribute", "read_write"):
        fs = await fresh(rung)
        seen = await vid(fs, "/work/a.txt")
        w = await fs.write(path=TMP, content="a FIXME\n", if_absent=True, authority=ALICE)
        t = await vid(fs, TMP)
        mv = await fs.move(TMP, "/work/a.txt", replace=True, if_vid=t, if_dest_vid=seen, authority=ALICE)
        fs2 = await fresh(rung)
        seen2 = await vid(fs2, "/work/a.txt")
        await fs2.write(path=TMP, content="a FIXME\n", if_absent=True, authority=ALICE)
        t2 = await vid(fs2, TMP)
        cp = await fs2.copy(TMP, "/work/a.txt", replace=True, if_vid=t2, if_dest_vid=seen2, authority=ALICE)
        dl = await fs2.delete(TMP, cascade=False, if_vid=t2, authority=ALICE)
        fs3 = await fresh(rung)
        one_write = await fs3.write(path="/work/a.txt", content="x\n", if_vid=await vid(fs3, "/work/a.txt"), authority=ALICE)
        print(f"1. rung {rung}: temp write {said(w)}; move {said(mv)}; copy {said(cp)}; delete of temp {said(dl)}; "
              f"a plain overwrite {said(one_write)}; left {await ls(fs2)}")

    fs = await fresh("read_write", deny=("delete",))
    seen = await vid(fs, "/work/a.txt")
    await fs.write(path=TMP, content="a FIXME\n", if_absent=True, authority=ALICE)
    t = await vid(fs, TMP)
    mv = await fs.move(TMP, "/work/a.txt", replace=True, if_vid=t, if_dest_vid=seen, authority=ALICE)
    cp = await fs.copy(TMP, "/work/a.txt", replace=True, if_vid=t, if_dest_vid=seen, authority=ALICE)
    dl = await fs.delete(TMP, cascade=False, if_vid=t, authority=ALICE)
    again = await fs.write(path=TMP, content="b\n", if_absent=True, authority=ALICE)
    print(f"2. mount masking delete: move {said(mv)}; copy {said(cp)}; delete of temp {said(dl)}; left {await ls(fs)}; "
          f"the next edit's exclusive create of the temporary {said(again)}")

    for target in ("/priv/h.txt", "/priv/none.txt"):
        fs = AsyncVirtualFileSystem()
        await fs.set_posture("/", "none", authority=SYSTEM)
        await fs.grant("/", "bob", "read_write", authority=SYSTEM)
        await fs.mkdir("/pub", authority=SYSTEM)
        await fs.mkdir("/priv", authority=SYSTEM)
        await fs.grant("/pub", "alice", "read_write", authority=SYSTEM)
        await fs.write(path="/priv/h.txt", content="secret\n", authority=BOB)
        tmp = "/pub/.!42!h.txt"
        hidden_stat = await fs.stat(target, columns=COLS, authority=ALICE)
        answers = []
        for name in ("copy", "move with absent", "move"):
            await fs.write(path=tmp, content="mine\n", if_absent=True, authority=ALICE)
            t = await vid(fs, tmp)
            if name == "copy":
                r = await fs.copy(tmp, target, replace=True, if_vid=t, authority=ALICE)
            elif name == "move with absent":
                r = await fs.move(tmp, target, replace=True, if_vid=t, if_dest_vid="absent", authority=ALICE)
            else:
                r = await fs.move(tmp, target, replace=True, if_vid=t, authority=ALICE)
            answers.append(f"{name} {said(r)}")
            await fs.delete(tmp, authority=SYSTEM)
        print(f"3. {target}, alice holds nothing under /priv: stat {said(hidden_stat)}; " + "; ".join(answers))

    fs = await fresh("read_write")
    await fs.mkdir("/work/d", authority=BOB)
    await fs.write(path=TMP, content="x\n", if_absent=True, authority=ALICE)
    t = await vid(fs, TMP)
    cp = await fs.copy(TMP, "/work/d", replace=True, if_vid=t, authority=ALICE)
    mv = await fs.move(TMP, "/work/d", replace=True, if_vid=t, authority=ALICE)
    print(f"4. onto a directory: copy {said(cp)}; move {said(mv)}; left {await ls(fs)}")

    fs = await fresh("read_write")
    await fs.write(path=TMP, content="x\n", if_absent=True, authority=ALICE)
    t = await vid(fs, TMP)
    free = await fs.move(TMP, "/work/new.txt", replace=True, if_vid=t, if_dest_vid="absent", authority=ALICE)
    trash = [r.path for r in (await fs.ls("/trash", authority=SYSTEM)).rows]
    await fs.write(path=TMP, content="y\n", if_absent=True, authority=ALICE)
    t = await vid(fs, TMP)
    occupied = await fs.move(TMP, "/work/a.txt", replace=True, if_vid=t, if_dest_vid="absent", authority=ALICE)
    print(f"5. move with if_dest_vid absent: onto a free path {said(free)}, trash {trash}; "
          f"onto an occupied path {said(occupied)}, a.txt body "
          f"{(await fs.read('/work/a.txt', authority=ALICE)).rows[0].content!r}")


asyncio.run(main())
