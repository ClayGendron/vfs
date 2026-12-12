"""W5: the records five failing policies write, on the tree before (argv[1]) and after (argv[2]): logger name, level, message,
format and args, module, function, exception type and traceback frames, and the text of the line each record names.

Also lists every `from vfs... import _name` across module boundaries in src/vfs on both trees.
Run from the worktree: uv run --no-sync python <this file> <before tree> <after tree>
"""
import ast
import json
import os
import pathlib
import subprocess
import sys

CHILD = r'''
import asyncio, json, linecache, logging, traceback
from vfs import Authority, Decision, Principal, Step, policy
from vfs import deadline as deadline_module
from vfs import judging as judging_module
from vfs.steps import build
now = [100.0]
deadline_module.monotonic = lambda: now[0]
records = []
class Keep(logging.Handler):
    def emit(self, record):
        records.append(record)
logging.getLogger().addHandler(Keep(level=logging.DEBUG))
logging.getLogger().setLevel(logging.DEBUG)
@policy
async def explodes(step: Step) -> Decision:
    raise RuntimeError("boom")
@policy
async def cancels(step: Step) -> Decision:
    raise asyncio.CancelledError
@policy
async def shrugs(step: Step) -> Decision:
    return None
@policy(timeout=0.02)
async def hangs(step: Step) -> Decision:
    await asyncio.sleep(5.0)
    return Decision.allow()
@policy(timeout=1.0)
async def hogs(step: Step) -> Decision:
    now[0] += 5.0
    return Decision.allow()
step = build("edit", {"path": "/a.md", "old": "x", "new": "y"}, authority=Authority.of(Principal("alice")))
asyncio.run(judging_module.judge(step, [explodes, cancels, shrugs, hangs, hogs]))
out = []
for r in records:
    if r.name != "vfs.decisions":
        continue
    frames = [f.name for f in traceback.extract_tb(r.exc_info[2])] if r.exc_info else []
    out.append({"name": r.name, "level": r.levelname, "msg": r.msg, "args": [str(a) for a in r.args],
                "message": r.getMessage(), "module": r.module, "func": r.funcName,
                "exc": r.exc_info[0].__name__ if r.exc_info else None, "frames": frames,
                "line": linecache.getline(r.pathname, r.lineno).strip()})
print(json.dumps(out))
'''


def records(tree: str) -> list[dict]:
    tree = os.path.abspath(tree)
    env = dict(os.environ, PYTHONPATH=os.path.join(tree, "src"))
    done = subprocess.run([sys.executable, "-c", CHILD], cwd=tree, env=env, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise SystemExit(done.stderr[-2000:])
    return json.loads(done.stdout)


def private_imports(tree: str) -> list[str]:
    found = []
    for path in sorted(pathlib.Path(tree, "src", "vfs").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("vfs"):
                found += [f"{path.relative_to(tree)}: from {node.module} import {a.name}" for a in node.names
                          if a.name.startswith("_") and not a.name.startswith("__") and a.name != "_native"]
    return found


before, after = records(sys.argv[1]), records(sys.argv[2])
broken = 0
print(f"records: {len(before)} before, {len(after)} after")
for b, a in zip(before, after, strict=False):
    keys = ("name", "level", "msg", "args", "message", "module", "func", "exc", "frames")
    same = all(b[k] == a[k] for k in keys)
    broken += not same
    print(f"{'HOLDS ' if same else 'BROKEN'}: {a['level']} {a['message']!r} from {a['module']}.{a['func']}, exc {a['exc']}, frames {a['frames']}")
    if not same:
        print(f"    before {b}\n    after  {a}")
    print(f"        line named before: {b['line']!r}; after: {a['line']!r}")
broken += len(before) != len(after)
pb, pa = private_imports(sys.argv[1]), private_imports(sys.argv[2])
added = sorted(set(pa) - set(pb))
print(f"{'HOLDS ' if not added else 'BROKEN'}: cross-module private imports added in src/vfs: {added}; removed: {sorted(set(pb) - set(pa))}")
broken += bool(added)
print(f"total: {broken} broken")
