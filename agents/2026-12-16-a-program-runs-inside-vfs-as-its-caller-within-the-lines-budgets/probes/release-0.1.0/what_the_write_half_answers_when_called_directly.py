"""The write half's prototype called directly, for the orders of calls that are awkward to make a program send.

Run from the repository root:

    timeout 60 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The provider is the throwaway prototype of `a_prototype_write_half_over_vfs_verbs.py`, read from the file beside this
one. No program runs. It prints what each call answered and what the store then held, and asserts nothing.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from vfs import AsyncVirtualFileSystem

SOURCE = Path(__file__).with_name("a_prototype_write_half_over_vfs_verbs.py").read_text()
PROTOTYPE: dict[str, Any] = {"__name__": __name__}
exec(compile(SOURCE.rstrip().removesuffix("asyncio.run(main())"), "prototype", "exec"), PROTOTYPE)
Files, SYSTEM, ANN = PROTOTYPE["Files"], PROTOTYPE["SYSTEM"], PROTOTYPE["ANN"]

FLAGS = {"create": False, "truncate": False, "exclusive": False, "append": False}
READ = {**FLAGS, "access": "ro"}
WRITE = {**FLAGS, "access": "wo", "create": True, "truncate": True}
ADD = {**FLAGS, "access": "rw", "create": True, "append": True}
BOTH = {**FLAGS, "access": "rw"}


async def shut(files: Any, handle: int) -> Any:
    ended = files.close(handle)
    return await ended if ended is not None else None


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/w/a", content="v1", parents=True, authority=SYSTEM)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.grant("/w", "ann", "read_write", authority=SYSTEM)

    async def put(path: str, text: str) -> None:
        await fs.write(path=path, content=text, authority=SYSTEM)

    async def show(path: str) -> str:
        read = await fs.read(path, columns=frozenset({"content", "source", "version"}), authority=SYSTEM)
        return "absent" if read.failures else repr(read.rows[0].content[:40])

    async def opened(files: Any, path: str, flags: dict) -> Any:
        answer = await files.open(path, **flags)
        return answer[0] if isinstance(answer, tuple) else answer

    print("a file read, changed by another caller, then opened to append, and then made whole:")
    for way in ("set_size 0", "set_size 3", "a write in the middle", "a second open that truncates"):
        await put("/w/a", "mine")
        files = Files(fs)
        reader = await opened(files, "/w/a", READ)
        await put("/w/a", "THEIRS")
        adder = await opened(files, "/w/a", ADD)
        if way.startswith("set_size"):
            answer = await files.set_size(adder, int(way[-1]))
        elif way.startswith("a write"):
            answer = await files.write(adder, b"x", offset=0)
        else:
            answer = await opened(files, "/w/a", WRITE)
        print(f"    {way}: {answer!r}; close {await shut(files, adder)!r}; {await show('/w/a')}; kept {files.refusals}")
        await shut(files, reader)

    await put("/w/a", "v1-AAAA-AAAA")
    files = Files(fs)
    reader = await opened(files, "/w/a", READ)
    await put("/w/a", "v2-BBBB-BBBB")
    adder = await opened(files, "/w/a", ADD)
    await files.write(adder, b"+", append=True)
    later = await opened(files, "/w/a", READ)
    print("one reader of each version beside an append:", await files.read_at(reader, 0, 99), await files.read_at(later, 0, 99))

    await put("/w/a", "one ")
    files = Files(fs)
    adder = await opened(files, "/w/a", ADD)
    await put("/w/a", "THEIRS ")
    await files.write(adder, b"mine", append=True)
    print("an append beside another caller's change:", await files.sync(adder), files.bodies["/w/a"].mixed, end="; ")
    print("then a first read of it:", await files.read_at(adder, 0, 99), files.bodies["/w/a"].mixed, end="; ")
    print("and a cut:", await files.set_size(adder, 3), await shut(files, adder), await show("/w/a"))

    for name, flags in (("read as absent", READ), ("never read", None)):
        files = Files(fs)
        if flags:
            await files.open("/w/new", **flags)
        adder = await opened(files, "/w/new", ADD)
        await files.write(adder, b"1", append=True)
        print(f"a file {name}, made by an append:", await shut(files, adder), "then opened to rewrite:", end=" ")
        rewriter = await opened(files, "/w/new", WRITE)
        print(rewriter if not isinstance(rewriter, int) else "opens", files.seen.get("/w/new") not in (None, "absent"))
        await fs.delete("/w/new", authority=SYSTEM)

    await put("/w/a", "one")
    files = Files(fs)
    await shut(files, await opened(files, "/w/a", READ))
    writer = await opened(files, "/w/a", WRITE)
    await files.write(writer, b"mine", offset=0)
    await put("/w/a", "THEIRS")
    print("a refused sync, then the close:", await files.sync(writer), await shut(files, writer), await show("/w/a"))

    files = Files(fs, hold_bytes=10)
    await put("/w/a", "good")
    writer = await opened(files, "/w/a", WRITE)
    answers = [await files.write(writer, b"12345", offset=0), await files.write(writer, b"1234567", offset=5)]
    answers += [await files.write(writer, b"6", offset=5), await files.sync(writer), await shut(files, writer)]
    print("one write that fits, one past hold_bytes, a small one, a sync, a close:", answers, await show("/w/a"), files.refusals)
    writer = await opened(files, "/w/a", WRITE)
    answers = [await files.write(writer, b"x" * 11, offset=0), await files.set_size(writer, 0)]
    answers += [await files.write(writer, b"short", offset=0), await shut(files, writer)]
    print("past hold_bytes, cut to 0, written again:", answers, await show("/w/a"), files.refusals[1:])

    edge = "a" * ((1 << 20) - 1) + "\u00e9" + "b" * 100
    await put("/w/edge", edge)
    files = Files(fs)
    both = await opened(files, "/w/edge", BOTH)
    print("a character across a window's edge, changed in the middle:", await files.write(both, b"Z", offset=5), await shut(files, both), end=" ")
    kept = (await fs.read("/w/edge", columns=frozenset({"content"}), authority=SYSTEM)).rows[0].content
    print(kept == edge[:5] + "Z" + edge[6:], len(files.verbs), "verb calls")

    files = Files(fs)
    for name, text in (("u", b"the caller's"), ("tmp", b"the run's"), ("third", b"third")):
        if name == "tmp":
            writer = await opened(files, "/w/tmp", WRITE)
            await files.write(writer, text, offset=0)
            await shut(files, writer)
        else:
            await put(f"/w/{name}", text.decode())
    await shut(files, await opened(files, "/w/u", READ))
    print("a caller's file moved over one the run made:", await files.rename("/w/u", "/w/tmp"), "made", files.made, end="; ")
    files.verbs.clear()
    await files.rename("/w/tmp", "/w/third")
    print("moved again by", [verb[0] for verb in files.verbs])

    for path in ("/w/d1", "/w/d1/sub"):
        await fs.mkdir(path, authority=ANN)
    await put("/w/d1/f", "f")
    files = Files(fs)
    print("absent under the new name:", await files.open("/w/d2/f", **READ), end="; ")
    writer = await opened(files, "/w/d1/sub/open", WRITE)
    await files.write(writer, b"written before and ", offset=0)
    print("rename of the folder:", await files.rename("/w/d1", "/w/d2"), end="; ")
    await files.write(writer, b"after", offset=19)
    print("close of the file open beneath it:", await shut(files, writer), await show("/w/d2/sub/open"), end="; ")
    print("open to write what was absent:", "opens" if isinstance(await opened(files, "/w/d2/f", WRITE), int) else "refused")
    print("rename onto itself:", await files.rename("/w/d2/f", "/w/d2//f"), await files.rename("/w/none", "/w/none"))


asyncio.run(main())
