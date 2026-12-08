"""Probe I: the window between comparing the stat record and renaming, and two ways to narrow it.

Run: uv run --no-project python i_window.py <scratch directory>
renameat2 is reached through ctypes: the standard library does not offer it.
"""

from __future__ import annotations

import ctypes
import errno
import os
import sys
import tempfile

ROOT = sys.argv[1]
os.makedirs(ROOT, exist_ok=True)
libc = ctypes.CDLL("libc.so.6", use_errno=True)
AT_FDCWD, RENAME_NOREPLACE, RENAME_EXCHANGE = -100, 1, 2


def renameat2(src: str, dst: str, flags: int) -> None:
    if libc.renameat2(AT_FDCWD, src.encode(), AT_FDCWD, dst.encode(), flags) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def staged(directory: str, body: bytes) -> str:
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=directory)
    with os.fdopen(fd, "wb") as handle:
        handle.write(body)
    return tmp


def record(path: str) -> tuple[int, int, int]:
    st = os.lstat(path)
    return (st.st_size, st.st_mtime_ns, st.st_ino)


print("# 1 compare, then rename: a change that lands between the two is replaced unseen")
p = os.path.join(ROOT, "plain.txt")
with open(p, "wb") as handle:
    handle.write(b"as last seen\n")
seen = record(p)
tmp = staged(ROOT, b"from vfs\n")
unchanged = record(p) == seen
with open(p, "wb") as handle:  # the other writer, inside the window
    handle.write(b"written by another program in the window\n")
os.replace(tmp, p)
print(f"  compare said unchanged={unchanged}; the file now holds {open(p, 'rb').read()!r}; the other body is on no path")

print("# 2 compare, then exchange the two names, then look at what came out")
p = os.path.join(ROOT, "exchange.txt")
with open(p, "wb") as handle:
    handle.write(b"as last seen\n")
seen = record(p)
tmp = staged(ROOT, b"from vfs\n")
unchanged = record(p) == seen
with open(p, "wb") as handle:
    handle.write(b"written by another program in the window\n")
renameat2(tmp, p, RENAME_EXCHANGE)
came_out = record(tmp)
print(f"  compare said unchanged={unchanged}; the target holds {open(p, 'rb').read()!r}")
print(f"  the file that came out equals the record: {came_out == seen}; it holds {open(tmp, 'rb').read()!r}")
keep = p + ".conflict"
os.rename(tmp, keep)
print(f"  kept beside the target as {os.path.basename(keep)}")

print("# 3 a create that must not replace: a file appeared at the path after the database judged it absent")
p = os.path.join(ROOT, "create.txt")
with open(p, "wb") as handle:
    handle.write(b"made by another program a moment ago\n")
tmp = staged(ROOT, b"from vfs\n")
try:
    renameat2(tmp, p, RENAME_NOREPLACE)
except OSError as exc:
    print(f"  renameat2 with NOREPLACE: errno={errno.errorcode[exc.errno]}; the file holds {open(p, 'rb').read()!r}")
try:
    os.link(tmp, p)
except OSError as exc:
    print(f"  os.link(temporary, target), the portable form: {type(exc).__name__} errno={errno.errorcode[exc.errno]}")
os.unlink(tmp)

print("# 4 exchange where it is not offered")
try:
    a = os.path.join("/dev/shm", "vfs-study-10-a")
    b = os.path.join("/dev/shm", "vfs-study-10-b")
    for name in (a, b):
        open(name, "wb").close()
    renameat2(a, b, RENAME_EXCHANGE)
    print("  tmpfs: exchanged")
except OSError as exc:
    print(f"  tmpfs: errno={errno.errorcode[exc.errno]}")
finally:
    for name in (a, b):
        if os.path.exists(name):
            os.unlink(name)
print("  os has renameat2:", hasattr(os, "renameat2"), "| os.rename takes flags:", "flags" in (os.rename.__doc__ or ""))
