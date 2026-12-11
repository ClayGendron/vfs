"""Shared live-HTTP harness for the correctness probes: starts `vfs.mcp.serve` on a free local port with the test verifier.

Imported by the c*/held* probes in this directory; run those from the pull request worktree with `uv run --no-sync python <probe>`.
"""
import asyncio, sys, os, json, contextlib, socket
sys.path.insert(0, os.getcwd())
import httpx2
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority, Principal, ATTEST_MEMBERS_SCOPE
from vfs.mcp import serve
SYSTEM = Authority.system()

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

def rpc(resp):
    ct = resp.headers.get("content-type", "")
    if "event-stream" in ct:
        for line in resp.text.splitlines():
            if line.startswith("data:") and line[5:].strip():
                return json.loads(line[5:])
        return {"_raw": resp.text}
    try: return resp.json()
    except Exception: return {"_raw": resp.text}

H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json", "MCP-Protocol-Version": "2025-11-25"}
async def post(hc, url, method, params=None, tok=None, sid=None, rid=1, extra=None, pv=None):
    h = dict(H)
    if pv: h["MCP-Protocol-Version"] = pv
    if tok: h["Authorization"] = f"Bearer {tok}"
    if sid: h["Mcp-Session-Id"] = sid
    if extra: h.update(extra)
    body = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None: body["params"] = params
    return await hc.post(url, json=body, headers=h)

async def init(hc, url, tok):
    r = await post(hc, url, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}, tok=tok, rid=0)
    assert r.status_code == 200, (r.status_code, r.text)
    sid = r.headers["mcp-session-id"]
    h = dict(H); h["Authorization"] = f"Bearer {tok}"; h["Mcp-Session-Id"] = sid
    await hc.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h)
    return sid

@contextlib.asynccontextmanager
async def served(fs, **kw):
    port = free_port()
    task = asyncio.create_task(serve(fs, transport="http", token_verifier=verifier(), host="127.0.0.1", port=port, **kw))
    url = f"http://127.0.0.1:{port}"
    async with httpx2.AsyncClient(timeout=20) as hc:
        for _ in range(200):
            if task.done(): task.result()
            try:
                await hc.get(url + "/nope"); break
            except httpx2.ConnectError:
                await asyncio.sleep(0.02)
        try:
            yield hc, url
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

async def make_fs():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.write(path="/alice.txt", content="ALICE-ONLY", authority=SYSTEM)
    await fs.write(path="/bob.txt", content="BOB-ONLY", authority=SYSTEM)
    await fs.write(path="/both.txt", content="BOTH", authority=SYSTEM)
    await fs.grant("/alice.txt", "alice", "read_write", authority=SYSTEM)
    await fs.grant("/bob.txt", "bob", "read", authority=SYSTEM)
    await fs.grant("/both.txt", "alice", "read", authority=SYSTEM)
    await fs.grant("/both.txt", "bob", "read", authority=SYSTEM)
    return fs


def brief(resp):
    j = rpc(resp)
    if "error" in j: return (resp.status_code, "ERR", j["error"].get("code") if isinstance(j["error"], dict) else j["error"], str(j["error"])[:160])
    res = j.get("result", j)
    sc = res.get("structuredContent") if isinstance(res, dict) else None
    if sc is not None:
        return (resp.status_code, "isError=%s" % res.get("isError"), str(sc)[:200])
    return (resp.status_code, str(res)[:220])
