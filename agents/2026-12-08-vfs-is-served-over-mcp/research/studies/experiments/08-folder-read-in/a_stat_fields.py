"""Probe A: what os.stat gives on this machine, and how fine its timestamps are.

Run: uv run python a_stat_fields.py <scratch-dir>
Prints facts only; nothing is asserted.
"""

from __future__ import annotations

import os
import platform
import sys
import time
from pathlib import Path


def main(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    print("platform", platform.platform())
    print("python", sys.version.split()[0])
    print("filesystem encoding", sys.getfilesystemencoding(), sys.getfilesystemencodeerrors())

    # 1. The fields a stat result carries.
    one = root / "one.txt"
    one.write_bytes(b"hello\n")
    st = os.lstat(one)
    fields = [name for name in dir(st) if name.startswith("st_")]
    print("stat fields", fields)
    print("st_mtime_ns", st.st_mtime_ns, "st_ctime_ns", st.st_ctime_ns, "st_ino", st.st_ino, "st_dev", st.st_dev)
    print("st_size", st.st_size, "st_mode", oct(st.st_mode), "st_nlink", st.st_nlink)

    # 2. Distinct modification times over 2,000 files created back to back.
    burst = root / "burst"
    burst.mkdir(exist_ok=True)
    stamps = []
    began = time.perf_counter_ns()
    for index in range(2000):
        target = burst / f"f{index:04d}"
        target.write_bytes(b"x")
        stamps.append(os.lstat(target).st_mtime_ns)
    took = time.perf_counter_ns() - began
    deltas = sorted({b - a for a, b in zip(stamps, stamps[1:], strict=False) if b != a})
    print("burst: files", len(stamps), "distinct mtime_ns", len(set(stamps)), "elapsed_ms", took // 1_000_000)
    print("burst: smallest nonzero gap ns", deltas[0] if deltas else None, "trailing zeros of stamps (ns digits)",
          min(len(str(s)) - len(str(s).rstrip("0")) for s in stamps))

    # 3. Same burst with no stat between the writes: does the kernel hand out a coarser clock?
    quiet = root / "quiet"
    quiet.mkdir(exist_ok=True)
    for index in range(2000):
        (quiet / f"f{index:04d}").write_bytes(b"x")
    stamps = [os.lstat(quiet / f"f{index:04d}").st_mtime_ns for index in range(2000)]
    deltas = sorted({b - a for a, b in zip(stamps, stamps[1:], strict=False) if b != a})
    print("quiet: files", len(stamps), "distinct mtime_ns", len(set(stamps)),
          "smallest nonzero gap ns", deltas[0] if deltas else None)

    # 4. A same-size rewrite in place, at once: does size+mtime notice it?
    same = root / "same.txt"
    unseen = 0
    unseen_ctime = 0
    trials = 2000
    for index in range(trials):
        same.write_bytes(b"aaaa")
        before = os.lstat(same)
        with open(same, "r+b") as handle:
            handle.write(b"bbbb")
        after = os.lstat(same)
        if (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
            unseen += 1
        if before.st_ctime_ns == after.st_ctime_ns:
            unseen_ctime += 1
    print("same-size rewrite right after a stat: trials", trials, "size+mtime_ns unchanged", unseen,
          "ctime_ns unchanged", unseen_ctime)

    # 5. The same rewrite with no stat between the two writes (the recorder looks only once, before).
    unseen = 0
    for index in range(trials):
        with open(same, "wb") as handle:
            handle.write(b"aaaa")
            handle.flush()
            first = os.fstat(handle.fileno())
        with open(same, "r+b") as handle:
            handle.write(b"bbbb")
        after = os.lstat(same)
        if (first.st_size, first.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
            unseen += 1
    print("same-size rewrite after an fstat on the writing handle: trials", trials, "size+mtime_ns unchanged", unseen)

    # 6. What a rename, a chmod and a replace-by-rename change.
    victim = root / "victim.txt"
    victim.write_bytes(b"0123456789")
    old = os.lstat(victim)
    time.sleep(0.05)
    os.chmod(victim, 0o755)
    moded = os.lstat(victim)
    print("chmod: mtime changed", old.st_mtime_ns != moded.st_mtime_ns, "ctime changed", old.st_ctime_ns != moded.st_ctime_ns)
    time.sleep(0.05)
    moved = root / "moved.txt"
    os.rename(victim, moved)
    renamed = os.lstat(moved)
    print("rename: mtime changed", moded.st_mtime_ns != renamed.st_mtime_ns,
          "ctime changed", moded.st_ctime_ns != renamed.st_ctime_ns, "inode changed", moded.st_ino != renamed.st_ino)

    # A replace-by-rename that keeps size and modification time: only inode and ctime tell.
    target = root / "target.txt"
    target.write_bytes(b"AAAAAAAAAA")
    os.utime(target, ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
    seen = os.lstat(target)
    twin = root / "twin.tmp"
    twin.write_bytes(b"BBBBBBBBBB")
    os.utime(twin, ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
    os.replace(twin, target)
    now = os.lstat(target)
    print("replace keeping size and mtime: size same", seen.st_size == now.st_size,
          "mtime same", seen.st_mtime_ns == now.st_mtime_ns,
          "inode changed", seen.st_ino != now.st_ino, "ctime changed", seen.st_ctime_ns != now.st_ctime_ns)

    # 7. utime can set any modification time, to the nanosecond, past or future.
    os.utime(target, ns=(4_102_444_800_123_456_789, 4_102_444_800_123_456_789))
    print("utime round trip", os.lstat(target).st_mtime_ns == 4_102_444_800_123_456_789)

    # 8. A directory's mtime moves when a child is added or removed, not when a child's content changes.
    box = root / "box"
    box.mkdir(exist_ok=True)
    child = box / "c.txt"
    child.write_bytes(b"1")
    time.sleep(0.05)
    d0 = os.lstat(box).st_mtime_ns
    child.write_bytes(b"22")
    time.sleep(0.05)
    d1 = os.lstat(box).st_mtime_ns
    (box / "d.txt").write_bytes(b"3")
    d2 = os.lstat(box).st_mtime_ns
    print("directory mtime: after child content change moved", d1 != d0, "after child added moved", d2 != d1)

    # 9. Names that are not UTF-8: what scandir hands back, and what it takes to store them.
    raw = os.fsencode(str(root)) + b"/bad-\xff-name.txt"
    with open(raw, "wb") as handle:
        handle.write(b"x")
    names = [entry.name for entry in os.scandir(root) if entry.name.startswith("bad-")]
    print("non-UTF-8 name as str", [ascii(name) for name in names])
    try:
        names[0].encode("utf-8")
        print("non-UTF-8 name encodes as utf-8: yes")
    except UnicodeEncodeError as exc:
        print("non-UTF-8 name encodes as utf-8: no,", exc.reason)

    # 10. Case: are A.txt and a.txt two files here?
    (root / "Case.txt").write_bytes(b"upper")
    (root / "case.txt").write_bytes(b"lower")
    print("case-sensitive folder", (root / "Case.txt").read_bytes() == b"upper")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
