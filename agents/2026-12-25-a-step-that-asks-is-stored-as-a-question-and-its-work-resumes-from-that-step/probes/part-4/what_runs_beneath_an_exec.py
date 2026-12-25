"""Which calls reach `_admit` around an exec, a line, a first-line word and a saved reply, and on which side of the exec's own admission.

Run with: uv run python <this file>. In-memory SQLite; prints verbs in order, never a time. It also asks a policy
about the ten verbs the plan's probe did not run.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, Edge, Principal, base, policy, tool
from vfs.deadline import current_exec_depth
from vfs.results import refused
from vfs.results.execution import run_of
from vfs.steps import STEPS, Step

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
SYS = Authority.system()


async def main() -> None:
    deny: set[str] = set()
    asked: list[str] = []

    @policy
    async def watch(step: Step) -> Decision:
        asked.append(step.verb)
        return Decision.deny("no") if step.verb in deny else Decision.allow()

    @tool
    async def count(text: str) -> str:
        """Count the characters of a text."""
        return str(len(text))

    fs = AsyncVirtualFileSystem(policies=[watch], default_authority=SYS)
    fs.add_tool(count)
    trace: list[str] = []
    real, core = fs._admit, fs._exec_core

    async def admit(op, answer, call, **kw):
        trace.append(f"{op}(depth {current_exec_depth()})")
        return await real(op, answer, call, **kw)

    async def exec_core(path, *a, **kw):
        trace.append(f"<exec {path}")
        try:
            return await core(path, *a, **kw)
        finally:
            trace.append("exec>")

    fs._admit, fs._exec_core = admit, exec_core

    async def no_program(word, *a, **kw):
        trace.append(f"[the program {word.name} starts at depth {current_exec_depth()}]")
        return base.ExecStreams((), run_of(refused("exec")))

    # The program itself is not run: only what is asked before it starts is shown.
    base.run_program = no_program

    def show(title: str, got) -> None:
        print(f"{title}: {' '.join(trace)}")
        trace.clear()

    await fs.mkdir("/w", authority=ANN)
    await fs.write(path="/w/a.txt", content="one two", authority=ANN)
    await fs.write(path="/w/run.sh", content="cat /w/a.txt\n", authority=ANN)
    await fs.write(path="/w/count.sh", content="#!/bin/python3\n", authority=ANN)
    await fs.chmod("/w/run.sh", executable=True, authority=ANN)
    await fs.chmod("/w/count.sh", executable=True, authority=ANN)
    trace.clear()

    show("a tool with an @path argument", await fs.exec("/bin/count", ["--text", "@/w/a.txt"], authority=ANN))
    show("a shipped word", await fs.exec("/bin/true", authority=ANN))
    show("a stored script", await fs.exec("/w/run.sh", authority=ANN))
    show("a script whose first line names a word", await fs.exec("/w/count.sh", authority=ANN))
    show("a line", await fs.cli("cat /w/a.txt; echo x > /w/b.txt; rm /w/b.txt", authority=ANN))
    show("a line that runs a tool", await fs.cli("count --text @/w/a.txt", authority=ANN))

    print("== the ten verbs, a policy denying each")
    e = Edge(source="/w/a.txt", target="/w/run.sh", edge_type="cites")
    calls = {
        "accept_body": lambda a: fs.accept_body("/w/a.txt", authority=a),
        "add_member": lambda a: fs.add_member("group:g", "bob", authority=a),
        "remove_member": lambda a: fs.remove_member("group:g", "bob", authority=a),
        "mkedge": lambda a: fs.mkedge([e], authority=a),
        "traverse": lambda a: fs.traverse("outbound", "/w/a.txt", authority=a),
        "rmedge": lambda a: fs.rmedge(source="/w/a.txt", target="/w/run.sh", edge_type="cites", authority=a),
        "grants": lambda a: fs.grants("/w", authority=a),
        "set_posture": lambda a: fs.set_posture("/w", "read_write", authority=a),
        "restore": lambda a: fs.restore("/w/b.txt", authority=a),
        "destroy": lambda a: fs.destroy("/trash/w/b.txt", authority=a),
    }
    for op, call in calls.items():
        trace.clear()
        asked.clear()
        deny.clear()
        deny.add(op)
        got = await call(ANN)
        kind = "ok" if got.success else str(got.failures[0].kind)
        print(f"{op}: {kind}; asked {asked}; admitted {trace}")
    print("in STEPS:", len(STEPS))
    await fs.close()


asyncio.run(main())
