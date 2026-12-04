"""Whether ``psycopg[binary]>=3.1`` in the dev group locks for every Python the lock covers, run on copies only.

Copies ``pyproject.toml``, ``uv.lock`` and ``README.md`` into the directory
given as the first argument (outside the repository), adds the dev-group
line decision 10 names, runs ``uv lock`` there, and prints the resolved
psycopg versions and the CPython tags of the psycopg-binary wheels the
lock records. The repository's own files are never written.

    uv run --no-sync python <this file> <an empty scratch directory>
"""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[3]
LINE = '    "pytest-xdist>=3.6",'


def main(target: str) -> int:
    scratch = pathlib.Path(target)
    scratch.mkdir(parents=True, exist_ok=True)
    for name in ("pyproject.toml", "uv.lock", "README.md"):
        shutil.copy(REPO / name, scratch / name)
    project = (scratch / "pyproject.toml").read_text()
    assert LINE in project
    (scratch / "pyproject.toml").write_text(project.replace(LINE, f'{LINE}\n    "psycopg[binary]>=3.1",', 1))
    done = subprocess.run(["uv", "lock"], cwd=scratch, capture_output=True, text=True, timeout=300, check=False)
    print("uv lock exit", done.returncode, done.stderr.strip().splitlines()[-3:])
    lock = (scratch / "uv.lock").read_text()
    print("requires-python:", re.search(r'requires-python = "([^"]+)"', lock).group(1))
    for name in ("psycopg", "psycopg-binary"):
        block = re.search(
            r'\[\[package\]\]\nname = "%s"\nversion = "([^"]+)"(.*?)(?=\n\[\[package\]\])' % name, lock, re.S
        )
        tags = sorted(set(re.findall(r"-(cp3\d+t?)-", block.group(2))))
        print(f"{name} {block.group(1)} wheel tags: {tags}")
    return done.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
