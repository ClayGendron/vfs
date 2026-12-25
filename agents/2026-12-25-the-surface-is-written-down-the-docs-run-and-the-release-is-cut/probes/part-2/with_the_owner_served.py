"""Run `owner_questions.py`, or a pytest node, over a scratch copy of `src/vfs` that serves the owner.

    uv run python with_the_owner_served.py                  # the questions
    uv run python with_the_owner_served.py --one-set-less   # the same, without the one select list of the point fetch
    uv run python with_the_owner_served.py tests/x.py::node # a node of the checkout's tests, over the copy

The copy lives in a temporary directory and is removed; the checkout is not touched. Each edit must match once.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "pyproject.toml").exists())

DATABASE = "storage/backends/database"
ONE_SET = [
    (f"{DATABASE}/reads.py", '    wanted = fetched | {"deleted_at"}\n    addresses =',
     '    wanted = fetched | {"deleted_at"} | (RIGHTS_FIELDS if judged else frozenset())\n    addresses ='),
    (f"{DATABASE}/reads.py",
     "    if judged:\n        columns = [*columns, *(tables.entry.c[field] for field in sorted(RIGHTS_FIELDS))]\n    entry, budget",
     "    entry, budget"),
]
EDITS = [
    ("models/entry.py", "    vid: Vid | None = None\n    created_at: datetime | None = None\n",
     "    vid: Vid | None = None\n    owner_id: str | None = None\n    created_at: datetime | None = None\n"),
    ("models/entry.py", "            created_at=self.created_at,\n",
     "            owner_id=self.owner_id,\n            created_at=self.created_at,\n"),
    (f"{DATABASE}/reads.py", '"mime_type", "size_bytes", "executable"}\n    | {"source", "render_status",',
     '"mime_type", "size_bytes", "executable", "owner_id"}\n    | {"source", "render_status",'),
    (f"{DATABASE}/topology.py", 'f"a rival write changed {row.entry_id} under the copy"', '"a rival write changed a file under the copy"'),
]


def main() -> int:
    words = sys.argv[1:]
    less = "--one-set-less" in words
    nodes = [word for word in words if not word.startswith("--")]
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "vfs"
        shutil.copytree(ROOT / "src/vfs", copy, ignore=shutil.ignore_patterns("__pycache__"))
        for name, old, new in EDITS + ([] if less else ONE_SET):
            text = (copy / name).read_text()
            assert text.count(old) == 1, (name, old, text.count(old))
            (copy / name).write_text(text.replace(old, new))
        env = os.environ | {"PYTHONPATH": scratch, "PYTHONDONTWRITEBYTECODE": "1"}
        command = [sys.executable, str(HERE / "owner_questions.py")]
        if nodes:
            command = [sys.executable, "-m", "pytest", "-n", "0", "-q", "-p", "no:cacheprovider", "--no-header", *nodes]
        return subprocess.run(command, cwd=ROOT, env=env, check=False, timeout=1200).returncode


sys.exit(main())
