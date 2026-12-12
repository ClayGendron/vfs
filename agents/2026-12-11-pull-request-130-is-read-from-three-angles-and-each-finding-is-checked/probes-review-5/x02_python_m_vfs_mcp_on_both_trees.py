"""W1: `python -m vfs.mcp` on the tree before (argv[1]) and after (argv[2]), with the extra and without it.

Without the extra is simulated by a `sitecustomize.py` in a scratch directory on PYTHONPATH that sets
`sys.modules[name] = None` for mcp, mcp_types, jwt, starlette and uvicorn before `-m vfs.mcp` runs.
Run from the worktree: uv run --no-sync python <this file> <before tree> <after tree>
"""
import os
import subprocess
import sys
import tempfile

BLOCK = 'import sys\nfor n in ("mcp", "mcp_types", "jwt", "starlette", "uvicorn"):\n    sys.modules[n] = None\n'
CASES = [
    ["--help"], ["--bogus"], [], ["--url", "sqlite+aiosqlite:///:memory:", "--as", "system"],
    ["--url", "sqlite+aiosqlite:///:memory:", "--transport", "http", "--as", "alice"],
    ["--url", "sqlite+aiosqlite:///:memory:", "--transport", "http", "--issuer", "i", "--audience", "a", "--public-key", "/no.pem"],
    ["--url", "sqlite+aiosqlite:///:memory:", "--as", "alice", "extra"],
    ["--url", "sqlite+aiosqlite:///:memory:", "--as", "alice", "--tools", ""],
]


def run(tree: str, argv: list[str], core: bool) -> tuple[int, str, str]:
    tree = os.path.abspath(tree)
    paths = [os.path.join(tree, "src")]
    if core:
        site = tempfile.mkdtemp(prefix="x02-site-")
        with open(os.path.join(site, "sitecustomize.py"), "w") as handle:
            handle.write(BLOCK)
        paths.insert(0, site)
    env = {k: v for k, v in os.environ.items() if not k.startswith("VFS_")}
    env["PYTHONPATH"] = os.pathsep.join(paths)
    done = subprocess.run([sys.executable, "-m", "vfs.mcp", *argv], cwd=tree, env=env, capture_output=True, text=True,
                          timeout=60, stdin=subprocess.DEVNULL)
    return done.returncode, done.stdout, done.stderr


broken = 0
for argv in CASES:
    before, after = run(sys.argv[1], argv, False), run(sys.argv[2], argv, False)
    same = before == after
    broken += not same
    print(f"{'HOLDS ' if same else 'BROKEN'}: with the extra, python -m vfs.mcp {argv[:6]} identical: exit {after[0]} err {after[2][-90:]!r}")
    if not same:
        print(f"    before {before}\n    after  {after}")
    core_before, core_after = run(sys.argv[1], argv, True), run(sys.argv[2], argv, True)
    tail = core_after[2].strip().splitlines()[-1:] if core_after[2] else []
    same_core = core_before[0] == core_after[0] and core_before[2].strip().splitlines()[-1:] == tail
    broken += not same_core
    print(f"{'HOLDS ' if same_core else 'BROKEN'}: without the extra, python -m vfs.mcp {argv[:6]} gives the same exit and last line on both trees: exit {core_after[0]} {tail}")
print(f"total: {broken} broken")
