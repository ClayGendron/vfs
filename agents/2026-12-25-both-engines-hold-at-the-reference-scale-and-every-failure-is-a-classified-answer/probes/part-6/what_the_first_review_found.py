"""The cases the first review of part 6 found, run again. Prints states and counts, never seconds.

Run from the root of a tree, `dev` or a copy with `the_amended_trial.patch` applied:
    PYTHONPATH=src timeout 300 uv run --no-sync --project <repository> python <this file>
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

sys.path.insert(0, ".")

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.deadline import row_ceiling, verb_ceilings  # noqa: E402
from vfs.models import EntryRow  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.results import ErrorKind, Rows, classified, refused  # noqa: E402
from vfs.results.kinds import Severity  # noqa: E402

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
VIEWS = ("/bin", "/dev", "/mcp", "/trash", "/home")


class Double(BindableStorage):
    """A storage whose answer to a verb is a value, or a function of the call's keywords, set by the case."""

    def __init__(self, *lacks: str) -> None:
        super().__init__(caps=BindableStorage().capabilities() - set(lacks))
        self.answers: dict[str, Any] = {}

    async def _or(self, op: str, kwargs: dict[str, Any], own: Any) -> Any:
        made = self.answers.get(op)
        if made is None:
            return await own(**kwargs)
        made = made(kwargs) if callable(made) else made
        return await made if asyncio.iscoroutine(made) else made

    async def stat(self, **kwargs: Any) -> Any:
        return await self._or("stat", kwargs, super().stat)

    async def ls(self, **kwargs: Any) -> Any:
        return await self._or("ls", kwargs, super().ls)

    async def tree(self, **kwargs: Any) -> Any:
        return await self._or("tree", kwargs, super().tree)

    async def glob(self, **kwargs: Any) -> Any:
        return await self._or("glob", kwargs, super().glob)

    async def grep(self, **kwargs: Any) -> Any:
        return await self._or("grep", kwargs, super().grep)


def rows_of(op: str, *paths: str, kind: str = "directory", errors: Any = ()) -> Rows[EntryRow]:
    return Rows[EntryRow](ops=(op,), rows=[EntryRow(path=Path(p), kind=kind) for p in paths], errors=list(errors))


def says(answer: Any) -> str:
    rows = [str(r.path) for r in answer.rows if not str(r.path).startswith(VIEWS)]
    records = [f"{e.kind.value}/{e.severity.value} at {e.path}" for e in answer.errors]
    return f"success={answer.success} rows={rows} records={records}"


async def drained(call: Any, limit: int) -> list[Any]:
    pages, key = [], None
    while True:
        pages.append(await call(limit=limit, after=key))
        key = pages[-1].next_after
        if key is None:
            return pages


async def a_tree_beneath_a_refusal() -> None:
    print("\n## H1. names beneath a mount that refuses the caller\n")
    for kind in (ErrorKind.permission_denied, ErrorKind.unauthenticated):
        fs = AsyncVirtualFileSystem(storage=BindableStorage())
        shut, down, skipped = Double(), Double(), Double("tree", "glob")
        await fs.add_mount(shut, "/a")
        await fs.add_mount(down, "/a/secretdown")
        await fs.add_mount(skipped, "/a/secretskip")
        await fs.add_mount(BindableStorage(), "/b")
        for op in ("tree", "glob", "ls", "stat"):
            shut.answers[op] = refused(op, classified(kind, Path("/")))
            down.answers[op] = refused(op, classified(ErrorKind.backend_unavailable, Path("/")))
        print(f"- {kind.value}, tree: {says(await fs.tree('/'))}")
        print(f"- {kind.value}, glob: {says(await fs.glob('**'))}")
        for name, call in (("tree", lambda **k: fs.tree("/", **k)), ("glob", lambda **k: fs.glob("**", **k))):
            for limit in (1, 50):
                pages = await drained(call, limit)
                named = sum("secret" in f"{e.path}{e.source}{e.message}" for page in pages for e in page.errors)
                named += sum("secret" in str(row.path) for page in pages for row in page.rows)
                shown = [str(r.path) for p in pages for r in p.rows if not str(r.path).startswith(VIEWS)]
                print(f"- {kind.value}, {name} drained at {limit}: shows {shown}, times a hidden name is told: {named}")
    fs = AsyncVirtualFileSystem(storage=BindableStorage())
    await fs.add_mount(BindableStorage(), "/a")
    await fs.add_mount(Double("tree"), "/a/s")
    print(f"- a mount that refuses nobody keeps the record of the one beneath: {says(await fs.tree('/'))}")


