"""Probe 8: lag. From a write to the event, and to the batch a library hands over.

    uv run --no-project --with watchfiles --with watchdog python 8_lag.py

Every figure printed here is a wall-clock measurement on this machine. It shows which setting the
lag follows, and is not a figure a test may assert.
"""

from __future__ import annotations

import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

from harness import IN_CLOSE_WRITE, IN_MODIFY, RawInotify, WatchdogObserver, WatchfilesObserver, machine, scratch_folder

TRIALS = 20


def summary(samples: list[float]) -> str:
    if not samples:
        return "no samples"
    ordered = sorted(samples)
    return f"min {ordered[0]:.1f}, median {statistics.median(ordered):.1f}, max {ordered[-1]:.1f} ms over {len(ordered)}"


def first_after(stamps: list[int], moment: int) -> float | None:
    later = [stamp for stamp in stamps if stamp >= moment]
    return (later[0] - moment) / 1e6 if later else None


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def section_one_write() -> None:
    print("\n## One write in place to an existing file, 20 times, 2.5 seconds apart; the clock starts before write()")
    with scratch_folder("lag") as root:
        target = Path(root, "a.txt")
        target.write_text("first\n")
        raw = RawInotify(root)
        raw.start()
        observers = {
            "watchfiles, defaults (debounce 1600, step 50)": WatchfilesObserver(root),
            "watchfiles, step 10": WatchfilesObserver(root, step=10),
            "watchfiles, step 200": WatchfilesObserver(root, step=200),
        }
        dog = WatchdogObserver(root)
        for observer in (*observers.values(), dog):
            observer.start()
        closes: list[int] = []
        for trial in range(TRIALS):
            fd = os.open(target, os.O_WRONLY)
            closes.append(time.monotonic_ns())
            os.write(fd, f"trial {trial:02d}\n".encode())
            os.close(fd)
            time.sleep(2.5)
        for observer in (*observers.values(), dog):
            observer.stop()
        raw.stop()
        raw_stamps = [event.at_ns for event in raw.events if event.mask & IN_CLOSE_WRITE]
        print(f"  raw inotify, write to CLOSE_WRITE read: {summary([s for c in closes if (s := first_after(raw_stamps, c)) is not None])}")
        dog_stamps = [at for at, kind, _, _ in dog.events if kind == "FileClosed"]
        print(f"  watchdog, write to FileClosed handler: {summary([s for c in closes if (s := first_after(dog_stamps, c)) is not None])}")
        for name, observer in observers.items():
            stamps = [at for at, _ in observer.batches]
            lags = [s for c in closes if (s := first_after(stamps, c)) is not None]
            print(f"  {name}, write to batch: {summary(lags)}; batches {len(stamps)}")


def section_one_file_written_slowly() -> None:
    print("\n## One file written in 10 pieces 300 ms apart, then closed")
    with scratch_folder("slow") as root:
        raw = RawInotify(root)
        raw.start()
        library = WatchfilesObserver(root)
        library.start()
        started = time.monotonic_ns()
        sizes_at: list[tuple[float, int]] = []
        with open(f"{root}/big.bin", "wb") as handle:
            for _ in range(10):
                handle.write(b"x" * 1000)
                handle.flush()
                time.sleep(0.3)
        closed = (time.monotonic_ns() - started) / 1e6
        time.sleep(2.5)
        library.stop()
        raw.stop()
        modifies = [(event.at_ns - started) / 1e6 for event in raw.events if event.mask & IN_MODIFY]
        closes = [(event.at_ns - started) / 1e6 for event in raw.events if event.mask & IN_CLOSE_WRITE]
        print(f"  the writer closed the file at {closed:.0f} ms; its final size is 10000 bytes")
        print(f"  raw MODIFY events: {len(modifies)}, the first at {modifies[0]:.0f} ms; raw CLOSE_WRITE events: {len(closes)}, at {closes[0]:.0f} ms")
        for at, batch in library.batches:
            moment = (at - started) / 1e6
            written = min(10, int(moment // 300) + 1) * 1000 if moment < closed else 10000
            sizes_at.append((moment, written))
            kinds = ", ".join(kind for kind, _ in batch)
            print(f"  watchfiles batch at {moment:.0f} ms: {kinds}; bytes the writer had written by then: {written}")
        early = sum(1 for moment, _ in sizes_at if moment < closed)
        print(f"  watchfiles batches handed over before the writer closed: {early} of {len(sizes_at)}")


def section_many_files_written_steadily() -> None:
    print("\n## A new file every 20 ms for 5 seconds (250 files): when batches are cut")
    with scratch_folder("steady") as root:
        library = WatchfilesObserver(root)
        library.start()
        started = time.monotonic_ns()
        script = "import sys,time\nfor n in range(250):\n    open(f'{sys.argv[1]}/f{n:03d}','w').close()\n    time.sleep(0.02)\n"
        subprocess.run([sys.executable, "-c", script, root], check=True, timeout=30)
        time.sleep(2.5)
        library.stop()
        for at, batch in library.batches:
            print(f"  watchfiles batch at {(at - started) / 1e6:.0f} ms: {len(batch)} changes")
        gaps = [(b[0] - a[0]) / 1e6 for a, b in zip(library.batches, library.batches[1:], strict=False)]
        if gaps:
            print(f"  gaps between batches: {', '.join(f'{gap:.0f}' for gap in gaps)} ms")


def main() -> None:
    print(f"machine: {machine()}; Python {sys.version.split()[0]}; scratch on ext4; load average {os.getloadavg()[0]:.2f}")
    section_one_write()
    section_one_file_written_slowly()
    section_many_files_written_steadily()


if __name__ == "__main__":
    main()
