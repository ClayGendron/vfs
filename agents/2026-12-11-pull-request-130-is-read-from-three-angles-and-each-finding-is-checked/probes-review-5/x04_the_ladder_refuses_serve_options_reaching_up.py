"""W1: the import ladder of `tests/lint/test_code_shape.py` refuses `vfs.serve_options` importing `vfs.mcp`, and the ladder is
not loosened: the edit adds one rung and moves no other module.

The source tree is copied to a scratch directory and the copy is mutated; the worktree is never written.
Run from the worktree: uv run --no-sync python <this file>
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")
from tests.lint import test_code_shape as shape  # noqa: E402

broken = 0
clean = shape.ladder_faults(shape.import_edges())
print(f"{'HOLDS ' if not clean else 'BROKEN'}: the worktree has no ladder fault: {clean}")
broken += bool(clean)
for mutant in ("from vfs.mcp import auth\n", "import vfs.mcp.command\n", "from vfs.cli import main\n"):
    scratch = Path(tempfile.mkdtemp(prefix="x04-")) / "vfs"
    shutil.copytree("src/vfs", scratch, ignore=shutil.ignore_patterns("*.so", "__pycache__"))
    target = scratch / "serve_options.py"
    text = target.read_text()
    target.write_text(text.replace("from __future__ import annotations\n", "from __future__ import annotations\n\n" + mutant, 1))
    faults = shape.ladder_faults(shape.import_edges(scratch))
    hit = any("serve_options" in fault for fault in faults)
    broken += not hit
    print(f"{'HOLDS ' if hit else 'BROKEN'}: a mutant serve_options with {mutant.strip()!r} is refused: {faults[:1]}")
    shutil.rmtree(scratch.parent)
before = subprocess.run(["git", "show", "abae2499:tests/lint/test_code_shape.py"], capture_output=True, text=True, timeout=30).stdout
namespace: dict = {}
start, end = before.index("LAYERS: Ladder = ("), before.index("\n)\n", before.index("LAYERS: Ladder = (")) + 3
exec("Ladder = tuple\n" + before[start:end], namespace)
old = [rung for rung in namespace["LAYERS"]]
new = [rung for rung in shape.LAYERS if rung != ("vfs.serve_options",)]
same = old == new
broken += not same
print(f"{'HOLDS ' if same else 'BROKEN'}: the ladder minus the new rung equals the ladder at abae2499")
print(f"total: {broken} broken")
