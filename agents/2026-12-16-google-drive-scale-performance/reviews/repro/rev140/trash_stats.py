"""Does a trashed visible file still count in bob's statistics / occupy his ranking? Run on tip and on base."""

from __future__ import annotations

import asyncio
import os

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
SCR = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev140"
TAG = os.environ.get("TAG", "x")


async def one(with_trash: bool):
    p = f"{SCR}/trash_{TAG}_{int(with_trash)}.sqlite"
    for s in ("", "-wal", "-shm"):
        if os.path.exists(p + s):
            os.remove(p + s)
    st = DatabaseStorage(url=f"sqlite+aiosqlite:///{p}")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/shared"), principal="bob", level="read", authority=SYSTEM)).success
        files = {"/shared/a.txt": "kestrel alpha\n", "/shared/b.txt": "kestrel beta words\n"}
        if with_trash:
            files.update({f"/shared/t{i}.txt": "kestrel kestrel kestrel gone\n" for i in range(30)})
        assert (await st.write(entries=[Entry(path=Path(k), content=v) for k, v in files.items()], parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        if with_trash:
            for i in range(30):
                assert (await st.delete(path=Path(f"/shared/t{i}.txt"), authority=SYSTEM)).success
            assert (await st.refresh()).success
        res = await st.search(query="kestrel", limit=2, authority=BOB)
        return [(str(r.path), r.score) for r in res.rows], res.lexical_stats, [str(e) for e in res.errors]
    finally:
        await st.close()


async def main():
    a = await one(True)
    b = await one(False)
    print(TAG, "trashed-30:", a)
    print(TAG, "never-had :", b)


asyncio.run(main())
