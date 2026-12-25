"""Every step a line sends to `_admit`, with the place it would have, over the requests a line can make.

Three questions. Does any request call two verbs at the same time? Is any place given to two steps of one line, with
the count of steps let through and without it? How many of the steps of one request change something, and is the
change its last?

Run with: uv run python <this file>. In-memory SQLite. Prints counts, never a time. No program is run.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, base, decisions, policy, tool
from vfs.ops import WRITE_GATED_OPS
from vfs.results import refused
from vfs.results.execution import run_of
from vfs.shell import host as shell_host
from vfs.steps import ExecStep

ANN = Authority.of(Principal("ann"))
Host = shell_host._Host
real_answer, real_init = Host.answer, Host.__init__
VERBS = {
    "read", "stat", "ls", "glob", "grep", "search", "traverse", "versions", "grants", "write", "edit", "delete",
    "move", "copy", "mkdir", "chmod", "grant", "revoke", "mkedge", "rmedge", "exec_streams",
}
entries: list[int] = []
frames: list[list[int]] = []
steps: list[tuple[str, str, int, str]] = []
running = {"now": 0, "most": 0}
serial = {"n": 0}


class Counted:
    def __init__(self, fs) -> None:
        self._inner = fs._inner if isinstance(fs, Counted) else fs

    def __getattr__(self, name):
        member = getattr(self._inner, name)
        if name not in VERBS:
            return member

        async def counted(*a, **kw):
            frames[-1][1] += 1
            frames[-1][2] = 0
            depth = len(frames)
            running["now"] += name != "exec_streams"
            running["most"] = max(running["most"], running["now"])
            try:
                return await member(*a, **kw)
            finally:
                running["now"] -= name != "exec_streams"
                assert len(frames) == depth

        return counted


def init(self, fs, *a, **kw):
    real_init(self, Counted(fs), *a, **kw)


async def answer(self, op, args):
    position = len(entries)
    entries.append(position)
    serial["n"] += 1
    frames.append([position, 0, 0, serial["n"]])
    try:
        return await real_answer(self, op, args)
    finally:
        frames.pop()
        # A finished request is one entry, whatever a script beneath it asked.
        del entries[position + 1 :]


LINES = {
    "every kind of change": "echo a > /w/x; echo b >> /w/x; mkdir /w/d; touch /w/t; cp /w/x /w/d/x; mv /w/t /w/u; "
    "chmod +x /w/u; rm /w/u; sed -i s/a/b/ /w/x; tee /w/y < /w/x; rm -r /w/d",
    "every program that changes": "edit /w/a.txt one ONE; grant /w/a.txt bob read; revoke /w/a.txt bob; "
    "mkedge -t cites /w/a.txt /w/run.sh; rmedge -t cites /w/a.txt /w/run.sh",
    "every program that finds": "grep -r one /w; grep -rc one /w; find /w -name '*.txt'; glob '*.txt' /w; "
    "traverse outbound /w/a.txt; versions /w/a.txt; grants /w/a.txt; skills /w; skills --check /w; ls /w",
    "scripts by path and by bash": "/w/run.sh; bash /w/run.sh; bash /w/run.sh; /w/run.sh | wc -l; echo hi | bash /w/run.sh",
    "a script whose first line names a program": "/w/count.sh x; /w/count.sh x",
    "a tool, with a file for an argument": "count --text @/w/a.txt; count --text hi",
}


async def main() -> None:
    @tool
    async def count(text: str) -> str:
        """Count the characters of a text."""
        return str(len(text))

    @policy
    async def allow(step: ExecStep) -> Decision:
        # Without a policy typed for `exec`, a tool's and a program's own `exec` never reach `_admit`.
        return Decision.allow()

    async def no_program(word, *a, **kw):
        return base.ExecStreams((), run_of(refused("exec")))

    base.run_program = no_program
    Host.answer, Host.__init__ = answer, init
    print("| Line | Steps sent to `_admit` | Most verbs at once | Places | Places with no count of steps | Requests of several changes | Requests with a step after their change |")
    print("|---|---|---|---|---|---|---|")
    shared: dict[str, list[str]] = {}
    for name, line in LINES.items():
        fs = AsyncVirtualFileSystem(policies=[allow])
        fs.add_tool(count)
        await fs.mkdir("/w", authority=ANN)
        await fs.write(path="/w/a.txt", content="one two", authority=ANN)
        await fs.write(path="/w/run.sh", content="cat /w/a.txt; echo x >> /w/log\n", executable=True, authority=ANN)
        await fs.write(path="/w/count.sh", content="#!/bin/python3\n", executable=True, authority=ANN)
        real = fs._admit

        async def admit(op, answer_type, call, **kw):
            if not frames:
                return await real(op, answer_type, call, **kw)
            ctx = decisions.current_context()
            assert not ctx.consulting
            place = ":".join(".".join(map(str, frame[:3])) for frame in frames)
            short = ":".join(".".join(map(str, frame[:2])) for frame in frames)
            steps.append((place, short, frames[-1][3], f"{op} {call.get('path') or ''}".strip()))
            admitted = await real(op, answer_type, call, **kw)
            if admitted.answer is None:
                frames[-1][2] += 1
            return admitted

        fs._admit = admit
        steps.clear()
        entries.clear()
        running.update(now=0, most=0)
        await fs.cli(line, authority=ANN)
        by_request: dict[int, list[str]] = {}
        for _, _, request, what in steps:
            by_request.setdefault(request, []).append(what)
        changes = {r: [w.split()[0] in WRITE_GATED_OPS for w in done] for r, done in by_request.items()}
        several = sum(sum(done) > 1 for done in changes.values())
        after = sum(any(done) and not done[-1] for done in changes.values())
        short = [s for _, s, _, _ in steps]
        shared[name] = [f"{s}: {w}" for _, s, _, w in steps if short.count(s) > 1]
        print(f"| {name} | {len(steps)} | {running['most']} | {len({p for p, _, _, _ in steps})} | {len(set(short))} | {several} | {after} |")
        await fs.close()
    print("\nThe steps that share a place when the steps of a verb call are not counted:\n")
    for name, found in shared.items():
        for one in found:
            print(f"- {name}: {one}")


asyncio.run(main())
