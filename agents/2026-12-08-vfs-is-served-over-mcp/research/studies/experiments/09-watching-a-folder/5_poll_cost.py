"""Probe 5: what a polling pass costs, and what placing the watches costs, on 100,000 files.

    uv run --no-project --with watchfiles --with watchdog python 5_poll_cost.py

The tree is 100,000 files in 10,000 leaf directories, 10 files each, four levels deep: 11,111
directories with the root. A pass lists every directory and stats every file. The counts (calls,
entries, bytes) are the evidence; the seconds are measurements on this machine with a warm cache.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import tracemalloc
from pathlib import Path

import watchfiles

from harness import RawInotify, machine, scratch_folder

Snapshot = dict[str, tuple[int, int, int]]

BUILD_TREE = """
import os, sys
root = sys.argv[1]
for a in range(10):
    for b in range(10):
        for c in range(10):
            for d in range(10):
                folder = f"{root}/a{a}/b{b}/c{c}/d{d}"
                os.makedirs(folder)
                for f in range(10):
                    with open(f"{folder}/f{f}.txt", "wb") as handle:
                        handle.write(b"body\\n")
"""

ONE_PASS = """
import os, sys
stack, files = [sys.argv[1]], 0
while stack:
    with os.scandir(stack.pop()) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                stack.append(entry.path)
            else:
                entry.stat(follow_symlinks=False)
                files += 1
