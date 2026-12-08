"""Adding a directory that is already watched: what the watch answers and what the kernel holds.

    uv run --no-project python 3_again.py     # after 0_build.sh
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import watchprobe  # noqa: E402


def inotify_watches() -> int:
    total = 0
    for descriptor in os.listdir("/proc/self/fdinfo"):
        try:
            text = Path(f"/proc/self/fdinfo/{descriptor}").read_text()
        except OSError:
            continue
        total += sum(1 for line in text.splitlines() if line.startswith("inotify wd:"))
    return total


def main() -> None:
    scratch = Path(tempfile.mkdtemp(prefix="watch-again-", dir=os.environ.get("PROBE_SCRATCH")))
    try:
        root = scratch / "folder"
        directories = ["", "a", "a/b", "c"]
        for name in directories:
            (root / name).mkdir(parents=True, exist_ok=True)
        watch = watchprobe.FolderWatch(os.fspath(root), drop_names=[".vfs"], drop_prefixes=[], keep=[], capacity=1000)
        print(f"first add: {watch.add(directories)}; inotify watches held: {inotify_watches()}")
        print(f"second add of the same four: {watch.add(directories)}; inotify watches held: {inotify_watches()}")
        (root / "d").mkdir()
        print(f"third add, the four and one new: {watch.add([*directories, 'd'])}; inotify watches held: {inotify_watches()}")
        seen: list[str] = []
        got = threading.Event()

        def read() -> None:
            paths, _subtrees, _lost, _kept, _closed, _errors = watch.next(20)
            seen.extend(sorted(os.fspath(p) for p in paths))
            got.set()

        reader = threading.Thread(target=read, daemon=True)
        # the mkdir of d above was seen by the watch on the root: read it away first
        first = watch.next(20)
        print(f"pending before the write: paths={sorted(os.fspath(p) for p in first[0])} subtrees={sorted(os.fspath(p) for p in first[1])}")
        reader.start()
        (root / "a/b/file.txt").write_text("x")
        if not got.wait(20):
            raise AssertionError("the write was not reported before the deadline")
        print(f"one write in a directory added three times is reported as: {seen}")
        gone = watch.add(["a", "never-there", "c"])
        print(f"an add that names a directory that does not exist: {gone}; inotify watches held: {inotify_watches()}")
        watch.close()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    main()
