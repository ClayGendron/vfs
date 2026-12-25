"""What a line does today when a script it is about to run may no longer start: is a machine made for it, and does `||` go on?

Each case changes /w/x.sh after the line has looked the script up and before it is run, which is where a replay stands
when it makes the call again: the lookup came from the journal. The line is `/w/x.sh || echo x > /w/fallback`, and the
same with `bash`. Prints states and counts, no seconds.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, ExecStep, Principal, policy
from vfs.shell import host as shell_host
from vfs.shell import host_components

ALICE, SYSTEM = Authority.of(Principal("alice")), Authority.system()
SCRIPT = "/w/x.sh"


@policy
async def no_scripts(step: ExecStep) -> Decision:
    return Decision.deny("not now")


async def unchanged(fs): ...
async def deleted(fs): await fs.delete(SCRIPT, authority=SYSTEM)
async def bit_removed(fs): await fs.chmod(SCRIPT, executable=False, authority=SYSTEM)
async def right_revoked(fs): await fs.revoke(SCRIPT, "alice", authority=SYSTEM)
async def denied_by_a_policy(fs): fs.add_policy(no_scripts)
async def past_the_source_budget(fs): await fs.write(path=SCRIPT, content="# " + "x" * (2 << 20), authority=SYSTEM)
async def text_changed(fs): await fs.write(path=SCRIPT, content="echo other\n", authority=SYSTEM)
async def first_line_names_a_program(fs):
    await fs.write(path=SCRIPT, content="#!/usr/bin/env python3\nprint(1)\n", authority=SYSTEM)


async def main() -> None:
    made: list[str] = []
    named: list[str] = []
    answers: list[str] = []
    state: dict[str, object] = {}
    real_init = shell_host._Host.__init__
    real_first = AsyncVirtualFileSystem._exec_first_line
    real_invoke = host_components.ExecRunner._invoke

    def init(self, *args, **kwargs):
        made.append("host")
        real_init(self, *args, **kwargs)

    async def first(self, line, script, **kwargs):
        named.append(line.word)
        return await real_first(self, line, script, **kwargs)

    async def invoke(self, *args):
        await state["case"](state["fs"])
        got = await real_invoke(self, *args)
        kind = type(got).__name__.removeprefix("_Exec").lower()
        answers.append(f"{kind} {got.status}, {got.message}" if kind == "refused" else kind)
        return got

    shell_host._Host.__init__ = init
    AsyncVirtualFileSystem._exec_first_line = first
    host_components.ExecRunner._invoke = invoke
    print("| The script before it is run | Run by | The answer of the call | Machines made for the script | Handed to a program | The fallback ran |")
    print("|---|---|---|---|---|---|")
    for case in (unchanged, text_changed, deleted, bit_removed, right_revoked, denied_by_a_policy, past_the_source_budget,
                 first_line_names_a_program):
        for how in ("its path", "bash"):
            fs = AsyncVirtualFileSystem()
            await fs.mkdir("/w", authority=ALICE)
            await fs.write(path=SCRIPT, content="echo ran\n", executable=True, authority=SYSTEM)
            await fs.set_posture(SCRIPT, "none", authority=SYSTEM)
            await fs.grant(SCRIPT, "alice", "read", authority=SYSTEM)
            state.update(case=case, fs=fs)
            made.clear(), named.clear(), answers.clear()
            head = "bash " if how == "bash" else ""
            await fs.cli(f"{head}{SCRIPT} || echo x > /w/fallback", authority=ALICE)
            there = (await fs.stat("/w/fallback", authority=ALICE)).success
            print(f"| {case.__name__} | {how} | {'; '.join(answers)} | {len(made) - 1} | {', '.join(named) or 'no'} | {'yes' if there else 'no'} |")
            await fs.close()


asyncio.run(main())
