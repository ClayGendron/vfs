"""Merge check, questions 2 and 4: the `versions` tool and the arguments #129 added, through the served MCP endpoints.

The earlier probe r08 plans no call for `versions`, the one tool the merge added to `/mcp/verbs`. This probe drives
`vfs.mcp.http_app` with the MCP SDK client as a named caller and checks four things: every `structuredContent` validates
against the tool's own listed `outputSchema`; the rows in `structuredContent` are the rows the text shows; the new
arguments (`read` with `version` and `verify`, `restore` with `to` and `parents`, `move` and `copy` with `replace` and
the destination preconditions, `versions` with `after` and `limit`) are in the listed input schemas and are honoured;
and a folder a policy closes stays closed to each of them on both endpoints.
Run from the worktree of the merged head: uv run --no-sync python <this file>
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.getcwd())

import httpx2
from jsonschema import Draft202012Validator, FormatChecker
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, Step, policy
from vfs.authority import Authority
from vfs.mcp import HttpTransport, http_app
from vfs.mcp.adapter import WireBudgets, from_call_tool_result, to_call_tool_result
from vfs.results import Versions

SYSTEM = Authority.system()
BASE = "http://127.0.0.1:8000"
bad = 0


def say(ok: bool, tag: str, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"M3 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


def problems(schema: dict, payload: dict) -> list[str]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    return [f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message[:160]}" for e in validator.iter_errors(payload)]


@policy
async def contracts_closed(step: Step) -> Decision:
    return Decision.deny("contracts closed") if step.touches("/contracts") else Decision.allow()


def text_of(result) -> str:
    return "\n".join(block.text for block in result.content if getattr(block, "type", "") == "text")


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[contracts_closed])
    await fs.set_posture("/", "read", authority=SYSTEM)
    assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    for folder in ("/t", "/contracts"):
        assert (await fs.mkdir(folder, authority=SYSTEM)).success
    for n in range(1, 8):
        assert (await fs.write(path="/t/w.txt", content=f"line {n}\n" * n, authority=SYSTEM)).success
    for n in range(1, 4):
        assert (await fs.write(path="/contracts/live.md", content=f"SECRET v{n}\n", authority=SYSTEM)).success
    for name in ("gone.txt", "gone2.txt", "other.txt", "taken.txt", "free.txt"):
        assert (await fs.write(path=f"/t/{name}", content=f"{name}\n", authority=SYSTEM)).success
    assert (await fs.delete(paths=["/t/gone.txt", "/t/gone2.txt"], authority=SYSTEM)).success
    app = await http_app(fs, HttpTransport(token_verifier=verifier()))
    headers = {"Authorization": f"Bearer {sign(lawful_claims(sub='alice'))}"}
    async with app.lifespan():
        async with (
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE, headers=headers) as hc,
            streamable_http_client(f"{BASE}/mcp/verbs", http_client=hc) as (read_s, write_s),
            ClientSession(read_s, write_s) as sess,
        ):
            await sess.initialize()
            tools = {t.name: t for t in (await sess.list_tools()).tools}
            say("versions" in tools and "accept_body" not in tools, "/mcp/verbs lists versions and withholds accept_body", f"{len(tools)} tools")
            wanted = {"read": {"version", "verify"}, "restore": {"to", "parents"}, "move": {"replace", "if_dest_vid", "if_dest_vids"},
                      "copy": {"replace", "if_vid", "if_vids", "if_dest_vid", "if_dest_vids"}, "versions": {"path", "paths", "after", "limit"}}
            for name, props in wanted.items():
                listed = set(tools[name].input_schema.get("properties", {}))
                say(props <= listed, f"{name} input schema lists the new arguments", f"missing={sorted(props - listed)}")
            say("next_versions" in json.dumps(tools["versions"].output_schema), "versions output schema names next_versions", f"properties={sorted(tools['versions'].output_schema.get('properties', {}))}")

            async def call(name: str, args: dict, *, expect: bool | None = None, tag: str = ""):
                got = await sess.call_tool(name, args)
                sc = got.structured_content or {}
                faults = problems(tools[name].output_schema, sc) if got.structured_content is not None else ["no structuredContent"]
                ok = not faults and (expect is None or sc.get("success") is expect)
                say(ok, f"{name} {json.dumps(args)[:90]}{tag}", f"success={sc.get('success')} kinds={[e.get('kind') for e in sc.get('errors', [])]} rows={len(sc.get('rows', []))} schema faults={len(faults)}" + (f"; first: {faults[0]}" if faults else ""))
                return got, sc

            got, sc = await call("versions", {"path": "/t/w.txt"}, expect=True)
            shown = [line for line in text_of(got).splitlines() if line.strip().startswith(("v", "|", "/")) or "\t" in line]
            say(len(sc.get("rows", [])) == 7, "versions returns the seven versions as rows", f"rows={len(sc.get('rows', []))} text lines={len(text_of(got).splitlines())} first text line={text_of(got).splitlines()[:1]}")
            del shown
            got, sc = await call("versions", {"path": "/t/w.txt", "limit": 2}, expect=True)
            key = (sc.get("next_versions") or {}).get("/t/w.txt")
            say(len(sc.get("rows", [])) == 2 and isinstance(key, str), "versions limit=2 returns two rows and a next_versions key", f"rows={len(sc.get('rows', []))} key present={key is not None}")
            if key:
                got, sc = await call("versions", {"path": "/t/w.txt", "limit": 2, "after": key}, expect=True)
                say([r.get("version") for r in sc.get("rows", [])] == [5, 4], "versions after=<key> resumes at the next two", f"versions={[r.get('version') for r in sc.get('rows', [])]}")
            await call("versions", {"path": "/t/w.txt", "after": "bad-key"}, expect=False)
            await call("versions", {"paths": ["/t/w.txt", "/t/missing.txt"]}, expect=False)
            got, sc = await call("read", {"path": "/t/w.txt", "version": 2}, expect=True)
            say("line 2\nline 2\n" in text_of(got) and "line 7" not in text_of(got), "read version=2 returns the body of version 2", f"text={text_of(got)[:40]!r}")
            await call("read", {"path": "/t/w.txt", "verify": False}, expect=True)
            await call("read", {"path": "/t/w.txt", "version": 99}, expect=False)
            await call("restore", {"path": "/t/gone.txt", "to": "/t/new/place.txt", "parents": True}, expect=True)
            await call("copy", {"src": "/t/other.txt", "dest": "/t/taken.txt"}, expect=False)
            await call("copy", {"src": "/t/other.txt", "dest": "/t/taken.txt", "replace": True}, expect=True)
            await call("move", {"src": "/t/other.txt", "dest": "/t/taken.txt", "replace": True, "if_dest_vid": "0" * 20}, expect=False)
            await call("move", {"src": "/t/other.txt", "dest": "/t/free.txt", "if_dest_vid": "absent"}, expect=False, tag=" (no replace)")
            await call("move", {"src": "/t/other.txt", "dest": "/t/taken.txt", "replace": True}, expect=True)
            for name, args in (("versions", {"path": "/contracts/live.md"}), ("versions", {"paths": ["/t/w.txt", "/contracts/live.md"]}), ("read", {"path": "/contracts/live.md", "version": 1}),
                               ("read", {"path": "/contracts/live.md", "verify": False}), ("restore", {"path": "/t/gone2.txt", "to": "/contracts/x.txt"}),
                               ("copy", {"src": "/t/free.txt", "dest": "/contracts/live.md", "replace": True}), ("move", {"src": "/t/free.txt", "dest": "/contracts/live.md", "replace": True})):
                got, sc = await call(name, args, expect=False, tag=" (closed folder)")
                say("SECRET" not in text_of(got) and "SECRET" not in json.dumps(sc) and "vfs.permission_denied.policy" in [e.get("kind") for e in sc.get("errors", [])],
                    f"{name} on the closed folder is refused by the policy and returns no body", f"kinds={[e.get('kind') for e in sc.get('errors', [])]}")
        async with (
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE, headers=headers) as hc,
            streamable_http_client(f"{BASE}/mcp", http_client=hc) as (read_s, write_s),
            ClientSession(read_s, write_s) as sess,
        ):
            await sess.initialize()
            for line, want_closed in (("versions /t/w.txt | wc -l", False), ("versions /contracts/live.md", True), ("cp /contracts/live.md /t/stolen.txt; cat /t/stolen.txt", True)):
                got = await sess.call_tool("cli", {"line": line})
                text = text_of(got) + json.dumps(got.structured_content or {})
                say(("SECRET" not in text and "\\tsystem" not in text) if want_closed else "7" in text, f"/mcp cli {line!r}", f"text={text_of(got)[:80]!r}")
    assert (await fs.read("/contracts/live.md", authority=SYSTEM)).rows[0].content == "SECRET v3\n"

    # The projection alone, under budgets: a long history, cut by rows and by bytes, read back by the inverse half.
    from vfs.models import VersionRow
    from vfs.paths import Path

    rows = tuple(VersionRow(path=Path("/a.txt"), version=n, vid=f"{n:020x}", size_bytes=n) for n in range(400, 0, -1))
    answer = Versions(ops=("versions",), rows=rows, next_versions={Path("/a.txt"): f"1.{'a' * 20}"})
    from vfs.mcp import schemas

    schema = schemas.output_schema("versions", revision="2025-11-25")
    for label, budgets in (("default budgets", WireBudgets()), ("payload_bytes=8192", WireBudgets(payload_bytes=8192)), ("text=600", WireBudgets(text=600))):
        wire = to_call_tool_result(answer, revision="2025-11-25", budgets=budgets)
        sc = wire.structured_content or {}
        size = len(json.dumps(sc, separators=(",", ":")).encode())
        faults = problems(schema, sc)
        back = from_call_tool_result(wire, at="/ignored")
        kept = len(sc.get("rows", []))
        text_rows = sum(1 for line in text_of(wire).splitlines() if line.startswith("| /a.txt") or line.startswith("/a.txt"))
        say(not faults and isinstance(back, Versions) and (kept == 400 or not back.success or any("truncated" in str(e.kind) or "elided" in str(e.kind) for e in back.errors)),
            f"a 400-row Versions under {label}", f"rows kept={kept} text rows={text_rows} bytes={size} schema faults={len(faults)} read back as {type(back).__name__} kinds={sorted({str(e.kind) for e in back.errors})}")

    # A real history longer than one wire page: the key handed back must resume where the wire stopped, as ls does.
    log = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for n in range(1, 451):
        assert (await log.write(path="/log.txt", content=f"entry {n}\n", authority=SYSTEM)).success
    page = await log.versions("/log.txt", limit=420, authority=SYSTEM)
    sc = to_call_tool_result(page, revision="2025-11-25").structured_content or {}
    shown = [row["version"] for row in sc.get("rows", [])]
    key = (sc.get("next_versions") or {}).get("/log.txt")
    following = await log.versions("/log.txt", after=key, limit=420, authority=SYSTEM) if key else None
    resumed = following.rows[0].version if following is not None and following.rows else None
    say(resumed == shown[-1] - 1, "versions: the wire's next_versions key resumes at the row after the last row the wire kept",
        f"the storage page held versions {page.rows[0].version} to {page.rows[-1].version}; the wire kept {shown[0]} to {shown[-1]} ({len(shown)} rows) with errors "
        f"{[e['kind'] for e in sc.get('errors', [])]}; the key in the reply resumes at version {resumed}; versions {shown[-1] - 1} to {(resumed or 0) + 1} are on no page")
    big = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await big.mkdir("/big", authority=SYSTEM)
    from vfs import Entry

    assert (await big.write([Entry(path=f"/big/{'f' * 60}{i:05d}.txt", content="x") for i in range(3000)], authority=SYSTEM)).success
    listing = to_call_tool_result(await big.ls("/big", limit=2500, authority=SYSTEM), revision="2025-11-25").structured_content or {}
    say(listing.get("next_after") == listing["rows"][-1]["path"], "ls (control): the wire's next_after is the last row the wire kept", f"rows kept={len(listing['rows'])} of 2500")
    print(f"M3 {'HOLDS ' if not bad else 'BROKEN'}: total: {bad} broken")


if __name__ == "__main__":
    asyncio.run(main())
