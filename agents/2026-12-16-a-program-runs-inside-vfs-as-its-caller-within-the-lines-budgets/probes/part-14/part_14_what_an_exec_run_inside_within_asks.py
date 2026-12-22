"""Whether the verbs of a run that `exec` starts are judged when the `exec` is made inside `decisions.within`.

Asks: spec 3's job spec carries an approved step out inside `decisions.within(fs)` (its decision
22), so the policies just asked are not asked again. When that step is an `exec`, are the verbs
the run makes inside it judged? A stored script stands in for a program: its verbs reach the
kernel in the `exec` call's context, as a program's file calls do (part 3, decision 4).

Run from /home/user/vfs:
    timeout 60 uv run --no-sync python \
      agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14/part_14_what_an_exec_run_inside_within_asks.py
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, WriteStep, decisions, policy
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
asked: list[str] = []


@policy(name="no_secret_writes")
async def no_secret_writes(step: WriteStep) -> Decision:
    asked.append(str(step.reach))
    if any("secret" in str(p) for p in step.reach):
        return Decision.deny("secret files are frozen")
    return Decision.allow()


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[no_secret_writes])
    await fs.add_mount(InMemoryStorage(), "/w", authority=SYSTEM)
    await fs.write(path="/w/s.sh", content="echo leaked > /w/secret.txt\n", executable=True, authority=SYSTEM)

    asked.clear()
    run = await fs.exec("/w/s.sh", authority=ALICE)
    st = await fs.stat(path="/w/secret.txt", authority=SYSTEM)
    print("plain exec: exit", run.exit_code, "| stderr", run.stderr.strip()[:120], "| policy calls", len(asked), "| secret.txt stored", st.success)

    asked.clear()
    with decisions.within(fs):
        run = await fs.exec("/w/s.sh", authority=ALICE)
    st = await fs.stat(path="/w/secret.txt", authority=SYSTEM)
    print("exec inside within: exit", run.exit_code, "| stderr", run.stderr.strip()[:120], "| policy calls", len(asked), "| secret.txt stored", st.success)


asyncio.run(main())
