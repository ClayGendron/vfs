"""The place of an asked step at the stop and on the walk, under the first draft's count and under the one decided.

A walk differs from the first run in four ways that a count can see. The preview has read beneath the step. The record
answers whether a target takes input, and no target that takes none was found to reach its admission behind a pipe. The text of a script that `exec` runs is not read. An `exec` beneath `/bin` or
`/mcp` is always admitted while a job is carried on, and at the first run only where a policy is typed for `exec`.
Each case is run on a fresh store both ways, and the place of the one asked step is taken each time.

A second table holds what a reader sees when a line's question could not be stored, by the kind the answer has.

Run with: uv run python <this file>. In-memory SQLite. Prints places, never a time.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, decisions, policy, tool
from vfs.exceptions import ErrorKind
from vfs.result_errors import classified
from vfs.results.execution import Run, failed_status
from vfs.shell import host as shell_host
from vfs.shell.invocation import Router
from vfs.steps import ExecStep
from vfs.tool_context import AsyncToolContext

ANN = Authority.of(Principal("ann"))
Host = shell_host._Host
real_answer, real_init = Host.answer, Host.__init__
COUNTED = {name for name in vars(Router) if not name.startswith("_")} - {"hop_budget", "keeps_homes"}


class Mode:
    def __init__(self, *, decided: bool, walk: bool) -> None:
        self.decided, self.walk = decided, walk
        self.frames: list[list[int]] = []
        self.found: list[str] = []

    def place(self) -> str:
        return ":".join(".".join(map(str, frame)) for frame in self.frames)


mode: Mode


class Counted:
    def __init__(self, fs) -> None:
        self._inner = fs._inner if isinstance(fs, Counted) else fs

    def __getattr__(self, name):
        member = getattr(self._inner, name)
        if name not in COUNTED:
            return member

        async def counted(*a, **kw):
            if name != "exec_takes_input" or not (mode.decided or mode.walk):
                mode.frames[-1][1] += 1
                mode.frames[-1][2] = 0
            return await member(*a, **kw)

        return counted


def init(self, fs, *a, **kw):
    real_init(self, Counted(fs), *a, **kw)
    self.asked = 0


async def answer(self, op, args):
    self.asked += 1
    mode.frames.append([self.asked, 0, 0])
    try:
        return await real_answer(self, op, args)
    finally:
        mode.frames.pop()


@tool
async def note(ctx: AsyncToolContext) -> str:
    """Write a note."""
    await ctx.write(path="/c/note", content="x")
    return "done"


@tool
async def count(text: str = "") -> str:
    """Count the characters of a text."""
    return str(len(text))


@policy
async def allow(step: ExecStep) -> Decision:
    return Decision.allow()


CASES = {
    "a script that `exec` runs, stopped at its copy": ("exec", "/w/run.sh", "copy"),
    "an `edit`, whose preview reads": ("cli", "cat /w/a; edit /c/old old new", "edit"),
    "`count --help` behind a pipe, asked about for its `exec`": ("cli", "echo hi | count --help", "exec"),
    "a tool with no pipe, stopped at its own write": ("cli", "note", "write"),
    "a script by its path, stopped at its copy": ("cli", "/w/run.sh", "copy"),
    "a script behind a pipe, stopped at its copy": ("cli", "echo hi | /w/run.sh", "copy"),
    "a script by `bash`, stopped at its copy": ("cli", "bash /w/run.sh", "copy"),
}


async def place_of(kind: str, what: str, asked: str, *, decided: bool, walk: bool) -> str:
    global mode
    fs = AsyncVirtualFileSystem()
    fs.add_tool(note)
    fs.add_tool(count)
    for path, text, runs in (
        ("/w/a", "one\n", False),
        ("/c/old", "old\n", False),
        ("/w/run.sh", "echo in; cp /w/a /c/a\n", True),
    ):
        await fs.write(path=path, content=text, executable=runs, parents=True, authority=ANN)
    mode = Mode(decided=decided, walk=walk)
    real_admit, real_matching = fs._admit, fs._matching_policies

    def matching(op, who):
        return (allow,) if op == "exec" and (decided or walk or asked == "exec") else real_matching(op, who)

    async def admit(op, answer_type, call, **kw):
        if op == asked and mode.frames and not mode.found:
            at_head = mode.place()
            if not walk and asked == "edit":
                # Only this case makes the preview's reads, so that each case shows one cause.
                with decisions.within(fs):
                    await fs.stat("/w/a", authority=ANN)
                    await fs.read("/w/a", authority=ANN)
            mode.found.append(at_head if decided or walk else mode.place())
        admitted = await real_admit(op, answer_type, call, **kw)
        inside = fs in decisions.current_context().inner
        if admitted.answer is None and mode.frames and not (decided and inside):
            mode.frames[-1][2] += 1
        return admitted

    fs._admit, fs._matching_policies = admit, matching
    if kind == "exec":
        # The group in front: the call's own admission is before it, and the read of the script is counted in it.
        real_load = shell_host.read_stored_script
        real_run = shell_host.run_script_streams

        async def load(*a, **kw):
            mode.frames.append([0, 1, 0])
            loaded = await real_load(*a, **kw)
            if walk:
                mode.frames[0][2] = 0
            return loaded

        async def begin(*a, **kw):
            if decided:
                mode.frames.pop()
            return await real_run(*a, **kw)

        shell_host.read_stored_script, shell_host.run_script_streams = load, begin
        try:
            await fs.exec(what, authority=ANN)
        finally:
            shell_host.read_stored_script, shell_host.run_script_streams = real_load, real_run
    else:
        await fs.cli(what, authority=ANN)
    await fs.close()
    return mode.found[0] if mode.found else "not asked"


async def main() -> None:
    Host.answer, Host.__init__ = answer, init
    print("| Case | First draft: at the stop | on the walk | Decided: at the stop | on the walk |")
    print("|---|---|---|---|---|")
    for name, (kind, what, asked) in CASES.items():
        row = [
            await place_of(kind, what, asked, decided=decided, walk=walk)
            for decided in (False, True)
            for walk in (False, True)
        ]
        print(f"| {name} | {' | '.join(row)} |")
    print("\nThe printed fact of a line whose question could not be stored, `retryable` false in each:\n")
    detail = (
        "this call cannot be stopped to wait for an answer: its question could not be stored, so that step was not "
        "done; what ran before it stays done, and the line is not to be run again whole"
    )
    for kind in (ErrorKind.unavailable, ErrorKind.internal, ErrorKind.policy_denied):
        print(
            f"- `{kind.value}`: {str(Run(ops=('cli',), errors=[classified(kind, detail=detail)], exit_code=126)).strip()}"
        )
    print("\nThe status `exec` gives a failure of each kind:\n")
    for kind in (ErrorKind.conflict, ErrorKind.internal, ErrorKind.policy_denied, ErrorKind.timeout):
        run = Run(ops=("exec",), errors=[classified(kind, detail="x")], exit_code=1)
        print(f"- `{kind.value}`: {failed_status(run)}")


asyncio.run(main())
