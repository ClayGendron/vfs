"""Point 1: `vfs --help`, each subcommand's help, 33 usage and refusal cases and four `python -m vfs.mcp` runs, compared.

HOLDS when the two trees print the same lines apart from those a contract names: `--as " anon "` beside `--actor` is
now refused with 64 (Q23), and a database that cannot be opened exits 78 at start (C6). The directory the URL names
is left missing on purpose, so the second shows. aiosqlite's worker-thread traceback after a failed connect is
dropped from the comparison, an upstream race the wave 1 record names.
Run from the worktree: uv run --no-sync python <this file>
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _trees import AFTER, BEFORE, extract, run  # noqa: E402

DUMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_cli_dump.py")
missing = os.path.join(tempfile.mkdtemp(), "missing")


def lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith(("ARGV", "PYM"))]


before, after = (lines(run(extract(c), DUMP, missing)) for c in (BEFORE, AFTER))
named = {"' anon '": "Q23", "'--cwd', '../..'": "C6"}
broken = 0
for b, a in zip(before, after, strict=True):
    if b == a:
        continue
    reason = next((tag for marker, tag in named.items() if marker in b), None)
    broken += reason is None
    print(f"{'HOLDS ' if reason else 'BROKEN'}: differs ({reason or 'no contract names it'}): {a[:200]}")
print(f"HOLDS : {sum(b == a for b, a in zip(before, after))} of {len(before)} lines identical")
print(f"total: {broken} broken")
