"""C1: `resources/read` returns a body that a `ReadStep` policy denies to the `read` verb.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio, os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c_harness import SYSTEM, init, post, rpc, served, sign, lawful_claims
from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, ReadStep, policy
from vfs.authority import Authority, Principal
from vfs.mcp.resources import read_resource

ALICE = Authority.of(Principal("alice"))
shown: list[str] = []


@policy
async def no_secret_reads(step: ReadStep) -> Decision:
    shown.append(f"{step.verb}:{[str(p) for p in step.paths]}")
    if step.touches("/secret"):
        return Decision.deny("secret is frozen")
    return Decision.allow()


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[no_secret_reads])
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.mkdir("/secret", authority=SYSTEM)
    await fs.write(path="/secret/key.txt", content="TOP-SECRET", authority=SYSTEM)

    verb = await fs.read("/secret/key.txt", authority=ALICE)
    print("in-process read verb:   success=%s errors=%s" % (verb.success, [str(e.kind) for e in verb.errors]))
    before = len(shown)
    res = await read_resource(fs, "vfs:///secret/key.txt", authority=ALICE)
    print("in-process read_resource: text=%r; policy calls made during it: %d" % (res.contents[0].text, len(shown) - before))

    tok = sign(lawful_claims(sub="alice"))
    async with served(fs) as (hc, url):
        v = url + "/mcp/verbs"
        sid = await init(hc, v, tok)
        tool = rpc(await post(hc, v, "tools/call", {"name": "read", "arguments": {"path": "/secret/key.txt"}}, tok=tok, sid=sid))
        sc = tool["result"]["structuredContent"]
        print("HTTP tools/call read:   success=%s errors=%s" % (sc.get("success"), [e.get("kind") for e in sc.get("errors", [])]))
        wire = rpc(await post(hc, v, "resources/read", {"uri": "vfs:///secret/key.txt"}, tok=tok, sid=sid))
        body = (wire.get("result") or {}).get("contents", [{}])[0].get("text")
        print("HTTP resources/read:    text=%r error=%s" % (body, wire.get("error")))
    await fs.close()
    if not verb.success and res.contents[0].text == "TOP-SECRET" and body == "TOP-SECRET":
        print("C1 REPRODUCED: the read verb is refused by the ReadStep policy, and resources/read returns the same body in-process and over HTTP")
    else:
        print("C1 not reproduced")


asyncio.run(main())