async def a_page_that_failed() -> None:
    print("\n## M1. a page of glob beside a named root that is missing\n")
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/m", authority=SYSTEM)
    await fs.write(path="/m/f.md", content="x", authority=SYSTEM)
    for page in ({}, {"limit": 50}, {"limit": 1}):
        answer = await fs.glob("**", paths=("/nope", "/"), authority=SYSTEM, **page)
        versions = [row.version for row in answer.rows if row.path == "/m"]
        print(f"- {page or 'unpaged'}: success={answer.success} next={answer.next_after} version of /m={versions}")


async def a_ceiling_that_refuses() -> None:
    print("\n## M2. the number a storage is sent for max_count, two mounts beneath it\n")
    for named, ceiling, rows in ((5, None, None), (5, 5, None), (5, 6, None), (5, None, 6), (5, 9, 6), (5, 9, 9)):
        root, sent = Double(), []
        root.answers["glob"] = lambda kwargs, sent=sent: sent.append(kwargs["max_count"]) or rows_of("glob")
        fs = AsyncVirtualFileSystem(storage=root)
        await fs.add_mount(BindableStorage(), "/x")
        await fs.add_mount(BindableStorage(), "/y")
        with verb_ceilings(glob_max_count=ceiling), row_ceiling(rows):
            await fs.glob("**/*.md", max_count=named)
        print(f"- max_count={named}, glob ceiling={ceiling}, row ceiling={rows}: sent {sent}")
    inner = AsyncVirtualFileSystem()
    await inner.write(path="/x.md", content="x", authority=SYSTEM)
    wrap = Double()
    wrap.answers["glob"] = lambda k: inner.glob(k["patterns"][0], max_count=k["max_count"], authority=SYSTEM)
    fs = AsyncVirtualFileSystem(storage=BindableStorage())
    await fs.add_mount(wrap, "/w")
    await fs.add_mount(BindableStorage(), "/w/n")
    with verb_ceilings(glob_max_count=5):
        print(f"- a storage that wraps a kernel, at the ceiling: {says(await fs.glob('**/*.md', max_count=5))}")


async def tree_and_glob_agree() -> None:
    print("\n## M3. a holder that fails and hands back a row for a road, and one that holds nothing\n")
    for kind in (ErrorKind.backend_unavailable, ErrorKind.permission_denied, ErrorKind.not_found):
        for silent in (True, False):
            fs, holder, leaf = AsyncVirtualFileSystem(storage=BindableStorage()), Double(), Double()
            await fs.add_mount(holder, "/a")
            await fs.add_mount(leaf, "/a/r/m", parents=True)
            for op in ("tree", "glob"):
                holder.answers[op] = rows_of(op, "/r", errors=[classified(kind, Path("/"))])
                leaf.answers[op] = rows_of(op) if silent else rows_of(op, "/f.md", kind="file")
            tree, glob = await fs.tree("/"), await fs.glob("**", paths=("/",))
            told = "gives no row" if silent else "gives a row"
            print(f"- {kind.value}, /a/r/m {told}, tree: {says(tree)}")
            print(f"- {kind.value}, /a/r/m {told}, glob: {says(glob)}")
    fs, holder, down = AsyncVirtualFileSystem(storage=BindableStorage()), Double(), Double()
    await fs.add_mount(holder, "/a")
    await fs.add_mount(down, "/a/m")
    holder.answers["grep"] = refused("grep", classified(ErrorKind.not_found, Path("/")))
    down.answers["grep"] = refused("grep", classified(ErrorKind.backend_unavailable, Path("/")))
    print(f"- grep, a holder that holds nothing, over a mount that is down: {says(await fs.grep('x'))}")


