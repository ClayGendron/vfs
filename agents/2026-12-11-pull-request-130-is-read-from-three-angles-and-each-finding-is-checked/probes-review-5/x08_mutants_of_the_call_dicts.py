"""Parity pin: mutants of the hand-written call dicts in src/vfs/base.py, each run against the new pin and the tests named.

Each mutant is made in a copy of the worktree's src/ and tests/ under a scratch directory (argv[1]); the worktree is never
written. A mutant the pin is meant to catch prints HOLDS when the pin fails on it; a store-back mutant, made after the gate,
reports which named tests fail, if any.
Run from the worktree: uv run --no-sync python <this file> <scratch dir>
"""
import os
import shutil
import subprocess
import sys

PIN = "tests/test_params.py::test_a_verb_hands_its_gate_each_argument_of_its_signature_under_its_own_name"
WIDE = ["tests/test_params.py", "tests/test_steps.py", "tests/base/test_policies.py", "tests/test_judging.py", "tests/test_decisions.py"]
MUTANTS = [
    ("pin", "a key dropped from stat", '"paths": paths, "columns": columns, "authority": authority}', '"paths": paths, "authority": authority}'),
    ("pin", "a key added to stat", '"paths": paths, "columns": columns, "authority": authority}', '"paths": paths, "columns": columns, "authority": authority, "extra": None}'),
    ("pin", "a key renamed in versions", '            "after": after,\n            "limit": limit,', '            "after": after,\n            "limt": limit,'),
    ("pin", "None under versions' limit", '            "after": after,\n            "limit": limit,', '            "after": after,\n            "limit": None,'),
    ("pin", "two values swapped in traverse", '"depth": depth,', '"depth": limit,'),
    ("equivalent", "exec hands the gate the raw args", '"args": words,', '"args": args,'),
    ("store", "edit stores its checked operations under a wrong key", 'call["edits"] = ops', 'call["edit"] = ops'),
    ("store", "exec does not store its resolved cwd", '        call["cwd"] = directory.path\n', ''),
]


def copy_tree(scratch: str) -> str:
    target = os.path.join(scratch, "tree")
    if os.path.exists(target):
        shutil.rmtree(target)
    os.makedirs(target)
    for part in ("src", "tests"):
        shutil.copytree(part, os.path.join(target, part), ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "conftest.py"):
        if os.path.exists(name):
            shutil.copy(name, target)
    return target


def run(tree: str, targets: list[str]) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=os.path.join(tree, "src"))
    cmd = [sys.executable, "-m", "pytest", *targets, "-p", "no:cov", "-q", "-n", "3", "-x", "--no-header", "-p", "no:cacheprovider"]
    done = subprocess.run(cmd, cwd=tree, env=env, capture_output=True, text=True, timeout=900)
    failed = [line for line in done.stdout.splitlines() if line.startswith("FAILED")]
    return done.returncode, (failed[0][:160] if failed else done.stdout.strip().splitlines()[-1][:160])


scratch = os.path.abspath(sys.argv[1])
tree = copy_tree(scratch)
base = os.path.join(tree, "src", "vfs", "base.py")
pristine = open(base).read()
code, last = run(tree, [PIN])
print(f"{'HOLDS ' if code == 0 else 'BROKEN'}: the pin passes on the unmutated copy: {last}")
broken = code != 0
for kind, what, old, new in MUTANTS:
    assert pristine.count(old) >= 1, what
    with open(base, "w") as handle:
        handle.write(pristine.replace(old, new, 1))
    if kind == "equivalent":
        code, last = run(tree, [PIN])
        print(f"NOTE  : {what}: the pin {'fails' if code else 'passes'}; with an object() for args the two are the same object: {last}")
    elif kind == "pin":
        code, last = run(tree, [PIN])
        print(f"{'HOLDS ' if code else 'BROKEN'}: the pin fails on {what}: {last}")
        broken += not code
    else:
        code_pin, last_pin = run(tree, [PIN])
        code_wide, last_wide = run(tree, WIDE)
        print(f"NOTE  : {what}: pin {'fails' if code_pin else 'passes'}; {len(WIDE)} files {'fail: ' + last_wide if code_wide else 'pass: ' + last_wide}")
with open(base, "w") as handle:
    handle.write(pristine)
shutil.rmtree(tree)
print(f"total: {broken} broken")
