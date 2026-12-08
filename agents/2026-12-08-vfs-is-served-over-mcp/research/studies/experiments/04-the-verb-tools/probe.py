"""Probe for the verb tools: op sets, capabilities, a schema derived from PARAMS, sizes, wire checks, refusals."""

from __future__ import annotations

import asyncio
import json

import mcp_types
from mcp_types import methods

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.mcp.adapter import PAYLOAD_ERROR_BUDGET, to_call_tool_result
from vfs.models import Entry
from vfs.ops import ALL_OPS, DEVELOPER_OPS, FRONT_METHODS, MANAGEMENT_METHODS, READ_OPS
from vfs.params import PARAMS, param_violation
from vfs.results import ErrorKind, Outcome, classified
from vfs.results.cut import RENDER_CHARACTER_BUDGET

OFFERED = ("read stat ls tree glob grep search traverse write edit mkdir move copy delete restore chmod "
           "mkedge rmedge exec").split()
PAGE_NEVER = {"grant", "revoke", "set_posture", "add_member", "add_mount", "destroy"}
WITHHELD = {"authority", "provenance"}
REVISIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28")

_STR = {"type": "string"}
_ITEMS = {
    "entries": {"type": "object", "properties": {"path": _STR, "content": _STR, "data": _STR,
                "executable": {"type": "boolean"}}, "required": ["path"], "additionalProperties": False},
    "edits": {"type": "object", "properties": {"old": _STR, "new": _STR, "replace_all": {"type": "boolean"}},
              "required": ["old", "new"], "additionalProperties": False},
    "pairs": {"type": "object", "properties": {"src": _STR, "dest": _STR}, "required": ["src", "dest"],
              "additionalProperties": False},
    "edges": {"type": "object", "properties": {"source": _STR, "target": _STR, "edge_type": _STR,
              "weight": {"type": "number"}}, "required": ["source", "target", "edge_type"],
              "additionalProperties": False},
}


def _value(spec):
    kind = str(spec.kind.value if hasattr(spec.kind, "value") else spec.kind)
    if kind in ("path", "str", "vid", "request_key", "bytes"):
        out = {"type": "string"}
    elif kind == "int":
        out = {"type": "integer"}
    elif kind == "bool":
        out = {"type": "boolean"}
    elif kind in ("dict", "str_map"):
        out = {"type": "object"}
    elif kind in ("str_seq", "str_set", "path_seq", "vids"):
        out = {"type": "array", "items": {"type": "string"}}
    elif kind == "range":
        out = {"type": "array", "items": {"type": "integer"}, "minItems": 2}
    elif kind in _ITEMS:
        out = {"type": "array", "items": _ITEMS[kind]}
    else:
        raise AssertionError(kind)
    if spec.choices:
        out["enum"] = sorted(spec.choices)
    doc = spec.doc or ""
    notes = []
    if kind == "bytes":
        notes.append("Base64.")
    if spec.minimum is not None or spec.maximum is not None:
        notes.append(f"From {spec.minimum} to {spec.maximum}.")
    if spec.default is not None:
        notes.append(f"Default {json.dumps(spec.default)}.")
    text = " ".join([doc, *notes]).strip()
    if text:
        out["description"] = text
    return out


def input_schema(op):
    props, required = {}, []
    for spec in PARAMS[op]:
        if spec.name in WITHHELD:
            continue
        props[spec.name] = _value(spec)
        if spec.required:
            required.append(spec.name)
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def section(title):
    print(f"\n== {title}")


