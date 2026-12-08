"""Probe 4: bursts. Thousands of files change at once; what arrives, in how many batches, and what is missed.

    uv run --no-project --with watchfiles --with watchdog python 4_bursts.py [notify_probe binary]
    uv run --no-project --with watchfiles --with watchdog python 4_bursts.py repeat

Each burst is made by another process. Three observers watch: the raw inotify queue, `watchfiles`
with its defaults and no filter, and `watchdog` with its defaults. Counts are the evidence. The two
millisecond figures in each block are measurements on this machine and nothing else.

The last section needs the small Rust program under notify_probe/, built with `cargo build --release`.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from harness import IN_Q_OVERFLOW, Seen, machine, observe, scratch_folder, tally

DEADLINE = 120

WRITE_FILES = """
import os, sys
root, directories, per_directory, make = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] == "mkdir"
for d in range(directories):
    folder = f"{root}/d{d:04d}" if directories > 1 or make else root
    if make:
        os.mkdir(folder)
    for f in range(per_directory):
        with open(f"{folder}/f{f:05d}.txt", "wb") as handle:
            handle.write(b"body of the file\\n")
"""


def run(*argv: str, cwd: str | None = None) -> None:
    subprocess.run(argv, cwd=cwd, check=True, timeout=DEADLINE, capture_output=True)


def files_under(root: str, *, skip: str = "/.git/") -> set[str]:
    found = set()
    for folder, _, names in os.walk(root):
        for name in names:
            path = f"{folder}/{name}"
            if skip not in path:
                found.add(path)
    return found


def measure(title: str, root: str, act: Callable[[str], None], expected: Callable[[str], set[str]], *, settle: float = 4.0) -> Seen:
    """Run one burst under the observers; print what each saw of the paths `expected` names afterwards."""
    print(f"\n## {title}")
    with observe(root, settle=settle) as seen:
        started = time.monotonic_ns()
        act(root)
        acted_ms = (time.monotonic_ns() - started) / 1e6
    wanted = expected(root)
    raw_paths = {event.path for event in seen.raw.events}
    overflowed = sum(bool(event.mask & IN_Q_OVERFLOW) for event in seen.raw.events)
    print(f"  the burst: {len(wanted)} paths; the process that made it ran for {acted_ms:.0f} ms")
    print(f"  raw inotify: {len(seen.raw.events)} events ({tally(seen.raw.events)})")
    print(f"    paths with no raw event: {len(wanted - raw_paths)}; Q_OVERFLOW events: {overflowed}")
    library = seen.by_watchfiles
    assert library is not None
    sizes = [len(batch) for _, batch in library.batches]
    reported = library.paths()
    print(f"  watchfiles: {len(sizes)} batches, sizes {sizes[:12]}{' ...' if len(sizes) > 12 else ''}, {sum(sizes)} changes")
    kinds = Counter(kind for _, batch in library.batches for kind, _ in batch)
    print(f"    changes by kind: {dict(sorted(kinds.items()))}")
    print(f"    paths never reported: {len(wanted - reported)}; raised: {library.error!r}")
    if library.batches:
        first = (library.batches[0][0] - started) / 1e6
        last = (library.batches[-1][0] - started) / 1e6
        print(f"    first batch {first:.0f} ms after the burst began, last batch {last:.0f} ms")
    dog = seen.by_watchdog
    assert dog is not None
    dog_kinds = Counter(kind for _, kind, _, _ in dog.events)
    print(f"  watchdog: {len(dog.events)} events ({', '.join(f'{k} {v}' for k, v in sorted(dog_kinds.items()))})")
    print(f"    paths never reported: {len(wanted - dog.paths())}; EventsLost events: {dog_kinds.get('EventsLost', 0)}")
    return seen


# ---------------------------------------------------------------------------
# The bursts
# ---------------------------------------------------------------------------


def ten_thousand_in_one_directory(root: str) -> None:
    run(sys.executable, "-c", WRITE_FILES, f"{root}/inbox", "1", "10000", "existing")


def ten_thousand_in_new_directories(root: str) -> None:
    run(sys.executable, "-c", WRITE_FILES, root, "1000", "10", "mkdir")


def unpack_archive(root: str) -> None:
    run("tar", "-xf", f"{root}.tar", "-C", root)


def git_checkout(root: str) -> None:
    run("git", "checkout", "-q", "other", cwd=root)


def remove_tree(root: str) -> None:
    run("rm", "-rf", f"{root}/tree")


def section_bursts() -> None:
    with scratch_folder("burst1") as root:
        os.mkdir(f"{root}/inbox")
        measure("10,000 files written into one existing directory", root, ten_thousand_in_one_directory, files_under)

    with scratch_folder("burst2") as root:
        measure("10,000 files written into 1,000 new directories", root, ten_thousand_in_new_directories, files_under)

    with scratch_folder("burst3") as root, scratch_folder("burst3src") as source:
        run(sys.executable, "-c", WRITE_FILES, source, "1000", "10", "mkdir")
        run("tar", "-cf", f"{root}.tar", "-C", source, ".")
        measure("An archive of 1,000 directories and 10,000 files unpacked with tar", root, unpack_archive, files_under)
        os.unlink(f"{root}.tar")

    with scratch_folder("burst4") as root:
        run(sys.executable, "-c", WRITE_FILES, root, "300", "10", "mkdir")
        git = ("git", "-c", "user.name=probe", "-c", "user.email=probe@example.invalid", "-c", "init.defaultBranch=main")
        run(*git, "init", "-q", cwd=root)
        run(*git, "add", "-A", cwd=root)
        run(*git, "commit", "-q", "-m", "first", cwd=root)
        run(*git, "checkout", "-q", "-b", "other", cwd=root)
        for path in files_under(root):
            with open(path, "ab") as handle:
                handle.write(b"a line the other branch adds\n")
        run(*git, "commit", "-q", "-am", "second", cwd=root)
        run(*git, "checkout", "-q", "main", cwd=root)
        seen = measure("git checkout of a branch that changes 3,000 files", root, git_checkout, files_under)
        inside = [event for event in seen.raw.events if "/.git" in event.path]
        one = next(event.path for event in seen.raw.events if event.path.endswith("/d0000/f00000.txt"))
        print(f"    raw events under /.git: {len(inside)} of {len(seen.raw.events)}")
        print("    raw sequence for one checked-out file:")
        for event in seen.raw.events:
            if event.path == one:
                print(f"      {event.line(root)}")
        library = seen.by_watchfiles
        assert library is not None
        both = library.paths("added") & library.paths("deleted")
        print(f"    watchfiles paths reported both added and deleted: {len(both - {p for p in both if '/.git' in p})}")

    with scratch_folder("burst5") as root:
        os.mkdir(f"{root}/tree")
        run(sys.executable, "-c", WRITE_FILES, f"{root}/tree", "1000", "10", "mkdir")
        gone = files_under(root)
        measure("rm -rf of 1,000 directories and 10,000 files", root, remove_tree, lambda _: gone)


def section_overflow_in_the_libraries() -> None:
    print("\n## Four processes write 200,000 files at once: does a library fall behind, and does it say so")
    with scratch_folder("flood") as root:
        for writer in range(4):
            os.mkdir(f"{root}/w{writer}")
        with observe(root, settle=6.0) as seen:
            writers = [
                subprocess.Popen([sys.executable, "-c", WRITE_FILES, f"{root}/w{writer}", "1", "50000", "existing"])
                for writer in range(4)
            ]
            for writer in writers:
                writer.wait(timeout=DEADLINE)
        wanted = files_under(root)
        library, dog = seen.by_watchfiles, seen.by_watchdog
        assert library is not None and dog is not None
        raw_overflows = sum(bool(event.mask & IN_Q_OVERFLOW) for event in seen.raw.events)
        print(f"  files written: {len(wanted)}")
        print(f"  raw reader (Python): {len(seen.raw.events)} events, Q_OVERFLOW seen {raw_overflows} times")
        missed = len(wanted - library.paths())
        sizes = [len(batch) for _, batch in library.batches]
        print(f"  watchfiles: {len(sizes)} batches, largest {max(sizes, default=0)}, paths never reported {missed}, raised {library.error!r}")
        dog_kinds = Counter(kind for _, kind, _, _ in dog.events)
        print(f"  watchdog: {len(dog.events)} events, paths never reported {len(wanted - dog.paths())}, EventsLost events {dog_kinds.get('EventsLost', 0)}")


def section_notify_slow_consumer(binary: str) -> None:
    print("\n## The notify crate (8.2.1) with a consumer that takes 200 microseconds an event")
    with scratch_folder("notify") as root:
        os.mkdir(f"{root}/inbox")
        probe = subprocess.Popen([binary, root, "200", "14", "6"], stdout=subprocess.PIPE, text=True)
        assert probe.stdout is not None
        assert probe.stdout.readline().strip() == "ready"
        run(sys.executable, "-c", WRITE_FILES, f"{root}/inbox", "1", "30000", "existing")
        out, _ = probe.communicate(timeout=DEADLINE)
        print("  30,000 files written into one directory while the handler sleeps 200 microseconds an event")
        for line in out.splitlines():
            print(f"    {line.replace(root, '')}")

    print("\n## The same watcher driven through `watchfiles` with its debug output on")
    with scratch_folder("wfdebug") as root:
        os.mkdir(f"{root}/inbox")
        script = (
            "import sys, threading, watchfiles\n"
            "stop = threading.Event()\n"
            "threading.Timer(12, stop.set).start()\n"
            "seen = set()\n"
            "batches = 0\n"
            "for changes in watchfiles.watch(sys.argv[1], watch_filter=None, stop_event=stop, debug=True):\n"
            "    batches += 1\n"
            "    seen.update(path for _, path in changes)\n"
            "print(f'batches={batches} paths={len(seen)}')\n"
        )
        with open(f"{root}.err", "wb") as err:
            watcher = subprocess.Popen([sys.executable, "-c", script, root], stdout=subprocess.PIPE, stderr=err, text=True)
            time.sleep(1.0)
            run(sys.executable, "-c", WRITE_FILES, f"{root}/inbox", "1", "60000", "existing")
            out, _ = watcher.communicate(timeout=DEADLINE)
        lines = Path(f"{root}.err").read_text(errors="replace").splitlines()
        rescans = [line for line in lines if "Rescan" in line]
        print("  60,000 files written into one directory; debug output makes the handler print each raw event")
        print(f"  files on the disk: {len(files_under(root))}; watchfiles answered: {out.strip()}")
        print(f"  debug lines: {len(lines)}; lines carrying a Rescan flag: {len(rescans)}")
        for line in rescans[:3]:
            print(f"    {line.replace(root, '')}")
        os.unlink(f"{root}.err")


def section_repeat_new_directories() -> None:
    print("\n## The new-directory burst five more times: how many files `watchfiles` never reports")
    for attempt in range(1, 6):
        with scratch_folder("again") as root, observe(root, settle=3.0) as seen:
            ten_thousand_in_new_directories(root)
            wanted = files_under(root)
        library, dog = seen.by_watchfiles, seen.by_watchdog
        assert library is not None and dog is not None
        folders = sum(1 for path in library.paths("added") if path not in wanted)
        print(
            f"  run {attempt}: files {len(wanted)}, never reported by watchfiles {len(wanted - library.paths())}, "
            f"new directories it reported {folders} of 1000, never reported by watchdog {len(wanted - dog.paths())}"
        )


def main() -> None:
    print(f"machine: {machine()}; Python {sys.version.split()[0]}; scratch on ext4")
    print(f"fs.inotify.max_queued_events = {Path('/proc/sys/fs/inotify/max_queued_events').read_text().strip()}")
    if sys.argv[1:] == ["repeat"]:
        section_repeat_new_directories()
        return
    section_bursts()
    section_overflow_in_the_libraries()
    if len(sys.argv) > 1:
        section_notify_slow_consumer(sys.argv[1])


if __name__ == "__main__":
    main()
