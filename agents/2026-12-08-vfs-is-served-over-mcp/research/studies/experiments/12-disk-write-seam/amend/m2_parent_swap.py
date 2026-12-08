"""Probe M2: a parent directory swapped for a symbolic link after it was checked, by path and by directory descriptor.

Run: uv run python <this file> <an empty directory>

Each case builds folder/a/ (a real directory holding f.txt) and outside/ beside the folder. The routine checks or
opens the parent, then the swap is made at a fixed point (the seam a test would use): folder/a is renamed to
folder/a.moved and a link folder/a -> outside is made. Then the routine does its one call. The case reports where
the call landed: inside the folder, outside it, or refused.

By path: the parent is checked once with realpath, and every later call names the full path.
By descriptor: the folder is opened, each segment below it is opened with O_DIRECTORY | O_NOFOLLOW relative to the
descriptor above, and every later call is relative to the parent's descriptor (dir_fd, src_dir_fd, dst_dir_fd).
A file whose mode is changed is opened relative to its parent with O_NOFOLLOW | O_NONBLOCK and changed by fchmod.
"""

from __future__ import annotations

import os
import shutil
import stat
import sys

BASE = os.path.realpath(sys.argv[1])
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
CREATE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC


def build() -> tuple[str, str, str]:
    shutil.rmtree(BASE, ignore_errors=True)
    folder, outside = os.path.join(BASE, "folder"), os.path.join(BASE, "outside")
    staging = os.path.join(folder, ".vfs", "tmp")
    os.makedirs(os.path.join(folder, "a"))
    os.makedirs(staging)
    os.makedirs(outside)
    for where in (os.path.join(folder, "a"), outside):
        with open(os.path.join(where, "f.txt"), "wb") as handle:
            handle.write(b"old")
        os.mkdir(os.path.join(where, "d"))
    return folder, outside, staging


def swap(folder: str, outside: str) -> None:
    os.rename(os.path.join(folder, "a"), os.path.join(folder, "a.moved"))
    os.symlink(outside, os.path.join(folder, "a"))


def walk(folder_fd: int, segments: list[str]) -> int:
    """Open each segment below the folder's descriptor, refusing a link at any of them."""
    current = os.dup(folder_fd)
    for segment in segments:
        try:
            following = os.open(segment, DIRECTORY, dir_fd=current)
        finally:
            os.close(current)
        current = following
    return current


def staged(staging: str) -> str:
    temporary = os.path.join(staging, ".vfs-tmp-1")
    fd = os.open(temporary, CREATE, 0o666)
    os.write(fd, b"new")
    os.close(fd)
    return temporary


def landed(folder: str, outside: str) -> str:
    try:
        with open(os.path.join(outside, "f.txt"), "rb") as handle:
            out = handle.read()
    except FileNotFoundError:
        out = b"removed"
    places = []
    if out != b"old" or not os.path.isdir(os.path.join(outside, "d")) or os.path.exists(os.path.join(outside, "n")):
        places.append("OUTSIDE")
    if os.path.exists(os.path.join(outside, "f.txt")) and stat.S_IMODE(os.stat(os.path.join(outside, "f.txt")).st_mode) & 0o100:
        places.append("OUTSIDE (mode)")
    return ", ".join(places) or "inside the folder only"


def by_path(op: str) -> str:
    folder, outside, staging = build()
    parent = os.path.join(folder, "a")
    assert os.path.realpath(parent) == parent  # the check, once
    temporary = staged(staging) if op == "replace" else None
    swap(folder, outside)
    target = os.path.join(parent, "f.txt")
    try:
        if op == "replace":
            os.replace(temporary, target)
        elif op == "unlink":
            os.unlink(target)
        elif op == "mkdir":
            os.mkdir(os.path.join(parent, "n"))
        elif op == "rmdir":
            os.rmdir(os.path.join(parent, "d"))
        elif op == "chmod":
            os.chmod(target, 0o755)
    except OSError as error:
        return f"refused: {error.strerror}"
    return landed(folder, outside)


def by_descriptor(op: str, swap_first: bool = False) -> str:
    folder, outside, staging = build()
    folder_fd = os.open(folder, DIRECTORY)
    if swap_first:
        swap(folder, outside)
    try:
        staging_fd = walk(folder_fd, [".vfs", "tmp"])
        parent_fd = walk(folder_fd, ["a"])
    except OSError as error:
        return f"refused at the walk: {error.strerror}"
    if op == "replace":
        staged(staging)
    if not swap_first:
        swap(folder, outside)
    try:
        if op == "replace":
            os.replace(".vfs-tmp-1", "f.txt", src_dir_fd=staging_fd, dst_dir_fd=parent_fd)
        elif op == "unlink":
            os.unlink("f.txt", dir_fd=parent_fd)
        elif op == "mkdir":
            os.mkdir("n", dir_fd=parent_fd)
        elif op == "rmdir":
            os.rmdir("d", dir_fd=parent_fd)
        elif op == "chmod":
            fd = os.open("f.txt", FILE, dir_fd=parent_fd)
            assert stat.S_ISREG(os.fstat(fd).st_mode)
            os.fchmod(fd, 0o755)
            os.close(fd)
    except OSError as error:
        return f"refused: {error.strerror}"
    finally:
        os.close(parent_fd)
        os.close(staging_fd)
        os.close(folder_fd)
    return landed(folder, outside)


if __name__ == "__main__":
    print(f"under {BASE}; dir_fd for open, stat, mkdir, rename, unlink, rmdir:",
          all(f in os.supports_dir_fd for f in (os.open, os.stat, os.mkdir, os.rename, os.unlink, os.rmdir)))
    for op in ("replace", "unlink", "mkdir", "rmdir", "chmod"):
        print(f"{op:8} by path, swap after the check:        {by_path(op)}")
        print(f"{op:8} by descriptor, swap after the open:   {by_descriptor(op)}")
        print(f"{op:8} by descriptor, link there at the walk: {by_descriptor(op, swap_first=True)}")
    shutil.rmtree(BASE, ignore_errors=True)