print(files)
"""


def take_snapshot(root: str) -> tuple[Snapshot, dict[str, int], int, int]:
    """One pass: every file's (mtime_ns, size, inode), every directory's mtime_ns, and the calls made."""
    files: Snapshot = {}
    directories: dict[str, int] = {}
    stack = [root]
    listings = stats = 0
    while stack:
        folder = stack.pop()
        directories[folder] = os.stat(folder).st_mtime_ns
        listings += 1
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                else:
                    status = entry.stat(follow_symlinks=False)
                    stats += 1
                    files[entry.path] = (status.st_mtime_ns, status.st_size, status.st_ino)
    return files, directories, listings, stats


def difference(before: Snapshot, after: Snapshot) -> tuple[int, int, int]:
    added = sum(1 for path in after if path not in before)
    deleted = sum(1 for path in before if path not in after)
    changed = sum(1 for path, seen in after.items() if path in before and before[path] != seen)
    return added, changed, deleted


def inotify_watches_of_this_process() -> int:
    total = 0
    for fd in os.listdir("/proc/self/fdinfo"):
        try:
            with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as handle:
                total += sum(1 for line in handle if line.startswith("inotify wd:"))
        except OSError:
            continue
    return total


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def section_pass(root: str) -> None:
    print("\n## One polling pass in Python (os.scandir, one stat a file)")
    durations = []
    for _ in range(5):
        started = time.perf_counter()
        files, directories, listings, stats = take_snapshot(root)
        durations.append(time.perf_counter() - started)
    print(f"  directories listed: {listings}; files statted: {stats}")
    print(f"  five warm passes: {', '.join(f'{d * 1000:.0f}' for d in durations)} ms")
    best = min(durations)
    print(f"  best pass: {best * 1000:.0f} ms, {stats / best:,.0f} files a second")
    counted = subprocess.run(
        ["strace", "-f", "-c", "-e", "trace=getdents64,lstat,stat,newfstatat,statx,openat,fstat", sys.executable, "-c", ONE_PASS, root],
        capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    print("  system calls of one pass in a fresh interpreter (strace -c), interpreter start included:")
    for line in counted.stderr.splitlines():
        parts = line.split()
        if parts and parts[-1] in {"getdents64", "lstat", "stat", "newfstatat", "statx", "openat", "fstat"}:
            print(f"    {parts[-1]}: {parts[3]} calls")

    tracemalloc.start()
    files, directories, _, _ = take_snapshot(root)
    current, _ = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"  the snapshot held in memory: {current / 1e6:.1f} MB for {len(files)} files, {current / len(files):.0f} bytes a file")

    before, dirs_before, _, _ = take_snapshot(root)
    time.sleep(0.05)
    leaf = f"{root}/a3/b3/c3/d3"
    with open(f"{leaf}/f0.txt", "r+b") as handle:
        handle.write(b"BODY")
    Path(leaf, "new.txt").write_text("new\n")
    os.unlink(f"{leaf}/f9.txt")
    after, dirs_after, _, _ = take_snapshot(root)
    print(f"  after one edit in place, one new file and one delete: (added, changed, deleted) = {difference(before, after)}")
    del dirs_before, dirs_after


def section_directory_mtime(root: str) -> None:
    print("\n## Which changes move a directory's own modification time")
    cases = {
        "a file edited in place": lambda leaf: Path(leaf, "f1.txt").open("r+b").write(b"EDIT"),
        "a file appended to": lambda leaf: Path(leaf, "f1.txt").open("ab").write(b"more"),
        "a file added": lambda leaf: Path(leaf, "added.txt").write_text("x"),
        "a file deleted": lambda leaf: os.unlink(f"{leaf}/f2.txt"),
        "a file replaced by a rename over it": lambda leaf: (Path(leaf, "t.tmp").write_text("x"), os.replace(f"{leaf}/t.tmp", f"{leaf}/f3.txt")),
    }
    for number, (title, act) in enumerate(cases.items()):
        leaf = f"{root}/a5/b5/c5/d{number}"
        _, before, _, _ = take_snapshot(root)
        time.sleep(0.05)
        act(leaf)
        _, after, _, _ = take_snapshot(root)
        moved = [path for path, stamp in after.items() if before.get(path) != stamp]
        print(f"  {title}: directories whose mtime moved: {len(moved)}")


def section_watch_placement(root: str) -> None:
    print("\n## Placing the watches on the same tree")
    started = time.perf_counter()
    raw = RawInotify(root)
    raw.add_tree(root)
    elapsed = time.perf_counter() - started
    print(f"  raw inotify: {raw.add_watch_calls} inotify_add_watch calls, {raw.watch_count()} watches held, placed in {elapsed * 1000:.0f} ms")
    os.close(raw.fd)

    stop = threading.Event()
    ready: list[float] = []
    batches: list[int] = []

    def consume() -> None:
        for changes in watchfiles.watch(root, watch_filter=None, stop_event=stop):
            ready.append(time.perf_counter())
            batches.append(len(changes))

    started = time.perf_counter()
    thread = threading.Thread(target=consume, daemon=True)
    thread.start()
    held = 0
    deadline = time.perf_counter() + 30
    while time.perf_counter() < deadline:
        now = inotify_watches_of_this_process()
        if now and now == held:
            break
        held = now
        time.sleep(0.2)
    print(f"  watchfiles: {held} inotify watches held by the process once the count stopped moving")
    marker = time.perf_counter()
    Path(root, "a7", "b7", "c7", "d7", "f7.txt").write_text("changed\n")
    time.sleep(1.0)
    stop.set()
    thread.join(timeout=10)
    if ready:
        print(f"  watchfiles: one edit deep in the tree reached a batch of {batches[0]} after {(ready[0] - marker) * 1000:.0f} ms")


def section_polling_library(root: str) -> None:
    print("\n## `watchfiles` told to poll (force_polling=True, its default delay of 300 ms)")
    stop = threading.Event()
    seen: list[tuple[float, int]] = []

    def consume() -> None:
        for changes in watchfiles.watch(root, watch_filter=None, stop_event=stop, force_polling=True):
            seen.append((time.perf_counter(), len(changes)))

    thread = threading.Thread(target=consume, daemon=True)
    cpu_before, wall_before = time.process_time(), time.perf_counter()
    thread.start()
    time.sleep(8.0)
    cpu_idle, wall_idle = time.process_time() - cpu_before, time.perf_counter() - wall_before
    print(f"  with nothing changing: {cpu_idle:.2f} CPU seconds used in {wall_idle:.1f} wall seconds ({100 * cpu_idle / wall_idle:.0f}% of one core)")
    marker = time.perf_counter()
    with open(f"{root}/a8/b8/c8/d8/f8.txt", "ab") as handle:
        handle.write(b"appended\n")
    time.sleep(4.0)
    stop.set()
    thread.join(timeout=20)
    after = [(at, size) for at, size in seen if at >= marker]
    if after:
        print(f"  one append deep in the tree reached a batch of {after[0][1]} after {(after[0][0] - marker) * 1000:.0f} ms")
    else:
        print("  one append deep in the tree reached no batch in 4 seconds")


def main() -> None:
    print(f"machine: {machine()}; Python {sys.version.split()[0]}; scratch on ext4; load average {os.getloadavg()[0]:.2f}")
    print(f"watchfiles {watchfiles.__version__}")
    with scratch_folder("tree") as root:
        started = time.perf_counter()
        subprocess.run([sys.executable, "-c", BUILD_TREE, root], check=True, timeout=300)
        print(f"tree built in {time.perf_counter() - started:.1f} s")
        section_pass(root)
        section_directory_mtime(root)
        section_watch_placement(root)
        section_polling_library(root)


if __name__ == "__main__":
    main()
