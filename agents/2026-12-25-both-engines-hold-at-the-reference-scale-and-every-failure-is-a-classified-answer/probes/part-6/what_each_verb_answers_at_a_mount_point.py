"""What glob, tree, stat, read and locate answer at a mount point and above one at 0b0dbfda. Prints states and counts.

Run from the repository root:
    timeout 120 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

sys.path.insert(0, ".")

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.models import EntryRow  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.results import ErrorKind, Rows, classified, refused  # noqa: E402

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
NOBODY = Authority.anonymous()


def show(label: str, answer: Any) -> None:
    rows = [f"{r.path}:{r.kind}" for r in answer.rows if not str(r.path).startswith(("/bin", "/dev", "/mcp", "/trash", "/home"))]
    errors = [f"{e.kind.value if hasattr(e.kind, 'value') else e.kind}/{e.severity.value} path={e.path} target={(e.data or {}).get('vfs.target')}" for e in answer.errors]
    print(f"- {label}: success={answer.success} rows={rows} errors={errors}")


def rows_of(op: str, *paths: str, kind: str = "directory", errors: Any = ()) -> Rows[EntryRow]:
    return Rows[EntryRow](ops=(op,), rows=[EntryRow(path=Path(p), kind=kind) for p in paths], errors=list(errors))


class Double(BindableStorage):
    """A storage whose answer to each verb can be set after it is mounted."""

    def __init__(self, **answers: Any) -> None:
        super().__init__()
        self.answers = answers

    async def _or(self, op: str, kwargs: dict[str, Any], own: Any) -> Any:
        self.calls.append((op, kwargs)) if op in self.answers else None
        made = self.answers.get(op)
        return await own(**kwargs) if made is None else made(kwargs) if callable(made) else made

    async def stat(self, **kwargs: Any) -> Any:
        return await self._or("stat", kwargs, super().stat)

    async def ls(self, **kwargs: Any) -> Any:
        return await self._or("ls", kwargs, super().ls)

    async def tree(self, **kwargs: Any) -> Any:
        return await self._or("tree", kwargs, super().tree)

    async def glob(self, **kwargs: Any) -> Any:
        return await self._or("glob", kwargs, super().glob)

    async def read(self, **kwargs: Any) -> Any:
        return await self._or("read", kwargs, super().read)


async def refused_names() -> None:
    print("\n## 1. records that name a mount beneath a refused root (anonymous caller, closed root)")
    fs = AsyncVirtualFileSystem(homes=False)
    await fs.add_mount(InMemoryStorage(), "/closed", authority=SYSTEM)
    await fs.add_mount(BindableStorage(caps=BindableStorage().capabilities() - {"glob", "grep", "tree"}), "/cannot", authority=SYSTEM)
    for path in ("/", "/closed"):
        await fs.set_posture(path, "none", authority=SYSTEM)
    show("ls /", await fs.ls("/", authority=NOBODY))
    show("tree /", await fs.tree("/", authority=NOBODY))
    show("glob **", await fs.glob("**", authority=NOBODY))
    show("grep x", await fs.grep("x", authority=NOBODY))
    show("search x", await fs.search("x", authority=NOBODY))


async def named_mount_point() -> None:
    print("\n## 2. a named root of glob that is a mount point")
    fs = AsyncVirtualFileSystem(storage=BindableStorage())
    m = Double()
    await fs.add_mount(m, "/a/m", parents=True)
    m.answers["stat"] = rows_of("stat", "/", kind="file")
    show("root is a file, ls /a", await fs.ls("/a"))
    show("root is a file, glob m beneath /a", await fs.glob("m", paths=("/a",)))
    show("root is a file, glob m at /a/m", await fs.glob("m", paths=("/a/m",)))
    show("root is a file, stat /a/m", await fs.stat("/a/m"))
    print("- root is a file, locate:", await fs.locate("/a/m", exists=True))
    m.answers["stat"] = rows_of("stat", "/", errors=[classified(ErrorKind.backend_unavailable, detail="down")])
    show("row beside a failure, ls /a", await fs.ls("/a"))
    show("row beside a failure, glob m at /a/m", await fs.glob("m", paths=("/a/m",)))
    m.answers["stat"] = refused("stat", classified(ErrorKind.backend_unavailable, detail="down"))
    show("stat fails, glob m at /a/m", await fs.glob("m", paths=("/a/m",)))
    m.answers["stat"] = refused("stat", classified(ErrorKind.permission_denied, detail="no"))
    show("stat denied, ls /a", await fs.ls("/a"))
    show("stat denied, stat /a/m", await fs.stat("/a/m"))
    show("stat denied, glob m at /a/m", await fs.glob("m", paths=("/a/m",)))
    turn = iter(range(100))
    m.answers["stat"] = lambda kwargs: Rows[EntryRow](ops=("stat",), rows=[EntryRow(path="/", kind="directory", version=next(turn))])
    m.calls.clear()
    found = await fs.glob("m", paths=("/a/m", "/a"))
    print("- both /a/m and /a named: stats of the root", [op for op, _ in m.calls].count("stat"), "version", [(str(r.path), r.version) for r in found.rows])


async def regions() -> None:
    print("\n## 3. a row in a region that failed")
    root = Double()
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(BindableStorage(), "/a/r/m", parents=True)
    root.answers["glob"] = rows_of("glob", "/a/r", errors=[classified(ErrorKind.backend_unavailable, Path("/a"))])
    show("glob ** at /a, the storage fails at /a and gives /a/r", await fs.glob("**", paths=("/a",)))
    show("glob ** the storage fails at /a and gives /a/r", await fs.glob("**"))


async def limits() -> None:
    print("\n## 4. max_count and rows hidden beneath a mount")
    storage = InMemoryStorage()
    fs, writer = AsyncVirtualFileSystem(storage=storage), AsyncVirtualFileSystem(storage=storage)
    await fs.add_mount(InMemoryStorage(), "/a", authority=SYSTEM)
    for path in ("/a/s1.md", "/a/s2.md", "/z/v1.md", "/z/v2.md"):
        assert (await writer.write(path=path, content="x", parents=True, authority=SYSTEM)).success
    for count in (1, 2, 3, 4):
        show(f"glob **/*.md max_count={count}", await fs.glob("**/*.md", max_count=count, authority=SYSTEM))


async def failed_holder() -> None:
    print("\n## 5. tree: a mount whose holder failed, and a storage that lists its own root")
    box, deep = Double(), Double()
    fs = AsyncVirtualFileSystem(storage=BindableStorage())
    await fs.add_mount(box, "/box")
    await fs.add_mount(deep, "/box/road/m", parents=True)
    deep.answers["tree"] = rows_of("tree", "/f.md", kind="file")
    deep.answers["glob"] = rows_of("glob", "/f.md", kind="file")
    for name, kind in (("unavailable", ErrorKind.backend_unavailable), ("denied", ErrorKind.permission_denied)):
        box.answers["tree"] = refused("tree", classified(kind, Path("/")))
        box.answers["glob"] = refused("glob", classified(kind, Path("/")))
        show(f"tree /, /box {name}", await fs.tree("/"))
        show(f"glob **, /box {name}", await fs.glob("**"))
    box.answers.clear()
    deep.answers["tree"] = rows_of("tree", "/", kind="directory")
    deep.answers["glob"] = rows_of("glob", "/", kind="directory")
    show("tree /, the storage lists its own root", await fs.tree("/"))
    show("glob m, the storage lists its own root", await fs.glob("m"))
    deep.answers["tree"] = Rows[EntryRow](ops=("tree",), rows=[EntryRow(path="/", kind="file", version=9)])
    show("tree /, the storage lists its own root as a file", await fs.tree("/"))


async def hidden_roads() -> None:
    print("\n## 6. a directory above a mount, to a caller who holds nothing there")
    fs = AsyncVirtualFileSystem(homes=False)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(), "/a/b", parents=True, authority=SYSTEM)
    await fs.set_posture("/a/b", "none", authority=SYSTEM)
    await fs.write(path="/a/real/x.md", content="x", parents=True, authority=SYSTEM)
    for who, name in ((ADA, "ada"), (SYSTEM, "system"), (NOBODY, "anonymous")):
        for path in ("/a", "/a/b", "/a/nope", "/a/real", "/a/nope/deep", "/a/real/x.md", "/nope/x", "/a/b/nope", "/"):
            for verb in ("stat", "read"):
                if verb == "read" and path not in ("/a", "/a/b", "/a/nope", "/"):
                    continue
                show(f"{name} {verb} {path}", await getattr(fs, verb)(path, authority=who))
        show(f"{name} read [/a, /a/b, /a/nope]", await fs.read(paths=["/a", "/a/b", "/a/nope"], authority=who))
        show(f"{name} tree /a/nope", await fs.tree("/a/nope", authority=who))
        show(f"{name} ls /a/nope", await fs.ls("/a/nope", authority=who))


async def replaced_road() -> None:
    print("\n## 7. a directory above a mount that another file system replaced with a file")
    storage = InMemoryStorage()
    fs, writer = AsyncVirtualFileSystem(storage=storage), AsyncVirtualFileSystem(storage=storage)
    await fs.add_mount(InMemoryStorage(), "/a/m", parents=True, authority=SYSTEM)
    assert (await writer.delete("/a", authority=SYSTEM)).success
    assert (await writer.write(path="/a", content="now a file", authority=SYSTEM)).success
    show("ls /", await fs.ls("/", authority=SYSTEM))
    show("ls /a", await fs.ls("/a", authority=SYSTEM))
    show("tree /", await fs.tree("/", authority=SYSTEM))
    show("tree /a", await fs.tree("/a", authority=SYSTEM))
    show("glob /*", await fs.glob("/*", authority=SYSTEM))
    show("stat /a", await fs.stat("/a", authority=SYSTEM))
    show("read /a", await fs.read("/a", authority=SYSTEM))
    print("- locate /a:", await fs.locate("/a", exists=True, authority=SYSTEM))


async def homes() -> None:
    print("\n## 8. /home and a caller's own home, which no storage may hold yet")
    fs = AsyncVirtualFileSystem()
    await fs.set_posture("/", "none", authority=SYSTEM)
    for path in ("/home", "/home/ada", "/home/ada/nope"):
        for verb in ("stat", "read"):
            answer = await getattr(fs, verb)(path, authority=ADA)
            print(f"- ada {verb} {path}: success={answer.success} errors={[(str(e.kind), str(e.path)) for e in answer.errors]}")


async def closed_after_removal() -> None:
    print("\n## 9. a storage removed and closed while a glob holds it")
    fs = AsyncVirtualFileSystem()
    child = InMemoryStorage()
    await fs.add_mount(child, "/m", authority=SYSTEM)
    removed = await fs.remove_mount("/m", authority=SYSTEM)
    await removed.storage.close()
    answer = await child.stat(path=Path("/"), authority=SYSTEM)
    print("- stat of the closed storage:", answer.success, [(str(e.kind), e.message) for e in answer.errors])


async def loops() -> None:
    print("\n## 10. a storage that wraps the file system it is mounted in, called at most 60 times")
    for verb in ("stat", "ls", "read", "write", "delete", "locate"):
        fs = AsyncVirtualFileSystem()
        calls = [0]

        class Loop(BindableStorage):
            async def _again(self, name: str, *args: Any, **kwargs: Any) -> Any:
                calls[0] += 1
                if calls[0] > 60:
                    raise RuntimeError("stopped by the probe")
                answer = await getattr(fs, name)(*args, **kwargs)
                return rows_of("stat") if name == "locate" else answer

        loop = Loop()
        await fs.add_mount(loop, "/loop")
        loop.stat = lambda **k: loop._again("locate" if verb == "locate" else "stat", "/loop/x", **({"exists": True} if verb == "locate" else {}))  # type: ignore[method-assign]
        loop.ls = lambda **k: loop._again("ls", "/loop/x")  # type: ignore[method-assign]
        loop.read = lambda **k: loop._again("read", "/loop/x")  # type: ignore[method-assign]
        loop.write = lambda **k: loop._again("write", path="/loop/x", content="c")  # type: ignore[method-assign]
        loop.delete = lambda **k: loop._again("delete", "/loop/x")  # type: ignore[method-assign]
        args = {"write": {"path": "/loop/x", "content": "c"}, "locate": {"path": "/loop/x", "exists": True}}.get(verb, {"path": "/loop/x"})
        try:
            answer = await getattr(fs, verb)(**args)
            ended = [str(e.kind) for e in answer.errors] if hasattr(answer, "errors") else answer
        except RuntimeError as stopped:
            ended = str(stopped)
        print(f"- {verb}: entered the storage {calls[0]} times, ended: {ended}")


async def main() -> None:
    print("# What each verb answers at a mount point, at `0b0dbfda`\n\nThe rows leave out `/bin`, `/dev`, `/mcp`, `/trash` and `/home`.")
    for part in (refused_names, named_mount_point, regions, limits, failed_holder, hidden_roads, replaced_road, homes, closed_after_removal, loops):
        await part()


asyncio.run(main())
