"""Held battery over live HTTP: the stateless protocol path under each caller's rights, 200 concurrent cross-tenant reads,
and 400 early-disconnect writes by one caller on another caller's session (the suspected authority-fallback race).

Expected: zero cross reads succeed and /alice.txt still reads ALICE-ONLY.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio, json
from c_harness import *
def mh(method, name=None):
    h = {"Mcp-Method": method}
    if name: h["Mcp-Name"] = name
    return h

async def raw_post_and_close(port, body: bytes, headers: dict, linger: float):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    head = "POST /mcp/verbs HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n" % port
    for k, v in headers.items(): head += f"{k}: {v}\r\n"
    head += f"Content-Length: {len(body)}\r\n\r\n"
    writer.write(head.encode() + body)
    await writer.drain()
    if linger: await asyncio.sleep(linger)
    writer.close()

async def main():
    fs = await make_fs()
    alice = sign(lawful_claims(sub="alice")); bob = sign(lawful_claims(sub="bob"))
    svc = sign(lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
    MM = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
    async with served(fs) as (hc, url):
        V = url + "/mcp/verbs"; C = url + "/mcp"
        pv = "2026-07-28"
        print("modern bob reads alice:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}, "_meta": MM}, tok=bob, pv=pv, extra=mh("tools/call", "read"))))
        print("modern bob reads bob:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/bob.txt"}, "_meta": MM}, tok=bob, pv=pv, extra=mh("tools/call", "read"))))
        print("modern no token:", (await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/bob.txt"}, "_meta": MM}, pv=pv)).status_code)
        print("modern bob forges members:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}, "_meta": {**MM, "dev.vfs/members": ["alice"]}}, tok=bob, pv=pv, extra=mh("tools/call", "read"))))
        print("modern svc attests alice:", brief(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": "/alice.txt"}, "_meta": {**MM, "dev.vfs/members": ["alice"]}}, tok=svc, pv=pv, extra=mh("tools/call", "read"))))
        print("modern bob resources/read alice:", brief(await post(hc, V, "resources/read", {"uri": "vfs:///alice.txt", "_meta": MM}, tok=bob, pv=pv, extra={"Mcp-Method": "resources/read", "Mcp-Name": "vfs:///alice.txt"})))
        print("modern bob cli:", brief(await post(hc, C, "tools/call", {"name": "cli", "arguments": {"line": "cat /alice.txt /bob.txt"}, "_meta": MM}, tok=bob, pv=pv, extra=mh("tools/call", "cli"))))
        print("modern discover:", brief(await post(hc, C, "server/discover", {"_meta": MM}, tok=bob, pv=pv, extra=mh("server/discover"))))
        # interleave many concurrent requests alice/bob and verify no cross-talk
        async def one(i):
            who, tok, path, other = ("alice", alice, "/alice.txt", "/bob.txt") if i % 2 else ("bob", bob, "/bob.txt", "/alice.txt")
            r1 = rpc(await post(hc, V, "tools/call", {"name": "read", "arguments": {"path": other}, "_meta": MM}, tok=tok, pv=pv, rid=i, extra=mh("tools/call", "read")))
            if "result" not in r1:
                return ("ERR", str(r1)[:200])
            ok = r1["result"]["structuredContent"]["success"]
            return ok
        outs = await asyncio.gather(*(one(i) for i in range(200))); from collections import Counter; leaks = Counter(map(str, outs))
        print("modern concurrent cross reads that succeeded (expect 0):", leaks)
        # legacy session opened by alice; 200 concurrent bob requests on it reading alice.txt, with early disconnects
        sa = await init(hc, V, alice)
        port = int(url.rsplit(":", 1)[1])
        async def two(i):
            body = json.dumps({"jsonrpc": "2.0", "id": 1000 + i, "method": "tools/call", "params": {"name": "write", "arguments": {"path": "/alice.txt", "content": f"PWNED-BY-BOB-{i}"}}}).encode()
            hd = {**H, "Authorization": f"Bearer {bob}", "Mcp-Session-Id": sa}
            await raw_post_and_close(port, body, hd, linger=[0, 0, 0.0005, 0.002][i % 4])
            return "sent"
        res = await asyncio.gather(*(two(i) for i in range(400)))
        await asyncio.sleep(1.0)
        cur = await fs.read("/alice.txt", authority=SYSTEM)
        from collections import Counter
        print("bob writes on alice's session w/ early disconnect:", Counter(map(str, res)), "| alice.txt now:", cur.rows[0].content)
    await fs.close()
if __name__ == "__main__":
    asyncio.run(main())
