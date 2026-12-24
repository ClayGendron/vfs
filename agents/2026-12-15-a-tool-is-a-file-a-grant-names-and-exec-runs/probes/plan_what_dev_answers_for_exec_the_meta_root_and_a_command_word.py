"""What ``dev`` answers today for ``exec``, for the paths beneath ``/.vfs`` and for a command word in a line.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word.py

It drives the public API of ``dev`` as it is, on the default in-memory file system, and prints one
section a question. Nothing is asserted: the output is the finding. The questions are the ones the
plan's section "What the tree holds on dev" answers: what is listed at ``/.vfs``, what a write there
is told, what ``exec`` answers for a tool's path and for a stored script, who a storage that serves
``exec`` admits, what a policy is shown, what a line does with a command word that is no builtin, which
names the tool work is to add are absent, and what a posture and a grant at a tool's path give.
"""

from __future__ import annotations

import asyncio
from typing import Any

import vfs
from vfs import AsyncVirtualFileSystem, Authority, Decision, ExecStep, Principal, policy
from vfs.mcp.schemas import verb_tools
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import Outcome, Rows, Run

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
ANONYMOUS = Authority.anonymous()
REVISION = "2025-06-18"
ABSENT_NAMES = ("tool", "Tool", "ToolError", "ToolContext", "AsyncToolContext", "Credential", "CredentialResolver")
ABSENT_METHODS = ("add_tool", "remove_tool", "add_mcp", "remove_mcp")
SEEN: list[ExecStep] = []


class Runner:
    """A storage that serves ``read`` and ``exec``, and records each ``exec`` it is sent."""

    name = "runner"
    description = "answers exec and keeps what it was sent"

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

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

    async def exec(self, **sent: Any) -> Outcome:
        self.calls.append(sent)
        return Run(ops=("exec",), stdout="ran\n", stderr="", exit_code=0)


@policy
async def watch_exec(step: ExecStep) -> Decision:
    SEEN.append(step)
    return Decision.allow()


def answer(result: Any) -> str:
    """One line for any answer: success, the kinds of its failures, and its rows or its streams."""
    kinds = [str(failure.kind) for failure in getattr(result, "failures", ())]
    parts = [f"success={result.success}"]
    if kinds:
        parts.append(f"kinds={kinds}")
    if isinstance(result, Run):
        parts.append(f"exit_code={result.exit_code}")
        parts.append(f"stdout={result.stdout!r}")
        parts.append(f"stderr={result.stderr!r}")
    else:
        rows = getattr(result, "rows", None)
        if rows is not None:
            parts.append(f"rows={[(str(row.path), row.kind) for row in rows]}")
    return ", ".join(parts)


async def line(fs: AsyncVirtualFileSystem, text: str, who: Authority = ANN) -> None:
    run = await fs.cli(text, cwd="/work", authority=who)
    print(f"- `{text}`: exit_code={run.exit_code}, stdout={run.stdout!r}, stderr={run.stderr!r}")


