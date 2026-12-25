"""Which calls reach ``_admit`` while one saved call is made, and what a lookup that finds, misses or fails tells it.

Run with: uv run python <this file>. In-memory SQLite. The mark is a stand-in for decision 8's: the id of the first call
begun inside the run with no parent. Prints calls, kinds and states, never a time.
"""

import asyncio
from contextvars import ContextVar

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal, base, decisions, policy
from vfs.call_ids import current_call
from vfs.decisions import Decision
from vfs.steps import EditStep, Mutation
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import TransportError
from vfs.storage.request_keys import digest

ANN = Authority.of(Principal("ann"))
SYS = Authority.system()
RUN: ContextVar[dict | None] = ContextVar("run", default=None)
KEY = digest(["vfs.resume.1", "0" * 32])


def watched(fs):
    real, seen = fs._admit, []

    async def admit(op, answer, call, **kw):
        ctx, active, run = decisions.current_context(), current_call(), RUN.get()
        if run is not None and "lone" not in run and active.parent_call_id is None:
            run["lone"] = active.call_id
        got = await real(op, answer, call, **kw)
        if op == "edit":
            with decisions.within(fs):
                await fs.stat("/a.md", authority=ANN)  # stands for a read of the preview
        lone = run is not None and active.call_id == run["lone"] and fs not in ctx.consulting and fs not in ctx.inner
        seen.append((op, "asked by a policy" if fs in ctx.consulting else "inside within" if fs in ctx.inner else "plain",
                     "whole answer" if got.answer is not None else "let through", "the lone call" if lone else "not it"))
        return got

    fs._admit = admit
    return seen


def facts(got):
    return [(str(e.kind), e.message, "retryable", e.retryable, str(e.retry_class)) for e in got.errors]


async def nested(log: bool) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYS, log=log)
    await fs.write(path="/a.md", content="one\n")
    await fs.write(path="/audit.md", content="")

    @policy
    async def notes(step: EditStep) -> Decision:
        await fs.read("/a.md", authority=SYS)
        await fs.write(path="/audit.md", content="asked\n", append=True, authority=SYS)
        return Decision.allow()

    fs.add_policy(notes)
    seen = watched(fs)
    token = RUN.set({})
    print(f"== one edit under a policy that calls the file system, log={log}")
    print("  success:", (await fs.edit("/a.md", "one", "two", authority=ANN)).success)
    RUN.reset(token)
    for row in seen:
        print("  ", *row, sep=" | ")
    await fs.close()


async def lookups() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYS)
    other = InMemoryStorage()
    await fs.add_mount(other, "/other")
    shown = []

    @policy
    async def allows(step: Mutation) -> Decision:
        shown.append([str(p) for p in step.reach])
        return Decision.allow()

    fs.add_policy(allows)
    batch = [Entry(path="/a.md", content="+\n"), Entry(path="/other/b.md", content="+\n")]

    async def send(entries=batch):
        return await fs.write(entries=entries, request_key=KEY, authority=ANN)

    print("== a keyed write over two mounts, the second of which is away as it is written")
    real = other.write

    async def away(**kw):
        raise TransportError("gone")

    other.write = away
    first = await send()
    print("  the first send:", first.success, facts(first), "; shown to the policy:", shown.pop() if shown else None)
    other.write = real

    print("== the same, sent again while a lookup fails")
    lookup = other.lookup_replay

    async def lost(*a, **kw):
        raise TransportError("gone")

    other.lookup_replay = lost
    again = await send()
    print("  a transport that failed:", again.success, facts(again), "; policies asked:", len(shown))
    other.lookup_replay = lookup

    found = fs._mounts[base.ROOT].storage._replays
    stored = found.lookup

    async def down(_prepared):
        raise OSError("the database is away")

    found.lookup = down
    again = await send()
    print("  a database that is away:", again.success, facts(again), "; policies asked:", len(shown))
    found.lookup = stored

    print("== the same, sent again with both lookups answering")
    again = await send()
    print("  the second send:", again.success, facts(again), "; shown to the policy:", shown.pop() if shown else None)
    for path in ("/a.md", "/other/b.md"):
        print(f"  the version of {path}:", (await fs.stat(path, authority=SYS)).one().version)
    changed = await fs.write(entries=[Entry(path="/a.md", content="-\n")], request_key=KEY, authority=ANN)
    print("  other arguments under the key:", changed.success, facts(changed))
    await fs.close()


async def main() -> None:
    await nested(True)
    await nested(False)
    await lookups()


asyncio.run(main())
