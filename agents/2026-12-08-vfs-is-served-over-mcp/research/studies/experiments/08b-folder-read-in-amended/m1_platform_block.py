"""Probe module: a Windows-only block beside its POSIX counterpart, as decisions 8 and 12 now lay them out."""

from __future__ import annotations

import os
import stat
import sys

LOCK_OFFSET = 1 << 20

if sys.platform == "win32":  # pragma: no cover - runs only on Windows
    import ctypes
    import msvcrt

    def try_lock(descriptor: int) -> bool:
        os.lseek(descriptor, LOCK_OFFSET, os.SEEK_SET)
        try:
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def is_junction(status: os.stat_result) -> bool:
        return status.st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT

    def final_path(descriptor: int) -> str:
        handle = msvcrt.get_osfhandle(descriptor)
        size = ctypes.windll.kernel32.GetFinalPathNameByHandleW(handle, None, 0, 0)
        return str(size)

else:
    import fcntl

    def try_lock(descriptor: int) -> bool:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def is_junction(status: os.stat_result) -> bool:
        return False

    def final_path(descriptor: int) -> str:
        raise NotImplementedError
