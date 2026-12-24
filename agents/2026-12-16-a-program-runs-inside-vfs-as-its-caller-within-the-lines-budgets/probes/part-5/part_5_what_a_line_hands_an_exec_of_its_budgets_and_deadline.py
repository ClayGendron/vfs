"""What a running line hands a call of `exec` it makes, of its budgets, its deadline and the depth of `exec`.

Run in vfs's environment on the branch, with nothing of wasiverse:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

An async host tool `peek` stands where part 6's word will stand: it reads `active_line_budget()`, the depth of
`exec` and the time left, and prints them. It is called directly, from a line under the file system's budgets, and
from a line that lowers them. A line of three verb calls then shows the `exec` of a tool draws one verb call of
the line. Last, a tool whose own deadline passes shows the status `exec` answers for a deadline. Clock readings
are research only.
"""

from __future__ import annotations

import asyncio
import json

from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
from vfs.deadline import current_exec_depth
from vfs.shell.host import active_line_budget

ANN = Authority.of(Principal("ann"))
SYSTEM = Authority.system()


@tool
async def peek() -> str:
    """Print what a running line hands this call."""
    active = active_line_budget()
    if active is None:
        return json.dumps({"active_line_budget": None, "exec_depth": current_exec_depth()})
    left = active.deadline.remaining()
    return json.dumps(
        {
            "limits": dict(active.limits),
            "fuel": active.fuel,
            "deadline_left_s": None if left is None else round(left, 1),
            "exec_depth": current_exec_depth(),
            "fields": sorted(type(active).__dataclass_fields__),
        },
        sort_keys=True,
    )


@tool(deadline=0.05)
async def slow() -> str:
    """Wait past the tool's own deadline."""
    await asyncio.Future()
    return "never"


async def main() -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 500, "deadline_ms": 20_000, "fuel": 9_000_000_000})
    fs.add_tool(peek)
    fs.add_tool(slow)
    for name in ("peek", "slow"):
        assert (await fs.grant(f"/bin/{name}", "ann", "contribute", authority=SYSTEM)).success
    direct = await fs.exec("/bin/peek", authority=ANN)
    print("direct exec:", direct.exit_code, direct.stdout.strip())
    top = await fs.cli("peek", authority=ANN)
    print("from a line under the file system's budgets:", top.exit_code, top.stdout.strip())
    lowered = await fs.cli("peek", authority=ANN, limits={"verb_calls": 40, "deadline_ms": 5_000, "output_bytes": 4096})
    print("from a line that lowers them:", lowered.exit_code, lowered.stdout.strip())
    for line in ("ls /; ls /; peek > /dev/null; echo reached", "ls /; ls /; ls /; peek > /dev/null; echo reached"):
        r = await fs.cli(line, authority=ANN, limits={"verb_calls": 3})
        print(f"verb_calls 3, {line!r}: exit {r.exit_code}, stdout {r.stdout!r}, stderr {r.stderr.strip()!r}")
    timed = await fs.exec("/bin/slow", authority=ANN)
    kinds = [str(e.kind) for e in timed.errors]
    print("a tool past its own deadline, direct:", timed.exit_code, timed.success, kinds)
    in_line = await fs.cli("slow; echo after $?", authority=ANN)
    print("the same from a line:", in_line.exit_code, repr(in_line.stdout), repr(in_line.stderr.strip()))
    await fs.close()


asyncio.run(main())
