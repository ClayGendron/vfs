"""C5: a second caller holding another caller's `Mcp-Session-Id` is served on that session and can end it.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio, os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c_harness import H, init, lawful_claims, make_fs, post, rpc, served, sign


async def main() -> None:
    fs = await make_fs()  # posture none; alice holds /alice.txt, bob holds read on /bob.txt
    alice = sign(lawful_claims(sub="alice"))
    bob = sign(lawful_claims(sub="bob"))
    async with served(fs) as (hc, url):
        v = url + "/mcp/verbs"
        sid = await init(hc, v, alice)
        read = lambda path: {"name": "read", "arguments": {"path": path}}
        own = rpc(await post(hc, v, "tools/call", read("/alice.txt"), tok=alice, sid=sid))
        print("alice on her session reads /alice.txt: success=%s" % own["result"]["structuredContent"]["success"])
        r = await post(hc, v, "tools/call", read("/bob.txt"), tok=bob, sid=sid)
        served_bob = r.status_code == 200 and rpc(r)["result"]["structuredContent"]["success"]
        print("bob's token on alice's session reads /bob.txt: http=%s success=%s" % (r.status_code, served_bob))
        r = await post(hc, v, "tools/call", read("/alice.txt"), tok=bob, sid=sid)
        crossed = rpc(r)["result"]["structuredContent"]["success"]
        print("bob's token on alice's session reads /alice.txt: success=%s (rights follow the token)" % crossed)
        r = await hc.delete(v, headers={**H, "Authorization": f"Bearer {bob}", "Mcp-Session-Id": sid})
        print("bob DELETEs alice's session: http=%s" % r.status_code)
        after = await post(hc, v, "tools/call", read("/alice.txt"), tok=alice, sid=sid)
        print("alice on her session afterwards: http=%s body=%s" % (after.status_code, after.text[:90]))
    await fs.close()
    if served_bob and not crossed and r.status_code == 200 and after.status_code == 404:
        print("C5 REPRODUCED: a session accepts any valid token, and another caller's DELETE ends it; no data crossed")
    else:
        print("C5 not reproduced")


asyncio.run(main())
