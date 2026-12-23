"""Round trips and bytes per verb call through the latency proxy. Usage: wire.py <url> <stats_port> <who> <op>..."""

import asyncio
import json
import subprocess
import sys
import time

from vfs.authority import Authority, Principal
from vfs.storage.backends.database import DatabaseStorage

PROXY = "/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py"


def stats(port, reset=False):
    cmd = ["python3", PROXY, "--query", str(port)] + (["--reset"] if reset else [])
    return json.loads(subprocess.check_output(cmd))


async def call(s, auth, op):
    if op.startswith("grep:"):
        return await s.grep(pattern=op[5:], output_mode="files", authority=auth)
    return await s.glob(patterns=(op,), authority=auth)


async def main(url, port, who, ops):
    s = DatabaseStorage(url=url)
    auth = Authority.of(Principal(who))
    try:
        for op in ops:
            r = await call(s, auth, op)
            assert r.success, r.errors
            await s._host.settle_statistics()
            stats(port, reset=True)
            n = 3
            t = time.time()
            for _ in range(n):
                r = await call(s, auth, op)
            el = (time.time() - t) / n
            st = stats(port)
            print(f"{who} {op!r}: rows={len(r.rows)} per-call round_trips={st['round_trips'] / n:.1f} c2s_bytes={st['c2s_bytes'] / n:.0f} s2c_bytes={st['s2c_bytes'] / n:.0f} conns={st['connections']} wall~{el * 1000:.0f}ms")
    finally:
        await s.close()


asyncio.run(main(sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4:]))
