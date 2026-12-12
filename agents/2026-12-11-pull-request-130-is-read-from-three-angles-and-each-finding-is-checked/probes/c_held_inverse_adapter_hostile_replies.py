"""Battery: from_call_tool_result on 34 hostile native and foreign replies; the raising lines are finding C3.

The rest held: bad base64 quarantined, 40 MiB legacy data not decoded, isError reconciled fail-closed, bad Run fields exit 126.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sys, os, json, time, base64
sys.path.insert(0, os.getcwd())
from vfs.mcp.adapter import from_call_tool_result, to_call_tool_result, WireBudgets
from vfs.results import Run, Rows
N = lambda **k: {"structuredContent": {"success": True, "ops": ["read"], "errors": [], **k}, "content": [{"type": "text", "text": "t"}]}
def nest_json(depth): return json.loads("[" * depth + "]" * depth)
def nest_obj(depth): return json.loads('{"k":' * depth + "1" + "}" * depth)
# max depth json.loads admits
lo = 100
for d in (500, 900, 990, 995, 1000, 2000, 5000, 20000, 100000):
    try: nest_json(d); lo = d
    except RecursionError: break
print("json.loads admits nesting depth", lo)
S = json.loads('"\\ud800"')
cases = {
  "foreign text lone surrogate (json.loads)": json.loads('{"content":[{"type":"text","text":"a\\ud800b"}]}'),
  "foreign structured lone surrogate": json.loads('{"content":[],"structuredContent":{"k":"\\udc00"}}'),
  "foreign resource text surrogate": json.loads('{"content":[{"type":"resource","resource":{"uri":"x:y","text":"\\ud800"}}]}'),
  "foreign link name surrogate": json.loads('{"content":[{"type":"resource_link","uri":"x:y","name":"\\ud800"}]}'),
  "foreign link uri surrogate": json.loads('{"content":[{"type":"resource_link","uri":"x:\\ud800","name":"n"}]}'),
  "foreign image mime surrogate": json.loads('{"content":[{"type":"image","data":"AAAA","mimeType":"image/\\ud800"}]}'),
  "foreign unknown block surrogate": json.loads('{"content":[{"type":"video","url":"\\ud800"}]}'),
  "foreign isError text surrogate": json.loads('{"isError":true,"content":[{"type":"text","text":"\\ud800"}]}'),
  "foreign structured nested %d" % lo: {"content": [], "structuredContent": {"a": nest_json(lo)}},
  "foreign structured nested obj 900": {"content": [], "structuredContent": nest_obj(min(lo, 900))},
  "foreign block nested": {"content": [{"type": "video", "x": nest_json(lo)}]},
  "native rows mix": N(rows=[None, 1, "x", {}, {"path": 5}, {"path": "relative"}, {"path": "/../x"}, {"path": "/a\x00"}, {"path": "/" + "a" * 5000}, {"path": "/ok", "content": "c"}]),
  "native row surrogate content": N(rows=[{"path": "/a", "content": S}]),
  "native row surrogate path": N(rows=[{"path": "/a" + S}]),
  "native error surrogate": {"structuredContent": {"success": True, "ops": ["read"], "errors": [{"kind": "vfs.not_found", "message": S, "severity": "warning"}], "rows": []}, "content": []},
  "native extras nested": N(rows=[], zzz=nest_json(lo)),
  "native rows nested": N(rows=nest_json(lo)),
  "native ops int": N(ops=5), "native ops unknown": N(ops=["rm -rf"]), "native ops many": N(ops=["read", "cli", "grant"]), "native ops nested": N(ops=nest_json(lo)),
  "native errors str": N(errors="x"), "native errors mix": N(errors=[None, 1, {}, {"kind": 5}, {"kind": "vfs.replayed", "message": "m", "severity": "info"}, {"kind": "x" * 100000, "message": "m" * 1000000}]),
  "native success str": {"structuredContent": {"success": "yes", "ops": ["read"], "errors": []}, "content": []},
  "native success absent w/ rows": {"structuredContent": {"ops": ["read"], "errors": [], "rows": [{"path": "/a", "content": "x"}]}, "content": []},
  "native success true + fatal error": {"structuredContent": {"success": True, "ops": ["read"], "errors": [{"kind": "vfs.not_found", "message": "m", "severity": "error"}], "rows": []}, "content": []},
  "native legacy data 40MiB b64": N(rows=[{"path": "/a.png", "data": "A" * (40 << 20), "mime_type": "image/png", "source": "bytes"}]),
  "native legacy data bad": N(rows=[{"path": "/a.png", "data": "!!!", "mime_type": "image/png", "source": "bytes"}, {"path": "/b", "data": 5}, {"path": "/c", "data": ["x"]}]),
  "native 200k rows": N(rows=[{"path": f"/r{i}", "content": "c"} for i in range(200000)]),
  "native run stdout surrogate": {"structuredContent": {"success": True, "ops": ["cli"], "errors": [], "stdout": S, "stderr": "", "exit_code": 0}, "content": []},
  "native run exit str": {"structuredContent": {"success": True, "ops": ["cli"], "errors": [], "stdout": "", "stderr": "", "exit_code": "0"}, "content": []},
  "native run exit float": {"structuredContent": {"success": True, "ops": ["cli"], "errors": [], "stdout": "", "stderr": "", "exit_code": 0.0}, "content": []},
  "native run exit 7 success true": {"structuredContent": {"success": True, "ops": ["cli"], "errors": [], "stdout": "", "stderr": "", "exit_code": 7}, "content": []},
  "native grants hostile": {"structuredContent": {"success": True, "ops": ["grants"], "errors": [], "grants": [{"principal_id": "*", "path_prefix": "/", "level": "read_write"}, 5, {"principal_id": 5}]}, "content": []},
  "native graph hostile": {"structuredContent": {"success": True, "ops": ["traverse"], "errors": [], "nodes": [{"path": "/a", "depth": -5}, 7], "edges": [{"source": "/a", "target": 5, "type": "x"}]}, "content": []},
}
bad = 0
for name, c in cases.items():
    t0 = time.perf_counter()
    try:
        out = from_call_tool_result(c, at="/mcp/t")
        res = f"{type(out).__name__} success={out.success} rows={len(getattr(out, 'rows', []) or [])} errs={[(str(e.kind), str(e.severity)) for e in out.errors][:3]}"
        if isinstance(out, Run): res += f" exit={out.exit_code}"
        # can the result be rendered / projected onward without raising?
        try:
            out.to_str(); to_call_tool_result(out, revision="2025-11-25").model_dump_json()
        except Exception as e:
            res += f" | DOWNSTREAM EXC {type(e).__name__}: {str(e)[:100]}"; bad += 1
    except RecursionError:
        res = "EXC RecursionError"; bad += 1
    except Exception as e:
        res = f"EXC {type(e).__name__}: {str(e)[:150]}"; bad += 1
    print(f"{name:40s} {time.perf_counter() - t0:6.2f}s {res}"[:420])
print("exceptions:", bad)
