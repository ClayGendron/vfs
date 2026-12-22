"""Whether a file system holding a tool hidden from a caller asks the same rights questions, in number and in paths, as one without it.

Part 7's leak test asserts both. Run in the vfs project environment:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It counts the seams handed to `vfs.catalogue.ask_rungs`; it times nothing.
"""

import asyncio

import vfs.catalogue as catalogue_module
from vfs import AsyncVirtualFileSystem, Authority, Principal, tool

ANN = Authority.of(Principal("ann"))
SYSTEM = Authority.system()
asked: list[tuple[str, ...]] = []
_real_ask = catalogue_module.ask_rungs


async def counting_ask(storage, mount_path, caps, seams, who):
    asked.append(tuple(str(s) for s in seams))
    return await _real_ask(storage, mount_path, caps, seams, who)


catalogue_module.ask_rungs = counting_ask


def make(name: str):
    def fn(x: int) -> int:
        return x

    fn.__name__ = name
    fn.__doc__ = f"The tool {name}."
    return tool(fn)


async def build(with_hidden: bool) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    for name in ("aaa", "jqz", "zzz"):
        fs.add_tool(make(name))
    if with_hidden:
        fs.add_tool(make("jb"))
    await fs.set_posture("/bin", "none", authority=SYSTEM)
    for name in ("aaa", "jqz", "zzz"):
        await fs.grant(f"/bin/{name}", "ann", "read", authority=SYSTEM)
    return fs


async def main() -> None:
    with_fs, without_fs = await build(True), await build(False)
    calls = [
        ("ls /bin", lambda f: f.ls("/bin", authority=ANN)),
        ("ls /bin limit=1", lambda f: f.ls("/bin", limit=1, authority=ANN)),
        ("glob * /bin", lambda f: f.glob("*", paths=["/bin"], authority=ANN)),
        ("grep tool /bin", lambda f: f.grep("tool", paths=["/bin"], authority=ANN)),
    ]
    for label, call in calls:
        out = []
        for fs in (with_fs, without_fs):
            asked.clear()
            res = await call(fs)
            out.append(([str(r.path) for r in res.rows], list(asked)))
        same_rows = out[0][0] == out[1][0]
        same_count = [len(q) for q in out[0][1]] == [len(q) for q in out[1][1]]
        same_paths = out[0][1] == out[1][1]
        print(f"{label}: rows equal {same_rows}; questions equal in number {same_count}; in paths {same_paths}")
        print(f"   with jb:    {out[0][1]}")
        print(f"   without jb: {out[1][1]}")
    await with_fs.close()
    await without_fs.close()


asyncio.run(main())
