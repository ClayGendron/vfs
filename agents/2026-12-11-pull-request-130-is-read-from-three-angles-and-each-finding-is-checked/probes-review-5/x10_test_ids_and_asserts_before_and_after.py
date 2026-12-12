"""Tests lens: the test ids of every test file the range touches, collected on the tree before (argv[1]) and after (argv[2]),
and the count of `assert` statements and `pytest.raises` blocks in each test function that exists on both trees; also any
new skip, xfail or coverage pragma in the range.

Run from the worktree: uv run --no-sync python <this file> <before tree> <after tree>
"""
import ast
import os
import subprocess
import sys

FILES = ["tests/base/test_policies.py", "tests/lint/test_code_shape.py", "tests/mcp/test_command.py",
         "tests/test_decisions.py", "tests/test_judging.py", "tests/test_params.py", "tests/test_serve_options.py"]


def ids(tree: str) -> set[str]:
    present = [f for f in FILES if os.path.exists(os.path.join(tree, f))]
    env = dict(os.environ, PYTHONPATH=os.path.join(tree, "src"))
    done = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cov", "-p", "no:cacheprovider",
                           "-n", "0", *present], cwd=tree, env=env, capture_output=True, text=True, timeout=600)
    return {line for line in done.stdout.splitlines() if "::" in line}


def checks(tree: str) -> dict[str, int]:
    out = {}
    for name in FILES:
        path = os.path.join(tree, name)
        if not os.path.exists(path):
            continue
        for node in ast.walk(ast.parse(open(path).read())):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                count = sum(isinstance(n, ast.Assert) for n in ast.walk(node))
                count += sum(isinstance(n, ast.With) and any("raises" in ast.unparse(i.context_expr) for i in n.items) for n in ast.walk(node))
                out[f"{name}::{node.name}"] = count
    return out


before_tree, after_tree = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
before, after = ids(before_tree), ids(after_tree)
gone, added = sorted(before - after), sorted(after - before)
print(f"ids: {len(before)} before, {len(after)} after, {len(added)} added, {len(gone)} gone")
for name in FILES:
    print(f"    {name}: {sum(i.startswith(name) for i in before)} -> {sum(i.startswith(name) for i in after)}")
print(f"{'HOLDS ' if not gone else 'BROKEN'}: no test id disappeared: {gone[:10]}")
cb, ca = checks(before_tree), checks(after_tree)
weaker = sorted(k for k in cb if k in ca and ca[k] < cb[k])
print(f"{'HOLDS ' if not weaker else 'BROKEN'}: no test function kept on both trees has fewer asserts or raises blocks: {weaker}")
changed = sorted(k for k in cb if k in ca and ca[k] != cb[k])
print(f"    functions whose count changed: {[(k, cb[k], ca[k]) for k in changed]}")
diff = subprocess.run(["git", "diff", "-U0", "abae2499", "5e43d0e8", "--", "src", "tests"], capture_output=True, text=True, timeout=60).stdout
added_lines = [line for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
marks = [line for line in added_lines if any(m in line for m in ("pragma: no cover", "pytest.mark.skip", "pytest.skip(", "xfail", "importorskip"))]
print(f"{'HOLDS ' if not marks else 'BROKEN'}: no skip, xfail or coverage pragma added in src/ or tests/: {marks}")
print(f"total: {bool(gone) + bool(weaker) + bool(marks)} broken")
