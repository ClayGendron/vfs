"""The cases the second review of part 6 found, and random tables drained by page. Prints states and counts only.

Run from the root of a tree, `dev` or a copy with a trial's patch applied, with a count of random tables:
    PYTHONPATH=src timeout 600 uv run --no-sync --project <repository> python <this file> 400
"""

from __future__ import annotations

import asyncio
import random
import sys
from collections import Counter
from typing import Any

sys.path.insert(0, ".")

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority  # noqa: E402
from vfs.models import EntryRow  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.results import ErrorKind, Rows, classified, refused  # noqa: E402

SYSTEM = Authority.system()
# Drains whose key did not move, so that they would never end.
STUCK: Counter[str] = Counter()
VIEWS = ("/bin", "/dev", "/mcp", "/trash", "/home")
DOWN, DENIED, SHUT, MISS = (
    ErrorKind.backend_unavailable,
    ErrorKind.permission_denied,
    ErrorKind.unauthenticated,
    ErrorKind.not_found,
)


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

    def fails(self, kind: ErrorKind, *ops: str) -> None:
        self.answers |= {op: refused(op, classified(kind, Path("/"))) for op in ops}

    def gives(self, *paths: str) -> None:
        rows = [EntryRow(path=Path(p), kind="directory" if p == "/" else "file") for p in paths]
        self.answers |= {op: Rows[EntryRow](ops=(op,), rows=rows) for op in ("tree", "glob")}


def names(rows: Any) -> list[str]:
    return [str(row.path) for row in rows if not str(row.path).startswith(VIEWS)]


def records(errors: Any) -> set[tuple[str, str]]:
    return {(error.kind.value, str(error.source)) for error in errors}


async def drained(call: Any, limit: int) -> list[Any]:
    pages, key = [], None
    while True:
        pages.append(await call(limit=limit, after=key))
        if pages[-1].next_after in (None, key):
            STUCK["drains"] += pages[-1].next_after is not None
            return pages
        key = pages[-1].next_after


def verbs(fs: Any, **who: Any) -> tuple[tuple[str, Any], ...]:
    return ("tree", lambda **k: fs.tree("/", **who, **k)), ("glob", lambda **k: fs.glob("**", **who, **k))


async def compared(title: str, fs: Any, **who: Any) -> None:
    for op, call in verbs(fs, **who):
        whole = await call()
        print(f"- {title}, {op}: whole {names(whole.rows)} {sorted(records(whole.errors))}")
        for limit in (1, 2, 50):
            pages = await drained(call, limit)
            got = [name for page in pages for name in names(page.rows)]
            told = records(error for page in pages for error in page.errors)
            lost = [name for name in names(whole.rows) if name not in got]
            extra = [name for name in got if name not in names(whole.rows)]
            print(f"  - limit={limit}: lost={lost} extra={extra} records as whole={told == records(whole.errors)}")


async def the_cases_of_the_review() -> None:
    print("\n## Live mounts beneath a mount that fails\n")
    fs, down = AsyncVirtualFileSystem(storage=BindableStorage()), Double()
    await fs.add_mount(down, "/a")
    await fs.add_mount(InMemoryStorage(), "/a/b", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(), "/a/b/c", authority=SYSTEM)
    for name in "xyz":
        await fs.write(path=f"/a/b/{name}.md", content="x", authority=SYSTEM)
    down.fails(DOWN, "tree", "glob", "stat")
    await compared("real stores, the first row of /a/b is a stored directory beneath a mount", fs, authority=SYSTEM)
    for kind in (DOWN, DENIED):
        fs, shut, held, silent = AsyncVirtualFileSystem(storage=BindableStorage()), Double(), Double(), Double()
        await fs.add_mount(shut, "/a")
        await fs.add_mount(held, "/a/b")
        await fs.add_mount(silent, "/a/b/c")
        shut.fails(kind, "tree", "glob", "stat")
        held.gives("/a.md", "/b.md")
        silent.gives()
        await compared(f"{kind.value}, a silent mount after the last row of its holder", fs)
    fs, down, held = AsyncVirtualFileSystem(storage=BindableStorage()), Double(), Double()
    await fs.add_mount(down, "/a")
    await fs.add_mount(held, "/a/b")
    await fs.add_mount(Double(), "/a/b/r/m", parents=True)
    down.fails(DOWN, "tree", "glob", "stat")
    held.gives("/r", "/s.md")
    await compared("a file at a road is the first row", fs)


async def a_key_the_caller_made_up() -> None:
    print("\n## A key that names a hidden mount\n")
    for holder in (DENIED, None):
        fs, shut, held, silent = AsyncVirtualFileSystem(storage=BindableStorage()), Double(), Double(), Double()
        await fs.add_mount(shut, "/a")
        await fs.add_mount(held, "/a/b")
        await fs.add_mount(silent, "/a/b/secret")
        shut.fails(DENIED, "tree", "glob", "stat", "ls")
        if holder is not None:
            held.fails(holder, "tree", "glob", "stat", "ls")
        silent.gives()
        for op, call in verbs(fs):
            page = await call(after="/a/b/0", limit=50)
            print(f"- /a/b {'refuses' if holder else 'answers'}, {op} after /a/b/0: {names(page.rows)}")
        print(f"- /a/b {'refuses' if holder else 'answers'}, ls('/a/b'): {names((await fs.ls('/a/b')).rows)}")


