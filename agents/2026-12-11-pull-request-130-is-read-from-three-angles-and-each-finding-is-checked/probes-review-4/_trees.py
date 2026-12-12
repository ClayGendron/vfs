"""Shared by the comparison probes: extract a commit's tree beside the worktree's built extension and run a script on it.

Each tree is `git archive <commit>` into a temporary directory, with the worktree's `src/vfs/_native*.so` copied in;
a script runs with that directory as its working directory and `PYTHONPATH=<tree>/src` on the worktree interpreter.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

BEFORE = "c27fc2c7"
AFTER = "98800d18"


def extract(commit: str) -> str:
    tree = tempfile.mkdtemp(prefix=f"review4-{commit}-")
    archive = subprocess.run(["git", "archive", commit], capture_output=True, check=True, timeout=120)
    subprocess.run(["tar", "-x", "-C", tree], input=archive.stdout, check=True, timeout=120)
    for built in glob.glob(os.path.join("src", "vfs", "_native*.so")):
        shutil.copy(built, os.path.join(tree, "src", "vfs"))
    return tree


def run(tree: str, script: str, *args: str, timeout: int = 600) -> str:
    env = dict(os.environ, PYTHONPATH=os.path.join(tree, "src"), PYTHONHASHSEED="0")
    done = subprocess.run([sys.executable, script, *args], cwd=tree, env=env, capture_output=True, text=True, timeout=timeout)
    return done.stdout + (f"\n[exit {done.returncode}]" if done.returncode else "")
