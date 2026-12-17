"""Exactness / leak probe: two corpora differing only in hidden files must give bob identical scores and stats.

usage: exact.py sqlite|postgres
For each scenario a fresh pair of stores (A with hidden canary files, B without) gets the same mutations after a
full rebuild; bob's search answers (paths, scores) and lexical_stats are compared.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
PG = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/"
SCR = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev140"

VISIBLE = {
    "/shared/a.txt": "kestrel alpha common words here\n",
    "/shared/b.txt": "kestrel beta other words\n",
    "/shared/c.txt": "plain gamma text kestrel kestrel\n",
}
HIDDEN = {
    "/secret/h1.txt": "kestrel kestrel canary canary canary\n",
    "/secret/deep/h2.txt": "kestrel canary long long long long long long long long long body\n",
}


async def url_for(engine: str, name: str) -> str:
    if engine == "sqlite":
        p = f"{SCR}/ex_{name}.sqlite"
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(p + suf):
                os.remove(p + suf)
        return f"sqlite+aiosqlite:///{p}"
    db = f"rv140_ex_{name}"
    admin = create_async_engine(PG + "vfs", isolation_level="AUTOCOMMIT")
    async with admin.connect() as c:
        await c.execute(text(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)"))
        await c.execute(text(f"CREATE DATABASE {db}"))
    await admin.dispose()
    e = create_async_engine(PG + db, isolation_level="AUTOCOMMIT")
    async with e.connect() as c:
        await c.execute(text("CREATE EXTENSION vector"))
    await e.dispose()
    return PG + db


async def drop(engine: str, name: str) -> None:
    if engine == "postgres":
        admin = create_async_engine(PG + "vfs", isolation_level="AUTOCOMMIT")
        async with admin.connect() as c:
            await c.execute(text(f"DROP DATABASE IF EXISTS rv140_ex_{name} WITH (FORCE)"))
        await admin.dispose()


def ok(r):
    assert r.success, r.errors
    return r


# Each scenario: list of async callables (storage, with_hidden) applied after rebuild.
async def s_none(st, h):
    pass


async def s_move_hidden_within_hidden(st, h):
    if h:
        ok(await st.mkdir(path=Path("/secret2"), parents=True, authority=SYSTEM))
        ok(await st.move(operations=[ResolvedPair(Path("/secret/h1.txt"), Path("/secret2/h1.txt"))], authority=SYSTEM))


async def s_move_visible_out(st, h):
    ok(await st.mkdir(path=Path("/vault"), parents=True, authority=SYSTEM))
    ok(await st.move(operations=[ResolvedPair(Path("/shared/b.txt"), Path("/vault/b.txt"))], authority=SYSTEM))


async def s_dir_move_hidden(st, h):
    if h:
        ok(await st.move(operations=[ResolvedPair(Path("/secret"), Path("/zsecret"))], authority=SYSTEM))


async def s_trash_hidden(st, h):
    if h:
        ok(await st.delete(path=Path("/secret/h1.txt"), authority=SYSTEM))


async def s_overwrite_hidden_refresh(st, h):
    if h:
        ok(await st.write(entries=[Entry(path=Path("/secret/h1.txt"), content="kestrel new canary body\n")], authority=SYSTEM))
    ok(await st.refresh())


async def s_relabel_roundtrip(st, h):
    ok(await st.set_posture(path=Path("/secret"), posture="read", authority=SYSTEM))
    ok(await st.set_posture(path=Path("/secret"), posture="none", authority=SYSTEM))


async def s_grant_revoke(st, h):
    ok(await st.grant(path=Path("/secret"), principal="bob", level="read", authority=SYSTEM))
    ok(await st.revoke(path=Path("/secret"), principal="bob", authority=SYSTEM))


async def s_copy_hidden_refresh(st, h):
    if h:
        ok(await st.copy(operations=[ResolvedPair(Path("/secret/h1.txt"), Path("/secret/h1copy.txt"))], authority=SYSTEM))
    ok(await st.refresh())


async def s_trash_hidden_then_restore_elsewhere(st, h):
    if h:
        ok(await st.delete(path=Path("/secret/h1.txt"), authority=SYSTEM))
        ok(await st.mkdir(path=Path("/secret3"), parents=True, authority=SYSTEM))
        ok(await st.restore(path=Path("/.vfs/trash/secret/h1.txt"), to=Path("/secret3/h1.txt"), authority=SYSTEM))


async def s_move_visible_out_and_refresh(st, h):
    await s_move_visible_out(st, h)
    ok(await st.refresh())


async def s_move_visible_dir_to_hidden_name_sorting_inside(st, h):
    # Move a hidden file to a path that sorts inside the /shared ordinal range, but stays hidden by posture.
    if h:
        ok(await st.mkdir(path=Path("/shared/zz_private"), parents=True, authority=SYSTEM))
        ok(await st.set_posture(path=Path("/shared/zz_private"), posture="none", authority=SYSTEM))
        ok(await st.move(operations=[ResolvedPair(Path("/secret/h1.txt"), Path("/shared/zz_private/h1.txt"))], authority=SYSTEM))


SCENARIOS = {name[2:]: fn for name, fn in dict(globals()).items() if name.startswith("s_")}


async def run_one(engine: str, scen: str, hidden: bool):
    name = f"{scen[:20]}_{int(hidden)}"
    url = await url_for(engine, name)
    st = DatabaseStorage(url=url)
    try:
        files = {**VISIBLE, **(HIDDEN if hidden else {})}
        ok(await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM))
        ok(await st.set_posture(path=Path("/shared"), posture="read", authority=SYSTEM))
        ok(await st.write(entries=[Entry(path=Path(p), content=c) for p, c in files.items()], parents=True, authority=SYSTEM))
        if not hidden:
            ok(await st.mkdir(path=Path("/secret/deep"), parents=True, authority=SYSTEM))
        ok(await st.rebuild())
        await SCENARIOS[scen](st, hidden)
        res = await st.search(query="kestrel canary", limit=10, authority=BOB)
        ok(res)
        rows = [(str(r.path), r.score) for r in res.rows]
        return rows, res.lexical_stats
    finally:
        await st.close()
        await drop(engine, name)


async def main(engine: str, only: list[str]):
    for scen in SCENARIOS:
        if only and scen not in only:
            continue
        a = await run_one(engine, scen, True)
        b = await run_one(engine, scen, False)
        same = a == b
        print(f"{engine} {scen}: {'SAME' if same else 'DIFFERENT'}", flush=True)
        if not same:
            print("   with hidden   :", json.dumps(a, default=str)[:600])
            print("   without hidden:", json.dumps(b, default=str)[:600])


asyncio.run(main(sys.argv[1], sys.argv[2:]))
