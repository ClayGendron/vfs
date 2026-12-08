"""Probe E: what the watchfiles package (the notify crate behind a Python face) reports for the same acts.

Run: uv run --no-project --with watchfiles python e_watchfiles.py <scratch directory>
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from importlib.metadata import version

from watchfiles import watch

ROOT = sys.argv[1]
os.makedirs(ROOT, exist_ok=True)
target = os.path.join(ROOT, "a.txt")
with open(target, "wb") as handle:
    handle.write(b"zero\n")


def replace(path: str, body: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=os.path.dirname(path))
    with os.fdopen(fd, "wb") as handle:
        handle.write(body)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def acts() -> None:
    time.sleep(0.5)
    replace(target, b"one\n")
    time.sleep(0.5)
    with open(target, "wb") as handle:
        handle.write(b"two\n")
    time.sleep(0.5)
    os.chmod(target, 0o755)
    time.sleep(0.5)
    os.unlink(target)


print("watchfiles", version("watchfiles"))
labels = iter(["replace by the routine", "in-place write", "chmod +x", "unlink"])
threading.Thread(target=acts, daemon=True).start()
stop = threading.Event()
threading.Timer(3.5, stop.set).start()
for changes in watch(ROOT, stop_event=stop, debounce=200, step=50):
    shown = sorted((change.name, os.path.basename(path)[:9]) for change, path in changes)
    print(f"{next(labels, '?')}: {shown}")
