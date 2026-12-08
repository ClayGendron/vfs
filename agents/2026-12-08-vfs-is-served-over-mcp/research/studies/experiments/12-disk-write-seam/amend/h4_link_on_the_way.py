"""Probe H4: a symbolic link on the way to a path, judged by the look as drafted and as amended.

Run: uv run python <this file> <an empty directory>

The walk opens each segment below the folder with O_DIRECTORY | O_NOFOLLOW relative to the descriptor above, after
an fstatat of the segment with no link followed (the `listed` status). An OSError from the open is mapped as spec 4's
FolderOpener maps it: ELOOP and EMLINK are "symlink", ENOENT and ENOTDIR are "changing", any other "unreadable".
As drafted, the walk opens every segment. As amended, a segment whose listed status is a link is refused "symlink"
before it is opened. The look's judgement is spec 6's decision 22; a "changing" path is refused conflict, brought
in (the pass skips it, so nothing changes), and looked at again, whose answer is decision 23's table.
Each case is tried three times, as a client that reads and retries would.
"""

from __future__ import annotations

import errno
import os
import shutil
import stat
import sys

BASE = os.path.realpath(sys.argv[1])
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FOLDER = os.path.join(BASE, "folder")
OUTSIDE = os.path.join(BASE, "outside")


def opener_errno(code: int) -> str:
    if code in (errno.ELOOP, errno.EMLINK):
        return "symlink"
    if code in (errno.ENOENT, errno.ENOTDIR):
        return "changing"
    return "unreadable"


def walk(segments: list[str], amended: bool, between=None) -> str | None:
    descriptors = [os.open(FOLDER, DIRECTORY)]
    try:
        for segment in segments:
            listed = os.stat(segment, dir_fd=descriptors[-1], follow_symlinks=False)
            if amended and stat.S_ISLNK(listed.st_mode):
                return "symlink"
            if between is not None:
                between()
            try:
                descriptor = os.open(segment, DIRECTORY, dir_fd=descriptors[-1])
            except OSError as error:
                return opener_errno(error.errno)
            descriptors.append(descriptor)
        return None
    finally:
        for descriptor in descriptors:
            os.close(descriptor)


def look(segments: list[str], amended: bool, between=None) -> str:
    refused = walk(segments, amended, between)
    if refused in ("symlink", "special_file"):
        return "wrong_kind"
    if refused in ("changing", "unreadable"):
        return "changed"
    return "passes"


def call(segments: list[str], amended: bool, between=None) -> tuple[str, int]:
    looks = 1
    first = look(segments, amended, between)
    if first != "changed":
        return first, looks
    looks += 1
    second = look(segments, amended)
    answer = {"passes": "conflict", "wrong_kind": "wrong_kind"}.get(second, "unavailable")
    return answer, looks


def outside_listing() -> list[str]:
    return sorted(os.listdir(OUTSIDE))


def build(case: str) -> None:
    shutil.rmtree(BASE, ignore_errors=True)
    os.makedirs(os.path.join(FOLDER, "inner"))
    os.makedirs(OUTSIDE)
    with open(os.path.join(OUTSIDE, "keep.txt"), "w") as handle:
        handle.write("outside\n")
    if case == "link to a directory outside":
        os.symlink(OUTSIDE, os.path.join(FOLDER, "a"))
    elif case == "link to a directory inside":
        os.symlink(os.path.join(FOLDER, "inner"), os.path.join(FOLDER, "a"))
    elif case == "dangling link":
        os.symlink(os.path.join(BASE, "nowhere"), os.path.join(FOLDER, "a"))
    else:
        os.makedirs(os.path.join(FOLDER, "a"))


def swap() -> None:
    os.rename(os.path.join(FOLDER, "a"), os.path.join(FOLDER, "a.moved"))
    os.symlink(OUTSIDE, os.path.join(FOLDER, "a"))


CASES = ["link to a directory outside", "link to a directory inside", "dangling link", "a real directory"]

print(f"platform {sys.platform}, os.supports_dir_fd holds open: {os.open in os.supports_dir_fd}")
for amended in (False, True):
    print(f"-- {'amended: listed link refused symlink before the open' if amended else 'drafted: every segment opened'}")
    for case in CASES:
        answers = []
        for _ in range(3):
            build(case)
            before = outside_listing()
            answers.append(call(["a"], amended))
            assert outside_listing() == before
        print(f"{case}: write /a/f.md answered {answers}; outside unchanged")
    build("a real directory")
    first = call(["a"], amended, between=swap)
    retry = call(["a"], amended)
    print(f"a real directory swapped for a link after its stat: first call {first}, retry {retry}")
