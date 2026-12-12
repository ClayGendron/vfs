"""Held battery over live HTTP: lone surrogates, NUL, deep nesting, wrong-typed and reserved arguments sent to served tools.

Expected: each is a JSON-RPC error or a classified refusal, and both sessions still answer afterwards.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio
from c_harness import *
async def main():
    fs = await make_fs()
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    alice = sign(lawful_claims(sub="alice"))
    async with served(fs) as (hc, url):
        V = url + "/mcp/verbs"; C = url + "/mcp"
        sv = await init(hc, V, alice); sc = await init(hc, C, alice)
        async def rawpost(u, sid, body: bytes):
            h = {**H, "Authorization": f"Bearer {alice}", "Mcp-Session-Id": sid}
            try:
                r = await hc.post(u, content=body, headers=h)
                return brief(r)
            except Exception as e:
                return ("EXC", type(e).__name__, str(e)[:100])
        tests = [
            ("read path surrogate", V, sv, b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"read","arguments":{"path":"/a\\ud800"}}}'),
            ("read unknown param surrogate", V, sv, b'{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"read","arguments":{"path":"/alice.txt","\\ud800":1}}}'),
            ("write content surrogate", V, sv, b'{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"write","arguments":{"path":"/s.txt","content":"x\\ud800y"}}}'),
            ("grep pattern surrogate", V, sv, b'{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"grep","arguments":{"pattern":"\\udfff"}}}'),
            ("tool name surrogate", V, sv, b'{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"\\ud800","arguments":{}}}'),
            ("resource uri surrogate", V, sv, b'{"jsonrpc":"2.0","id":6,"method":"resources/read","params":{"uri":"vfs:///\\ud800"}}'),
            ("cli line surrogate", C, sc, b'{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"cli","arguments":{"line":"echo \\ud800"}}}'),
            ("cli line NUL", C, sc, b'{"jsonrpc":"2.0","id":8,"method":"tools/call","params":{"name":"cli","arguments":{"line":"echo a\\u0000b"}}}'),
            ("after: still alive verbs", V, sv, b'{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"read","arguments":{"path":"/alice.txt"}}}'),
            ("after: still alive cli", C, sc, b'{"jsonrpc":"2.0","id":10,"method":"tools/call","params":{"name":"cli","arguments":{"line":"echo ok"}}}'),
            ("deep nested args", V, sv, b'{"jsonrpc":"2.0","id":11,"method":"tools/call","params":{"name":"read","arguments":{"path":' + b"[" * 3000 + b"]" * 3000 + b'}}}'),
            ("arguments not object", V, sv, b'{"jsonrpc":"2.0","id":12,"method":"tools/call","params":{"name":"read","arguments":[1,2]}}'),
            ("arguments null", V, sv, b'{"jsonrpc":"2.0","id":13,"method":"tools/call","params":{"name":"read","arguments":null}}'),
            ("no arguments", V, sv, b'{"jsonrpc":"2.0","id":14,"method":"tools/call","params":{"name":"read"}}'),
            ("columns hostile", V, sv, b'{"jsonrpc":"2.0","id":15,"method":"tools/call","params":{"name":"read","arguments":{"path":"/alice.txt","columns":["content","id","owner_id","embedding","nope",5]}}}'),
            ("columns internal", V, sv, b'{"jsonrpc":"2.0","id":16,"method":"tools/call","params":{"name":"stat","arguments":{"path":"/alice.txt","columns":["owner_id","id","embedding"]}}}'),
            ("ls limit huge", V, sv, b'{"jsonrpc":"2.0","id":17,"method":"tools/call","params":{"name":"ls","arguments":{"path":"/","limit":99999999999999999999}}}'),
            ("ls limit float", V, sv, b'{"jsonrpc":"2.0","id":18,"method":"tools/call","params":{"name":"ls","arguments":{"path":"/","limit":1.0}}}'),
            ("ls limit bool", V, sv, b'{"jsonrpc":"2.0","id":19,"method":"tools/call","params":{"name":"ls","arguments":{"path":"/","limit":true}}}'),
            ("mkedge provenance system", V, sv, b'{"jsonrpc":"2.0","id":20,"method":"tools/call","params":{"name":"mkedge","arguments":{"source":"/alice.txt","target":"/both.txt","edge_type":"cites","provenance":"system"}}}'),
            ("write request_key", V, sv, b'{"jsonrpc":"2.0","id":21,"method":"tools/call","params":{"name":"write","arguments":{"path":"/k.txt","content":"k","request_key":"rk1"}}}'),
            ("write data b64", V, sv, b'{"jsonrpc":"2.0","id":22,"method":"tools/call","params":{"name":"write","arguments":{"path":"/b.bin","data":"AAEC"}}}'),
            ("write data bad b64", V, sv, b'{"jsonrpc":"2.0","id":23,"method":"tools/call","params":{"name":"write","arguments":{"path":"/b2.bin","data":"!!"}}}'),
            ("write entries w/ owner", V, sv, b'{"jsonrpc":"2.0","id":24,"method":"tools/call","params":{"name":"write","arguments":{"entries":[{"path":"/o.txt","content":"x","owner_id":"bob","kind":"directory"}]}}}'),
            ("glob redos-ish", V, sv, b'{"jsonrpc":"2.0","id":25,"method":"tools/call","params":{"name":"glob","arguments":{"pattern":"' + b"*a" * 200 + b'"}}}'),
            ("grep redos", V, sv, b'{"jsonrpc":"2.0","id":26,"method":"tools/call","params":{"name":"grep","arguments":{"pattern":"(a+)+$","allow_scan":true}}}'),
        ]
        for name, u, sid, body in tests:
            t0 = asyncio.get_event_loop().time()
            res = await rawpost(u, sid, body)
            print(f"{name:32s} {asyncio.get_event_loop().time() - t0:5.2f}s", str(res)[:300])
    await fs.close()
if __name__ == "__main__":
    asyncio.run(main())
