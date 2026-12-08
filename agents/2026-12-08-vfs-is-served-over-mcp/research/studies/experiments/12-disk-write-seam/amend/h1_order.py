"""Probe H1: where the file system's clock is read decides whether a save made after vfs's rename can be taken as vfs's own.

Run: uv run python <this file> <an empty directory on the file system to test>

For each order, each try stages a file, renames it onto its target, and then a person's save of the same size is
made in place on the target, straight after the rename. A record is "trusted and wrong" when it is settled by the
rule mtime_ns < reading and the target's later stat equals the record while the target holds the person's bytes.

Orders:
  after   - the clock is read once after the rename (the draft's step 12), one file at a time
  after512 - the same, read once after a chunk of 512 renames, each save made straight after its own rename
  before  - the clock is read once after the file is staged and closed and before the rename (the amended order)
  before512 - the same, read once a chunk of 512, after all are staged and before the first rename
  stamp   - the clock is read once a file before it is staged, and the staged file's modification time is set to
            that reading less one nanosecond before its stat is taken; the record is settled when its time is below
            the reading, which it always is
  stamp512 - the same, in chunks of 512, each save made straight after its own rename

Part 2, an unsettled record (a file staged with no stamp, standing for a record of a recent save): the record is not settled (the file's time is not below the reading), a later
change through vfs hashes the file, a person saves the same size in place after the hash, and the second look
compares the stat. "unseen" counts saves the second look did not see. With the guard, the clock is read before the
hash and a record whose time is not below that reading is left owed and not replaced.
"""

from __future__ import annotations

import hashlib
import os
import sys

ROOT = os.path.realpath(sys.argv[1])
STAGING = os.path.join(ROOT, ".vfs", "tmp")
LOCK = os.path.join(ROOT, ".vfs", "lock")
os.makedirs(STAGING, exist_ok=True)
open(LOCK, "w").close()
TRIES = 2000
CHUNK = 512


def file_system_now() -> int:
    os.utime(LOCK)
    return os.stat(LOCK).st_mtime_ns


def stage(name: str, body: bytes, stamp: int | None = None) -> tuple[str, os.stat_result]:
    temporary = os.path.join(STAGING, ".vfs-tmp-" + name)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o666)
    os.write(fd, body)
    if stamp is not None:
        os.utime(fd, ns=(stamp - 1, stamp - 1))
    os.fsync(fd)
    st = os.fstat(fd)
    os.close(fd)
    return temporary, st


def save_in_place(target: str, body: bytes) -> None:
    with open(target, "r+b") as handle:
        handle.write(body)


def key(st: os.stat_result) -> tuple[int, int, int]:
    return (st.st_size, st.st_mtime_ns, st.st_ino)


def run(order: str) -> tuple[int, int]:
    """Answer (settled, trusted and wrong) for TRIES files."""
    folder = os.path.join(ROOT, order)
    os.makedirs(folder)
    chunk = CHUNK if order.endswith("512") else 1
    settled = wrong = 0
    for start in range(0, TRIES, chunk):
        names = [f"f{i}.txt" for i in range(start, min(start + chunk, TRIES))]
        readings = {}
        staged = []
        for n in names:
            stamp = file_system_now() if order.startswith("stamp") else None
            readings[n] = stamp
            staged.append((os.path.join(folder, n), *stage(f"{order}-{n}", b"A" * 64, stamp)))
        reading = file_system_now() if order.startswith("before") else None
        for target, temporary, _ in staged:
            os.replace(temporary, target)
            save_in_place(target, b"B" * 64)
        if reading is None and not order.startswith("stamp"):
            reading = file_system_now()
        for target, _, st in staged:
            limit = readings[os.path.basename(target)] if order.startswith("stamp") else reading
            is_settled = st.st_mtime_ns < limit
            settled += is_settled
            wrong += is_settled and key(os.lstat(target)) == key(st)
    return settled, wrong


def run_unsettled(guard: bool) -> tuple[int, int, int]:
    """Answer (replaced, left owed, unseen saves replaced) for TRIES second changes through vfs."""
    folder = os.path.join(ROOT, f"unsettled-{'guard' if guard else 'plain'}")
    os.makedirs(folder)
    replaced = owed = unseen = 0
    for i in range(TRIES):
        target = os.path.join(folder, f"f{i}.txt")
        temporary, record = stage(f"u{guard}-{i}-a", b"A" * 64)
        os.replace(temporary, target)
        # A second change through vfs, at once: the record is vfs's own, most often not settled on a coarse clock.
        reading = file_system_now()
        if guard and not record.st_mtime_ns < reading:
            owed += 1
            continue
        with open(target, "rb") as handle:
            assert hashlib.sha256(handle.read()).digest() == hashlib.sha256(b"A" * 64).digest()
        first_look = os.lstat(target)
        save_in_place(target, b"B" * 64)  # the person's save, after the hash and before the second look
        temporary, _ = stage(f"u{guard}-{i}-b", b"C" * 64)
        second_look = os.lstat(target)
        if key(second_look) != key(first_look):
            os.unlink(temporary)
            continue
        os.replace(temporary, target)
        replaced += 1
        unseen += 1  # the save was in the file at the second look, and the rename replaced it
    return replaced, owed, unseen


if __name__ == "__main__":
    print(f"file system at {ROOT}: {os.uname().release}")
    for order in ("after", "after512", "before", "before512", "stamp", "stamp512"):
        settled, wrong = run(order)
        print(f"order {order:10}: {settled:5} of {TRIES} settled; settled records over the person's bytes behind an equal stat: {wrong}")
    for guard in (False, True):
        replaced, owed, unseen = run_unsettled(guard)
        name = "with the guard" if guard else "no guard     "
        print(f"unsettled record, {name}: replaced {replaced}, left owed {owed}, saves replaced unseen {unseen} of {TRIES}")
