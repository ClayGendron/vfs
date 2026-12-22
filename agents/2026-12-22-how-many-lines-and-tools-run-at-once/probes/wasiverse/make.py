"""Make the snapshots the measurement opens from, and say what each cost and weighs."""

import os
import sys
import time

import wasiverse

SNAPS = sys.argv[1]
MB = 1 << 20

STDLIB_PY = """
import sys, importlib, pkgutil
skip = {"antigravity", "this", "idlelib", "turtledemo", "test", "lib2to3", "ensurepip", "turtle", "__phello__"}
good = bad = 0
for name in sorted(sys.stdlib_module_names):
    if name in skip or name.startswith("_"):
        continue
    try:
        importlib.import_module(name); good += 1
    except BaseException:
        bad += 1
print(good, bad, len(sys.modules))
"""


def rss() -> float:
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / MB


def make(name: str, program: str, **what: object) -> None:
    before, t0 = rss(), time.perf_counter()
    try:
        snap = wasiverse.make_snapshot(program, timeout_s=250, max_memory_bytes=3 << 30, **what)
    except Exception as exc:
        print(f"{name:12} FAILED {type(exc).__name__}: {str(exc)[:400]}", flush=True)
        return
    took = time.perf_counter() - t0
    path = f"{SNAPS}/{name}.snap"
    snap.save(path)
    print(f"{name:12} made in {took:6.2f} s, file {os.path.getsize(path)/MB:7.1f} MB, rss +{rss()-before:.0f} MB", flush=True)


for wanted in sys.argv[2:]:
    if wanted == "py-stdlib":
        make(wanted, "python", code=STDLIB_PY)
    elif wanted == "py-all":
        make(wanted, "python", packages=True)
    elif wanted == "py-pandas":
        make(wanted, "python", packages=["pandas"])
    elif wanted == "js":
        make(wanted, "js", code="globalThis.ready = 1;")
    elif wanted == "perl":
        make(wanted, "perl", code="use strict; use warnings; use List::Util; use Data::Dumper; use JSON::PP; use POSIX (); 1;")
