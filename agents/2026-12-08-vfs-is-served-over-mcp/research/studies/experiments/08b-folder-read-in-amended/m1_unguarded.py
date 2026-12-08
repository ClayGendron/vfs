"""Probe: how ty treats Windows-only names, with and without a sys.platform guard."""

from __future__ import annotations

import os
import stat
import sys


def unguarded(descriptor: int, status: os.stat_result) -> object:
    import msvcrt

    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
    return (status.st_reparse_tag, stat.IO_REPARSE_TAG_MOUNT_POINT)


if sys.platform == "win32":
    import ctypes
    import msvcrt

    def guarded(descriptor: int, status: os.stat_result) -> object:
        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        handle = msvcrt.get_osfhandle(descriptor)
        size = ctypes.windll.kernel32.GetFinalPathNameByHandleW(handle, None, 0, 0)
        return (status.st_reparse_tag, stat.IO_REPARSE_TAG_MOUNT_POINT, size)

else:
    import fcntl

    def guarded(descriptor: int, status: os.stat_result) -> object:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return status.st_ino
