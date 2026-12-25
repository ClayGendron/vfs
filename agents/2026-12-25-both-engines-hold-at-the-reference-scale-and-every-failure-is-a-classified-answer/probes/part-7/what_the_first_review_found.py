"""The cases of the first review of part 7, on the amended trial. Counts and states only.

Run from the repository root, on a copy of `src/` that carries the amended patch of this directory:
    PYTHONPATH=<copy>/src timeout 300 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

sys.path.insert(0, os.getcwd())

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.deadline import Deadline, current_line_deadline, current_row_ceiling, line_deadline, row_ceiling  # noqa: E402

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
LATE = frozenset({"stat", "glob", "grep", "search", "tree"})


class Mounted(InMemoryStorage):
    """A real store whose ops in `stuck` never answer, and whose `grep` may take a while. `sent` counts calls."""

    def __init__(self, stuck: frozenset[str] = frozenset(), grep_takes: float = 0.0) -> None:
        super().__init__()
        self.stuck, self.grep_takes, self.sent, self.seen = stuck, grep_takes, {}, []

    async def _held(self, op: str, call: Any) -> Any:
        self.sent[op] = self.sent.get(op, 0) + 1
        if op == "root stat":
            self.seen.append((current_line_deadline() is not None, current_row_ceiling()))
        if op in self.stuck or (op == "root stat" and "stat" in self.stuck):
            call.close()
            await asyncio.Event().wait()
        if op == "grep" and self.grep_takes:
            try:
                await asyncio.sleep(self.grep_takes)
            except asyncio.CancelledError:
                call.close()
                raise
        return await call

    async def stat(self, **kw: Any) -> Any:
        alone = str(kw.get("path")) == "/"
        return await self._held("root stat" if alone else "named stat", super().stat(**kw))

    async def tree(self, **kw: Any) -> Any:
        return await self._held("tree", super().tree(**kw))

    async def glob(self, **kw: Any) -> Any:
        return await self._held("glob", super().glob(**kw))

    async def grep(self, **kw: Any) -> Any:
        return await self._held("grep", super().grep(**kw))

    async def search(self, **kw: Any) -> Any:
        return await self._held("search", super().search(**kw))


async def made(mount: Any, timeout: float) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), mount_timeout=timeout)
    await fs.add_mount(InMemoryStorage(), "/fast", authority=SYSTEM)
    await fs.add_mount(mount, "/m", authority=SYSTEM)
    held = getattr(mount, "stuck", frozenset())
    mount.stuck = frozenset()
    for path in ("/fast/a.md", "/m/a.md"):
        assert (await fs.write(path=path, content="hay\n", authority=SYSTEM)).success
    mount.stuck, mount.sent, mount.seen = held, {}, []
    return fs


def kinds(found: Any) -> list[str]:
    return [error.kind.value for error in found.errors if str(error.source) == "/m"]


def marked(fs: AsyncVirtualFileSystem) -> bool:
    return any(str(path) == "/m" for path in fs._late.marks)


async def long_calls_of_a_live_mount() -> None:
    print("\n## H1: a long call of a live mount, whose root answers at once, with a timeout of 1 s\n")
    for name, args, kwargs, stuck in (
        ("glob", ("**/*.md",), {}, "glob"),
        ("grep", ("hay",), {}, "grep"),
        ("search", ("hay",), {}, "search"),
        ("tree", ("/",), {"limit": 50}, "tree"),
        ("grep", ("hay",), {"paths": ("/fast/a.md", "/m/a.md")}, "named stat"),
    ):
        mount = Mounted(frozenset({stuck}))
        fs = await made(mount, 1.0)
        first = await getattr(fs, name)(*args, authority=SYSTEM, **kwargs)
        await asyncio.sleep(0.2)
        state, sent = marked(fs), dict(mount.sent)
        listed = await fs.ls("/", authority=ADA)
        mount.sent = {}
        again = await getattr(fs, name)(*args, authority=ADA, **kwargs)
        print(f"- `{name}` with {stuck} stuck: {kinds(first)}, sent={sent}, marked={state}")
        print(f"  - the next caller: ls errors={kinds(listed)}; the same call was sent: {bool(mount.sent.get(stuck))}, {kinds(again)}")
        await asyncio.wait_for(fs.close(), 20)


async def cut_calls_of_a_dead_mount() -> None:
    print("\n## H1: ten greps cut by a line of 2 s over a dead mount whose timeout is 3 s\n")
    mount = Mounted(LATE)
    fs = await made(mount, 3.0)

    async def one() -> Any:
        with line_deadline(Deadline.after(2.0)), row_ceiling(7):
            return await fs.grep("hay", authority=SYSTEM)

    found = await asyncio.gather(*(one() for _ in range(10)))
    await asyncio.sleep(0.1)
    print(f"- the ten: {sorted({k for f in found for k in kinds(f)})}, sent={mount.sent}, marked={marked(fs)}")
    print(f"- the check saw a line's deadline and a row ceiling: {mount.seen}")
    await asyncio.wait(tuple(fs._late.checks.values()), timeout=20)
    print(f"- after the check has run its timeout: marked={marked(fs)}, checks out={len(fs._late.checks)}")
    mount.sent = {}
    after = await fs.grep("hay", authority=SYSTEM)
    print(f"- the next grep: {kinds(after)}, sent={mount.sent}")
    await asyncio.wait_for(fs.close(), 20)


async def a_mark_that_is_due() -> None:
    print("\n## L1 and decision 7: a mark that is due, with a timeout of 1 s\n")

    async def due(mount: Mounted, timeout: float = 1.0) -> AsyncVirtualFileSystem:
        fs = await made(mount, timeout)
        await fs.ls("/", authority=SYSTEM)
        assert marked(fs)
        await asyncio.sleep(timeout + 0.1)
        mount.sent = {}
        return fs

    mount = Mounted(LATE)
    fs = await due(mount, 3.0)
    found = await asyncio.gather(*(fs.grep("hay", authority=SYSTEM) for _ in range(10)))
    print(f"- ten greps at once, still dead, with a timeout of 3 s: {sorted({k for f in found for k in kinds(f)})}, sent={mount.sent}, marked={marked(fs)}, checks still out={len(fs._late.checks)}")
    await asyncio.wait_for(fs.close(), 20)

    mount = Mounted(LATE)
    fs = await due(mount)
    mount.stuck = frozenset()
    found = await fs.grep("hay", authority=SYSTEM)
    print(f"- one grep, the mount is well again: rows={sorted(str(r.path) for r in found.rows)}, {kinds(found)}, sent={mount.sent}, marked={marked(fs)}")
    await asyncio.wait_for(fs.close(), 20)

    mount = Mounted(LATE)
    fs = await due(mount)
    mount.stuck = frozenset()
    slow, gate = mount.stat, asyncio.Event()

    async def gated(**kw: Any) -> Any:
        await gate.wait()
        return await slow(**kw)

    mount.stat = gated  # type: ignore[method-assign]
    call = asyncio.create_task(fs.grep("hay", authority=SYSTEM))
    await asyncio.sleep(0.1)
    call.cancel()
    await asyncio.wait({call})
    print(f"- its caller is cancelled while the check is out: cancelled={call.cancelled()}, checks out={len(fs._late.checks)}")
    gate.set()
    await asyncio.sleep(0.2)
    found = await fs.grep("hay", authority=ADA)
    print(f"  - the root then answers: marked={marked(fs)}, the next caller {kinds(found)}, rows={len(found.rows)}")
    await asyncio.wait_for(fs.close(), 20)

    mount = Mounted(LATE)
    fs = await due(mount)
    mount.stuck = frozenset({"grep"})
    found = await fs.grep("hay", authority=SYSTEM)
    await asyncio.sleep(0.2)
    print(f"- a grep that runs long over a mount that is well again: {kinds(found)}, marked={marked(fs)}")
    await asyncio.wait_for(fs.close(), 20)


async def two_searches_in_a_line() -> None:
    print("\n## M1: two searches in one line of 30 s; `/live` takes 1.5 s, `/m` is dead, its timeout is 40 s\n")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), mount_timeout=40.0)
    live, dead = Mounted(grep_takes=1.5), Mounted(LATE)
    await fs.add_mount(live, "/live", authority=SYSTEM)
    assert (await fs.write(path="/live/a.md", content="hay\n", authority=SYSTEM)).success
    for _ in range(4):  # each thread of the shell's pool loads its module once, which is not the line's to pay here
        await fs.cli("grep -r hay / ; echo second ; grep -r hay /", limits={"deadline_ms": 60_000}, authority=ADA)
    await fs.add_mount(dead, "/m", authority=SYSTEM)
    for turn in ("the first line", "the same line after the check"):
        run = await fs.cli("grep -r hay / ; echo second ; grep -r hay /", limits={"deadline_ms": 30_000}, authority=ADA)
        out = run.stdout if isinstance(run.stdout, str) else bytes(run.stdout).decode()
        named = [(str(e.source), e.kind.value) for e in run.errors]
        first, _, second = out.partition("second")
        print(f"- {turn}: exit={run.exit_code}, rows before and after `second`: {'/live' in first} and {'/live' in second}")
        print(f"  - stderr: {run.stderr if isinstance(run.stderr, str) else bytes(run.stderr).decode()!r}")
        print(f"  - records={named}, marked={[str(p) for p in fs._late.marks]}")
        if fs._late.checks:
            await asyncio.wait(tuple(fs._late.checks.values()), timeout=60)
    await asyncio.wait_for(fs.close(), 20)


async def a_check_that_is_out() -> None:
    print("\n## A check that is out when the mount goes or the file system closes\n")
    for how in ("close", "remove_mount", "update_mount"):
        mount = Mounted(LATE)
        fs = await made(mount, 1.0)
        await fs.grep("hay", authority=SYSTEM)
        await asyncio.sleep(0)
        out = tuple(fs._late.checks.values())
        if how == "close":
            await asyncio.wait_for(fs.close(), 20)
        elif how == "remove_mount":
            await fs.remove_mount("/m", authority=SYSTEM)
        else:
            await fs.update_mount("/m", timeout=2.0, authority=SYSTEM)
        await asyncio.sleep(0.1)
        print(f"- {how}: checks out before={len(out)}, cancelled={[c.cancelled() for c in out]}, late calls left={len(fs._late.tasks)}, marks={len(fs._late.marks)}")
        if how != "close":
            await asyncio.wait_for(fs.close(), 20)


class NoStat(BindableStorage):
    """A storage that declares no `stat` and never answers a `grep`."""

    def capabilities(self) -> frozenset[str]:
        return super().capabilities() - {"stat"}

    async def grep(self, **_kw: Any) -> Any:
        await asyncio.Event().wait()


async def main() -> None:
    print("# What the first review found, on the amended trial")
    await long_calls_of_a_live_mount()
    await cut_calls_of_a_dead_mount()
    await a_mark_that_is_due()
    await two_searches_in_a_line()
    await a_check_that_is_out()
    print("\n## A storage that declares no `stat`\n")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), mount_timeout=0.5)
    await fs.add_mount(NoStat(), "/m", authority=SYSTEM)
    for _ in range(2):
        found = await fs.grep("hay", authority=SYSTEM)
        print(f"- grep: {kinds(found)}, marked={marked(fs)}, checks out={len(fs._late.checks)}")
    await asyncio.wait_for(fs.close(), 20)


asyncio.run(main())
