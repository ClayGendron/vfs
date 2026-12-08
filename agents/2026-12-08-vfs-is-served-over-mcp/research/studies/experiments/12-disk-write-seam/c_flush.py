"""Probe C: what flushing each file and each changed directory adds to the replace routine.

Run: uv run python <this file> <an empty directory>

10,000 files of 4,096 bytes into 100 directories, staged under .vfs/tmp and renamed into place, on one thread,
in chunks of 256 files. Counts the flushes and times each one. The disk under the scratch folder is mounted
nobarrier, so a flush here does not wait for the device's own cache and costs less than on a disk with barriers.
"""

from __future__ import annotations

import os
import statistics
import sys
import time

FOLDER = os.path.realpath(sys.argv[1])
STAGING = os.path.join(FOLDER, ".vfs", "tmp")
FILES, DIRECTORIES, CHUNK, BODY = 10_000, 100, 256, b"x" * 4096
FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC


def run(label: str, *, flush_files: bool, flush_directories: bool, generation: int) -> None:
    file_flushes: list[int] = []
    directory_flushes: list[int] = []
    started = time.perf_counter()
    for first in range(0, FILES, CHUNK):
        changed: set[str] = set()
        for i in range(first, min(first + CHUNK, FILES)):
            directory = os.path.join(FOLDER, f"d{i % DIRECTORIES:02d}")
            temporary = os.path.join(STAGING, f".vfs-tmp-{os.getpid()}-{generation}-{i}")
            descriptor = os.open(temporary, FLAGS, 0o666)
            try:
                os.write(descriptor, BODY)
                if flush_files:
                    before = time.perf_counter_ns()
                    os.fsync(descriptor)
                    file_flushes.append(time.perf_counter_ns() - before)
                os.fstat(descriptor)
            finally:
                os.close(descriptor)
            os.replace(temporary, os.path.join(directory, f"f{i:05d}.txt"))
            changed.add(directory)
        if flush_directories:
            for directory in changed:
                descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    before = time.perf_counter_ns()
                    os.fsync(descriptor)
                    directory_flushes.append(time.perf_counter_ns() - before)
                finally:
                    os.close(descriptor)
    wall = time.perf_counter() - started
    print(f"{label}: {FILES} files in {wall:.2f} s, {FILES / wall:,.0f} files a second")
    for name, taken in (("file", file_flushes), ("directory", directory_flushes)):
        if taken:
            taken.sort()
            total = sum(taken) / 1e9
            print(
                f"    {len(taken)} {name} flushes, {total:.2f} s in all; microseconds each: "
                f"median {statistics.median(taken) / 1000:.0f}, 99th in 100 {taken[int(len(taken) * 0.99)] / 1000:.0f}, "
                f"max {taken[-1] / 1000:.0f}"
            )


def main() -> None:
    os.makedirs(STAGING, exist_ok=True)
    for d in range(DIRECTORIES):
        os.makedirs(os.path.join(FOLDER, f"d{d:02d}"), exist_ok=True)
    with open("/proc/self/mountinfo") as handle:
        options = next((line.strip() for line in handle if line.split()[4] == "/"), "?")
    print(f"root mount: {options}")
    run("new files, no flush", flush_files=False, flush_directories=False, generation=0)
    run("replaced, no flush", flush_files=False, flush_directories=False, generation=1)
    run("replaced, each file flushed", flush_files=True, flush_directories=False, generation=2)
    run("replaced, each file and each changed directory of a chunk flushed", flush_files=True, flush_directories=True, generation=3)
    run("replaced, no flush, again", flush_files=False, flush_directories=False, generation=4)


main()
