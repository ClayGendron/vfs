"""Round trips per traverse call through the latency proxy (VFS_TEST_POSTGRES_URL must point at the proxy).

usage: uv run --no-sync python rtt.py STATS_PORT
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import fuzz  # noqa: E402
from vfs.paths import Path  # noqa: E402

PROXY = "/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py"


def stats(port, reset=False):
    args = ["python3", PROXY, "--query", str(port)] + (["--reset"] if reset else [])
    return json.loads(subprocess.check_output(args, timeout=20))


async def main():
    port = int(sys.argv[1])
    case = fuzz.gen_case(3, "dense")
    storage, schema = await fuzz.pg_storage()
    try:
        await fuzz.build(storage, case)
        hot = [e[0] for e in case["edges"]][:1]
        seeds2 = [case["edges"][0][0], case["edges"][5][1]]
        for caller in ("system", "big", "small"):
            for method, depth, seeds in (
                ("outbound", 1, hot),
                ("outbound", 3, hot),
                ("neighborhood", 2, hot),
                ("meet", 3, seeds2),
                ("outbound", None, hot),
            ):
                kw = dict(method=method, paths=[Path(s) for s in seeds], depth=depth, limit=None, authority=fuzz.authority(caller))
                await storage.traverse(**kw)  # warm caches
                stats(port, reset=True)
                t0 = time.monotonic()
                n = 5
                for _ in range(n):
                    r = await storage.traverse(**kw)
                dt = (time.monotonic() - t0) / n
                s = stats(port, reset=True)
                print(
                    f"{caller:7s} {method:12s} depth={depth!s:4s} nodes={len(r.nodes):3d} "
                    f"round_trips/call={s['round_trips'] / n:.1f} c2s_bytes/call={s['c2s_bytes'] / n:.0f} "
                    f"s2c_bytes/call={s['s2c_bytes'] / n:.0f} ms/call={dt * 1000:.0f}"
                )
    finally:
        await storage.close()
        await fuzz.drop_schema(schema)


asyncio.run(main())
