"""Moved restore after a rebuild: does bob see the restored file, and do his stats count a file restored out of view?"""

from __future__ import annotations

import asyncio
import os

import vfs
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
SCR = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev140"


async def main():
    p = f"{SCR}/restore_{os.getpid()}.sqlite"
    st = DatabaseStorage(url=f"sqlite+aiosqlite:///{p}")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/shared"), principal="bob", level="read", authority=SYSTEM)).success
        files = {
            "/shared/a.txt": "kestrel alpha\n",
            "/shared/out.txt": "kestrel leaving shared canaryout canaryout\n",
            "/secret/in.txt": "kestrel arriving canaryin\n",
        }
        assert (await st.write(entries=[Entry(path=Path(k), content=v) for k, v in files.items()], parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        for src, dst in (("/secret/in.txt", "/shared/in.txt"), ("/shared/out.txt", "/secret/out.txt")):
            assert (await st.delete(path=Path(src), authority=SYSTEM)).success
            r = await st.restore(path=Path("/.vfs/trash" + src), to=Path(dst), authority=SYSTEM)
            assert r.success, r.errors
        for q in ("canaryin", "kestrel canaryout"):
            res = await st.search(query=q, limit=10, authority=BOB)
            print(vfs.__file__.split("/rev140/")[-1][:20], q, [str(r.path) for r in res.rows], res.lexical_stats)
    finally:
        await st.close()
        for s in ("", "-wal", "-shm"):
            if os.path.exists(p + s):
                os.remove(p + s)


asyncio.run(main())
