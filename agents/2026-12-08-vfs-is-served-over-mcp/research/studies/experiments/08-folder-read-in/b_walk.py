"""Probe B: what it costs to walk a tree, stat every file, and read and hash every file.

Run: uv run python b_walk.py <root> [cold]

With "cold", the page cache is dropped before each timed step (needs root).
Every figure is wall-clock on one machine and is a fact about that machine.
"""

from __future__ import annotations

import hashlib
import os
import stat
import sys
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


def drop_caches() -> None:
    os.sync()
    with open("/proc/sys/vm/drop_caches", "w") as handle:
        handle.write("3\n")


def timed(label: str, step: Callable[[], object], *, cold: bool) -> object:
    if cold:
        drop_caches()
    began = time.perf_counter()
    result = step()
    took = time.perf_counter() - began
    print(f"{label}: {took:.2f}s -> {result}")
    return result


def walk_and_lstat(root: str) -> tuple[int, int]:
    files = directories = 0
    for current, names, leaves in os.walk(root):
        directories += len(names)
        for leaf in leaves:
            os.lstat(os.path.join(current, leaf))
            files += 1
    return files, directories


def scandir_count(root: str) -> tuple[int, int]:
    """Count files with the directory entry's own type: no stat call per file."""
    files = directories = 0
    stack = [root]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    directories += 1
                    stack.append(entry.path)
                else:
                    files += 1
    return files, directories


def scandir_stat(root: str) -> tuple[int, int, int]:
    files = directories = size = 0
    stack = [root]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    directories += 1
                    stack.append(entry.path)
                else:
                    size += entry.stat(follow_symlinks=False).st_size
                    files += 1
    return files, directories, size


def ordered(root: str, prefix: str = "/") -> Iterator[tuple[str, os.stat_result | None]]:
    """Every path under *root* in the byte order of its full path, a directory before what it holds.

    A directory sorts twice among its siblings: once as its own name, and
    once as its name followed by a slash, where its children belong.
    """
    items: list[tuple[bytes, os.DirEntry[str], bool]] = []
    with os.scandir(root) as entries:
        for entry in entries:
            name = entry.name.encode("utf-8", "surrogateescape")
            if entry.is_dir(follow_symlinks=False):
                items.append((name, entry, False))
                items.append((name + b"/", entry, True))
            else:
                items.append((name, entry, False))
    items.sort(key=lambda item: item[0])
    for _, entry, descend in items:
        if descend:
            yield from ordered(entry.path, prefix + entry.name + "/")
        elif entry.is_dir(follow_symlinks=False):
            yield prefix + entry.name, None
        else:
            yield prefix + entry.name, entry.stat(follow_symlinks=False)


def ordered_walk(root: str) -> tuple[int, int, bool]:
    files = directories = 0
    last = b""
    in_order = True
    for path, found in ordered(root):
        key = path.encode("utf-8", "surrogateescape")
        in_order = in_order and key > last
        last = key
        if found is None:
            directories += 1
        else:
            files += 1
    return files, directories, in_order


def read_and_hash(root: str) -> tuple[int, int]:
    files = size = 0
    for path, found in ordered(root):
        if found is not None and stat.S_ISREG(found.st_mode):
            with open(root + path, "rb") as handle:
                body = handle.read()
            hashlib.sha256(body).digest()
            files += 1
            size += len(body)
    return files, size


def _hash_one(path: str) -> int:
    with open(path, "rb") as handle:
        body = handle.read()
    hashlib.sha256(body).digest()
    return len(body)


def read_and_hash_pooled(root: str, workers: int) -> tuple[int, int]:
    paths = [root + path for path, found in ordered(root) if found is not None]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        sizes = list(pool.map(_hash_one, paths, chunksize=256))
    return len(sizes), sum(sizes)


def decode_all(root: str) -> tuple[int, int, int]:
    """Read every file and decode it as UTF-8: how many are text, how many hold a NUL."""
    text = binary = nul = 0
    for path, found in ordered(root):
        if found is None:
            continue
        with open(root + path, "rb") as handle:
            body = handle.read()
        if b"\x00" in body:
            nul += 1
            continue
        try:
            body.decode("utf-8")
            text += 1
        except UnicodeDecodeError:
            binary += 1
    return text, binary, nul


def main(root: str, cold: bool) -> None:
    print("root", root, "cold" if cold else "warm", "cpus", os.cpu_count())
    timed("os.walk + lstat per file (files, directories)", lambda: walk_and_lstat(root), cold=cold)
    timed("scandir, count only, no stat (files, directories)", lambda: scandir_count(root), cold=cold)
    timed("scandir + stat per file (files, directories, bytes)", lambda: scandir_stat(root), cold=cold)
    timed("ordered walk + stat per file (files, directories, in byte order)", lambda: ordered_walk(root), cold=cold)
    timed("ordered walk + read + sha256, one thread (files, bytes)", lambda: read_and_hash(root), cold=cold)
    timed("read + sha256, four threads (files, bytes)", lambda: read_and_hash_pooled(root, 4), cold=cold)
    timed("read + utf-8 decode, one thread (text, not utf-8, holds NUL)", lambda: decode_all(root), cold=cold)

    tracemalloc.start()
    ordered_walk(root)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print("ordered walk peak traced memory bytes", peak)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]), len(sys.argv) > 2 and sys.argv[2] == "cold")
