"""C5 and the removed request-authority fallback, over a live `serve()` on a local port.

1. Session binding on both endpoints (`/mcp/verbs` and `/mcp`): a session alice opens is refused (404) to bob, to an
   anonymous caller, to a delegated token whose subject is alice but whose actor differs is served (subjects equal,
   actor different, is the documented state), and a DELETE by bob or by no token leaves the session alive.
2. 600 concurrent calls from alice and bob, half on the modern stateless revision and half on a legacy session of
   each caller's own, every call reading both its own file and the other's: HOLDS when every own read succeeds, every
   cross read is refused, and no call fails with "missing request authority".

Run from the pull request worktree: uv run --no-sync python <this file>      (about a minute)
"""

import asyncio
import os
import sys
from collections import Counter

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "probes"))

from c_harness import H, SYSTEM, init, lawful_claims, make_fs, post, rpc, served, sign  # noqa: E402

bad = 0
MODERN = "2026-07-28"
MM = {"io.modelcontextprotocol/protocolVersion": MODERN, "io.modelcontextprotocol/clientCapabilities": {}}


def report(tag: str, ok: bool, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail[:220]}")


def success_of(resp) -> object:
    body = rpc(resp)
    if "result" in body:
        return body["result"].get("structuredContent", {}).get("success", body["result"].get("isError") is False)
    return ("http", resp.status_code, str(body.get("error", body))[:120])


async def main() -> None:
    fs = await make_fs()
    alice = sign(lawful_claims(sub="alice"))
    bob = sign(lawful_claims(sub="bob"))
    alice_via_agent = sign(lawful_claims(sub="alice", act={"sub": "agent-7", "kind": "service"}))
    async with served(fs, allow_anonymous=True) as (hc, url):
        for endpoint, tool, args in (
            ("/mcp/verbs", "read", {"path": "/both.txt"}),
            ("/mcp", "cli", {"line": "cat /both.txt"}),
        ):
            u = url + endpoint
            sid = await init(hc, u, alice)
            call = {"name": tool, "arguments": args}
            own = await post(hc, u, "tools/call", call, tok=alice, sid=sid)
            report(f"{endpoint}: alice on her session", own.status_code == 200, str(success_of(own)))
            for name, tok in (("bob", bob), ("no token", None)):
                r = await post(hc, u, "tools/call", call, tok=tok, sid=sid)
                report(f"{endpoint}: {name} on alice's session is told it does not exist", r.status_code == 404, f"http={r.status_code}")
            r = await post(hc, u, "tools/call", call, tok=alice_via_agent, sid=sid)
            report(f"{endpoint}: alice's subjects through another actor are served (documented)", r.status_code == 200, f"http={r.status_code} {success_of(r)}")
            for name, tok in (("bob", bob), ("no token", None)):
                h = dict(H)
                h["Mcp-Session-Id"] = sid
                if tok:
                    h["Authorization"] = f"Bearer {tok}"
                d = await hc.delete(u, headers=h)
                after = await post(hc, u, "tools/call", call, tok=alice, sid=sid)
                report(f"{endpoint}: DELETE by {name} leaves alice's session", d.status_code == 404 and after.status_code == 200, f"delete={d.status_code} after={after.status_code}")

        verbs = url + "/mcp/verbs"
        sessions = {"alice": await init(hc, verbs, alice), "bob": await init(hc, verbs, bob)}
        tokens = {"alice": alice, "bob": bob}
        files = {"alice": "/alice.txt", "bob": "/bob.txt"}

        async def one(i: int):
            who = "alice" if i % 2 else "bob"
            other = "bob" if who == "alice" else "alice"
            legacy = (i // 2) % 2 == 0
            results = []
            for path, expect in ((files[who], True), (files[other], False)):
                params = {"name": "read", "arguments": {"path": path}}
                if legacy:
                    r = await post(hc, verbs, "tools/call", params, tok=tokens[who], sid=sessions[who], rid=i)
                else:
                    r = await post(hc, verbs, "tools/call", {**params, "_meta": MM}, tok=tokens[who], pv=MODERN, rid=i,
                                   extra={"Mcp-Method": "tools/call", "Mcp-Name": "read"})
                got = success_of(r)
                results.append("ok" if got is expect else f"WRONG {who} {path} legacy={legacy} got={got}")
            return results

        outs = await asyncio.gather(*(one(i) for i in range(300)))
        flat = Counter(x for pair in outs for x in pair)
        report("600 concurrent reads by two callers, each judged as its own caller", set(flat) == {"ok"}, str(flat.most_common(4)))
    cur = await fs.read("/alice.txt", authority=SYSTEM)
    report("alice's file unchanged", cur.rows[0].content == "ALICE-ONLY", cur.rows[0].content)
    await fs.close()
    print(f"total: {bad} broken")


asyncio.run(main())
