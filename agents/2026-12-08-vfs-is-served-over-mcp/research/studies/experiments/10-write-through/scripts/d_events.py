"""Probe D: the inotify events one directory reports for each way a file changes.

Run: uv run --no-project python d_events.py <scratch directory>
Raw inotify through ctypes, so the events are the kernel's own and no watcher library coalesces them.
"""

from __future__ import annotations

import ctypes
import os
import struct
import sys
import tempfile

ROOT = sys.argv[1]
os.makedirs(ROOT, exist_ok=True)

libc = ctypes.CDLL("libc.so.6", use_errno=True)
NAMES = {
    0x1: "ACCESS", 0x2: "MODIFY", 0x4: "ATTRIB", 0x8: "CLOSE_WRITE", 0x10: "CLOSE_NOWRITE", 0x20: "OPEN",
    0x40: "MOVED_FROM", 0x80: "MOVED_TO", 0x100: "CREATE", 0x200: "DELETE", 0x400: "DELETE_SELF", 0x800: "MOVE_SELF",
}
MASK = 0x2 | 0x4 | 0x8 | 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800

fd = libc.inotify_init1(os.O_NONBLOCK)
libc.inotify_add_watch(fd, ROOT.encode(), MASK)
sub = os.path.join(ROOT, "sub")
os.makedirs(sub, exist_ok=True)
libc.inotify_add_watch(fd, sub.encode(), MASK)
WATCHES = {1: ".", 2: "sub"}


def drain() -> list[str]:
    out = []
    try:
        data = os.read(fd, 65536)
    except BlockingIOError:
        return out
    offset = 0
    while offset < len(data):
        wd, mask, cookie, length = struct.unpack_from("iIII", data, offset)
        name = data[offset + 16 : offset + 16 + length].rstrip(b"\0").decode()
        if name.startswith(".vfs-tmp-"):
            name = ".vfs-tmp-*"
        flags = "|".join(v for k, v in NAMES.items() if mask & k) + ("|ISDIR" if mask & 0x40000000 else "")
        out.append(f"{WATCHES.get(wd, wd)}/{name} {flags}" + (f" cookie={'same' if cookie else 0}" if cookie else ""))
        offset += 16 + length
    return out


def show(label: str) -> None:
    events = drain()
    print(f"# {label}: {len(events)} events")
    for event in events:
        print("   ", event)


def replace(path: str, body: bytes, *, mode: int | None = None) -> None:
    handle_fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=os.path.dirname(path))
    with os.fdopen(handle_fd, "wb") as handle:
        handle.write(body)
        handle.flush()
        if mode is not None:
            os.fchmod(handle.fileno(), mode)
        os.fsync(handle.fileno())
    os.replace(tmp, path)


drain()
target = os.path.join(ROOT, "a.txt")
replace(target, b"one\n")
show("vfs creates a file by the replace routine")
replace(target, b"two\n", mode=0o644)
show("vfs replaces it, copying a mode")
with open(target, "wb") as handle:
    handle.write(b"three\n")
show("a tool writes it in place (open, truncate, write, close)")
with open(target, "ab") as handle:
    handle.write(b"x")
    handle.flush()
    handle.write(b"y")
show("a tool appends twice before closing")
os.chmod(target, 0o755)
show("chmod +x")
os.rename(target, os.path.join(ROOT, "b.txt"))
show("rename inside the directory")
os.rename(os.path.join(ROOT, "b.txt"), os.path.join(sub, "b.txt"))
show("move to a subdirectory that is watched")
os.unlink(os.path.join(sub, "b.txt"))
show("unlink")
os.mkdir(os.path.join(ROOT, "newdir"))
with open(os.path.join(ROOT, "newdir", "inside.txt"), "wb") as handle:
    handle.write(b"x")
show("mkdir, then a file inside it before any watch is added on it")
os.rename(os.path.join(ROOT, "newdir"), os.path.join(ROOT, "renamed"))
show("rename of a directory")
swap = os.path.join(ROOT, "swap.txt")
with open(swap, "wb") as handle:
    handle.write(b"x")
drain()
os.rename(swap, swap + "~")
with open(swap, "wb") as handle:
    handle.write(b"saved by an editor that keeps a backup\n")
show("an editor's save: rename the old file to a backup name, write a new one")
