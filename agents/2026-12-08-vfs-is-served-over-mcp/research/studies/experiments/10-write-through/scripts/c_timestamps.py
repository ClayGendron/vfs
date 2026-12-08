"""Probe C: what a stat record can and cannot tell on this file system.

Run: uv run --no-project python c_timestamps.py <scratch directory on the file system under test>
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

ROOT = sys.argv[1]
os.makedirs(ROOT, exist_ok=True)


def replace(path: str, body: bytes) -> os.stat_result:
    """Write a temporary file, fstat it before it is closed, rename it over the target; return that fstat."""
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=os.path.dirname(path))
    with os.fdopen(fd, "wb") as handle:
        handle.write(body)
        handle.flush()
        taken = os.fstat(handle.fileno())
    os.replace(tmp, path)
    return taken


def record(st: os.stat_result) -> tuple[int, int, int, int]:
    return (st.st_size, st.st_mtime_ns, st.st_ino, st.st_mode)


print("# 1 resolution: 5,000 files created one after another")
stamps = []
for i in range(5000):
    p = os.path.join(ROOT, f"r{i}")
    with open(p, "wb") as handle:
        handle.write(b"x")
    stamps.append(os.stat(p).st_mtime_ns)
deltas = sorted({b - a for a, b in zip(stamps, stamps[1:]) if b != a})
print(f"  distinct mtimes: {len(set(stamps))} of {len(stamps)}; smallest step {deltas[0]} ns; "
      f"equal neighbours: {sum(1 for a, b in zip(stamps, stamps[1:]) if a == b)}")
print(f"  low digits of five mtimes: {[s % 1_000_000 for s in stamps[:5]]}")

print("# 2 one file written in place twice, same size, as fast as Python can")
for with_stat in (False, True):
    same = 0
    trials = 2000
    for i in range(trials):
        p = os.path.join(ROOT, "twice")
        with open(p, "wb") as handle:
            handle.write(b"aaaa")
        first = os.stat(p).st_mtime_ns if with_stat else None
        with open(p, "wb") as handle:
            handle.write(b"bbbb")
        second = os.stat(p).st_mtime_ns
        if with_stat:
            same += first == second
        else:
            with open(p, "wb") as handle:
                handle.write(b"cccc")
            same += os.stat(p).st_mtime_ns == second
    how = "a stat between the two writes" if with_stat else "no stat between the two writes (stat, write, stat)"
    print(f"  {how}: mtime did not move in {same} of {trials}")

print("# 3 the racy entry: vfs replaces a file and records its stat; a same-size in-place write follows at once")
unseen = 0
trials = 2000
for i in range(trials):
    p = os.path.join(ROOT, "racy")
    taken = replace(p, b"from vfs")
    with open(p, "r+b") as handle:
        handle.write(b"by other")
    unseen += record(os.stat(p)) == record(taken)
print(f"  record taken by fstat before the rename still equals the file after the second write: {unseen} of {trials}")
unseen = 0
for i in range(trials):
    p = os.path.join(ROOT, "racy2")
    replace(p, b"from vfs")
    taken = os.stat(p)
    with open(p, "r+b") as handle:
        handle.write(b"by other")
    unseen += record(os.stat(p)) == record(taken)
print(f"  record taken by a stat after the rename, same test: {unseen} of {trials}")

print("# 4 the file clock against the wall clock")
early = 0
worst = 0
for i in range(2000):
    p = os.path.join(ROOT, "clock")
    before = time.time_ns()
    with open(p, "wb") as handle:
        handle.write(b"x")
    m = os.stat(p).st_mtime_ns
    if m < before:
        early += 1
        worst = max(worst, before - m)
print(f"  mtime earlier than time.time_ns() read before the write: {early} of 2000; worst by {worst} ns")

print("# 5 which field moves for which act (size, mtime, ctime, inode, mode, nlink)")


def diff(a: os.stat_result, b: os.stat_result) -> list[str]:
    names = ["st_size", "st_mtime_ns", "st_ctime_ns", "st_ino", "st_mode", "st_nlink"]
    return [n for n in names if getattr(a, n) != getattr(b, n)] or ["nothing"]


p = os.path.join(ROOT, "fields")
with open(p, "wb") as handle:
    handle.write(b"12345678")
time.sleep(0.02)
base = os.stat(p)
os.chmod(p, 0o755)
print("  chmod +x:", diff(base, os.stat(p)))
base = os.stat(p)
time.sleep(0.02)
q = p + ".moved"
os.rename(p, q)
print("  rename to another name:", diff(base, os.stat(q)))
os.rename(q, p)
base = os.stat(p)
time.sleep(0.02)
os.link(p, p + ".link")
print("  a hard link added:", diff(base, os.stat(p)))
os.unlink(p + ".link")
base = os.stat(p)
time.sleep(0.02)
with open(p, "r+b") as handle:
    handle.write(b"87654321")
os.utime(p, ns=(base.st_atime_ns, base.st_mtime_ns))
print("  same-size content change, then the old mtime put back (as cp -p, rsync -t or tar do):", diff(base, os.stat(p)))
base = os.stat(p)
time.sleep(0.02)
replace(p, b"87654321")
print("  replaced whole by the same bytes:", diff(base, os.stat(p)))
base = os.stat(p)
with open(p, "rb") as handle:
    handle.read()
print("  read:", diff(base, os.stat(p)))

print("# 6 the directory's own mtime")
d = os.path.join(ROOT, "dir")
os.makedirs(d, exist_ok=True)
f = os.path.join(d, "f")
with open(f, "wb") as handle:
    handle.write(b"x")
time.sleep(0.02)
base = os.stat(d)
with open(f, "r+b") as handle:
    handle.write(b"y")
print("  after an in-place write of a child:", diff(base, os.stat(d)))
time.sleep(0.02)
replace(f, b"z")
print("  after a replace of a child:", diff(base, os.stat(d)))

print("# 7 the fstat of the temporary file, taken before the rename, against an lstat of the target after it")
equal = 0
ctime_moved = 0
for i in range(2000):
    p = os.path.join(ROOT, "own")
    taken = replace(p, b"from vfs")
    after = os.lstat(p)
    equal += record(taken) == record(after)
    ctime_moved += taken.st_ctime_ns != after.st_ctime_ns
print(f"  size, mtime, inode and mode equal: {equal} of 2000; ctime differs: {ctime_moved} of 2000")