async def main():
    section("1. op sets against the page")
    print("ALL_OPS", len(ALL_OPS), sorted(ALL_OPS))
    print("offered not in ALL_OPS:", sorted(set(OFFERED) - ALL_OPS))
    print("page's never-served not in ALL_OPS:", sorted(PAGE_NEVER - ALL_OPS),
          "| in MANAGEMENT_METHODS:", sorted(PAGE_NEVER & MANAGEMENT_METHODS))
    print("ops neither offered nor excluded by the page:", sorted(ALL_OPS - set(OFFERED) - PAGE_NEVER))
    print("ALL_OPS - DEVELOPER_OPS:", len(ALL_OPS - DEVELOPER_OPS), "| minus offered:",
          sorted(ALL_OPS - DEVELOPER_OPS - set(OFFERED)))
    print("FRONT_METHODS", sorted(FRONT_METHODS), "READ_OPS", sorted(READ_OPS))

    section("2. capabilities of a default file system, no embedder")
    fs = AsyncVirtualFileSystem()
    caps = fs.capabilities()
    ops_declared = sorted(c for c in caps if c in ALL_OPS) if not isinstance(caps, dict) else sorted(
        k for k in caps if k in ALL_OPS)
    print("type", type(caps).__name__)
    print("ops declared:", len(ops_declared), ops_declared)
    print("search declared:", "search" in ops_declared, "| exec declared:", "exec" in ops_declared)
    if isinstance(caps, dict):
        print("search_signals:", caps.get("search_signals"))
    listed = [op for op in OFFERED if op in ops_declared]
    print("tools listed on the default file system:", len(listed))

    section("3. a schema derived from PARAMS, per tool")
    tools, total = [], 0
    for op in OFFERED:
        schema = input_schema(op)
        size = len(compact(schema).encode())
        bare = len(compact(_strip(schema)).encode())
        offered = list(schema["properties"])
        withheld = [s.name for s in PARAMS[op] if s.name in WITHHELD]
        print(f"{op:9} schema {size:5} bytes, without descriptions {bare:5}, {len(offered):2} arguments, "
              f"withheld {withheld}")
        tools.append({"name": op, "description": f"The {op} verb.", "inputSchema": schema})
        total += size
    whole = compact({"tools": tools})
    print("whole list:", len(whole), "characters,", len(whole.encode()), "bytes; largest tool under 5,000:",
          max(len(compact(t["inputSchema"]).encode()) for t in tools) < 5000)
    kinds = sorted({str(getattr(s.kind, "value", s.kind)) for op in OFFERED for s in PARAMS[op]})
    print("param kinds among the offered verbs:", kinds)
    undocumented = [f"{op}.{s.name}" for op in OFFERED for s in PARAMS[op] if not s.doc and s.name not in WITHHELD]
    print("offered parameters with no doc:", len(undocumented), undocumented[:8])

    section("4. tools/list and tools/call against each revision's wire model")
    output_schema = {"type": "object", "properties": {"success": {"type": "boolean"}, "ops": {"type": "array"},
                     "rows": {"type": "array"}, "errors": {"type": "array"}, "next_after": {"type": "string"}},
                     "required": ["success", "ops", "errors"]}
    for revision in REVISIONS:
        row = dict(tools[2])
        row["annotations"] = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                              "openWorldHint": False}
        notes = []
        for label, extra in (("plain", {}), ("with outputSchema", {"outputSchema": output_schema})):
            try:
                body = {"tools": [{**row, **extra}]}
                if revision == "2026-07-28":
                    body |= {"ttlMs": 0, "cacheScope": "public"}
                out = methods.serialize_server_result("tools/list", revision, body)
                kept = sorted(out["tools"][0]) if isinstance(out, dict) else type(out).__name__
                notes.append(f"{label}: ok keys={kept}")
            except Exception as exc:  # noqa: BLE001
                notes.append(f"{label}: {type(exc).__name__}: {str(exc)[:120]}")
        print(revision, "|", " | ".join(notes))

    section("5. ls of 10,000 files: the text against the payload")
    made = await fs.write([Entry(path=f"/big/file-{i:05d}.txt", content="x") for i in range(10_000)], parents=True)
    print("seed write:", made.success, made.to_str()[:120])
    answer = await fs.ls("/big", limit=10_000)
    text = answer.to_str(budget=RENDER_CHARACTER_BUDGET, max_errors=PAYLOAD_ERROR_BUDGET)
    lines = [ln for ln in text.splitlines() if ln.startswith("/big/") or "file-" in ln]
    payload = answer.to_payload(max_errors=PAYLOAD_ERROR_BUDGET)
    whole_bytes = len(compact(payload).encode())
    per_row = whole_bytes / max(len(payload["rows"]), 1)
    print("rows answered:", len(answer.rows), "| next_after:", answer.next_after)
    print("text characters:", len(text), "| lines naming a file:", len(lines))
    print("text tail:", text[-170:].replace("\n", " / "))
    print("payload bytes, every row:", whole_bytes, f"| bytes a row: {per_row:.0f}")
    print("payload bytes of the rows the text showed:", int(per_row * len(lines)))
    print("one row:", compact(payload["rows"][0]))
    default = await fs.ls("/big")
    print("ls with no limit: rows", len(default.rows), "next_after", default.next_after)
    page = await fs.ls("/big", limit=1_000)
    ptext = page.to_str(budget=RENDER_CHARACTER_BUDGET, max_errors=PAYLOAD_ERROR_BUDGET)
    print("ls limit=1000: rows", len(page.rows), "next_after", page.next_after, "| text", len(ptext), "| tail:",
          ptext[-150:].replace("\n", " / "))
    small = await fs.ls("/big", limit=500)
    stext = small.to_str(budget=RENDER_CHARACTER_BUDGET, max_errors=PAYLOAD_ERROR_BUDGET)
    print("ls limit=500: rows", len(small.rows), "next_after", small.next_after, "| text", len(stext), "| tail:",
          stext[-90:].replace("\n", " / "), "| payload bytes", len(compact(small.to_payload()).encode()))
    lean = await fs.ls("/big", limit=500, columns=frozenset({"path"}))
    print("ls limit=500 columns={path}: payload bytes", len(compact(lean.to_payload()).encode()), "| one row:",
          compact(lean.to_payload()["rows"][0]))
    both = await fs.read(paths=["/big/file-00000.txt", "/big/file-00001.txt", "/nope.txt"])
    print("batch read: success", both.success, "rows", len(both.rows), "errors", len(both.errors), "| text:",
          repr(both.to_str()[:220]))
    reply = to_call_tool_result(answer, revision="2025-11-25")
    print("adapter today: structured_content is None:", reply.structured_content is None)
    wire = {"content": [{"type": "text", "text": text}], "structuredContent": payload, "isError": False}
    for revision in REVISIONS:
        try:
            out = methods.serialize_server_result("tools/call", revision, wire)
            print(revision, "tools/call ok, keeps structuredContent:", "structuredContent" in out)
        except Exception as exc:  # noqa: BLE001
            print(revision, "tools/call", type(exc).__name__, str(exc)[:100])

    section("6. a batch write's answer")
    wrote = await fs.write([Entry(path=f"/w/f-{i:05d}.txt", content="y") for i in range(10_000)], parents=True)
    wtext = wrote.to_str(budget=RENDER_CHARACTER_BUDGET, max_errors=PAYLOAD_ERROR_BUDGET)
    wpayload = compact(wrote.to_payload(max_errors=PAYLOAD_ERROR_BUDGET))
    print("text:", wtext[:160].replace("\n", " / "))
    print("payload bytes:", len(wpayload.encode()), "| one row:", compact(wrote.to_payload()["rows"][0]))
    request = compact({"entries": [{"path": f"/w/f-{i:05d}.txt", "content": "y"} for i in range(10_000)]})
    print("request bytes for 10,000 one-character entries:", len(request.encode()))
    paths = compact({"paths": [f"/w/f-{i:05d}.txt" for i in range(10_000)]})
    print("request bytes for 10,000 paths:", len(paths.encode()))

    section("7. bytes in an error's data")
    odd = Outcome(ops=("read",), errors=(classified(ErrorKind.invalid, detail="x", data={"blob": b"\xff\xfe"}),))
    for kwargs in ({}, {"include_bytes": True}):
        try:
            out = odd.to_payload(**kwargs)
            json.dumps(out)
            print(kwargs, "ok", compact(out)[:200])
        except Exception as exc:  # noqa: BLE001
            print(kwargs, type(exc).__name__, str(exc)[:160])

    section("8. refusals and the gate")
    print("gate, two targets:", param_violation("read", {"path": "/a", "paths": ["/b"]}))
    print("gate, wrong type:", param_violation("ls", {"path": "/", "limit": "ten"}))
    print("gate, unknown name:", param_violation("read", {"path": "/a", "file_path": "/a"}))
    closed = AsyncVirtualFileSystem()
    await closed.write(path="/secret.txt", content="s")
    posture = await closed.set_posture("/", "none", authority=Authority.system())
    print("posture set:", posture.success, posture.to_str()[:100])
    for label, who in (("anonymous", Authority.anonymous()), ("named", Authority.of(Principal(sub="grace")))):
        for verb, call in (("read", closed.read("/secret.txt", authority=who)),
                           ("write", closed.write(path="/n.txt", content="n", authority=who)),
                           ("ls", closed.ls("/", authority=who))):
            try:
                got = await call
                kinds = [str(e.kind) for e in got.errors]
                print(f"{label:9} {verb:5} success={got.success} kinds={kinds} text={got.to_str()[:150]!r}")
                if not got.success and verb == "read":
                    print("   payload:", compact(got.to_payload())[:400])
            except Exception as exc:  # noqa: BLE001
                print(f"{label:9} {verb:5} raised {type(exc).__name__}: {str(exc)[:160]}")
    miss = await fs.read("/nope.txt")
    print("missing file:", repr(miss.to_str()[:200]))
    run = await fs.exec("/big/file-00000.txt")
    print("exec on the default storage:", run.success, getattr(run, "exit_code", None), repr(run.to_str()[:200]))
    print("exec reply:", to_call_tool_result(run, revision="2025-11-25").model_dump(by_alias=True, exclude_none=True))


def _strip(value):
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k != "description"}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


asyncio.run(main())
