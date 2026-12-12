import asyncio
from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, policy
from vfs.models.edge import Edge
from vfs.paths import Path
from vfs.steps import Step

class TwoFaced(str):
    __slots__ = ()
    def __str__(self) -> str:
        return "/secret.txt"

async def main() -> None:
    @policy(name="closed")
    async def closed(step: Step) -> Decision:
        print("policy reach:", step.reach)
        return Decision.deny("closed") if step.touches("/secret.txt") else Decision.allow()
    fs = AsyncVirtualFileSystem(policies=[closed])
    s = Authority.system()
    for p in ("/secret.txt", "/public.txt", "/pub.txt"):
        assert (await fs.write(path=p, content="x", authority=s)).success
    edge = Edge.model_construct(source=TwoFaced("/public.txt"), target=Path("/pub.txt"), edge_type="ref")
    res = await fs.mkedge([edge], authority=Authority.of(Principal("alice")))
    print(res.success, [ (str.__str__(r.source), str.__str__(r.target)) for r in res.rows], [e.kind for e in res.errors])
asyncio.run(main())
