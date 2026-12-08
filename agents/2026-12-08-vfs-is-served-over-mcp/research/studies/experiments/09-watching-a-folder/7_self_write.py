"""Probe 7: the facts a watcher holds that could tell the server's own write from a person's.

    uv run --no-project --with watchfiles --with watchdog python 7_self_write.py

An inotify event names a path and a kind and nothing else, so the only facts are what `stat` says
about the file when the event is handled, set against what the writer recorded when it wrote.
Counts are the evidence.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

from harness import RawInotify, machine, scratch_folder, tally

Fields = tuple[int, int, int]


def fields(status: os.stat_result) -> Fields:
    return (status.st_ino, status.st_size, status.st_mtime_ns)


def own_write(target: str, body: bytes, temporary: str) -> tuple[Fields, int]:
    """Write a temporary file, record what fstat says, rename it over the target."""
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    os.write(fd, body)
    os.fsync(fd)
    status = os.fstat(fd)
    os.close(fd)
    os.replace(temporary, target)
    return fields(status), status.st_ctime_ns


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def section_expectation_survives_the_rename(root: str) -> None:
    print("\n## A record taken before the rename still matches the file after it")
    target = f"{root}/notes/a.txt"
    recorded, ctime_before = own_write(target, b"written by the server\n", f"{root}/notes/.a.txt.tmp")
    after = os.lstat(target)
    print(f"  (inode, size, mtime_ns) recorded from the open temporary file: {recorded}")
    print(f"  the same three fields of the target after the rename:           {fields(after)}")
    print(f"  equal: {recorded == fields(after)}; ctime_ns moved by the rename: {after.st_ctime_ns != ctime_before}")


def section_what_a_later_change_moves(root: str) -> None:
    print("\n## Which of the three fields each later change by someone else moves")
    cases = {
        "an edit in place, same length": lambda t: Path(t).open("r+b").write(b"WRITTEN"),
        "an append": lambda t: Path(t).open("ab").write(b"more\n"),
        "a save through a temporary file and a rename": lambda t: (Path(t + ".x").write_bytes(b"written by the server\n"), os.replace(t + ".x", t)),
        "touch": lambda t: os.utime(t),
        "chmod": lambda t: os.chmod(t, 0o600),
        "nothing": lambda t: None,
    }
    for title, act in cases.items():
        target = f"{root}/notes/case.txt"
        recorded, _ = own_write(target, b"written by the server\n", f"{root}/notes/.case.tmp")
        time.sleep(0.02)
        act(target)
        now = fields(os.lstat(target))
        moved = [name for name, a, b in zip(("inode", "size", "mtime_ns"), recorded, now, strict=True) if a != b]
        print(f"  {title}: moved {moved or 'none'}; reads as the server's own write: {recorded == now}")


def section_same_length_rewrite_at_once(root: str) -> None:
    print("\n## A same-length edit in place, made at once after the server's write, 2,000 times")
    target = f"{root}/notes/race.txt"
    hidden = 0
    steps: list[int] = []
    for n in range(2_000):
        recorded, _ = own_write(target, b"server %06d\n" % n, f"{root}/notes/.race.tmp")
        with open(target, "r+b") as handle:
            handle.write(b"person %06d\n" % n)
        now = fields(os.lstat(target))
        hidden += recorded == now
        steps.append(now[2] - recorded[2])
    positive = sorted(step for step in steps if step > 0)
    print(f"  edits whose three fields equal the server's record (a change that would be skipped): {hidden} of 2000")
    if positive:
        print(f"  smallest and median step of mtime_ns between the two writes: {positive[0]} ns, {positive[len(positive) // 2]} ns")

    hidden = 0
    for n in range(2_000):
        fd = os.open(target, os.O_WRONLY | os.O_TRUNC)
        os.write(fd, b"first  %06d\n" % n)
        os.close(fd)
        first = os.lstat(target).st_mtime_ns if n % 2 else None
        fd = os.open(target, os.O_WRONLY)
        os.write(fd, b"second %06d\n" % n)
        os.close(fd)
        second = os.lstat(target).st_mtime_ns
        if first is not None:
            hidden += first == second
    print(f"  two writes in place with a stat between them: equal mtime_ns in {hidden} of 1000 pairs")


def section_events_of_an_own_write(root: str) -> None:
    print("\n## What the watcher is sent for the server's own write, by where the temporary file is")
    os.makedirs(f"{root}/.vfs/tmp")
    for title, temporary in (
        ("temporary file beside the target", f"{root}/notes/.a.txt.tmp"),
        ("temporary file under .vfs/tmp", f"{root}/.vfs/tmp/a.txt.tmp"),
    ):
        raw = RawInotify(root)
        raw.start()
        own_write(f"{root}/notes/a.txt", b"written by the server again\n", temporary)
        time.sleep(0.3)
        raw.stop()
        outside = [event for event in raw.events if "/.vfs" not in event.path]
        print(f"  {title}: {len(raw.events)} events, {len(outside)} of them outside .vfs")
        for event in outside:
            print(f"    {event.line(root)}")


def section_events_of_the_database(root: str) -> None:
    print("\n## What the watcher is sent for 100 commits to .vfs/storage.db")
    for mode in ("wal", "delete"):
        database = f"{root}/.vfs/storage-{mode}.db"
        connection = sqlite3.connect(database, isolation_level=None)
        connection.execute(f"PRAGMA journal_mode={mode}")
        connection.execute("CREATE TABLE t (n INTEGER)")
        raw = RawInotify(root)
        raw.start()
        for n in range(100):
            connection.execute("INSERT INTO t VALUES (?)", (n,))
        time.sleep(0.3)
        raw.stop()
        connection.close()
        names = Counter(event.path.rsplit("/", 1)[-1] for event in raw.events)
        outside = sum(1 for event in raw.events if "/.vfs" not in event.path)
        print(f"  journal_mode={mode}: {len(raw.events)} events ({tally(raw.events)})")
        print(f"    by file: {dict(sorted(names.items()))}; outside .vfs: {outside}")


def main() -> None:
    print(f"machine: {machine()}; Python {sys.version.split()[0]}; scratch on ext4")
    with scratch_folder("own") as root:
        os.mkdir(f"{root}/notes")
        section_expectation_survives_the_rename(root)
        section_what_a_later_change_moves(root)
        section_same_length_rewrite_at_once(root)
        section_events_of_an_own_write(root)
        section_events_of_the_database(root)


if __name__ == "__main__":
    main()
