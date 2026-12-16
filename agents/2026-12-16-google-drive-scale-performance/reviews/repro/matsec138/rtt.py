"""Round trips per ls / glob for a 40-share caller through the latency proxy: unmaterialized vs materialized,
and the background materialization transaction itself. usage: rtt.py <tag>"""

import asyncio
import json
import subprocess
import sys

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
PROXY = "/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py"


def stats():
    return json.loads(subprocess.check_output(["python3", PROXY, "--query", "15706", "--reset"]))


async def main():
    tag = sys.argv[1]
    st = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15606/rv_matsec138", schema=f"rt_{tag}")
    files = [f"/shares/s{i:03d}/d.txt" for i in range(400)]
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await st.write(entries=[Entry(path=Path(f), content="x") for f in files], parents=True, authority=SYSTEM)).success
    for i in range(0, 400, 2):
        assert (await st.grant(path=Path(f"/shares/s{i:03d}/d.txt"), principal="u", level="read", authority=SYSTEM)).success
    u = Authority.of(Principal("u"))
    has = hasattr(st._host, "settle_rights_materialization")
    await st.ls(path=Path("/"), authority=u)  # warm the rights cache and connection pool
    stats()
    r = await st.ls(path=Path("/shares"), authority=u)
    s1 = stats()
    print("ls /shares (first, unmaterialized) rows", len(r.rows), "rt", s1["round_trips"], "c2s", s1["c2s_bytes"])
    if has:
        await st._host.settle_rights_materialization()
        s2 = stats()
        print("background materialization txn rt", s2["round_trips"], "c2s", s2["c2s_bytes"])
    for label, call in [("ls /shares", lambda: st.ls(path=Path("/shares"), authority=u)),
                        ("glob /shares/*", lambda: st.glob(patterns=("/shares/*",), authority=u))]:
        r = await call()
        s = stats()
        print(f"{label} (steady) rows {len(r.rows)} rt {s['round_trips']} c2s {s['c2s_bytes']}")
    await st.close()


asyncio.run(main())
