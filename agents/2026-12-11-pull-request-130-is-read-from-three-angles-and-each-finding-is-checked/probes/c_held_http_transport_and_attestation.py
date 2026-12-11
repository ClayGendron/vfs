"""Held battery over live HTTP: unauthenticated methods and paths, malformed Authorization headers, sessions,
member attestation forgeries, endpoint separation, withheld developer verbs, Origin and Host checks, batch and 5 MiB bodies.

The session lines are finding C5; every other line is a refusal or the caller's own rights.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio
from c_harness import *

async def main():
    fs = await make_fs()
    alice = sign(lawful_claims(sub="alice")); bob = sign(lawful_claims(sub="bob"))
    svc = sign(lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
    user_scoped = sign(lawful_claims(sub="bob", scope=ATTEST_MEMBERS_SCOPE))
    svc_unscoped = sign(lawful_claims(sub="svc2", kind="service"))
    svc_act = sign(lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE, act={"sub": "x", "kind": "service"}))
    async with served(fs) as (hc, url):
        V = url + "/mcp/verbs"; C = url + "/mcp"
        print("== unauthenticated")
        for u in (V, C, url + "/mcp/", url + "/mcp/verbs/", url + "//mcp", url + "/MCP", url + "/mcp/verbs/x", url + "/"):
            r = await post(hc, u, "tools/list"); print(" POST", u[len(url):], r.status_code)
            r = await hc.get(u, headers={"Accept": "text/event-stream"}); print(" GET ", u[len(url):], r.status_code)
            r = await hc.delete(u); print(" DEL ", u[len(url):], r.status_code)
            r = await hc.options(u); print(" OPT ", u[len(url):], r.status_code)
        for hdr in ("Bearer", "Bearer ", "bearer  " + alice, "Basic " + alice, "Bearer " + alice + " x", "Bearer\t" + alice, "BEARER " + alice, "Bearer " + alice + "é"):
            try:
                r = await hc.post(V, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={**H, "Authorization": hdr.encode("latin-1", "replace")})
                print(" hdr", repr(hdr[:12]), r.status_code)
            except Exception as e: print(" hdr", repr(hdr[:12]), "EXC", type(e).__name__)
        print("== sessions")
        sa = await init(hc, V, alice)
        r = await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}}, tok=alice, sid=sa); print(" alice own:", brief(r))
        r = await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}}, tok=bob, sid=sa); print(" bob on alice's session reads alice.txt:", brief(r))
        r = await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/bob.txt"}}, tok=bob, sid=sa); print(" bob on alice's session reads bob.txt:", brief(r))
        r = await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}}, sid=sa); print(" no token on alice's session:", r.status_code)
        r = await hc.delete(V, headers={**H, "Authorization": f"Bearer {bob}", "Mcp-Session-Id": sa}); print(" bob DELETEs alice's session:", r.status_code)
        r = await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}}, tok=alice, sid=sa); print(" alice after bob's delete:", r.status_code, r.text[:80])
        print("== attestation")
        ss = await init(hc, V, svc); sb = await init(hc, V, bob); su = await init(hc, V, user_scoped); sx = await init(hc, V, svc_unscoped); sact = await init(hc, V, svc_act)
        M = lambda m: {"name": "read", "arguments": {"path": "/alice.txt"}, "_meta": {"dev.vfs/members": m}}
        print(" svc attests [alice]:", brief(await post(hc, V, "tools/call", M(["alice"]), tok=svc, sid=ss)))
        print(" svc attests [alice,bob] alice.txt:", brief(await post(hc, V, "tools/call", M(["alice", "bob"]), tok=svc, sid=ss)))
        print(" svc attests [alice,bob] both.txt:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/both.txt"}, "_meta": {"dev.vfs/members": ["alice", "bob"]}}, tok=svc, sid=ss)))
        print(" svc no meta:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}}, tok=svc, sid=ss)))
        print(" bob (user) forges members [alice]:", brief(await post(hc, V, "tools/call", M(["alice"]), tok=bob, sid=sb)))
        print(" user w/ scope forges:", brief(await post(hc, V, "tools/call", M(["alice"]), tok=user_scoped, sid=su)))
        print(" unscoped svc forges:", brief(await post(hc, V, "tools/call", M(["alice"]), tok=svc_unscoped, sid=sx)))
        print(" delegated svc forges:", brief(await post(hc, V, "tools/call", M(["alice"]), tok=svc_act, sid=sact)))
        for m in (None, [], "alice", ["alice", 5], [["alice"]], ["system"], ["*"], ["group:x"], ["bridge"], ["alice"] * 65, ["anon"], {"0": "alice"}, [""], ["alice", "alice"]):
            print("  members", str(m)[:30], brief(await post(hc, V, "tools/call", M(m), tok=svc, sid=ss)))
        # members in arguments / different placements
        print(" bob puts members in arguments:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt", "_meta": {"dev.vfs/members": ["alice"]}}}, tok=bob, sid=sb)))
        print(" bob puts authority in arguments:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt", "authority": "system"}}, tok=bob, sid=sb)))
        # resources
        print(" bob resources/read alice:", brief(await post(hc, V, "resources/read", {"uri": "vfs:///alice.txt"}, tok=bob, sid=sb)))
        print(" bob resources/read missing:", brief(await post(hc, V, "resources/read", {"uri": "vfs:///nope.txt"}, tok=bob, sid=sb)))
        print(" bob resources/read own:", brief(await post(hc, V, "resources/read", {"uri": "vfs:///bob.txt"}, tok=bob, sid=sb)))
        print(" bob resources/read forged members:", brief(await post(hc, V, "resources/read", {"uri": "vfs:///alice.txt", "_meta": {"dev.vfs/members": ["alice"]}}, tok=bob, sid=sb)))
        print(" svc resources/read attested alice:", brief(await post(hc, V, "resources/read", {"uri": "vfs:///alice.txt", "_meta": {"dev.vfs/members": ["alice"]}}, tok=svc, sid=ss)))
        # cli endpoint
        sc = await init(hc, C, bob)
        print(" bob cli cat alice:", brief(await post(hc, C, "tools/call", {"name": "cli", "arguments": {"line": "cat /alice.txt; ls /; cat /bob.txt"}}, tok=bob, sid=sc)))
        print(" bob cli verbs tool on /mcp:", brief(await post(hc, C, "tools/call", {"name": "read", "arguments": {"path": "/bob.txt"}}, tok=bob, sid=sc)))
        print(" bob cli tool on /mcp/verbs:", brief(await post(hc, V, "tools/call", {"name": "cli", "arguments": {"line": "ls /"}}, tok=bob, sid=sb)))
        # developer ops over wire
        for name, args in [("grant", {"path": "/", "principal": "bob", "level": "read_write"}), ("set_posture", {"path": "/", "posture": "read_write"}), ("add_member", {"group": "group:g", "member": "bob"}), ("destroy", {}), ("exec", {"path": "/bob.txt"}), ("grants", {"path": "/"})]:
            print(" bob", name, brief(await post(hc, V, "tools/call", {"name": name, "arguments": args}, tok=bob, sid=sb)))
        r = await post(hc, V, "tools/list", {}, tok=bob, sid=sb); j = rpc(r); print(" verbs tools:", [t["name"] for t in j["result"]["tools"]])
        # modern stateless protocol path (no session)
        for pv in ("2026-07-28", "2099-01-01", "garbage"):
            r = await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}}, tok=bob, pv=pv); print(" modern pv", pv, "bob reads alice:", brief(r))
            r = await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}}, pv=pv); print(" modern pv", pv, "no token:", r.status_code)
        # host header / origin
        r = await post(hc, V, "tools/list", {}, tok=bob, sid=sb, extra={"Origin": "http://evil.example"}); print(" evil origin:", r.status_code)
        r = await post(hc, V, "tools/list", {}, tok=bob, sid=sb, extra={"Host": "evil.example"}); print(" evil host:", r.status_code)
        # batch json-rpc array
        h = {**H, "Authorization": f"Bearer {bob}", "Mcp-Session-Id": sb}
        r = await hc.post(V, json=[{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}], headers=h); print(" batch array:", r.status_code, r.text[:100])
        # big body
        r = await hc.post(V, content=b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"read","arguments":{"path":"/' + b"a" * (5 * 1024 * 1024) + b'"}}}', headers=h); print(" 5MiB body:", r.status_code, r.text[:100])
    await fs.close()
if __name__ == "__main__":
    asyncio.run(main())
