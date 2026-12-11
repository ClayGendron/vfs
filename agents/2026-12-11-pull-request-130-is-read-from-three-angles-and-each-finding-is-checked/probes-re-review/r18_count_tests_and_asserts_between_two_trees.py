"""F18 re-review: per test file, the count of test functions, `assert` statements, `pytest.raises` blocks and parametrised tables on two trees.

The older tree is made with `git archive 5461e6cc tests | tar -x -C <directory>`; the newer tree defaults to the current directory.
A file is printed only where a count differs. A total line comes first, then one F18 line that says whether any file lost
test functions, and one that lists the files whose `assert` statements fell, which is where a split may have dropped a check.
Run from the pull request worktree: uv run --no-sync python <this file> <older tree> [newer tree]
"""
import ast
import os
import sys

KEYS = ("tests", "asserts", "raises", "parametrize", "and_names", "lines")


def scan(root: str) -> dict[str, dict[str, int]]:
    found: dict[str, dict[str, int]] = {}
    for folder, _, files in os.walk(os.path.join(root, "tests")):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            tree = ast.parse(source)
            nodes = list(ast.walk(tree))
            tests = [n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")]
            found[os.path.relpath(path, root)] = {
                "tests": len(tests),
                "asserts": sum(isinstance(n, ast.Assert) for n in nodes),
                "raises": sum(isinstance(n, (ast.With, ast.AsyncWith)) and any("raises" in ast.dump(i.context_expr) for i in n.items) for n in nodes),
                "parametrize": sum(isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "parametrize" for n in nodes),
                "and_names": sum("_and_" in t.name for t in tests),
                "longest": max((t.end_lineno - t.lineno + 1 for t in tests), default=0),
                "lines": source.count("\n"),
            }
    return found


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)
    old = scan(sys.argv[1])
    new = scan(sys.argv[2] if len(sys.argv) > 2 else os.getcwd())
    total = {key: (sum(v[key] for v in old.values()), sum(v[key] for v in new.values())) for key in KEYS}
    print("F18 TOTAL : " + "; ".join(f"{key} {a} -> {b}" for key, (a, b) in total.items()) + f"; files {len(old)} -> {len(new)}")
    zero = dict.fromkeys((*KEYS, "longest"), 0)
    print(f"{'file':52} {'tests':>11} {'asserts':>13} {'raises':>9} {'tables':>9} {'_and_':>9} {'longest':>9}")
    fewer_tests: list[str] = []
    fewer_asserts: list[str] = []
    for rel in sorted(set(old) | set(new)):
        o, n = old.get(rel, zero), new.get(rel, zero)
        if all(o[key] == n[key] for key in KEYS):
            continue
        tag = "" if rel in old and rel in new else (" (new)" if rel in new else " (removed)")
        print(f"{rel + tag:52} {o['tests']:>5}->{n['tests']:<5} {o['asserts']:>6}->{n['asserts']:<6} {o['raises']:>4}->{n['raises']:<4} {o['parametrize']:>4}->{n['parametrize']:<4} {o['and_names']:>4}->{n['and_names']:<4} {o['longest']:>4}->{n['longest']:<4}")
        if rel in new and n["tests"] < o["tests"]:
            fewer_tests.append(f"{rel} {o['tests']}->{n['tests']}")
        if rel in new and n["asserts"] < o["asserts"]:
            fewer_asserts.append(f"{rel} {o['asserts']}->{n['asserts']}")
    print(f"F18 {'HOLDS ' if not fewer_tests else 'NOTE  '}: files that kept their name and lost test functions: {fewer_tests or 'none'}")
    print(f"F18 NOTE  : files that kept their name and hold fewer assert statements (read each: a table can replace several): {fewer_asserts or 'none'}")


if __name__ == "__main__":
    main()
