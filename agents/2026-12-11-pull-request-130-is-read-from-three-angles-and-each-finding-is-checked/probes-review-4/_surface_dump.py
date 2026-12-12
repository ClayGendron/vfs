"""Dump the served surface: tools/list on every revision and both endpoints, and a spread of tool answers."""
import asyncio, json, os, re, sys
sys.path.insert(0, os.getcwd())
import httpx2
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority
from vfs.mcp import HttpTransport, http_app

SYSTEM = Authority.system()
BASE = "http://127.0.0.1:8000"
REVS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28")

def rpc(resp):
    if "event-stream" in resp.headers.get("content-type", ""):
        for line in resp.text.splitlines():
            if line.startswith("data:") and line[5:].strip():
                return json.loads(line[5:])
    try:
        return resp.json()
    except Exception:
        return {"_raw": resp.text[:300], "_status": resp.status_code}

NORM = [(re.compile(r"\b\d+\.\d{20}\b"), "<KEY>"), (re.compile(r"\b[0-9a-f]{32,64}\b"), "<HEX>"),
        (re.compile(r"\d{4}-\d\d-\d\dT[0-9:.]+(\+00:00|Z)?"), "<TS>"), (re.compile(r"\b0[0-9a-z]{25}\b"), "<VID>")]
def norm(s):
    for rx, rep in NORM:
        s = rx.sub(rep, s)
    return s

CALLS_VERBS = [
    ("read", {"path": "/notes/a.md"}), ("read", {"paths": ["/notes/b.md", "/notes/a.md"]}),
    ("stat", {"path": "/notes/a.md"}), ("ls", {"path": "/notes"}), ("ls", {"path": "/notes", "limit": 1}),
    ("glob", {"pattern": "**/*.md"}), ("grep", {"pattern": "alpha"}), ("search", {"query": "alpha"}),
    ("versions", {"paths": ["/notes/b.md", "/notes/a.md"], "limit": 2}),
    ("tree", {"path": "/"}), ("write", {"path": "/notes/c.md", "content": "gamma"}),
    ("edit", {"path": "/notes/c.md", "old": "gamma", "new": "delta"}),
    ("delete", {"path": "/notes/c.md"}), ("read", {"path": "/nope.md"}), ("read", {"path": 5}),
    ("ls", {"path": "/.vfs/trash"}), ("copy", {"source": "/notes/a.md", "destination": "/notes/a2.md"}),
]
CALLS_CLI = ["cat /notes/a.md", "ls /notes", "grep -r alpha /notes", "cat /missing", "echo hi | wc -c", "stat /notes/a.md"]

def meta(rev, params):
    if rev == "2026-07-28":
        params = {**params, "_meta": {"io.modelcontextprotocol/protocolVersion": rev, "io.modelcontextprotocol/clientCapabilities": {}}}
    return params

async def main():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.mkdir("/notes", authority=SYSTEM)
    for i in range(4):
        await fs.write(path="/notes/a.md", content=f"alpha {i}\nline two", authority=SYSTEM)
        await fs.write(path="/notes/b.md", content=f"beta alpha {i}", authority=SYSTEM)
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    app = await http_app(fs, HttpTransport(token_verifier=verifier()))
    headers = {"Authorization": f"Bearer {sign(lawful_claims(sub='alice'))}"}
    async with app.lifespan():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE) as hc:
            for endpoint in ("/mcp", "/mcp/verbs"):
                for rev in REVS:
                    hdr = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", "MCP-Protocol-Version": rev, **headers}
                    if rev != "2026-07-28":
                        init = await hc.post(endpoint, headers=hdr, json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": rev, "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}})
                        r = rpc(init)
                        print("INIT", endpoint, rev, json.dumps(r.get("result", r), sort_keys=True)[:4000])
                        if "mcp-session-id" in init.headers:
                            hdr["Mcp-Session-Id"] = init.headers["mcp-session-id"]
                            await hc.post(endpoint, headers=hdr, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
                    tl = rpc(await hc.post(endpoint, headers={**hdr, "Mcp-Method": "tools/list"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": meta(rev, {})}))
                    print("TOOLS", endpoint, rev, json.dumps(tl, sort_keys=True))
                    calls = CALLS_VERBS if endpoint == "/mcp/verbs" else [("cli", {"line": l}) for l in CALLS_CLI]
                    for n, (name, args) in enumerate(calls):
                        ans = rpc(await hc.post(endpoint, headers={**hdr, "Mcp-Method": "tools/call", "Mcp-Name": name}, json={"jsonrpc": "2.0", "id": 10 + n, "method": "tools/call", "params": meta(rev, {"name": name, "arguments": args})}))
                        print("CALL", endpoint, rev, name, json.dumps(args), norm(json.dumps(ans, sort_keys=True)))
    await fs.close()

asyncio.run(main())
