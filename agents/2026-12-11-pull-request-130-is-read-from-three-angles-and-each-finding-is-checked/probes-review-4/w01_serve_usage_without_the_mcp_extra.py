"""W1: without the mcp extra, a serve usage error and `vfs serve --help` exit 78, where the serve spec orders the usage check first.

The serve-command spec (agents/2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/spec.md:103)
orders validation as (1) CLI flags and `--as system`, EX_USAGE 64, then (2) the lazy load of vfs.mcp, EX_CONFIG 78.
The extra's modules are poisoned in sys.modules, as tests/test_package.py does.
Run from the worktree: uv run --no-sync python <this file>
"""
import io
import sys

for name in ("mcp", "mcp_types", "jwt", "starlette", "uvicorn"):
    sys.modules[name] = None

from vfs import cli  # noqa: E402

URL = "sqlite+aiosqlite:///:memory:"
CASES = [
    (["serve", "--help"], 0, "help prints"),
    (["serve", "--as", "system", "--url", URL], 64, "--as system is a usage error"),
    (["serve", "--bogus"], 64, "an unknown flag is a usage error"),
    (["serve"], 64, "a missing --url is a usage error"),
    (["serve", "--transport", "nope"], 64, "a bad --transport is a usage error"),
    (["serve", "--url", URL, "--as", "alice"], 78, "a valid line names the missing extra"),
    (["--help"], 0, "vfs --help"),
    (["sh", "--help"], 0, "vfs sh --help"),
    (["rebuild", "--help"], 0, "vfs rebuild --help"),
]
broken = 0
for argv, expected, what in CASES:
    out, err = io.StringIO(), io.StringIO()
    code = cli._run(argv, stdout=out, stderr=err)
    ok = code == expected
    broken += not ok
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {what}: {argv} exit {code}, expected {expected}; stderr {err.getvalue().strip()[:90]!r}")
loaded = sorted(m for m in sys.modules if m.startswith("vfs.mcp") and sys.modules[m] is not None)
print(f"{'HOLDS ' if not loaded else 'BROKEN'}: no vfs.mcp module loaded: {loaded}")
print(f"total: {broken} broken")
