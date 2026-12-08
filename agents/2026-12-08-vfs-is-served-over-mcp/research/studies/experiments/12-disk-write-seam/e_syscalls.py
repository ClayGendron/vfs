"""Probe E: the system calls of one replace as the routine is decided, traced by e_syscalls.sh.

The first look at the target, the temporary file under .vfs/tmp, the mode copied, the file flushed, the stat
that is recorded, the second look, the rename, and the flush of the target's directory.
"""

from __future__ import annotations

import os
import stat
import sys

folder = sys.argv[1]
target = os.path.join(folder, "notes", "a.txt")
temporary = os.path.join(folder, ".vfs", "tmp", f".vfs-tmp-{os.getpid()}-1")
os.write(2, b"MARK begin\n")
before = os.lstat(target)
descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o666)
try:
    os.write(descriptor, b"new body\n")
    os.fchmod(descriptor, stat.S_IMODE(before.st_mode))
    os.fsync(descriptor)
    taken = os.fstat(descriptor)
finally:
    os.close(descriptor)
again = os.lstat(target)
os.replace(temporary, target)
directory = os.open(os.path.dirname(target), os.O_RDONLY | os.O_DIRECTORY)
os.fsync(directory)
os.close(directory)
os.write(2, b"MARK end\n")
