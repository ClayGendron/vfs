"""What `decisions.within(fs)` lets pass beneath an `exec`, and whether removing the kernel from `ctx.inner` restores judging.

Asks: (A) inside `within`, is a policy typed on `ExecStep` asked about a nested `exec` that a stored
script makes, and is a write the nested script makes judged? (B) a write made as a task in a copy of a
context copied inside `within`, as part 3 decision 4's provider makes each verb call: is it judged? (C) the same, with the kernel removed from `ctx.inner` in
the copied context before the write, as part 14's `decisions.outside` would: is it judged?

Run from /home/user/vfs:
    timeout 120 uv run --no-sync python \
      agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14-review/review_what_within_lets_pass_and_what_removing_the_kernel_restores.py
"""

from __future__ import annotations

import asyncio
import contextvars

from vfs import AsyncVirtualFileSystem, Authority, Decision, ExecStep, Principal, WriteStep, decisions, policy
from vfs.decisions import _CTX, CallContext
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
asked: list[str] = []


@policy(name="no_secret_writes")
async def no_secret_writes(step: WriteStep) -> Decision:
    asked.append("write " + str(step.reach))
    if any("secret" in str(p) for p in step.reach):
        return Decision.deny("secret files are frozen")
    return Decision.allow()


@policy(name="no_inner_script")
async def no_inner_script(step: ExecStep) -> Decision:
    asked.append("exec " + str(step.path))
    if str(step.path).endswith("inner.sh"):
        return Decision.deny("inner.sh may not run")
    return Decision.allow()


async def write_as_the_provider_does(fs: AsyncVirtualFileSystem, ctx: contextvars.Context, path: str) -> bool:
    # Part 3 decision 4: each verb is awaited as create_task(coro, context=<the copy taken at the exec>.copy()).
    task = asyncio.get_running_loop().create_task(fs.write(path=path, content="x", authority=ALICE), context=ctx.copy())
    return (await task).success


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[no_secret_writes, no_inner_script])
    await fs.add_mount(InMemoryStorage(), "/w", authority=SYSTEM)
    await fs.write(path="/w/inner.sh", content="echo leaked > /w/secret.txt\n", executable=True, authority=SYSTEM)
    await fs.write(path="/w/outer.sh", content="/w/inner.sh\n", executable=True, authority=SYSTEM)

    asked.clear()
    run = await fs.exec("/w/outer.sh", authority=ALICE)
    st = await fs.stat(path="/w/secret.txt", authority=SYSTEM)
    print("A plain: exit", run.exit_code, "| policy calls", asked, "| secret.txt stored", st.success)

    asked.clear()
    with decisions.within(fs):
        run = await fs.exec("/w/outer.sh", authority=ALICE)
    st = await fs.stat(path="/w/secret.txt", authority=SYSTEM)
    print("A inside within: exit", run.exit_code, "| policy calls", asked, "| secret.txt stored", st.success)

    asked.clear()
    with decisions.within(fs):
        copied = contextvars.copy_context()
    ok = await write_as_the_provider_does(fs, copied, "/w/secret2.txt")
    print("B a context copied inside within, the write made as a task in a copy of it: write success", ok, "| policy calls", asked)

    asked.clear()

    def remove_kernel() -> None:
        ctx = _CTX.get()
        _CTX.set(CallContext(via=ctx.via, consulting=ctx.consulting, inner=ctx.inner - {fs}))

    with decisions.within(fs):
        copied = contextvars.copy_context()
    copied.run(remove_kernel)
    ok = await write_as_the_provider_does(fs, copied, "/w/secret3.txt")
    print("C the same with the kernel removed from inner: write success", ok, "| policy calls", asked)


asyncio.run(main())
