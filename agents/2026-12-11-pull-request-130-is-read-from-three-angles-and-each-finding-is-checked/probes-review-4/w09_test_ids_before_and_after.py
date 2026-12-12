"""Point 6: every test id collected at c27fc2c7 that no test at 98800d18 carries by the same name, and the new ones.

Ids are compared by their name and parameters, so a test moved to another file is not counted as lost. Observed:
39 ids gone, every one renamed (router_from_url to kernel_from_url, the serve command tests, the adapter extra test)
or replaced by a test of the new rule (the five session tests, now parametrized over both endpoints; the serve
keyword-at-default tests, whose rule was reversed by V3; the step.paths rename test); 207 new.
Run from the worktree: uv run --no-sync python <this file>      (about three minutes)
"""
import collections
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _trees import AFTER, BEFORE, extract  # noqa: E402


def ids(commit: str) -> list[str]:
    tree = extract(commit)
    env = dict(os.environ, PYTHONPATH=os.path.join(tree, "src"))
    done = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-n", "0", "-p", "no:cov", "-p", "no:cacheprovider", "tests"],
                          cwd=tree, env=env, capture_output=True, text=True, timeout=900)
    return sorted(line.strip() for line in done.stdout.splitlines() if "::" in line)


before, after = ids(BEFORE), ids(AFTER)
name = lambda test_id: test_id.partition("::")[2]  # noqa: E731
kept = collections.Counter(map(name, after))
gone = [t for t in before if not kept[name(t)]]
print(f"collected: {len(before)} before, {len(after)} after")
for test_id in gone:
    print(f"GONE  : {test_id}")
print(f"total: {len(gone)} ids gone by name; read each against its replacement")