async def a_batch_of_directories() -> None:
    print("\n## M5. the most calls in flight on mounted storages, 10 directories of 20 mounts each\n")
    flying, most = 0, 0

    async def slow(_kwargs: Any) -> Any:
        nonlocal flying, most
        flying += 1
        most = max(most, flying)
        await asyncio.sleep(0.01)
        flying -= 1
        return rows_of("stat", "/")

    fs = AsyncVirtualFileSystem(storage=BindableStorage())
    for held in ("", "/n"):
        if held:
            await fs.add_mount(BindableStorage(), held)
        for i in range(5):
            for j in range(20):
                await fs.add_mount(BindableStorage(), f"{held}/d{i}/m{j}", parents=True)
    for mount in fs._listing.mounts.values():
        if "/m" in mount.path:
            mount.storage.stat = lambda **kwargs: slow(kwargs)
    listed = await fs.ls(paths=[f"{held}/d{i}" for held in ("", "/n") for i in range(5)])
    print(f"- ls of 10 paths in 2 mounts: rows={len(listed.rows)}, most in flight={most}")
    for name, call in (("tree", lambda: fs.tree("/")), ("glob", lambda: fs.glob("**"))):
        most = 0
        await call()
        print(f"- {name}: most in flight={most}")


async def a_miss_in_the_trash() -> None:
    print("\n## L6. a miss beneath a road, live and in the trash\n")
    fs = AsyncVirtualFileSystem(homes=False)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(), "/a/b", parents=True, authority=SYSTEM)
    for path in ("/a/nope", "/trash/a", "/trash/a/nope", "/trash/a/nope/deep", "/trash/nope"):
        for verb in (fs.stat, fs.read, fs.ls):
            answer = await verb(path, authority=ADA)
            said = [f"{e.kind.value} at {e.path}" for e in answer.errors]
            print(f"- {verb.__name__} {path}: success={answer.success} {said}")


async def records_of_one_kind() -> None:
    print("\n## L3. the records of a head and of a tree\n")
    fs, mount = AsyncVirtualFileSystem(storage=BindableStorage()), Double()
    await fs.add_mount(mount, "/m")

    def cut(detail: str) -> Any:
        return classified(ErrorKind.truncated, Path("/x"), severity=Severity.warning, detail=detail)

    mount.answers = {"stat": rows_of("stat", "/", errors=[cut("one")]), "tree": rows_of("tree", "/x", errors=[cut("two")])}
    print(f"- two warnings of one kind: {len((await fs.tree('/')).errors)} whole, {len((await fs.tree('/', limit=50)).errors)} on a page")
    for stat_kind in (ErrorKind.backend_unavailable, ErrorKind.timeout):
        for op, kind in (("stat", stat_kind), ("tree", ErrorKind.backend_unavailable), ("glob", ErrorKind.backend_unavailable)):
            mount.answers[op] = refused(op, classified(kind, Path("/"), detail=f"{op} is down"))
        for name, call in (("tree", lambda **k: fs.tree("/", **k)), ("glob", lambda **k: fs.glob("**", **k))):
            whole, page = await call(), await call(limit=50)
            print(f"- {name}, down, its stat says {stat_kind.value}: {len(whole.errors)} whole, {len(page.errors)} on a page")


async def main() -> None:
    cases = (
        a_tree_beneath_a_refusal,
        a_page_that_failed,
        a_ceiling_that_refuses,
        tree_and_glob_agree,
        a_batch_of_directories,
        a_miss_in_the_trash,
        records_of_one_kind,
    )
    for case in cases:
        await case()


asyncio.run(main())
