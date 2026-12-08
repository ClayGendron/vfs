"""Probe B: the replace routine with its temporary file under .vfs/tmp, on the file system of the folder given.

Run: uv run python <this file> <an empty directory on the file system to test>

Measures, by counting and by reading stamps the file system itself wrote:
1. whether the stat taken from the open temporary file equals the target's stat after a rename out of .vfs/tmp;
2. the mode a new file and a replaced file end with, and the rule for the one executable bit;
3. the time between the last look at the target and the rename that replaces it;
4. how many records could be trusted at once, by the test "the file system's clock has moved past the file's time",
   and whether a same-size write in place made straight after such a record is seen by a stat.
"""

from __future__ import annotations

import os
import stat
import statistics
import sys
import time

FOLDER = os.path.realpath(sys.argv[1])
STATE = os.path.join(FOLDER, ".vfs")
STAGING = os.path.join(STATE, "tmp")
LOCK = os.path.join(STATE, "lock")
PREFIX = ".vfs-tmp-"
FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
_counter = 0


def file_system_now() -> int:
    """The file system's own clock: touch the lock file and read the time it was given."""
    os.utime(LOCK)
    return os.stat(LOCK).st_mtime_ns


def record_of(st: os.stat_result) -> tuple[int, int, int, bool]:
    return (st.st_size, st.st_mtime_ns, st.st_ino, bool(st.st_mode & 0o100))


def mode_for(before: os.stat_result | None, executable: bool | None) -> int | None:
    """The mode to give the temporary file, or None to leave what the creation gave it."""
    if before is None:
        return None
    mode = stat.S_IMODE(before.st_mode)
    if executable is None or executable == bool(mode & 0o100):
        return mode
    return mode | ((mode & 0o444) >> 2) if executable else mode & ~0o111


def replace(target: str, body: bytes, executable: bool | None = None, *, flush: bool = True) -> tuple[os.stat_result, int]:
    """Write *body* to a temporary file under .vfs/tmp and rename it over *target*; the stat recorded, and the window."""
    global _counter
    _counter += 1
    temporary = os.path.join(STAGING, f"{PREFIX}{os.getpid()}-{_counter}")
    try:
        before = os.lstat(target)
    except FileNotFoundError:
        before = None
    descriptor = os.open(temporary, FLAGS, 0o777 if executable and before is None else 0o666)
    try:
        view = memoryview(body)
        while view:
            view = view[os.write(descriptor, view) :]
        mode = mode_for(before, executable)
        if mode is not None:
            os.fchmod(descriptor, mode)
        if flush:
            os.fsync(descriptor)
        taken = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    looked = time.perf_counter_ns()
    try:
        again = os.lstat(target)
    except FileNotFoundError:
        again = None
    if (again is None) != (before is None) or (again is not None and before is not None and record_of(again) != record_of(before)):
        os.unlink(temporary)
        raise RuntimeError("the target changed while the file was staged")
    os.replace(temporary, target)
    return taken, time.perf_counter_ns() - looked


def main() -> None:
    os.makedirs(STAGING, mode=0o700, exist_ok=True)
    open(LOCK, "a").close()
    os.stat(LOCK)
    notes = os.path.join(FOLDER, "notes")
    os.makedirs(notes, exist_ok=True)
    old = os.umask(0o022)
    print(f"folder: {FOLDER}; file system: {fs_type(FOLDER)}; python {sys.version.split()[0]}; umask 022")

    print("# 1 the stat taken before the rename against the target's stat after it, 2,000 files, half of them replaced")
    equal = 0
    windows = []
    for i in range(2_000):
        target = os.path.join(notes, f"f{i % 1000:04d}.txt")
        taken, window = replace(target, f"body {i}\n".encode() * 100)
        windows.append(window)
        equal += record_of(taken) == record_of(os.lstat(target))
    print(f"  size, mtime_ns, inode and the owner's execute bit equal: {equal} of 2000")
    print(f"  temporary files left under .vfs/tmp: {len(os.listdir(STAGING))}")

    print("# 2 modes")
    new = os.path.join(notes, "new.txt")
    replace(new, b"x\n")
    print(f"  a new file: {stat.filemode(os.lstat(new).st_mode)}")
    script = os.path.join(notes, "new.sh")
    replace(script, b"#!/bin/sh\n", executable=True)
    print(f"  a new file whose row is executable: {stat.filemode(os.lstat(script).st_mode)}")
    private = os.path.join(notes, "private.txt")
    replace(private, b"1\n")
    os.chmod(private, 0o640)
    replace(private, b"2\n")
    print(f"  a file of mode 0640, replaced with the bit unstated: {stat.filemode(os.lstat(private).st_mode)}")
    replace(private, b"3\n", executable=True)
    print(f"  the same, replaced as executable: {stat.filemode(os.lstat(private).st_mode)}")
    replace(private, b"4\n", executable=False)
    print(f"  the same, replaced as not executable: {stat.filemode(os.lstat(private).st_mode)}")
    os.chmod(script, 0o700)
    replace(script, b"#!/bin/sh\n# 2\n")
    print(f"  a file of mode 0700, replaced with the bit unstated: {stat.filemode(os.lstat(script).st_mode)}")

    print("# 3 from the last look at the target to the end of the rename, 2,000 replaces")
    windows.sort()
    print(
        f"  nanoseconds: min {windows[0]}, median {int(statistics.median(windows))}, "
        f"99th in 100 {windows[int(len(windows) * 0.99)]}, max {windows[-1]}"
    )

    print("# 4 a record trusted at once when the file system's clock has moved past the file's time")
    for label, flush in (("flushed", True), ("not flushed", False)):
        trusted = unseen = unseen_any = 0
        for i in range(2_000):
            target = os.path.join(notes, f"s{i % 500:04d}.txt")
            taken, _ = replace(target, b"A" * 64, flush=flush)
            past = taken.st_mtime_ns < file_system_now()
            trusted += past
            with open(target, "r+b") as handle:
                handle.write(b"B" * 64)
            hidden = record_of(os.lstat(target)) == record_of(taken)
            unseen_any += hidden
            unseen += hidden and past
        print(f"  one file at a time, {label}: trusted at once {trusted} of 2000")
        print(f"    a same-size write in place straight after: unseen by a stat {unseen_any} of 2000; unseen and trusted {unseen}")
    taken_all = []
    for i in range(2_560):
        target = os.path.join(notes, f"c{i:04d}.txt")
        taken_all.append(replace(target, b"C" * 64)[0])
        if len(taken_all) % 256 == 0:
            now = file_system_now()
            chunk = taken_all[-256:]
            taken_all[-256:] = [(st, st.st_mtime_ns < now) for st in chunk]
    trusted = sum(past for _, past in taken_all)
    print(f"  ten chunks of 256 files, the clock read once after each chunk: trusted at once {trusted} of 2560")
    distinct = len({st.st_mtime_ns for st, _ in taken_all})
    print(f"  distinct mtime_ns among those 2,560 files: {distinct}")
    os.umask(old)


def fs_type(path: str) -> str:
    best = ("", "?")
    with open("/proc/self/mountinfo") as handle:
        for line in handle:
            left, _, right = line.partition(" - ")
            mount = left.split()[4]
            if (path == mount or path.startswith(mount.rstrip("/") + "/")) and len(mount) >= len(best[0]):
                best = (mount, right.split()[0])
    return best[1]


main()
