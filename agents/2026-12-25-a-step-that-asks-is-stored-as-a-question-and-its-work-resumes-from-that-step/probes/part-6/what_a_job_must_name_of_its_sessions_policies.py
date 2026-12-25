"""Which verbs start calls of other verbs, what a call back through a second file system finds, and who unpacks a label.

Run with: uv run python <this file>. In-memory SQLite. The session's policies are a context variable and a patched
`_matching_policies`, as the part would build them. It prints verbs, names and kinds, never a time.
"""

import asyncio
from contextvars import ContextVar
from typing import NamedTuple

import vfs.session
from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Decision, Principal, policy, tool
from vfs.call_ids import current_session
from vfs.decisions import PolicySet, current_context
from vfs.steps import WriteStep
from vfs.storage.backends import InMemoryStorage

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
SYS = Authority.system()
OWN: ContextVar[PolicySet] = ContextVar("own", default=PolicySet())


class Six(NamedTuple):
    owner_id: str
    id: str
    turn_id: str | None
    turn_number: int
    write_guard: bool = True
    life: str | None = None


def bind(fs: AsyncVirtualFileSystem) -> None:
    real = fs._matching_policies

    def matching(op, who):
        if who.is_system or fs in current_context().consulting:
            return ()
        return (*real(op, who), *OWN.get().for_op(op))

    fs._matching_policies = matching


@policy
async def no_writes(step: WriteStep) -> Decision:
    return Decision.deny("no")


class Writes:
    """A re-ranker of the host that writes a file as the caller it was made for."""

    fs: AsyncVirtualFileSystem

    async def rerank(self, query, candidates, *, limit):
        await self.fs.write(path="/by_the_reranker", content="x", authority=ANN)
        return candidates


async def of_a_search() -> None:
    stage = Writes()
    fs = AsyncVirtualFileSystem(rerankers=(stage,), default_authority=SYS)
    stage.fs = fs
    await fs.add_mount(InMemoryStorage(name="m"), "/m")
    for path in ("/a.txt", "/m/b.txt"):
        await fs.write(path=path, content="alpha beta\n", authority=ANN)
    bind(fs)
    session = await fs.session("s", authority=ANN)
    own = PolicySet.from_policies([no_writes])
    print("a policy typed for a write is asked about a search:", bool(own.for_op("search")))
    print("a policy typed for a write is asked about an exec:", bool(own.for_op("exec")))
    for title, bound in (("bound", own), ("not bound", PolicySet())):
        token = OWN.set(bound)
        found = await session.search("alpha")
        OWN.reset(token)
        there = (await fs.stat("/by_the_reranker", authority=ANN)).success
        print(f"  a search with the session's policy {title}: answers {found.success}; the re-ranker's file is there: {there}")


async def of_a_call_back() -> None:
    one = AsyncVirtualFileSystem(default_authority=SYS)
    two = AsyncVirtualFileSystem(default_authority=SYS)
    seen: list[tuple[str, bool]] = []

    @tool
    async def back(ctx: AsyncToolContext) -> str:
        seen.append(("in the tool of the second", current_session(one) is not None))
        return "done"

    @tool
    async def over(ctx: AsyncToolContext) -> str:
        seen.append(("in the tool of the first", current_session(one) is not None))
        inner = await two.session("t", authority=ANN)
        await inner.exec("/bin/back")
        return "done"

    one.add_tool(over)
    two.add_tool(back)
    session = await one.session("s", authority=ANN)
    run = await session.exec("/bin/over")
    print("the call answers", run.success)
    for where, found in seen:
        print(f"  {where}, a label of the first file system is found: {found}")


async def of_a_label() -> None:
    fs = AsyncVirtualFileSystem(default_authority=SYS)
    session = await fs.session("s", authority=ANN)
    kept = vfs.session.SessionLabel
    vfs.session.SessionLabel = Six
    try:
        await session.write(path="/x", content="x")
        print("a write under a label of six fields is made")
    except ValueError as error:
        print("a write under a label of six fields raises ValueError:", error)
    finally:
        vfs.session.SessionLabel = kept


async def main() -> None:
    await of_a_search()
    await of_a_call_back()
    await of_a_label()


asyncio.run(main())