async def the_hop_of_a_page() -> None:
    print("\n## hop_budget=1, a mount that wraps a kernel\n")
    inner = AsyncVirtualFileSystem(storage=InMemoryStorage())
    wrap = Double()
    wrap.answers = {"stat": lambda k: inner.stat("/", authority=SYSTEM), "tree": lambda k: inner.tree("/", authority=SYSTEM)}
    wrap.answers["glob"] = lambda k: inner.glob("**", authority=SYSTEM)
    fs = AsyncVirtualFileSystem(storage=BindableStorage(), hop_budget=1)
    await fs.add_mount(wrap, "/w")
    for op, call in (("ls", lambda **k: fs.ls("/", **k)), *verbs(fs)):
        for page in ({}, {"limit": 50}):
            answer = await call(**page)
            versions = [row.version for row in answer.rows if row.path == "/w"]
            print(f"- {op} {page or 'whole'}: version of /w={versions} records={sorted(records(answer.errors))}")


async def a_recovered_miss() -> None:
    print("\n## A miss at a root that is recovered, beside a stat that fails\n")
    fs, holder = AsyncVirtualFileSystem(storage=BindableStorage()), Double()
    await fs.add_mount(holder, "/a")
    await fs.add_mount(Double(), "/a/m")
    holder.fails(DOWN, "stat")
    holder.fails(MISS, "tree", "glob")
    await compared("/a", fs)


async def a_random_table(seed: int, seen: Counter[str], first: dict[str, Any], *, own_root: bool) -> None:
    draw = random.Random(seed)
    fs = AsyncVirtualFileSystem(storage=BindableStorage(), log=False)
    points: set[str] = set()
    size = draw.randint(3, 6)
    while len(points) < size:
        points.add("/" + "/".join(draw.choice("aab") for _ in range(draw.randint(1, 4))))
    made, refusing, shape = [], [], {}
    for point in sorted(points):
        double = Double(*(("tree", "glob") if draw.random() < 0.15 else ()))
        await fs.add_mount(double, point, parents=True)
        made.append((point, double))
    for point, double in made:
        state = draw.choice(("ok", "ok", "silent", DOWN, DENIED, SHUT, MISS))
        files = draw.sample(["/a", "/b", "/c/f", "/x.md"], draw.randint(1, 3)) if state == "ok" else []
        files += ["/"] if own_root and draw.random() < 0.5 else []
        shape[point] = (str(state), files, "tree" in double.capabilities())
        if isinstance(state, ErrorKind):
            double.fails(state, "tree", "glob", "stat")
            refusing += [point] if state in (DENIED, SHUT) and "tree" in double.capabilities() else []
        else:
            double.gives(*files)

    def note(what: str, *said: Any) -> None:
        seen[what] += 1
        first.setdefault(what, (seed, *said, shape))

    shown = {}
    for op, call in verbs(fs):
        whole = await call()
        rows = shown[op] = names(whole.rows)

        def hidden(errors: Any, rows: list[str] = rows) -> bool:
            """Whether a record names a mount beneath one that refuses, with no mount between them that a row shows."""
            for source in {str(e.source) for e in errors} - set(rows):
                holders = [point for point in points if source.startswith(point + "/")]
                nearest = next((p for p in sorted(holders, key=len, reverse=True) if p in refusing or p in rows), None)
                if nearest in refusing:
                    return True
            return False

        if hidden(whole.errors):
            note("a hidden name told whole", op)
        for limit in (1, 2):
            seen["drains"] += 1
            pages = await drained(call, limit)
            got = [name for page in pages for name in names(page.rows)]
            errors = [error for page in pages for error in page.errors]
            if set(rows) - set(got):
                note("a row lost", op, limit, sorted(set(rows) - set(got)))
            if set(got) - set(rows):
                note("a row more", op, limit, sorted(set(got) - set(rows)))
            if got != sorted(set(got)):
                note("a row repeated or out of order", op, limit)
            if records(errors) != records(whole.errors):
                note("other records", op, limit, records(errors) ^ records(whole.errors))
            if hidden(errors):
                note("a hidden name told on a page", op, limit)
    if sorted(shown["tree"]) != sorted(shown["glob"]):
        note("tree and glob differ", shown)


async def main() -> None:
    for case in (the_cases_of_the_review, a_key_the_caller_made_up, the_hop_of_a_page, a_recovered_miss):
        await case()
    tables = int(sys.argv[1])
    for own_root in (False, True):
        seen: Counter[str] = Counter()
        first: dict[str, Any] = {}
        for seed in range(tables):
            await a_random_table(seed, seen, first, own_root=own_root)
        listed = "some storages list their own root" if own_root else "no storage lists its own root"
        print(f"\n## {tables} random tables, {listed}\n\n- {dict(sorted(seen.items()))}")
        print(f"- drains whose key stood still: {STUCK.pop('drains', 0)}")
        for what, said in first.items():
            print(f"- first, {what}: {said}")


asyncio.run(main())
