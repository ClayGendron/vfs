"""Probe H: the system calls of one replace, with the directory flushed too. Run under strace by h_syscalls.sh."""

from __future__ import annotations

import os
import stat
import sys
import tempfile

path = sys.argv[1]
os.write(2, b"MARK begin\n")
directory = os.path.dirname(path)
fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=directory)
with os.fdopen(fd, "wb") as handle:
    handle.write(b"new body\n")
    handle.flush()
    os.fchmod(handle.fileno(), stat.S_IMODE(os.stat(path).st_mode))
    os.fsync(handle.fileno())
    taken = os.fstat(handle.fileno())
os.replace(tmp, path)
dfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
os.fsync(dfd)
os.close(dfd)
os.write(2, b"MARK end\n")
