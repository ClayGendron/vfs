"""Record the statement texts of deep and meet traversals, to diff between the base and the head checkouts.

Usage: stmt_compare.py <sqlite|pg> <out>
"""

import asyncio
import json
import os
import random
import sys

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()


async def main(engine, out):
    if engine == "sqlite":
        st = InMemoryStorage()
    else:
        st = PostgresStorage(url="postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs", schema=os.environ["CMP_SCHEMA"])
    rng = random.Random(5)
    files = [f"/d{d}/s{s}/f{f}.md" for d in range(3) for s in range(3) for f in range(6)]
    pads = [f"/pad/p{i:03d}.md" for i in range(40)]
    assert (await st.write(entries=[Entry(path=Path(p), content="x") for p in files + pads], parents=True, authority=SYSTEM)).success
    edges = {(rng.choice(files), rng.choice(files), rng.choice(("refs", "imports"))) for _ in range(150)}
    edges |= {(f"/d{rng.randrange(3)}/s{rng.randrange(3)}", rng.choice(files), "refs") for _ in range(10)}
    assert (await st.mkedge(edges=[Edge(source=Path(a), target=Path(b), edge_type=t) for a, b, t in sorted(edges)], authority=SYSTEM)).success
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    for p in rng.sample(files, 20):
        assert (await st.grant(path=Path(p), principal="u4", level="read", authority=SYSTEM)).success
        assert (await st.grant(path=Path(p), principal="u40", level="read", authority=SYSTEM)).success
    for p in pads:
        assert (await st.grant(path=Path(p), principal="u40", level="read", authority=SYSTEM)).success
    texts = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: texts.append(s))
    record = {}
    for who, auth in (("system", SYSTEM), ("u4", Authority.of(Principal("u4"))), ("u40", Authority.of(Principal("u40")))):
        for method in ("outbound", "inbound", "neighborhood", "meet"):
            for depth in (2, 3, None) if method != "meet" else (1, 2, 3):
                for limit in (5, 128, None):
                    seeds = [Path(files[0]), Path(files[7])] if method == "meet" else [Path(files[0])]
                    await st.traverse(method=method, paths=seeds, depth=depth, limit=limit, authority=auth)
                    texts.clear()
                    r = await st.traverse(method=method, paths=seeds, depth=depth, limit=limit, authority=auth)
                    record[f"{who} {method} {depth} {limit}"] = {
                        "statements": list(texts),
                        "nodes": [(str(n.path), n.depth) for n in r.nodes],
                        "edges": sorted((str(e.source), e.type, str(e.target)) for e in r.edges),
                    }
    await st.close()
    json.dump(record, open(out, "w"), indent=0)


asyncio.run(main(sys.argv[1], sys.argv[2]))
