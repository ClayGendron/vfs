"""What wasiverse's `Session.checkpoint` can hold, and whether it can stop a run inside a file call.

Asks: which entry points offer a checkpoint (`run_async` and `Session`); whether a checkpoint
can be taken while a turn is blocked inside a provider call; whether one can be taken while a
file is open; how large a saved checkpoint is after `x = 1` and after `import pandas`; and
whether a saved checkpoint is loaded by a second process (a run started from the file).

Run from /home/user/wasi-python against the built wheel:
    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 600 uv run --no-sync python \
      /home/user/vfs/agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14/part_14_what_a_wasiverse_checkpoint_can_hold.py
"""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
import tempfile
import threading
import time

import wasiverse
from wasiverse import Mount, Stat

print("== A. which entry points offer a checkpoint")
for name in ("run", "run_async", "run_wasm"):
    params = inspect.signature(getattr(wasiverse, name)).parameters
    print(f"{name}: has a checkpoint or suspend keyword:", any(k in params for k in ("checkpoint", "suspend", "pause")))
print("Session has checkpoint:", hasattr(wasiverse.Session, "checkpoint"))
print("Session takes program= or argv=:", any(k in inspect.signature(wasiverse.Session).parameters for k in ("program", "argv")))
print("Session.run takes:", list(inspect.signature(wasiverse.Session.run).parameters)[:3])


class Slow:
    """A read-only provider whose read of /slow.txt blocks until released."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.entered = threading.Event()

    def stat(self, path):
        if path in ("/", ""):
            return Stat("dir")
        return Stat("file", 3)

    def list(self, path):
        return ["slow.txt"]

    def read(self, path):
        self.entered.set()
        self.release.wait(30)
        return b"abc"


print("== B. a checkpoint while a turn is blocked inside a provider call")
prov = Slow()
with wasiverse.Session(mounts=[Mount(prov, "/m")]) as sess:
    sess.run("x = 1\n")
    result: dict[str, object] = {}

    def turn() -> None:
        result["done"] = sess.run("data = open('/m/slow.txt').read()\nprint(data)\n")

    t = threading.Thread(target=turn)
    t.start()
    prov.entered.wait(30)
    try:
        sess.checkpoint()
        print("checkpoint during a blocked turn: taken")
    except BaseException as exc:  # noqa: BLE001
        print("checkpoint during a blocked turn:", type(exc).__name__, exc)
    prov.release.set()
    t.join(30)
    print("the turn then ended:", result["done"].exit_code, result["done"].stdout)  # type: ignore[union-attr]

    print("== C. a checkpoint while a file is held open between turns")
    sess.run("_f = open('/m/slow.txt', 'rb')\n")
    try:
        sess.checkpoint()
        print("checkpoint with a file open: taken")
    except BaseException as exc:  # noqa: BLE001
        print("checkpoint with a file open:", type(exc).__name__, str(exc)[:160])
    sess.run("_f.close()\n")

print("== D. how large a saved checkpoint is")
tmp = tempfile.mkdtemp(prefix="p14-")
for label, code in (("x = 1", "x = 1\n"), ("import pandas", "import pandas as pd\nx = pd.DataFrame({'a': [1, 2]})\n")):
    with wasiverse.Session(memory_bytes=512 << 20) as sess:
        t0 = time.perf_counter()
        done = sess.run(code)
        t1 = time.perf_counter()
        snap = sess.checkpoint()
        t2 = time.perf_counter()
        path = os.path.join(tmp, label.replace(" ", "_") + ".wpsnap")
        snap.save(path)
        t3 = time.perf_counter()
        print(f"{label}: exit {done.exit_code}; saved {os.path.getsize(path):,} bytes; turn {t1 - t0:.2f} s, checkpoint {t2 - t1:.2f} s, save {t3 - t2:.2f} s (research only)")

print("== E. a saved checkpoint started in a second process")
path = os.path.join(tmp, "x_=_1.wpsnap")
with wasiverse.Session() as sess:
    sess.run("x = 41\n")
    sess.checkpoint().save(path)
child = (
    "import wasiverse, sys\n"
    "snap = wasiverse.Snapshot.load(sys.argv[1])\n"
    "done = wasiverse.run(['-c', 'print(x + 1)'], snapshot=snap)\n"
    "print('second process:', done.exit_code, done.stdout.strip())\n"
)
out = subprocess.run([sys.executable, "-c", child, path], capture_output=True, text=True, timeout=300)
print(out.stdout.strip() or out.stderr.strip()[-300:])
