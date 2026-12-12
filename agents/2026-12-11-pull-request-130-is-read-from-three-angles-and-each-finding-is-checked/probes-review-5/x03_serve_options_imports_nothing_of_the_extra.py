"""W1: `import vfs.serve_options` (and `vfs.cli` with `serve --help` run) asks for no module of `vfs.mcp` or of the extra.

A meta-path finder placed first records every module name the import system is asked for, transitively, so an attempt
that a `try/except ImportError` would swallow is still seen. Runs on the tree in the working directory.
Run from the worktree: uv run --no-sync python <this file>
"""
import io
import json
import subprocess
import sys

CHILD = r'''
import io, json, sys
asked = []
class Recorder:
    def find_spec(self, name, path=None, target=None):
        asked.append(name)
        return None
sys.meta_path.insert(0, Recorder())
import vfs.serve_options
after_options = list(asked)
from vfs.cli import _run
code = _run(["serve", "--help"], stdout=io.StringIO(), stderr=io.StringIO())
code2 = _run(["serve", "--url", "sqlite+aiosqlite:///:memory:", "--as", "system"], stdout=io.StringIO(), stderr=io.StringIO())
print(json.dumps([after_options, list(asked), code, code2]))
'''
EXTRA = ("mcp", "mcp_types", "jwt", "starlette", "uvicorn", "cryptography", "httpx", "anyio", "sse_starlette", "pydantic_settings")
done = subprocess.run([sys.executable, "-c", CHILD], capture_output=True, text=True, timeout=120)
after_options, after_cli, code, code2 = json.loads(done.stdout)
broken = 0
for label, asked in (("import vfs.serve_options", after_options), ("vfs serve --help and a usage error", after_cli)):
    bad = sorted({name for name in asked if name.startswith("vfs.mcp") or name.split(".")[0] in EXTRA})
    broken += bool(bad)
    print(f"{'HOLDS ' if not bad else 'BROKEN'}: {label} asks for no vfs.mcp or extra module: {bad}")
print(f"{'HOLDS ' if (code, code2) == (0, 64) else 'BROKEN'}: exits {code}, {code2}")
print(f"total: {broken + ((code, code2) != (0, 64))} broken")