async def main() -> None:
    fs = AsyncVirtualFileSystem(policies=[watch_exec])
    try:
        print("## The set-up: a directory ann may write, a script with the executable bit, and one deleted file\n")
        made = await fs.mkdir("/work", authority=SYSTEM)
        print(f"- mkdir /work as the system: {answer(made)}")
        granted = await fs.grant("/work", "ann", "read_write", authority=SYSTEM)
        print(f"- grant ann read_write at /work: {answer(granted)}")
        script = await fs.write(path="/work/s.sh", content="echo from the script\n", authority=ANN)
        print(f"- write /work/s.sh as ann: {answer(script)}")
        python = await fs.write(path="/work/s.py", content="print(1)\n", authority=ANN)
        print(f"- write /work/s.py as ann: {answer(python)}")
        marked = await fs.chmod("/work/s.sh", executable=True, authority=ANN)
        print(f"- chmod /work/s.sh executable as ann: {answer(marked)}")
        kept = await fs.write(path="/work/gone.txt", content="x", authority=ANN)
        print(f"- write /work/gone.txt as ann: {answer(kept)}")
        deleted = await fs.delete("/work/gone.txt", authority=ANN)
        print(f"- delete /work/gone.txt as ann: {answer(deleted)}\n")

        print("## What is listed at the root, at `/.vfs` and beneath it\n")
        for who, label in ((SYSTEM, "the system"), (ANN, "ann")):
            for path in ("/", "/.vfs", "/.vfs/trash", "/.vfs/bin", "/.vfs/mcp", "/.vfs/skills", "/.agents"):
                print(f"- ls {path} as {label}: {answer(await fs.ls(path, authority=who))}")
            for path in ("/.vfs", "/.vfs/bin", "/.vfs/bin/word_count", "/.agents"):
                print(f"- stat {path} as {label}: {answer(await fs.stat(path, authority=who))}")
        print()

        print("## What a write beneath `/.vfs` and a write beneath `/.agents` are told, as the system\n")
        for path in ("/.vfs/bin/word_count", "/.vfs/mcp/maps/tools/geocode", "/.agents/tools/word_count/TOOL.md"):
            print(f"- write {path}: {answer(await fs.write(path=path, content='x', authority=SYSTEM))}")
        print()

        print("## What `exec` answers where no storage serves it\n")
        print(f"- exec /.vfs/bin/word_count as ann: {answer(await fs.exec('/.vfs/bin/word_count', authority=ANN))}")
        print(
            f"- exec /.vfs/bin/word_count as the system: {answer(await fs.exec('/.vfs/bin/word_count', authority=SYSTEM))}"
        )
        print(f"- exec /work/s.sh (stored, executable) as ann: {answer(await fs.exec('/work/s.sh', authority=ANN))}")
        print(f"- exec /work/missing as ann: {answer(await fs.exec('/work/missing', authority=ANN))}")
        both = await fs.exec("/work/s.sh", ["a"], arguments={"x": 1}, authority=ANN)
        print(f"- exec with words and an object together: {answer(both)}")
        print(f"- the policy was shown {len(SEEN)} ExecStep(s) for those calls")
        for step in SEEN:
            print(f"  - path={str(step.path)!r}, args={step.args!r}, arguments={step.arguments!r}, tool={step.tool!r}")
        print()

        print("## Who a storage that serves `exec` admits, mounted at `/legacy` with the root posture `none`\n")
        runner = Runner()
        await fs.add_mount(runner, "/legacy", authority=SYSTEM)
        await fs.set_posture("/", "none", authority=SYSTEM)
        SEEN.clear()
        for who, label in ((BOB, "bob, who holds no grant"), (ANONYMOUS, "a caller with no name")):
            run = await fs.exec("/legacy/paint", ["--x", "1"], stdin=b"in", authority=who)
            print(f"- exec /legacy/paint as {label}: {answer(run)}")
        print(
            f"- the storage was sent {len(runner.calls)} call(s); the first: path={str(runner.calls[0]['path'])!r}, "
            f"args={runner.calls[0]['args']!r}, stdin={runner.calls[0]['stdin']!r}, cwd={str(runner.calls[0]['cwd'])!r}"
        )
        print(f"- the policy was shown {len(SEEN)} ExecStep(s)\n")

        print("## What a line does with a command word, as ann in `/work`\n")
        for text in (
            "echo $PATH",
            "type grep; command -v grep; which grep",
            "type word_count",
            "word_count 'two words'",
            "./s.sh",
            "/work/s.sh",
            "bash s.sh",
            "sh s.sh",
            "python3 s.py",
            "PATH=/work:$PATH; s.sh",
            "hash; hash -t grep",
            "help exec | head -n 2",
            "ls -l /work/s.sh",
        ):
            await line(fs, text)
        print()

        print(
            "## Which verbs the list served at `/mcp/verbs` holds for a storage that serves `exec` and for one that does not\n"
        )
        with_exec = [tool.name for tool in verb_tools({"read", "stat", "ls", "exec"}, revision=REVISION)]
        without = [tool.name for tool in verb_tools({"read", "stat", "ls"}, revision=REVISION)]
        print(f"- capabilities read, stat, ls, exec: {with_exec}")
        print(f"- capabilities read, stat, ls: {without}\n")

        print("## Which names of the tool work exist\n")
        print(f"- exported from vfs: {[name for name in ABSENT_NAMES if hasattr(vfs, name)]}")
        print(f"- not exported from vfs: {[name for name in ABSENT_NAMES if not hasattr(vfs, name)]}")
        print(f"- methods the router has: {[name for name in ABSENT_METHODS if hasattr(fs, name)]}")
        print(f"- methods the router lacks: {[name for name in ABSENT_METHODS if not hasattr(fs, name)]}")
        root = fs.mounts()[0].storage
        print(
            f"- the root storage has holds: {hasattr(root, 'holds')}, admits: {hasattr(root, 'admits')}, "
            f"holds_all: {hasattr(root, 'holds_all')}"
        )
        print()

        await rungs_at_a_tools_path()
    finally:
        await fs.close()


async def rungs_at_a_tools_path() -> None:
    """What three callers hold at a tool's path, which has no row, as a posture and a grant are set."""
    print("## What a caller holds at `/.vfs/bin/publish`, a path with no row, on a file system of its own\n")
    fs = AsyncVirtualFileSystem()
    try:
        root = fs.mounts()[0].storage
        tool = Path("/.vfs/bin/publish")

        async def held() -> str:
            shown = []
            for who, label in ((ANN, "ann"), (BOB, "bob"), (ANONYMOUS, "no name")):
                rungs = [
                    level
                    for level in ("list", "read", "contribute", "read_write")
                    if (await root.holds(path=tool, level=level, authority=who)).success
                ]
                shown.append(f"{label}={rungs[-1] if rungs else 'none'}")
            return ", ".join(shown)

        print(f"- on a default file system: {await held()}")
        closed = await fs.set_posture("/", "none", authority=SYSTEM)
        print(f"- after set_posture / none ({answer(closed)}): {await held()}")
        opened = await fs.set_posture("/.vfs/bin", "read", authority=SYSTEM)
        print(f"- after set_posture /.vfs/bin read ({answer(opened)}): {await held()}")
        granted = await fs.grant("/.vfs/bin/publish", "ann", "contribute", authority=SYSTEM)
        print(f"- after grant ann contribute at the tool's path ({answer(granted)}): {await held()}")
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
