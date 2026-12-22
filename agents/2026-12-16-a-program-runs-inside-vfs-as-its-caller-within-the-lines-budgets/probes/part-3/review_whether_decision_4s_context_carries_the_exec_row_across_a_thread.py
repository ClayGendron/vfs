"""Whether decision 4's context rule makes each provider verb a policy step and a call-log row beneath a real `exec`.

A real `exec` of an async host tool stands in for part 6's `exec` of a word: the tool body makes a provider as
decision 4 says (copy_context at construction; each verb a task made with context=copy), then a plain thread
with its own event loop, as part 2 decision 21's `vfs-programs` pool is, sends the provider's methods to the
file system's loop with `asyncio.run_coroutine_threadsafe`. Run three ways: a direct call, a line that types
the tool, and a session's `exec` with the session's guard as the router. Then a cancel of a sent method while
its verb waits on a slow policy. It also prints what `read` of `/`, `/dev`, `/bin` and `/mcp` answers in data.

Run from the repository root:

    timeout 300 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-3/review_whether_decision_4s_context_carries_the_exec_row_across_a_thread.py

Written by the review of part 3 of spec 6. It counts and prints; it times nothing.
"""

import asyncio
import contextvars
import threading
from typing import Any

from sqlalchemy import select

from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Decision, Principal, Step, policy, tool
from vfs.call_ids import current_call

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
READ_COLUMNS = frozenset({"content", "source", "size_bytes", "version", "content_hash", "updated_at"})
STAT_COLUMNS = frozenset({"path", "kind", "size_bytes", "updated_at"})
MIB = 1 << 20


class Provider:
    """Decision 4 as written: the context is copied once, and each verb runs in a task made with a copy of it."""

    def __init__(self, router: Any, authority: Authority) -> None:
        self.router, self.authority = router, authority
        self._context = contextvars.copy_context()

    async def _verb(self, name: str, *args: Any, **kw: Any) -> Any:
        coro = getattr(self.router, name)(*args, authority=self.authority, **kw)
        return await asyncio.get_running_loop().create_task(coro, context=self._context.copy())

    async def open_read(self, path: str) -> Any:
        return await self._verb("read", path, columns=READ_COLUMNS, range=(0, MIB))

    async def stat_path(self, path: str) -> Any:
        return await self._verb("stat", path, columns=STAT_COLUMNS)


def from_another_thread(main_loop: asyncio.AbstractEventLoop, provider: Provider) -> list[str]:
    """What part 6's call site does: the run's own loop on a plain thread, each provider call hopped to the main loop."""
    out: list[str] = []

    async def run_there() -> None:
        for coro in (provider.open_read("/work/a.txt"), provider.stat_path("/work/a.txt"), provider.open_read("/sys/x")):
            res = await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, main_loop))
            out.append("ok" if res.success else str(res.failures[0].kind))

    t = threading.Thread(target=lambda: asyncio.run(run_there()))
    t.start()
    t.join()
    return out


async def rows_of(fs: AsyncVirtualFileSystem) -> list[dict[str, Any]]:
    store = fs._kernel_store  # noqa: SLF001
    await store.drain()
    calls = store.tables.calls

    async def _read(tx: Any) -> list[dict[str, Any]]:
        return [dict(r) for r in (await tx.execute(select(calls).order_by(calls.c.call_id))).mappings().all()]

    return await store.query(_read)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/a.txt", content="alpha\n", parents=True, authority=SYSTEM)
    seen: list[tuple[str, str | None, str]] = []
    slow = {"on": False}

    @policy
    async def note(step: Step) -> Decision:
        c = current_call()
        seen.append((step.verb, None if c is None else c.parent_call_id, "line" if step.via is not None else "none"))
        if slow["on"] and step.verb == "read":
            await asyncio.sleep(3600)
        return Decision.allow()

    fs.add_policy(note)
    box: dict[str, Any] = {}

    @tool
    async def peek(ctx: AsyncToolContext) -> str:  # noqa: ARG001
        """Stand-in for exec of a word: make the provider here and run it from another thread."""
        main_loop = asyncio.get_running_loop()
        router = box.get("router") or fs
        if callable(router):
            router = router()
        provider = Provider(router, ANN)
        box["exec_call"] = current_call().call_id
        answers = await main_loop.run_in_executor(None, from_another_thread, main_loop, provider)
        return " ".join(answers) + "\n"

    fs.add_tool(peek)

    def report(label: str, rows: list[dict[str, Any]]) -> None:
        exec_id = box["exec_call"]
        child = [(r["verb"], r["session_id"], r["turn_id"]) for r in rows if r["parent_call_id"] == exec_id]
        steps = [s for s in seen if s[0] != "exec"]
        print(f"--- {label}")
        print(f"    exec row present: {any(r['call_id'] == exec_id for r in rows)}; rows beneath it: {child}")
        print(f"    policy steps (verb, parent, via): {steps}; parents equal the exec row: {all(s[1] == exec_id for s in steps)}")

    seen.clear()
    r = await fs.exec("/bin/peek", authority=ANN)
    print("direct exec:", r.exit_code, r.stdout.strip())
    report("a direct exec", await rows_of(fs))

    seen.clear()
    line = await fs.cli("peek", authority=ANN)
    print("line:", line.exit_code, line.stdout.strip())
    report("a line that types the word", await rows_of(fs))

    seen.clear()
    sess = await fs.session("s1", principal="ann")
    await sess.start_turn("t1")
    box["router"] = sess._guard  # noqa: SLF001
    r = await sess.exec("/bin/peek")
    print("session exec:", r.exit_code, r.stdout.strip())
    report("a session's exec, the guard as the router", await rows_of(fs))
    store = fs._kernel_store  # noqa: SLF001
    await store.drain()
    stamps = store.tables.stamps

    async def _stamps(tx: Any) -> list[tuple[Any, ...]]:
        return [(r["path"], r["vid"]) for r in (await tx.execute(select(stamps))).mappings().all()]

    print("    stamps the guard left for the provider's reads:", await store.query(_stamps))
    box.pop("router")

    print("--- a cancel of a sent method while its verb waits on a slow policy")
    provider = Provider(fs, ANN)
    slow["on"] = True
    main_loop = asyncio.get_running_loop()
    state: dict[str, Any] = {}

    def cancel_from_thread() -> None:
        async def run_there() -> None:
            fut = asyncio.run_coroutine_threadsafe(provider.open_read("/work/a.txt"), main_loop)
            state["fut"] = fut
            await asyncio.sleep(0.2)
            fut.cancel()
            try:
                await asyncio.wrap_future(fut)
            except asyncio.CancelledError:
                state["outer"] = "cancelled"

        asyncio.run(run_there())

    before = {t for t in asyncio.all_tasks()}
    await main_loop.run_in_executor(None, cancel_from_thread)
    await asyncio.sleep(0.05)
    left = [t for t in asyncio.all_tasks() if t not in before and not t.done()]
    print("    outer:", state.get("outer"), "; tasks of the verb still running on the main loop:", len(left))
    slow["on"] = False

    print("--- read of the root's directories: the data of wrong_kind")
    for p in ("/", "/dev", "/bin", "/mcp", "/trash", "/work"):
        res = await fs.read(p, columns=READ_COLUMNS, range=(0, MIB), authority=ANN)
        f = res.failures[0] if res.failures else None
        print(f"    {p:7} {None if f is None else f.kind} data={None if f is None else f.data}")
    await fs.close()


asyncio.run(main())
