"""W1: mutants of the serve fix, each made in a scratch copy of src/ (argv[1]) and run against the serve tests of the worktree.

The worktree is never written; pytest runs from the worktree with PYTHONPATH set to the mutated copy.
Run from the worktree: uv run --no-sync python <this file> <scratch dir>
"""
import os
import shutil
import subprocess
import sys

TESTS = ["tests/test_serve_options.py", "tests/mcp/test_command.py", "tests/test_cli.py", "tests/test_package.py"]
MUTANTS = [
    ("cli loads vfs.mcp.command before the usage checks", "src/vfs/cli.py",
     "    try:\n        options = checked_serve_options(args)",
     "    importlib.import_module(_SERVE_MODULE)\n    try:\n        options = checked_serve_options(args)"),
    ("a usage error answered with EX_CONFIG", "src/vfs/cli.py",
     "    except ValueError as exc:\n        return report_error(stderr, prog, str(exc), EX_USAGE)\n    # The usage",
     "    except ValueError as exc:\n        return report_error(stderr, prog, str(exc), EX_CONFIG)\n    # The usage"),
    ("the HTTP flags beside stdio are no longer refused", "src/vfs/serve_options.py",
     "    if http_flags:\n", "    if False:\n"),
    ("serve_options reads the default port as 8080", "src/vfs/serve_options.py", "    port = 8000\n", "    port = 8080\n"),
    ("python -m vfs.mcp reports a usage error as EX_CONFIG", "src/vfs/mcp/command.py",
     "return report_error(err_stream, prog, str(exc), EX_USAGE)", "return report_error(err_stream, prog, str(exc), EX_CONFIG)"),
]


def run(src: str) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=src)
    cmd = [sys.executable, "-m", "pytest", *TESTS, "-p", "no:cov", "-p", "no:cacheprovider", "-q", "-n", "3", "--no-header"]
    done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900)
    return done.returncode, done.stdout.strip().splitlines()[-1][:140]


scratch = os.path.abspath(sys.argv[1])
broken = 0
src = os.path.join(scratch, "src")
code, last = run(os.path.abspath("src"))
print(f"{'HOLDS ' if code == 0 else 'BROKEN'}: the serve tests pass on the worktree: {last}")
broken += code != 0
for what, path, old, new in MUTANTS:
    if os.path.exists(src):
        shutil.rmtree(src)
    shutil.copytree("src", src, ignore=shutil.ignore_patterns("__pycache__"))
    target = os.path.join(scratch, path)
    text = open(target).read()
    assert text.count(old) == 1, what
    open(target, "w").write(text.replace(old, new))
    code, last = run(src)
    print(f"{'HOLDS ' if code else 'BROKEN'}: the serve tests fail on the mutant '{what}': {last}")
    broken += not code
shutil.rmtree(src)
print(f"total: {broken} broken")
