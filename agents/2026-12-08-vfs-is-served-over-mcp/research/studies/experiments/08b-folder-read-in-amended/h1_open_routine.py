"""The open routine of spec 4, decision 12, run against the review's swaps on Linux.

Usage: uv run python h1_open_routine.py <empty scratch directory>
Each case lists a directory, swaps a name after the listing, and opens it by the routine.
"""

from __future__ import annotations

import errno
import os
import socket
import stat
import sys
import threading

FILE_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)
DIRECTORY_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
LINK_ERRNOS = {errno.ELOOP, errno.EMLINK}
GONE_ERRNOS = {errno.ENOENT, errno.ENOTDIR}
SPECIAL_ERRNOS = {errno.ENXIO, errno.EOPNOTSUPP}


def refusal(error: OSError) -> str:
    if error.errno in LINK_ERRNOS:
        return "symlink"
    if error.errno in GONE_ERRNOS:
        return "changing"
    if error.errno in SPECIAL_ERRNOS:
        return "special_file"
    return "unreadable"


def same(a: os.stat_result, b: os.stat_result) -> bool:
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def open_file(parent: int, name: str, listed: os.stat_result):
    try:
        fd = os.open(name, FILE_FLAGS, dir_fd=parent)
    except OSError as error:
        return None, refusal(error), error.errno
    status = os.fstat(fd)
    if not stat.S_ISREG(status.st_mode):
        os.close(fd)
        return None, "special_file", None
    # No identity check here: the descriptor chain and O_NOFOLLOW already prove a regular file inside the folder.
    os.set_blocking(fd, True)
    return fd, None, None


def open_directory(parent: int, name: str, listed: os.stat_result):
    try:
        fd = os.open(name, DIRECTORY_FLAGS, dir_fd=parent)
    except OSError as error:
        return None, refusal(error), error.errno
    status = os.fstat(fd)
    if not stat.S_ISDIR(status.st_mode):
        os.close(fd)
        return None, "changing", None
    return fd, None, None


def listed(parent: int, name: str) -> os.stat_result:
    with os.scandir(parent) as it:
        for entry in it:
            if entry.name == name:
                assert not entry.is_symlink()
                return entry.stat(follow_symlinks=False)
    raise LookupError(name)


def read(fd: int) -> bytes:
    with os.fdopen(fd, "rb") as handle:
        return handle.read()


def main(base: str) -> None:
    base = os.path.abspath(base)
    folder = os.path.join(base, "folder")
    outside = os.path.join(base, "outside")
    os.makedirs(os.path.join(folder, "d"))
    os.makedirs(outside)
    with open(os.path.join(outside, "secret.txt"), "w") as h:
        h.write("outside the folder\n")
    with open(os.path.join(outside, "a.txt"), "w") as h:
        h.write("outside a.txt\n")
    root = os.open(folder, DIRECTORY_FLAGS)
    target = os.path.join(folder, "d", "a.txt")

    def fresh() -> None:
        if os.path.lexists(target):
            os.unlink(target)
        with open(target, "w") as h:
            h.write("inside\n")

    print("platform", sys.platform, "python", sys.version.split()[0])
    print("os.open in supports_dir_fd", os.open in os.supports_dir_fd, "| os.stat in supports_dir_fd", os.stat in os.supports_dir_fd, "| os.scandir in supports_fd", os.scandir in os.supports_fd)

    # Case 0: the review's baseline, an open by path follows the swapped link.
    fresh()
    d_fd = os.open("d", DIRECTORY_FLAGS, dir_fd=root)
    before = listed(d_fd, "a.txt")
    os.unlink(target); os.symlink(os.path.join(outside, "secret.txt"), target)
    with open(target, "rb") as h:
        print("case 0, open by path after a swap to a link reads:", h.read())

    # Case 1: the routine on the same swap.
    fresh(); before = listed(d_fd, "a.txt")
    os.unlink(target); os.symlink(os.path.join(outside, "secret.txt"), target)
    fd, why, code = open_file(d_fd, "a.txt", before)
    print("case 1, file swapped for a link: descriptor", fd, "skip", why, "errno", code and errno.errorcode[code])

    # Case 2: swapped for a FIFO; the open must return at once.
    fresh(); before = listed(d_fd, "a.txt")
    os.unlink(target); os.mkfifo(target)
    result = []
    t = threading.Thread(target=lambda: result.append(open_file(d_fd, "a.txt", before)), daemon=True)
    t.start(); t.join(1.0)
    print("case 2, file swapped for a FIFO: returned within 1 s", bool(result), "result", result[0][:2] if result else None)

    # Case 3: swapped for another regular file, a new inode.
    fresh(); before = listed(d_fd, "a.txt")
    with open(target + ".new", "w") as h:
        h.write("replaced\n")
    os.replace(target + ".new", target)
    fd, why, code = open_file(d_fd, "a.txt", before)
    print("case 3, file replaced by rename with another regular file (an editor's save): inode moved", os.fstat(fd).st_ino != before.st_ino if fd is not None else None, "read", read(fd) if fd is not None else why)

    # Case 4: a Unix socket swapped in.
    fresh(); before = listed(d_fd, "a.txt")
    os.unlink(target)
    s = socket.socket(socket.AF_UNIX); s.bind(target)
    fd, why, code = open_file(d_fd, "a.txt", before)
    print("case 4, file swapped for a socket: descriptor", fd, "skip", why, "errno", code and errno.errorcode[code])
    s.close(); os.unlink(target)

    # Case 5: the unswapped file is read, and the descriptor is blocking.
    fresh(); before = listed(d_fd, "a.txt")
    fd, why, code = open_file(d_fd, "a.txt", before)
    print("case 5, unswapped file: blocking", os.get_blocking(fd), "bytes", read(fd))
    os.close(d_fd)

    # Case 6: a directory swapped for a link to an outside directory between its listing and its open.
    d_listed = listed(root, "d")
    os.rename(os.path.join(folder, "d"), os.path.join(base, "d-moved"))
    os.symlink(outside, os.path.join(folder, "d"))
    fd, why, code = open_directory(root, "d", d_listed)
    print("case 6, directory swapped for a link: descriptor", fd, "skip", why, "errno", code and errno.errorcode[code])
    os.unlink(os.path.join(folder, "d")); os.rename(os.path.join(base, "d-moved"), os.path.join(folder, "d"))

    # Case 7: a directory swapped for a link after it was opened; its files are opened by the held descriptor.
    d_listed = listed(root, "d")
    d_fd, why, _ = open_directory(root, "d", d_listed)
    fresh(); before = listed(d_fd, "a.txt")
    os.rename(os.path.join(folder, "d"), os.path.join(base, "d-moved"))
    os.symlink(outside, os.path.join(folder, "d"))
    fd, why, code = open_file(d_fd, "a.txt", before)
    print("case 7, directory swapped after its open: file read through the held descriptor:", read(fd) if fd is not None else why)
    os.close(d_fd)
    os.unlink(os.path.join(folder, "d")); os.rename(os.path.join(base, "d-moved"), os.path.join(folder, "d"))

    # Case 8: the identity check alone, the Windows sequence: lstat by path, open by path following links, fstat.
    fresh(); by_path = os.lstat(target)
    os.unlink(target); os.symlink(os.path.join(outside, "secret.txt"), target)
    fd = os.open(target, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    status = os.fstat(fd); os.close(fd)
    print("case 8, open by path that follows, identity equal to the listing:", same(status, by_path), "-> skip changing" if not same(status, by_path) else "-> READ")
    os.close(root)


if __name__ == "__main__":
    main(sys.argv[1])
