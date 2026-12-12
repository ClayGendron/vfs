"""C3: `from_call_tool_result` raises on replies a peer can send as valid JSON, where its contract quarantines them.

Every reply below is built by `json.loads` from a JSON text, so it is what an MCP client hands over after parsing a
peer's bytes. Run from the pull request worktree: uv run --no-sync python <this file>
"""
import json
import traceback

from vfs.mcp.adapter import from_call_tool_result, to_call_tool_result

DEPTH = 5000
assert json.loads("[" * DEPTH + "]" * DEPTH) is not None  # json.loads admits this depth on this interpreter
CASES = {
    "foreign text block, lone surrogate": '{"content":[{"type":"text","text":"a\\ud800b"}]}',
    "foreign structuredContent, lone surrogate": '{"content":[],"structuredContent":{"k":"\\udc00"}}',
    "foreign resource_link name, lone surrogate": '{"content":[{"type":"resource_link","uri":"x:y","name":"\\ud800"}]}',
    "foreign image mimeType, lone surrogate": '{"content":[{"type":"image","data":"AAAA","mimeType":"image/\\ud800"}]}',
    "foreign unknown block, lone surrogate": '{"content":[{"type":"video","url":"\\ud800"}]}',
    "foreign isError text, lone surrogate": '{"isError":true,"content":[{"type":"text","text":"\\ud800"}]}',
    "foreign structuredContent, 5000 nested arrays": '{"content":[],"structuredContent":{"a":' + "[" * DEPTH + "]" * DEPTH + "}}",
    "foreign structuredContent, 900 nested objects": '{"content":[],"structuredContent":' + '{"k":' * 900 + "1" + "}" * 900 + "}",
    "foreign unknown block, 5000 nested arrays": '{"content":[{"type":"video","x":' + "[" * DEPTH + "]" * DEPTH + "}]}",
    "native Rows, lone surrogate in a row body": '{"structuredContent":{"success":true,"ops":["read"],"errors":[],"rows":[{"path":"/a","content":"\\ud800"}]},"content":[]}',
    "native Run, lone surrogate in stdout": '{"structuredContent":{"success":true,"ops":["cli"],"errors":[],"stdout":"\\ud800","stderr":"","exit_code":0},"content":[]}',
    "native Rows, 5000 nested arrays in an unknown key": '{"structuredContent":{"success":true,"ops":["read"],"errors":[],"rows":[],"zzz":' + "[" * DEPTH + "]" * DEPTH + "},\"content\":[]}",
    "control: foreign text block, well formed": '{"content":[{"type":"text","text":"hello"}]}',
    "control: foreign bad base64 image": '{"content":[{"type":"image","data":"!!!","mimeType":"image/png"}]}',
}
raised_inverse = 0
raised_downstream = 0
for name, text in CASES.items():
    reply = json.loads(text)
    try:
        answer = from_call_tool_result(reply, at="/mcp/tool")
    except BaseException as exc:  # noqa: BLE001 - the probe records whatever escapes
        frames = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename.endswith("vfs/mcp/adapter.py")]
        where = f"adapter.py:{frames[-1].lineno} in {frames[-1].name}" if frames else "outside adapter.py"
        print(f"RAISED     {name}: {type(exc).__name__} at {where}")
        raised_inverse += 0 if name.startswith("control") else 1
        continue
    kinds = [str(e.kind) for e in answer.errors]
    try:
        answer.to_str()
        to_call_tool_result(answer, revision="2025-11-25").model_dump_json()
        print(f"answered   {name}: {type(answer).__name__} success={answer.success} errors={kinds}")
    except BaseException as exc:  # noqa: BLE001
        print(f"ADMITTED, THEN RAISES ON RE-PROJECTION  {name}: errors={kinds}; {type(exc).__name__}")
        raised_downstream += 1
if raised_inverse or raised_downstream:
    print(f"C3 REPRODUCED: {raised_inverse} JSON-reachable replies raise out of from_call_tool_result, and {raised_downstream} are admitted without a warning and raise when the answer is projected onward")
else:
    print("C3 not reproduced")
