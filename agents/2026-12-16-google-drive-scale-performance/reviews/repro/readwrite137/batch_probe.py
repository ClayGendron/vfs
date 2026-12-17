"""Count statements, binds, peak Python memory and proxy round trips for a batch write, a read and an overwrite.

usage: batch_probe.py <url> <files> [stats_port]
"""

import asyncio
import json
import socket
import sys
import time
import tracemalloc
from collections import Counter

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, DatabaseStorage, Entry
from vfs.paths import Path

URL, FILES = sys.argv[1], int(sys.argv[2])
STATS = int(sys.argv[3]) if len(sys.argv) > 3 else None


def proxy(reset=True):
    if STATS is None:
        return None
    import subprocess

    out = subprocess.run(
        [sys.executable, "/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py", "--query", str(STATS)]
        + (["--reset"] if reset else []),
        capture_output=True,
        text=True,
        timeout=20,
    )
    return out.stdout.strip()


class Rec:
    def __init__(self):
        self.reset()

    def reset(self):
        self.count = 0
        self.families = Counter()
        self.max_binds = 0
        self.max_binds_stmt = ""
        self.execmany_rows = 0

    def __call__(self, conn, cursor, statement, parameters, context, executemany):
        self.count += 1
        text = " ".join(statement.split())
        self.families[text[:40]] += 1
        if executemany and parameters and isinstance(parameters[0], (tuple, list, dict)):
            rows = len(parameters)
            self.execmany_rows += rows
            width = len(parameters[0]) if rows else 0
            binds = width  # executemany sends one row's binds per execution
        else:
            binds = len(parameters) if parameters else 0
        if binds > self.max_binds:
            self.max_binds = binds
            self.max_binds_stmt = text[:90]


async def main():
    storage = DatabaseStorage(url=URL)
    rec = Rec()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.write(path="/warm.txt", content="warm")).success
        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", rec)
        entries = [Entry(path=Path(f"/d{i % 100}/f{i}.txt"), content=f"row {i} " * 8) for i in range(FILES)]
        rec.reset()
        proxy()
        tracemalloc.start()
        t0 = time.perf_counter()
        res = await fs.write(entries=entries, parents=True)
        dt = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        print(json.dumps({"phase": f"batch{FILES}", "ok": res.success, "statements": rec.count,
                          "max_binds": rec.max_binds, "max_binds_stmt": rec.max_binds_stmt,
                          "peak_py_mb": round(peak / 2**20, 1), "secs": round(dt, 2)}))
        print("  proxy:", proxy())
        for fam, n in rec.families.most_common(30):
            print(f"    {n:6d}  {fam}")
        # single read
        for phase, call in (
            ("read1", lambda: fs.read(path="/d7/f7.txt")),
            ("overwrite1", lambda: fs.write(path="/d7/f7.txt", content="new body")),
            ("read1b", lambda: fs.read(path="/d8/f8.txt")),
            ("overwrite1b", lambda: fs.write(path="/d8/f8.txt", content="new body b")),
        ):
            rec.reset()
            proxy()
            t0 = time.perf_counter()
            r = await call()
            dt = time.perf_counter() - t0
            print(json.dumps({"phase": phase, "ok": r.success, "statements": rec.count, "secs": round(dt, 4)}))
            print("  proxy:", proxy())
            for fam, n in rec.families.items():
                print(f"    {n:6d}  {fam}")
    finally:
        await fs.close()


asyncio.run(main())
