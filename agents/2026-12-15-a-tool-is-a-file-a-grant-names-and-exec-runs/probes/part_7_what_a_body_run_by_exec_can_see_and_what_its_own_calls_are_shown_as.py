"""What code run by ``exec`` can see of its call on ``dev``, and how a verb it calls is judged and logged.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_7_what_a_body_run_by_exec_can_see_and_what_its_own_calls_are_shown_as.py

It mounts a storage that serves ``exec`` and, from inside that method, reads what the kernel has bound
for the call and calls a verb back on the same file system as the caller. A registered function will
stand where this method stands, so what it can see here is what a context can be built from. Nothing is
asserted: the output is the finding. The questions: is the call's row, its parent and its session bound
where the body runs? Is a verb the body calls judged by the policies, and whose row is its parent? What
does a thread started with a copy of the context see, and what does a blocking wait on the loop from that
thread return? What is left of the hop budget?
"""

from __future__ import annotations

import asyncio
import contextvars
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, Step, policy
from vfs import decisions
from vfs.base import _hop_budget
from vfs.call_ids import current_call, current_session
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import Outcome, Rows, Run

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
SEEN: list[str] = []
NOTES: list[str] = []


def bound(label: str, fs: object) -> None:
    call = current_call()
    context = decisions.current_context()
    NOTES.append(
        f"{label}: call bound={call is not None}, "
        f"parent set={call is not None and call.parent_call_id is not None}, "
        f"session of the call={call.session_id if call else None!r}, "
        f"current_session={current_session(fs)!r}, via={context.via!r}, "
        f"inner holds the file system={fs in context.inner}, hop budget={_hop_budget.get()!r}"
    )


class Runner:
    """A storage that serves ``exec`` and, inside it, calls back on the file system it is mounted in."""

    name = "runner"
    description = "calls back from inside exec"

    def __init__(self) -> None:
        self.fs: AsyncVirtualFileSystem | None = None

    def capabilities(self) -> frozenset[str]:
        return frozenset({"read", "stat", "ls", "tree", "exec"})

    async def read(self, *, path: Path | None = None, **_: Any) -> Rows[Any]:
        return Rows[EntryRow](ops=("read",), rows=[EntryRow(path=path or Path("/"), kind="directory")])

    async def stat(self, *, path: Path | None = None, **_: Any) -> Rows[Any]:
        return await self.read(path=path)

    async def ls(self, **_: Any) -> Rows[Any]:
        return Rows[EntryRow](ops=("ls",), rows=[])

    async def tree(self, **_: Any) -> Rows[Any]:
        return Rows[EntryRow](ops=("tree",), rows=[])

    async def exec(self, *, authority: Authority | None = None, cwd: Path, **_: Any) -> Outcome:
        fs = self.fs
        assert fs is not None
        outer = current_call()
        bound("inside exec, on the loop", fs)
        wrote = await fs.write(path="/work/from-the-body.txt", content="x", authority=authority)
        NOTES.append(f"a write made from the body as the caller: success={wrote.success}")
        inner_rows: list[tuple[bool, bool]] = []

        async def nested() -> None:
            await fs.stat("/work", authority=authority)

        @policy
        async def note_parent(step: Step) -> Decision:
            call = current_call()
            inner_rows.append(
                (call is not None, call is not None and outer is not None and call.parent_call_id == outer.call_id)
            )
            return Decision.allow()

        fs.add_policy(note_parent)
        try:
            await nested()
        finally:
            fs.remove_policy(note_parent)
        NOTES.append(f"a verb called from the body: its row is bound, and its parent is the exec's row: {inner_rows}")

        loop = asyncio.get_running_loop()

        def in_a_thread() -> str:
            bound("inside a thread started with a copy of the context", fs)
            future = asyncio.run_coroutine_threadsafe(fs.stat("/work", authority=authority), loop)
            answer = future.result(timeout=5)
            return f"a blocking wait on the loop from that thread: success={answer.success}"

        context = contextvars.copy_context()
        NOTES.append(await loop.run_in_executor(None, context.run, in_a_thread))

        def in_a_bare_thread() -> None:
            bound("inside a thread started with no copy of the context", fs)

        await loop.run_in_executor(None, in_a_bare_thread)
        return Run(ops=("exec",), stdout=f"cwd={cwd}\n", stderr="", exit_code=0)


@policy
async def watch(step: Step) -> Decision:
    call = current_call()
    SEEN.append(
        f"{step.verb} at {getattr(step, 'path', None)}, via={step.via!r}, parent set={call is not None and call.parent_call_id is not None}"
    )
    return Decision.allow()


async def main() -> None:
    fs = AsyncVirtualFileSystem(policies=[watch])
    runner = Runner()
    runner.fs = fs
    try:
        await fs.mkdir("/work", authority=SYSTEM)
        await fs.grant("/work", "ann", "read_write", authority=SYSTEM)
        await fs.add_mount(runner, "/legacy", authority=SYSTEM)
        SEEN.clear()

        print("## A direct call of `exec` as ann, with `cwd` `/work`\n")
        run = await fs.exec("/legacy/paint", cwd="/work", authority=ANN)
        print(f"- the answer: success={run.success}, exit_code={run.exit_code}, stdout={run.stdout!r}")
        for note in NOTES:
            print(f"- {note}")
        print("- what the policy was shown, in order:")
        for seen in SEEN:
            print(f"  - {seen}")
        print()

        NOTES.clear()
        SEEN.clear()
        print("## The same call through a session of ann's, id `s1`\n")
        session = await fs.session("s1", authority=ANN)
        run = await session.exec("/legacy/paint", cwd="/work")
        print(f"- the answer: success={run.success}, exit_code={run.exit_code}")
        for note in NOTES:
            print(f"- {note}")
        print()

        print("## What a relative path is for a verb, with no directory to resolve it from\n")
        for path in ("from-the-body.txt", "./from-the-body.txt", "work/from-the-body.txt"):
            stat = await fs.stat(path, authority=ANN)
            kinds = [str(failure.kind) for failure in stat.failures]
            print(
                f"- stat `{path}`: success={stat.success}, kinds={kinds}, rows={[str(row.path) for row in stat.rows]}"
            )
        print(f"- `Path('/work') / 'report.md'`: {Path('/work') / 'report.md'}")
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
