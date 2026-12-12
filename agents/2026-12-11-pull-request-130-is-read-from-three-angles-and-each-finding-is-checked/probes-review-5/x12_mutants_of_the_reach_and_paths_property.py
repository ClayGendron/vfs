"""W2: the new policy test against two mutants of `src/vfs/steps.py`, each in a scratch copy of src/ (argv[1]): the original
path of a trash address left out of `reach`, and `paths` widened to equal `reach` (the old meaning).

Run from the worktree: uv run --no-sync python <this file> <scratch dir>
"""
import os
import shutil
import subprocess
import sys

TEST = "tests/base/test_policies.py::test_a_batch_naming_a_trash_address_reaches_the_original_path_which_its_paths_argument_does_not_hold"
MUTANTS = [
    ("the trash original left out of reach",
     "    return _with_trash_originals(_raw_reach_of(step), mount_of, head_names_root=not isinstance(step, DestroyStep))",
     "    return _raw_reach_of(step)"),
    ("paths widened to the reach",
     "        object.__setattr__(self, \"subtree\", _subtree_of(self))\n",
     "        object.__setattr__(self, \"subtree\", _subtree_of(self))\n"
     "        if getattr(self, \"paths\", None) is not None:\n            object.__setattr__(self, \"paths\", self.reach)\n"),
]


def run(src: str) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=src)
    cmd = [sys.executable, "-m", "pytest", TEST, "-p", "no:cov", "-p", "no:cacheprovider", "-q", "-n", "0", "--no-header"]
    done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
    return done.returncode, done.stdout.strip().splitlines()[-1][:120]


scratch = os.path.abspath(sys.argv[1])
src = os.path.join(scratch, "src")
code, last = run(os.path.abspath("src"))
broken = code != 0
print(f"{'HOLDS ' if code == 0 else 'BROKEN'}: the test passes on the worktree: {last}")
for what, old, new in MUTANTS:
    if os.path.exists(src):
        shutil.rmtree(src)
    shutil.copytree("src", src, ignore=shutil.ignore_patterns("__pycache__"))
    target = os.path.join(src, "vfs", "steps.py")
    text = open(target).read()
    assert text.count(old) == 1, what
    open(target, "w").write(text.replace(old, new))
    code, last = run(src)
    broken += not code
    print(f"{'HOLDS ' if code else 'BROKEN'}: the test fails on '{what}': {last}")
shutil.rmtree(src)
print(f"total: {broken} broken")
