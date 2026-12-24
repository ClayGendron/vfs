"""Review probe for part 8, round 2: what the amended rename's calls answer when the destination is a file the
caller may not see, in a directory the caller may write, against the same calls onto a free path.

Run in the vfs project environment:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

Everyone holds read_write at `/`; `/work/h.txt`, bob's, sits under a posture of `none` set on the file alone. It prints
each answer; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
TMP = "/work/.!42!x"


def said(result) -> str:  # noqa: ANN001
    return f"{result.success} {[e.kind.value for e in result.errors]}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/work", authority=SYSTEM)
    await fs.grant("/", "bob", "read_write", authority=SYSTEM)
    await fs.write(path="/work/h.txt", content="secret\n", authority=BOB)
    print("set_posture on the file:", said(await fs.set_posture("/work/h.txt", "none", authority=SYSTEM)))
    listing = [r.path for r in (await fs.ls("/work", authority=ALICE)).rows]
    print("alice lists /work:", listing)
    for target in ("/work/h.txt", "/work/free.txt"):
        answers = [f"stat {said(await fs.stat(target, authority=ALICE))}"]
        answers.append(f"write if_absent {said(await fs.write(path=target, content='m', if_absent=True, authority=ALICE))}")
        if target == "/work/free.txt":
            await fs.delete(target, authority=SYSTEM)
        for name in ("move absent", "copy", "move"):
            await fs.write(path=TMP, content="mine\n", if_absent=True, authority=ALICE)
            t = (await fs.stat(TMP, authority=ALICE)).rows[0].vid
            if name == "move absent":
                r = await fs.move(TMP, target, replace=True, if_vid=t, if_dest_vid="absent", authority=ALICE)
            elif name == "copy":
                r = await fs.copy(TMP, target, replace=True, if_vid=t, authority=ALICE)
            else:
                r = await fs.move(TMP, target, replace=True, if_vid=t, authority=ALICE)
            answers.append(f"{name} {said(r)}")
            await fs.delete(TMP, authority=SYSTEM)
            if target == "/work/free.txt":
                await fs.delete(target, authority=SYSTEM)
        print(target, "->", "; ".join(answers))
    print("bob's body after:", repr((await fs.read("/work/h.txt", authority=BOB)).rows[0].content))


asyncio.run(main())
