"""Which steps of an exec a policy of the session is typed for, with and without the session's policies in the context.

Run with: uv run python <this file>. In-memory SQLite. The session's policies are a context variable and a patched
`_matching_policies`, as the part would build them. It prints verbs and names, never a time.
"""

import asyncio
from contextvars import ContextVar

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, policy
from vfs.decisions import PolicySet, current_context
from vfs.steps import ExecStep, Step, WriteStep

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
OWN: ContextVar[PolicySet] = ContextVar("own", default=PolicySet())


async def main() -> None:
    asked: list[str] = []

    @policy
    async def of_the_kernel(step: ExecStep) -> Decision:
        asked.append(f"of_the_kernel:{step.verb}")
        return Decision.allow()

    @policy
    async def of_the_session(step: WriteStep) -> Decision:
        asked.append(f"of_the_session:{step.verb}")
        return Decision.deny("no")

    fs = AsyncVirtualFileSystem(policies=[of_the_kernel], default_authority=Authority.system())
    await fs.write(path="/run.sh", content="echo x > /made\n", executable=True, authority=ANN)
    session = await fs.session("s", authority=ANN)
    real = fs._matching_policies

    def matching(op, who):
        if who.is_system or fs in current_context().consulting:
            return ()
        return (*real(op, who), *OWN.get().for_op(op))
    fs._matching_policies = matching

    for title, own in (("bound", PolicySet.from_policies([of_the_session])), ("not bound", PolicySet())):
        asked.clear()
        token = OWN.set(own)
        run = await session.exec("/run.sh")
        OWN.reset(token)
        there = (await fs.stat("/made", authority=ANN)).success
        print(f"the session's policy {title}: asked {asked}; the exit status is {run.exit_code}; "
              f"the script's file is there: {there}")


asyncio.run(main())
