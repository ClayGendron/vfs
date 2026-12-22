"""What ends a call a program makes to a tool, and whether a stopped run's verb can land after its caller is answered.

The tool is one coroutine that calls vfs's own `write` over SQLite in a file whose commit is held for 2 s. The run
is stopped while that commit is in flight, in three ways: a cancel of the task that awaits wasiverse, wasiverse's own
time limit, and a cancel where the run waits for the tool's task before it ends. Then: how requests are counted and
what a program meets past each limit, what an exception of a tool becomes, and what the largest request and answer are.

Run from the repository root: uv run --no-sync --with wasiverse==0.1.0 python <this file>. It needs `perl` and `js`
in the program store. It prints, and asserts nothing.
"""

from __future__ import annotations

import asyncio
import tempfile
import time
from typing import Any

import aiosqlite
import wasiverse
from sqlalchemy import Engine, event
from wasiverse.tools import tool

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.database import DatabaseStorage

HOLD = BODY_SENT = False
BEGUN = asyncio.Event()
real_commit = aiosqlite.Connection.commit


async def held_commit(self: Any) -> None:
    global BODY_SENT
    if HOLD and BODY_SENT:
        BODY_SENT = False
        BEGUN.set()
        await asyncio.sleep(2)
    await real_commit(self)


@event.listens_for(Engine, "before_cursor_execute")
def note_the_body(connection: Any, cursor: Any, statement: str, *rest: Any) -> None:
    global BODY_SENT
    BODY_SENT = BODY_SENT or statement.startswith("INSERT INTO vfs_content")


aiosqlite.Connection.commit = held_commit
PERL = 'use Host::Tools; $r = eval { Host::Tools->write(path => "/work/new", content => "x") }; print $@ ? $@->kind . " " . $@->message : "ok";'


class Door:
    def __init__(self, fs: AsyncVirtualFileSystem) -> None:
        self.fs, self.tasks, self.answer = fs, set(), None

    async def write(self, path: str, content: str) -> dict:
        """Write one file."""
        self.tasks.add(asyncio.current_task())
        answer = await self.fs.write(path=path, content=content)
        self.answer = answer.success, [str(e.kind) for e in answer.errors]
        return answer.to_payload()

    async def settled(self) -> None:
        """Wait for every tool's task. A cancel met meanwhile is raised once they have ended."""
        kept: asyncio.CancelledError | None = None
        while running := {task for task in self.tasks if not task.done()}:
            try:
                await asyncio.wait(running)
            except asyncio.CancelledError as cancel:
                kept = cancel
        if kept is not None:
            raise kept


async def stopped_in_flight(name: str, *, waits: bool, cancel: bool, timeout_s: float = 30, late: bool = False) -> None:
    global HOLD, BEGUN
    BEGUN = asyncio.Event()
    with tempfile.TemporaryDirectory() as folder:
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/a.db"))
        await fs.mkdir("/work")
        door = Door(fs)

        async def start() -> Any:
            try:
                return await wasiverse.run_async("perl", ["-e", PERL], tools=[tool(door.write)], timeout_s=timeout_s)
            finally:
                if waits:
                    await door.settled()

        HOLD = True
        run = asyncio.ensure_future(start())
        await BEGUN.wait()
        begun = time.monotonic()
        if cancel:
            await asyncio.sleep(0.3)
            run.cancel()
        if late:
            await asyncio.sleep(0.9)
            print("    the run is cancelled as it waits:", run.cancel())
        try:
            done = await run
            answer = f"exit {done.exit_code}, stopped {done.stopped}, printed {done.stdout.decode()!r}"
        except asyncio.CancelledError:
            answer = "cancelled"
        took = time.monotonic() - begun
        HOLD = False
        at_answer = (await fs.stat("/work/new")).success
        await asyncio.sleep(2.3)
        later = (await fs.stat("/work/new")).success
        verdict = "LANDED AFTER THE ANSWER" if later and not at_answer else "the answer was the last word"
        print(
            f"{name}: {answer}; answered {took:.1f} s after the commit began; there {at_answer}, then {later}: {verdict}"
        )
        print(f"    the verb answered {door.answer}")
        await fs.close()


