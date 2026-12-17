"""How many calls of `exec` one line lowered to a few verb calls makes, and how many of them run at once.

Run in vfs's environment on the branch, with nothing of wasiverse:

    cd /home/user/vfs && timeout 60 uv run --no-sync python <this file>

An async host tool `hold` stands where part 6's word will stand. It counts the calls in flight and the most in
flight at once, waits 0.2 s, and prints the `verb_calls` ceiling `active_line_budget()` hands it, which is
what part 5's `budget_for` would hand a run. Part A: a line lowered to `verb_calls` 10 calls `hold` in a
sequence until the line stops. Part B: the same line starts four `hold` in the background and waits. The
clock readings are research only.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
from vfs.shell.host import active_line_budget

ANN = Authority.of(Principal("ann"))
SYSTEM = Authority.system()
state = {"in_flight": 0, "most": 0, "calls": 0, "ceilings": set()}


@tool
async def hold() -> str:
    """Count this call, wait, and print the ceiling a run would be handed."""
    state["calls"] += 1
    state["in_flight"] += 1
    state["most"] = max(state["most"], state["in_flight"])
    active = active_line_budget()
    state["ceilings"].add(None if active is None else active.limits.get("verb_calls"))
    try:
        await asyncio.sleep(0.2)
    finally:
        state["in_flight"] -= 1
    return "held"


def reset() -> None:
    state.update(in_flight=0, most=0, calls=0, ceilings=set())


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    fs.add_tool(hold)
    assert (await fs.grant("/bin/hold", "ann", "contribute", authority=SYSTEM)).success
    reset()
    line = "; ".join(["hold > /dev/null"] * 30)
    r = await fs.cli(line, authority=ANN, limits={"verb_calls": 10})
    print(f"A: verb_calls 10, thirty `hold` in sequence: exit {r.exit_code}; `exec` calls made {state['calls']}; "
          f"each handed verb_calls {sorted(state['ceilings'], key=str)}; most at once {state['most']}")
    print(f"A:   stderr {r.stderr.strip()!r}")
    reset()
    r = await fs.cli("hold & hold & hold & hold & wait; echo done", authority=ANN, limits={"verb_calls": 100})
    print(f"B: verb_calls 100, four `hold` in the background: exit {r.exit_code}, stdout {r.stdout.strip()!r}; "
          f"`exec` calls made {state['calls']}; most in flight at once {state['most']}")
    print(f"B:   stderr {r.stderr.strip()!r}")
    await fs.close()


asyncio.run(main())
