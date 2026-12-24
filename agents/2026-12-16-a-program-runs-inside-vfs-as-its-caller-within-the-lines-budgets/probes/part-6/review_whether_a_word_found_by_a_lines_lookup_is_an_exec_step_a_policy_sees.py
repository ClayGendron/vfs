"""Whether a command a line finds on PATH and starts is the same exec step a policy denies for a direct call.

A stored script stands in for a served word, since both reach the kernel by one exec_streams call
after the lookup (spec 5 part 9). Run in the vfs project environment:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It prints statuses and error kinds; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, ExecStep, Principal, policy

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
seen: list[tuple[str, str]] = []


@policy
async def deny_alice_word(step: ExecStep) -> Decision:
    who = str(step.authority.actor)
    seen.append((who, str(step.path)))
    if "alice" in who and str(step.path) == "/work/word":
        return Decision.deny("alice may not run this word")
    return Decision.allow()


async def main() -> None:
    fs = AsyncVirtualFileSystem(policies=[deny_alice_word])
    await fs.write(path="/work/word", content="echo ran\n", executable=True, parents=True, authority=Authority.system())
    await fs.grant("/", "alice", "read_write", authority=Authority.system())
    await fs.grant("/", "bob", "read_write", authority=Authority.system())
    for name, who in (("alice", ALICE), ("bob", BOB)):
        run = await fs.exec("/work/word", authority=who)
        print(f"direct exec as {name}:", run.exit_code, [e.kind.value for e in run.errors], repr(run.stdout))
        run = await fs.cli("PATH=/work:$PATH; word", authority=who)
        print(f"typed in a line as {name}:", run.exit_code, [e.kind.value for e in run.errors], repr(run.stdout))
    print("exec steps the policy saw:", len(seen))
    await fs.close()


asyncio.run(main())
