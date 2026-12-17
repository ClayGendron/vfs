"""Run searches for several callers; dump ranked output, statements, bind counts, payload bytes.

usage: probe.py URL OUT.json [--explain] [--queries q1,q2]
"""
import asyncio, json, sys, time
from sqlalchemy import event
from vfs.storage.backends.database import DatabaseStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.authority import Authority, Principal

URL, OUT = sys.argv[1], sys.argv[2]
EXPLAIN = "--explain" in sys.argv
QUERIES = ["lantern quartz", "w0001 w0002", "harbor meadow w0500", "w0000", "pubsecret", "pubopen"]
for a in sys.argv:
    if a.startswith("--queries="):
        QUERIES = a.split("=", 1)[1].split(",")
CALLERS = {
    "system": Authority.system(),
    "bob": Authority.of(Principal("bob")),
    "carol": Authority.of(Principal("carol")),
    "anon": Authority.anonymous(),
    "dave": Authority.of(Principal("dave")),
}


def size(p):
    if isinstance(p, (list, tuple)):
        return sum(size(x) for x in p) + 4
    if isinstance(p, dict):
        return sum(size(x) for x in p.values())
    if isinstance(p, (bytes, bytearray, memoryview)):
        return len(p)
    if isinstance(p, str):
        return len(p.encode())
    return 8


def nbinds(p):
    if isinstance(p, dict):
        return len(p)
    if isinstance(p, (list, tuple)):
        return len(p)
    return 0


async def main() -> None:
    st = DatabaseStorage(url=URL, embedder=HashEmbeddingProvider(64))
    rec: list = []

    def on_exec(_c, _cur, stmt, params, _ctx, many):
        rec.append((stmt, params))

    await st.search(query="warmup", authority=CALLERS["system"])
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", on_exec)
    out = {}
    for cname, who in CALLERS.items():
        for q in QUERIES:
            rec.clear()
            t = time.time()
            try:
                r = await st.search(query=q, limit=10, authority=who)
            except Exception as exc:
                print(cname, q, "RAISED", type(exc).__name__, exc, flush=True)
                out[f"{cname}|{q}"] = {"rows": "RAISED " + type(exc).__name__, "stats": None, "legs": {}}
                continue
            el = time.time() - t
            stmts = [
                {"sql": s[:160].replace("\n", " "), "binds": nbinds(p), "bytes": size(p), "len": len(s)}
                for s, p in rec
            ]
            out[f"{cname}|{q}"] = {
                "success": r.success,
                "errors": [str(e.kind) + ":" + (e.message or "")[:80] for e in r.errors],
                "rows": [[str(h.path), round(h.score, 6)] for h in r.rows],
                "stats": r.lexical_stats,
                "legs": {k: v for k, v in (r.legs or {}).items() if k in ("lexical", "vector")},
                "n_statements": len(rec),
                "max_binds": max((x["binds"] for x in stmts), default=0),
                "param_bytes": sum(x["bytes"] for x in stmts),
                "statements": stmts,
                "seconds": round(el, 3),
                "full_sql": [(s, repr(p)[:400]) for s, p in rec] if EXPLAIN else None,
            }
            print(cname, q, r.success, len(r.rows), "stmts", len(rec), "bytes", out[f"{cname}|{q}"]["param_bytes"],
                  "maxb", out[f"{cname}|{q}"]["max_binds"], f"{el:.2f}s", flush=True)
    json.dump(out, open(OUT, "w"), indent=1, default=str)
    await st.close()


asyncio.run(main())
