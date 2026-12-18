"""Induced fetch, one direction: blocks and index of `near IN (..) AND far IN (..)` against `near IN (..)`. Usage: sweep.py <port> <db>"""

import asyncio
import re
import sys

import asyncpg


async def main(port, db):
    c = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:{port}/{db}")
    ids = [r[0] for r in await c.fetch("SELECT entry_id FROM vfs_entries WHERE path LIKE '/shapes/wide/f%' ORDER BY path LIMIT 600")]
    print("version", (await c.fetchval("show server_version")).split()[0])
    print("near far | base blocks index | head blocks index | ratio")
    for near in (1, 4, 16, 64, 127):
        for far in (2, 13, 32, 64, 128, 256, 512):
            n, f = ids[:near], ids[: max(far, near)][:far] if far >= near else ids[:far]
            out = []
            for sql, args in (
                ("SELECT source_id,target_id,edge_type,weight,distance FROM vfs_edges WHERE source_id = ANY($1::uuid[]) AND edge_type != 'x'", (n,)),
                ("SELECT source_id,target_id,edge_type,weight,distance FROM vfs_edges WHERE source_id = ANY($1::uuid[]) AND target_id = ANY($2::uuid[]) AND edge_type != 'x'", (n, f)),
            ):
                lit = sql.replace("$1::uuid[]", "'{" + ",".join(str(x) for x in args[0]) + "}'::uuid[]")
                if len(args) > 1:
                    lit = lit.replace("$2::uuid[]", "'{" + ",".join(str(x) for x in args[1]) + "}'::uuid[]")
                plan = "\n".join(r[0] for r in await c.fetch("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) " + lit))
                blocks = sum(int(x) for x in re.findall(r"Buffers: shared hit=(\d+)", plan.split("Planning")[0])[:1])
                index = re.search(r"(?:using|on) (\w+)", plan)
                out.append((blocks, index.group(1) if index else "seq"))
            print(near, far, "|", *out[0], "|", *out[1], "|", round(out[1][0] / max(1, out[0][0]), 1))
    await c.close()


asyncio.run(main(*sys.argv[1:]))