COUNT = """
use Host::Tools;
for (1 .. 5) { my $r = eval { Host::Tools->ask(n => $_) }; print defined $r ? "ok " : $@->kind . " "; }
"""
RAW = """
for (1 .. 5) { my $r = Host::Door::call('{"v":1,"id":1,"op":"call","tool":"ask","args":{"n":1}}'); print $r =~ /"ok":true/ ? "ok " : $r =~ /"kind":"(\\w+)"/, " "; }
"""


async def main() -> None:
    print("## a commit in flight at a stop")
    await stopped_in_flight("no stop                           ", waits=False, cancel=False)
    await stopped_in_flight("a cancel, the tool not waited for ", waits=False, cancel=True)
    await stopped_in_flight("a cancel, the tool waited for     ", waits=True, cancel=True)
    await stopped_in_flight("timeout_s=0.8, not waited for     ", waits=False, cancel=False, timeout_s=0.8)
    await stopped_in_flight("timeout_s=0.8, waited for         ", waits=True, cancel=False, timeout_s=0.8)
    await stopped_in_flight("timeout_s=0.8, then a cancel      ", waits=True, cancel=False, timeout_s=0.8, late=True)

    reached = []

    async def ask(n: int, size: int = 0, fail: str = "", letter: str = "x") -> str:
        """Count."""
        reached.append(n)
        if fail:
            raise RuntimeError(fail)
        return letter * size

    async def run(name: str, word: str, code: str, **kw: Any) -> None:
        reached.clear()
        done = await wasiverse.run_async(word, ["-e", code], tools=[tool(ask)], **kw)
        print(
            f"{name}: {done.stdout.decode().strip()!r} {done.stderr.decode()[:200]!r} exit {done.exit_code}; tool ran {len(reached)}; requests {done.tools.requests}"
        )
        for o in done.tools.outcomes:
            if o.fault or o.outcome not in ("ok", "budget_exceeded"):
                print(f"    {o.outcome}: {o.message!r}, fault {o.fault!r}")

    print("## how requests are counted")
    await run("perl by name, max_tool_requests=4", "perl", COUNT, max_tool_requests=4)
    await run("perl raw frames, max_tool_requests=4", "perl", RAW, max_tool_requests=4)
    js = 'const { tools: t } = require("wasiverse:host"); let s = ""; for (let i = 0; i < 5; i++) { try { t.ask({ n: i }); s += "ok " } catch (e) { s += e.kind + " " } } console.log(s)'
    await run("node by name, max_tool_requests=4", "node", js, max_tool_requests=4)
    await run("perl by name, max_tool_requests=None", "perl", COUNT, max_tool_requests=None)
    await run("perl by name, max_tool_requests=0", "perl", COUNT, max_tool_requests=0)
    await run(
        "node, 3 wrong arguments of 5", "node", js.replace("{ n: i }", '{ n: i < 3 ? "a" : i }'), max_tool_requests=4
    )
    print("## what an exception becomes, and the sizes")
    one = 'const { tools: t } = require("wasiverse:host"); try { console.log(t.ask(%s).length) } catch (e) { console.log(e.kind, e.message) }'
    await run("a tool that raises", "node", one % '{ n: 1, fail: "/srv/secret" }')
    await run("an answer of 16 MiB less 1 KiB", "node", one % f"{{ n: 1, size: {(16 << 20) - 1024} }}")
    await run("an answer of 16 MiB", "node", one % f"{{ n: 1, size: {16 << 20} }}")
    for mib in (4, 8):
        await run(f"{mib} MiB of a two-byte letter", "node", one % f'{{ n: 1, size: {mib << 19}, letter: "\u0436" }}')
        await run(f"{mib} MiB of newlines", "node", one % f'{{ n: 1, size: {mib << 20}, letter: "\\n" }}')
    await run("a request over 1 MiB", "node", one % '{ n: 1, fail: "y".repeat(1 << 20) }')


asyncio.run(main())
