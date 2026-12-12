"""F8 re-review: every structured answer the served tools return validates against the output schema the server advertises.

Part 1 drives `vfs.mcp.http_app` with the MCP SDK client: each of the 22 tools is called with arguments that succeed and
arguments that are refused, and each `structuredContent` is validated against that tool's own listed `outputSchema`.
Part 2 projects answers of every answer class (rows, grep hits, ranking, graph, changes, edge changes, grants, run, maintenance,
outcome) under default, tight and truncating budgets, and validates each against `output_schema(op)`.
Part 3 shows the validation can fail: a payload with a wrong type, and a schema rebuilt from a model with one field changed.
Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio
import base64
import json
import os
import sys

sys.path.insert(0, os.getcwd())

import httpx2
from jsonschema import Draft202012Validator, FormatChecker
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import create_model

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, Entry, InMemoryStorage
from vfs.authority import Authority
from vfs.mcp import HttpTransport, http_app, schemas
from vfs.mcp.adapter import WireBudgets, to_call_tool_result
from vfs.results import ANSWERS, ErrorKind, Maintenance, Outcome, Run, classified, refused
from vfs.results.maintenance import EmbeddingReport, RenderingReport

SYSTEM = Authority.system()
BASE = "http://127.0.0.1:8000"
REV = "2025-11-25"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
bad = 0


def say(ok: bool, tag: str, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"F8 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


def problems(schema: dict, payload: dict) -> list[str]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    return [f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message[:160]}" for e in validator.iter_errors(payload)]


CALLS: dict[str, list[dict]] = {
    "write": [{"path": "/t/w.txt", "content": "one\ntwo\n"}, {"entries": [{"path": "/t/b1.txt", "content": "b"}, {"path": "/nodir/x.txt", "content": "x"}]},
              {"path": "/t/img.png", "data": base64.b64encode(PNG).decode()}, {"path": "/t/w.txt", "content": "x", "if_absent": True}, {"path": "/t/w.txt", "data": "QR=="}],
    "read": [{"path": "/t/w.txt"}, {"paths": ["/t/w.txt", "/missing.txt"]}, {"path": "/t/img.png", "columns": ["path", "data"]}, {"path": "/t/w.txt", "range": [0, 3]}, {"path": "/big/f0001.txt"}],
    "stat": [{"path": "/t/w.txt"}, {"paths": ["/t", "/missing"]}],
    "ls": [{"path": "/t"}, {"path": "/big", "limit": 3}, {"path": "/big"}, {"path": "/missing"}],
    "tree": [{"path": "/"}, {"path": "/", "max_depth": 1, "limit": 2}, {"path": "/missing"}],
    "glob": [{"pattern": "/**/*.txt"}, {"pattern": "/big/*", "limit": 2}, {"pattern": "["}],
    "grep": [{"pattern": "two"}, {"pattern": "line", "output_mode": "count"}, {"pattern": "line", "before_context": 1, "after_context": 1, "max_count": 2}, {"pattern": "("}],
    "search": [{"query": "hello world"}, {"query": "line", "limit": 3}, {"query": ""}],
    "edit": [{"path": "/t/w.txt", "old": "one", "new": "uno"}, {"path": "/t/w.txt", "old": "absent", "new": "x"}, {"path": "/missing.txt", "old": "a", "new": "b"}],
    "chmod": [{"path": "/t/w.txt", "executable": True}, {"path": "/missing.txt", "executable": True}],
    "mkdir": [{"path": "/t/sub/deep", "parents": True}, {"path": "/t/sub"}, {"path": "/x/y/z"}],
    "copy": [{"src": "/t/w.txt", "dest": "/t/copy.txt"}, {"src": "/missing.txt", "dest": "/t/c2.txt"}],
    "move": [{"src": "/t/copy.txt", "dest": "/t/moved.txt"}, {"src": "/missing.txt", "dest": "/t/m2.txt"}],
    "mkedge": [{"source": "/t/w.txt", "target": "/t/moved.txt", "edge_type": "cites"}, {"source": "/missing.txt", "target": "/t/w.txt", "edge_type": "cites"}],
    "traverse": [{"method": "neighbors", "path": "/t/w.txt"}, {"method": "descendants", "path": "/t/w.txt", "depth": 3, "minimal": True}, {"method": "nonsense", "path": "/t/w.txt"}],
    "rmedge": [{"source": "/t/w.txt", "target": "/t/moved.txt", "edge_type": "cites"}, {"source": "/t/w.txt", "target": "/t/moved.txt", "edge_type": "cites"}],
    "grant": [{"path": "/t", "principal": "bob", "level": "read"}, {"path": "/t", "principal": "bob", "level": "nonsense"}],
    "grants": [{"path": "/t"}, {"path": "/"}],
    "revoke": [{"path": "/t", "principal": "bob"}, {"path": "/t", "principal": "nobody"}],
    "delete": [{"path": "/t/moved.txt"}, {"path": "/t", "cascade": False}, {"path": "/missing.txt"}],
    "restore": [{"path": "/t/moved.txt"}, {"path": "/never.txt"}],
}


async def served() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.set_posture("/", "read", authority=SYSTEM)
    for folder in ("/t", "/big"):
        assert (await fs.mkdir(folder, authority=SYSTEM)).success
    wrote = await fs.write([Entry(path=f"/big/f{i:04d}.txt", content=f"hello world line {i}\n" * (1 + i % 400)) for i in range(600)], authority=SYSTEM)
    assert wrote.success, wrote.errors
    assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    app = await http_app(fs, HttpTransport(token_verifier=verifier()))
    headers = {"Authorization": f"Bearer {sign(lawful_claims(sub='alice'))}"}
    async with app.lifespan():
        for endpoint in ("/mcp/verbs", "/mcp"):
            async with (
                httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE, headers=headers) as hc,
                streamable_http_client(f"{BASE}{endpoint}", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                tools = {t.name: t for t in (await sess.list_tools()).tools}
                say(all(t.output_schema for t in tools.values()), f"{endpoint} tools/list", f"{len(tools)} tools, each with an outputSchema")
                if endpoint == "/mcp":
                    plan = {"cli": [{"line": "ls /t"}, {"line": "cat /big/f0599.txt /big/f0598.txt | wc -l"}, {"line": "cat /missing; false"}, {"line": "cat /t/img.png"},
                                    {"line": "echo hi > /t/c.txt && cat /t/c.txt"}, {"line": "grep -rn line /big | head -3"}, {"line": "((("}, {"line": "ls /t", "cwd": "/missing"}]}
                else:
                    plan = CALLS
                    say(set(plan) == set(tools), f"{endpoint} coverage", f"calls planned for {len(set(plan) & set(tools))} of {len(tools)} tools; unplanned={sorted(set(tools) - set(plan))}")
                for name, arg_sets in plan.items():
                    seen_ok = seen_refused = 0
                    faults: list[str] = []
                    for args in arg_sets:
                        got = await sess.call_tool(name, args)
                        sc = got.structured_content
                        if sc is None:
                            faults.append(f"{args}: no structuredContent")
                            continue
                        seen_ok += bool(sc["success"])
                        seen_refused += not sc["success"]
                        faults += [f"{json.dumps(args)[:80]}: {p}" for p in problems(tools[name].output_schema, sc)]
                    one_sided = "" if seen_ok and seen_refused else " (one side only reached)"
                    say(not faults and seen_ok + seen_refused == len(arg_sets), f"{endpoint} {name}",
                        f"{len(arg_sets)} calls, {seen_ok} succeeded, {seen_refused} refused{one_sided}, {len(faults)} schema faults" + (f"; first: {faults[0]}" if faults else ""))


async def projected() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    A = {"authority": SYSTEM}
    for folder in ("/d", "/b"):
        assert (await fs.mkdir(folder, **A)).success
    assert (await fs.write([Entry(path=f"/d/f{i:04d}.txt", content=("héllo wörld 🎉 " * (i % 40 + 1)) + "\n" + "x" * (i * 7 % 3000)) for i in range(800)], **A)).success
    for i in range(12):
        assert (await fs.write(path=f"/b/i{i}.png", data=PNG + bytes([i]) * (10 ** (i % 7)), **A)).success
    out: dict[str, tuple[str, object]] = {}
    out["read many"] = ("read", await fs.read(paths=[f"/d/f{i:04d}.txt" for i in range(0, 800, 2)], **A))
    out["read binary"] = ("read", await fs.read(paths=[f"/b/i{i}.png" for i in range(12)], columns=frozenset({"data", "mime_type", "size_bytes", "source"}), **A))
    out["stat missing"] = ("stat", await fs.stat(paths=[f"/nope/{i}" for i in range(300)], **A))
    out["ls"] = ("ls", await fs.ls("/d", **A))
    out["tree"] = ("tree", await fs.tree("/", **A))
    out["glob"] = ("glob", await fs.glob("/**/*", **A))
    out["grep"] = ("grep", await fs.grep("wörld", **A))
    out["search"] = ("search", await fs.search("héllo", limit=50, **A))
    out["write refused batch"] = ("write", await fs.write([Entry(path=f"/nodir{i}/x.txt", content="x") for i in range(200)], **A))
    out["edit"] = ("edit", await fs.edit("/d/f0001.txt", "héllo", "hallo", **A))
    out["chmod"] = ("chmod", await fs.chmod("/d/f0001.txt", executable=True, **A))
    out["copy"] = ("copy", await fs.copy("/d/f0001.txt", "/d/copy.txt", **A))
    out["move"] = ("move", await fs.move("/d/copy.txt", "/d/moved.txt", **A))
    out["mkdir"] = ("mkdir", await fs.mkdir("/d/sub", **A))
    for i in range(1, 60):
        await fs.mkedge(source="/d/f0001.txt", target=f"/d/f{i + 1:04d}.txt", edge_type="cites", **A)
    out["mkedge"] = ("mkedge", await fs.mkedge(source="/d/f0002.txt", target="/d/f0003.txt", edge_type="cites", **A))
    out["traverse"] = ("traverse", await fs.traverse("neighbors", "/d/f0001.txt", **A))
    out["traverse minimal"] = ("traverse", await fs.traverse("descendants", "/d/f0001.txt", depth=3, minimal=True, **A))
    out["rmedge"] = ("rmedge", await fs.rmedge(source="/d/f0002.txt", target="/d/f0003.txt", edge_type="cites", **A))
    for i in range(120):
        await fs.grant(f"/d/f{i:04d}.txt", f"user-{i}", "read", **A)
    out["grant"] = ("grant", await fs.grant("/d", "bob", "read_write", **A))
    out["grants"] = ("grants", await fs.grants("/d/f0001.txt", **A))
    out["revoke"] = ("revoke", await fs.revoke("/d", "bob", **A))
    out["set_posture"] = ("set_posture", await fs.set_posture("/d", "read", **A))
    out["add_member"] = ("add_member", await fs.add_member("team", "carol", **A))
    out["remove_member"] = ("remove_member", await fs.remove_member("team", "carol", **A))
    out["delete"] = ("delete", await fs.delete("/d/moved.txt", **A))
    out["restore"] = ("restore", await fs.restore("/d/moved.txt", **A))
    await fs.delete("/d/moved.txt", **A)
    out["destroy"] = ("destroy", await fs.destroy("/.vfs/trash/d/moved.txt", **A))
    out["cli"] = ("cli", await fs.cli("cat /d/f00*.txt; ls /zzz; false", **A))
    out["cli binary"] = ("cli", await fs.cli("cat /b/i3.png", **A))
    out["run synthetic"] = ("cli", Run(ops=("cli",), stdout="é" * 100000, stderr="\x1b[31m" + "ü" * 90000, exit_code=255, statuses=tuple((i % 256,) for i in range(5000))))
    out["maintenance synthetic"] = ("rebuild", Maintenance(ops=("rebuild",), embedding=EmbeddingReport(model="m", embedded=3), rendering=RenderingReport()))
    out["refused rows"] = ("read", refused("read", *[classified(ErrorKind.not_found, f"/p{i}", detail="d" * 3000, data={"k": "v" * 3000, "n": i}) for i in range(300)]))
    out["outcome"] = ("holds", Outcome(ops=("holds",), errors=[classified(ErrorKind.internal, detail="x" * 50000)]))
    budgets = (WireBudgets(), WireBudgets(payload_bytes=8192), WireBudgets(payload_bytes=8192, max_errors=1, media_blocks=0, media_block_bytes=0, media_bytes=0),
               WireBudgets(text=200, payload_bytes=20000, max_errors=2), WireBudgets(payload_bytes=100000, media_block_bytes=100))
    reached = set()
    served_ops = {*CALLS, "cli"}
    for label, (op, answer) in out.items():
        reached.add(type(answer).__name__)
        # One schema serves every tool; an op that is no served tool is checked against the same one.
        schema = schemas.output_schema(op if op in served_ops else "read", revision=REV)  # type: ignore[arg-type]
        faults: list[str] = []
        cases = 0
        for budget in budgets:
            for pageable in (False, True):
                reply = to_call_tool_result(answer, revision=REV, budgets=budget, pageable=pageable)  # type: ignore[arg-type]
                cases += 1
                faults += problems(schema, reply.structured_content)
        say(not faults, f"projected {label} ({type(answer).__name__})", f"{cases} budget cases, {len(faults)} schema faults" + (f"; first: {faults[0]}" if faults else ""))
    classes = {cls.__name__ for cls in ANSWERS.values()}
    print(f"F8 NOTE  : answer classes reached {sorted(reached)}; not reached {sorted(classes - reached)}")


def can_fail() -> None:
    schema = schemas.output_schema("read", revision=REV)
    for label, payload in (
        ("success as a string", {"success": "yes", "ops": ["read"], "errors": []}),
        ("row with bytes in data", {"success": True, "ops": ["read"], "errors": [], "rows": [{"path": "/a", "data": "AAAA"}]}),
        ("row with no path", {"success": True, "ops": ["read"], "errors": [], "rows": [{"kind": "file"}]}),
        ("populated naming data", {"success": True, "ops": ["read"], "errors": [], "rows": [{"path": "/a", "populated": ["data"]}]}),
        ("exit_code 256", {"success": True, "ops": ["cli"], "errors": [], "exit_code": 256}),
        ("error with no kind", {"success": False, "ops": ["read"], "errors": [{"message": "m"}]}),
        ("missing errors", {"success": True, "ops": ["read"]}),
    ):
        faults = problems(schema, payload)
        say(bool(faults), f"schema refuses {label}", faults[0] if faults else "ACCEPTED")
    # A field added to an answer class and to a row class must appear in a rebuilt schema.
    answer_models = tuple(dict.fromkeys(ANSWERS.values()))
    extra_answer = create_model("ExtraAnswer", __base__=answer_models[0], probe_total=(int | None, None))
    extra_row = create_model("ExtraRow", __base__=schemas.ROW_TYPES[0], probe_flag=(bool | None, None))
    rebuilt = schemas._build_output_schema((*answer_models, extra_answer), (*schemas.ROW_TYPES, extra_row))
    say("probe_total" in rebuilt["properties"], "derivation follows the answer classes", f"probe_total in properties={'probe_total' in rebuilt['properties']}")
    say("probe_flag" in rebuilt["$defs"]["WireRow"]["properties"], "derivation follows the row classes", f"probe_flag in WireRow={'probe_flag' in rebuilt['$defs']['WireRow']['properties']}")
    say("probe_total" not in schema["properties"], "served schema is built from the real classes only", "probe_total absent from the served schema")


async def main() -> None:
    await served()
    await projected()
    can_fail()
    print(f"F8 {'HOLDS ' if not bad else 'BROKEN'}: total: {bad} broken")


if __name__ == "__main__":
    asyncio.run(main())
