"""Probe 1: what Linux inotify itself does, read with no library in between.

    uv run --no-project --with watchfiles --with watchdog python 1_kernel.py
    unshare -U -r uv run --no-project --with watchfiles --with watchdog python 1_kernel.py limit

The first form runs every section. The second runs the watch-limit section alone inside a new user
namespace, whose own limit is lowered to 40 so that the machine's setting is left as it was.
Each section prints counts and event sequences; no figure here is a time.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from harness import (
    IN_CREATE,
    IN_MODIFY,
    IN_Q_OVERFLOW,
    RawInotify,
    machine,
    mask_names,
    scratch_folder,
    tally,
)

PAUSE = 0.3


def sysctl(name: str) -> str:
    return Path(f"/proc/sys/{name}").read_text(encoding="ascii").strip()


def show(raw: RawInotify, root: str, *, limit: int = 30) -> None:
    for event in raw.events[:limit]:
        print(f"    {event.line(root)}")
    if len(raw.events) > limit:
        print(f"    ... {len(raw.events) - limit} more")


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def section_limits() -> None:
    print("\n## The three limits on this machine")
    for name in ("fs/inotify/max_user_watches", "fs/inotify/max_queued_events", "fs/inotify/max_user_instances"):
        print(f"  {name} = {sysctl(name)}")
    with open("/proc/meminfo", encoding="ascii") as handle:
        print(f"  {handle.readline().strip()}")


def section_one_watch_per_directory() -> None:
    print("\n## One watch per directory, none per file")
    with scratch_folder("perdir") as root:
        for d in range(30):
            folder = Path(root, f"d{d:02d}")
            folder.mkdir()
            for f in range(10):
                Path(folder, f"f{f}.txt").write_text("x")
        raw = RawInotify(root)
        raw.start()
        print("  tree: 30 directories under the root, 300 files")
        print(f"  inotify_add_watch calls: {raw.add_watch_calls}")
        print(f"  watches the kernel holds (/proc/self/fdinfo): {raw.watch_count()}")
        raw.stop()


def section_no_recursion() -> None:
    print("\n## A watch on a directory does not cover its subdirectories")
    with scratch_folder("norec") as root:
        Path(root, "sub").mkdir()
        raw = RawInotify(root, follow_new_directories=False)
        raw.add_watch(root)
        Path(root, "top.txt").write_text("x")
        Path(root, "sub", "inner.txt").write_text("x")
        time.sleep(PAUSE)
        raw.events = raw.read_available()
        print("  watched: the root alone. Written: /top.txt and /sub/inner.txt")
        show(raw, root)
        print(f"  events naming inner.txt: {sum('inner.txt' in e.path for e in raw.events)}")
        os.close(raw.fd)


def section_watch_limit() -> None:
    print("\n## The watch limit: what the call that crosses it returns")
    limit_file = Path("/proc/sys/user/max_inotify_watches")
    before = limit_file.read_text().strip()
    limit_file.write_text("40")
    print(f"  user namespace limit lowered from {before} to {limit_file.read_text().strip()}")
    with scratch_folder("limit") as root:
        for d in range(60):
            Path(root, f"d{d:02d}").mkdir()
        raw = RawInotify(root)
        placed = 0
        try:
            for directory in [root, *sorted(str(p) for p in Path(root).iterdir())]:
                raw.add_watch(directory)
                placed += 1
        except OSError as error:
            print(f"  watches placed before the refusal: {placed}")
            print(f"  the refusal: errno {error.errno} ({os.strerror(error.errno)})")
        Path(root, "d00", "seen.txt").write_text("x")
        Path(root, "d59", "unseen.txt").write_text("x")
        time.sleep(PAUSE)
        events = raw.read_available()
        print(f"  events for a file in a watched directory: {sum('seen.txt' in e.path and '/d00/' in e.path for e in events)}")
        print(f"  events for a file in a directory past the limit: {sum('unseen.txt' in e.path for e in events)}")
        os.close(raw.fd)


def section_overflow() -> None:
    print("\n## The queue limit: what a reader that falls behind is told")
    with scratch_folder("overflow") as root:
        raw = RawInotify(root, mask=IN_CREATE, follow_new_directories=False)
        raw.add_watch(root)
        made = 20_000
        for n in range(made):
            os.close(os.open(f"{root}/f{n:05d}", os.O_CREAT | os.O_WRONLY))
        events = raw.read_available()
        overflow_at = next((i for i, e in enumerate(events) if e.mask & IN_Q_OVERFLOW), None)
        print(f"  files created while nothing was read: {made}")
        print(f"  events then read: {len(events)}")
        print(f"  CREATE events delivered: {sum(bool(e.mask & IN_CREATE) for e in events)}")
        print(f"  position of Q_OVERFLOW in the queue: {overflow_at} (0-based), mask {mask_names(events[overflow_at].mask)}")
        print(f"  path the overflow event names: {events[overflow_at].path}")
        print(f"  creations with no event: {made - sum(bool(e.mask & IN_CREATE) for e in events)}")
        os.close(os.open(f"{root}/after", os.O_CREAT | os.O_WRONLY))
        time.sleep(PAUSE)
        after = raw.read_available()
        print(f"  events for a file created after the queue was drained: {len(after)} ({tally(after)})")
        os.close(raw.fd)


def section_coalescing() -> None:
    print("\n## Identical events in a row are merged, so events cannot be counted")
    with scratch_folder("merge") as root:
        target = Path(root, "a.txt")
        target.write_text("x")
        raw = RawInotify(root, mask=IN_MODIFY, follow_new_directories=False)
        raw.add_watch(root)
        fd = os.open(target, os.O_WRONLY | os.O_APPEND)
        for _ in range(1_000):
            os.write(fd, b"y")
        os.close(fd)
        events = raw.read_available()
        print("  write() calls on one file while nothing was read: 1000")
        print(f"  MODIFY events then read: {len(events)}")
        os.close(raw.fd)


def section_renames() -> None:
    print("\n## Renames and moves")
    cases = [
        ("a file renamed inside one directory", lambda r: os.rename(f"{r}/in/a.txt", f"{r}/in/b.txt")),
        ("a file moved between two watched directories", lambda r: os.rename(f"{r}/in/a.txt", f"{r}/other/a.txt")),
        ("a file moved out of the watched tree", lambda r: os.rename(f"{r}/in/a.txt", f"{r}.outside/a.txt")),
        ("a file moved into the watched tree", lambda r: os.rename(f"{r}.outside/x.txt", f"{r}/in/x.txt")),
        ("a directory of 3 files renamed", lambda r: os.rename(f"{r}/in", f"{r}/renamed")),
        ("a directory of 3 files moved in from outside", lambda r: os.rename(f"{r}.outside/tree", f"{r}/tree")),
    ]
    for title, act in cases:
        with scratch_folder("mv") as root:
            outside = Path(f"{root}.outside")
            for folder in (Path(root, "in"), Path(root, "other"), outside, outside / "tree"):
                folder.mkdir(parents=True)
            for name in ("a.txt", "b2.txt", "c.txt"):
                Path(root, "in", name).write_text("x")
                Path(outside, "tree", name).write_text("x")
            Path(outside, "x.txt").write_text("x")
            keeps_old_table = title == "a directory of 3 files renamed"
            raw = RawInotify(root, follow_new_directories=not keeps_old_table)
            raw.start()
            act(root)
            time.sleep(PAUSE)
            cookies = {e.cookie for e in raw.events if e.cookie}
            print(f"  {title}: {len(raw.events)} events, {len(cookies)} distinct cookies")
            show(raw, root)
            if keeps_old_table:
                seen = len(raw.events)
                Path(root, "renamed", "a.txt").write_text("changed")
                time.sleep(PAUSE)
                print(f"  watches held after the rename: {raw.watch_count()} (the watch follows the directory)")
                print("  then /renamed/a.txt is written; a reader that kept its descriptor-to-path table reports:")
                for event in raw.events[seen:]:
                    print(f"    {event.line(root)}")
            raw.stop()
            for leftover in outside.rglob("*"):
                if leftover.is_file():
                    leftover.unlink()
            subprocess.run(["rm", "-rf", str(outside)], check=True, timeout=10)


def section_new_directory_race() -> None:
    print("\n## A file written into a directory before its watch is placed")
    with scratch_folder("race") as root:
        raw = RawInotify(root)
        raw.start()
        trials = 300
        script = "import os,sys\nfor n in range(%d):\n    d=f'{sys.argv[1]}/n{n:03d}'\n    os.mkdir(d)\n    open(d+'/f.txt','w').close()\n" % trials
        subprocess.run([sys.executable, "-c", script, root], check=True, timeout=30)
        time.sleep(1.0)
        directories = sum(bool(e.mask & IN_CREATE) and e.path.rsplit("/", 1)[-1].startswith("n") for e in raw.events)
        files = sum(bool(e.mask & IN_CREATE) and e.path.endswith("/f.txt") for e in raw.events)
        print(f"  another process made {trials} directories and wrote one file into each at once")
        print(f"  CREATE events for the directories: {directories}")
        print(f"  CREATE events for the files inside them: {files}")
        print(f"  files with no event: {trials - files}")
        raw.stop()


def section_root_removed() -> None:
    print("\n## The watched root is deleted, then made again")
    with scratch_folder("gone") as parent:
        root = f"{parent}/served"
        os.mkdir(root)
        Path(root, "a.txt").write_text("x")
        raw = RawInotify(root)
        raw.start()
        subprocess.run(["rm", "-rf", root], check=True, timeout=10)
        time.sleep(PAUSE)
        show(raw, root)
        print(f"  watches the kernel still holds: {raw.watch_count()}")
        seen = len(raw.events)
        os.mkdir(root)
        Path(root, "b.txt").write_text("x")
        time.sleep(PAUSE)
        print(f"  events after the root was made again and a file written: {len(raw.events) - seen}")
        raw.stop()


def section_unmount() -> None:
    print("\n## The file system under the watched root is unmounted")
    with scratch_folder("umount") as root:
        mounted = subprocess.run(["mount", "-t", "tmpfs", "none", root], capture_output=True, text=True, timeout=10)
        if mounted.returncode != 0:
            print(f"  not run: mount refused ({mounted.stderr.strip()})")
            return
        Path(root, "a.txt").write_text("x")
        raw = RawInotify(root)
        raw.start()
        Path(root, "a.txt").write_text("y")
        time.sleep(PAUSE)
        subprocess.run(["umount", "-l", root], check=True, timeout=10)
        time.sleep(PAUSE)
        show(raw, root)
        print(f"  watches the kernel still holds: {raw.watch_count()}")
        raw.stop()


def section_bind_mount() -> None:
    print("\n## A write through another mount of the same directory (a Linux bind mount)")
    with scratch_folder("bind-a") as real, scratch_folder("bind-b") as view:
        mounted = subprocess.run(["mount", "--bind", real, view], capture_output=True, text=True, timeout=10)
        if mounted.returncode != 0:
            print(f"  not run: mount refused ({mounted.stderr.strip()})")
            return
        try:
            raw = RawInotify(view)
            raw.start()
            Path(real, "a.txt").write_text("x")
            time.sleep(PAUSE)
            print("  watched: the bind mount. Written: a.txt through the original path")
            show(raw, view)
            raw.stop()
        finally:
            subprocess.run(["umount", view], check=True, timeout=10)


def section_pseudo_file_system() -> None:
    print("\n## A file system that sends no events: /proc")
    raw = RawInotify("/proc", follow_new_directories=False)
    raw.add_watch("/proc")
    child = subprocess.Popen(["sleep", "0.5"])
    appeared = Path(f"/proc/{child.pid}").is_dir()
    child.wait(timeout=5)
    time.sleep(PAUSE)
    events = raw.read_available()
    print("  inotify_add_watch('/proc'): accepted")
    print(f"  a process was started and ended; /proc/<pid> appeared: {appeared}; still there: {Path(f'/proc/{child.pid}').exists()}")
    print(f"  events read: {len(events)}")
    os.close(raw.fd)
    with open("/proc/self/mountinfo", encoding="utf-8") as handle:
        kinds = sorted({line.split(" - ", 1)[1].split()[0] for line in handle})
    print(f"  file system types in /proc/self/mountinfo: {', '.join(kinds)}")


def main() -> None:
    print(f"machine: {machine()}; Python {sys.version.split()[0]}; scratch on ext4")
    if sys.argv[1:] == ["limit"]:
        section_watch_limit()
        return
    section_limits()
    section_one_watch_per_directory()
    section_no_recursion()
    section_overflow()
    section_coalescing()
    section_renames()
    section_new_directory_race()
    section_root_removed()
    section_unmount()
    section_bind_mount()
    section_pseudo_file_system()


if __name__ == "__main__":
    main()
