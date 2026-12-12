"""C4: with one allow-all policy registered, a caller without rights gets a different refusal list than with none.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio
from vfs import AsyncVirtualFileSystem, Decision, Edge, Entry, InMemoryStorage, Step, policy
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
policy_calls = 0


@policy
async def allow_all(step: Step) -> Decision:
    global policy_calls
    policy_calls += 1
    return Decision.allow()


async def refusals(policies: list) -> dict[str, list[tuple[str, str]]]:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.mkdir("/d", authority=SYSTEM)
    rows = [Entry(path="/d/a.txt", content="a", owner_id="alice"), Entry(path="/d/b.txt", content="b", owner_id="bob")]
    await fs.write(rows, authority=SYSTEM)
    out = {}
    edges = [Edge(source="/d/b.txt", target="/d/a.txt", edge_type="x"), Edge(source="/d/a.txt", target="/d/b.txt", edge_type="x")]
    r = await fs.mkedge(edges, authority=BOB)
    out["mkedge, two edges"] = [(str(e.kind), str(e.path)) for e in r.errors]
    r = await fs.copy(copies=[("/d/b.txt", "/d/c1.txt"), ("/d/c1.txt", "/d/c2.txt")], authority=Authority.anonymous())
    out["copy, chained pair, anonymous caller"] = [(str(e.kind), str(e.path)) for e in r.errors]
    await fs.close()
    return out


async def main() -> None:
    without = await refusals([])
    before = policy_calls
    with_policy = await refusals([allow_all])
    differs = False
    for call in without:
        same = without[call] == with_policy[call]
        differs |= not same
        print(f"{call}: no policy -> {len(without[call])} errors {without[call]}")
        print(f"{call}: allow-all -> {len(with_policy[call])} errors {with_policy[call]}")
    print("policy calls made for the refused steps:", policy_calls - before)
    if differs:
        print("C4 REPRODUCED: the refused call's error list differs once any matching policy is registered")
    else:
        print("C4 not reproduced")


asyncio.run(main())
