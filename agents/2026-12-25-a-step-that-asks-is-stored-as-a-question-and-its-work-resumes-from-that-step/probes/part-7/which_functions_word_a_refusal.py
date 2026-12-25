"""Which of the host's functions gives the words of a refusal, for each kind of command that meets one."""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, policy
from vfs.shell import host_components, invocation, programs, served
from vfs.steps import Step

ALICE = Authority.of(Principal("alice"))
SHUT = {"on": False}


@policy
async def closed(step: Step) -> Decision:
    return Decision.deny("frozen") if SHUT["on"] and step.touches("/shut") else Decision.allow()


async def main() -> None:
    called: list[str] = []

    def spy(module, name, label=None):
        real = getattr(module, name)

        def said(*args, **kwargs):
            called.append(label or name)
            return real(*args, **kwargs)

        setattr(module, name, said)

    log_refusal = host_components.RefusalLog.refusal

    def refusal(self, result, **kwargs):
        got = log_refusal(self, result, **kwargs)
        if got is not None:
            called.append("RefusalLog.refusal")
        return got

    host_components.RefusalLog.refusal = refusal
    for module in (host_components, invocation, programs, served):
        if hasattr(module, "reason"):
            spy(module, "reason")
    spy(served, "_stat_error_message")
    spy(host_components, "lookup_refusal_message")
    spy(host_components, "_exec_refusal_message")
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/shut", authority=ALICE)
    await fs.write(path="/shut/a", content="one\n", executable=True, authority=ALICE)
    fs.add_policy(closed)
    SHUT["on"] = True
    for line in ("cat /shut/a", "rm /shut/a", "/shut/a", "bash /shut/a", "edit /shut/a one two", "grep one /shut/a", "grep -c one /shut/a",
                 "grep -r one /shut", "find /shut -name a", "grep -rc one /shut", "grep one --files-from=/shut/a", "PATH=/shut a"):
        called.clear()
        run = await fs.cli(line, authority=ALICE)
        print(f"- `{line}`: {run.exit_code}, `{run.stderr.strip()}`, worded by {list(dict.fromkeys(called)) or 'none'}")
    await fs.close()


asyncio.run(main())
