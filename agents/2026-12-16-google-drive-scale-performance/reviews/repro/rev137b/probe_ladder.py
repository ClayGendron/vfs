"""Run read verbs per ladder rung; print statements, bind bytes, max params, rows, truncation, time.

usage: probe_ladder.py <engine> <where> <verbs,comma> [rungs,comma]
"""
import asyncio
import hashlib
import json
import sys
import time

from sqlalchemy import event

from vfs import Authority, Path, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

engine, where, verbs = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
rungs = sys.argv[4].split(",") if len(sys.argv) > 4 else ["g1", "g10", "g100", "g1000", "g10000", "group1000"]
COMMON = "/shapes/ladder/common"
import os
WORDS = os.environ.get("Q", "zephyr quartz beacon")


def principal(r):
    return "ladder-m00" if r == "group1000" else f"ladder-g{int(r[1:]):05d}"


class Count:
    def __init__(self):
        self.reset()

    def reset(self):
        self.n = 0
        self.bytes = 0
        self.maxp = 0
        self.sql = []

    def before(self, conn, cursor, statement, parameters, context, executemany):
        self.n += 1
        size = len(statement)
        params = parameters if not executemany else (parameters[0] if parameters else ())
        try:
            np = len(params)
        except TypeError:
            np = 0
        self.maxp = max(self.maxp, np)
        self.bytes += size + len(repr(parameters))
        self.sql.append(statement[:80].replace("\n", " "))


async def main():
    emb = HashEmbeddingProvider(dimension=64)
    if engine == "sqlite":
        s = SQLiteStorage(path=where, embedder=emb, posture="none")
    else:
        s = PostgresStorage(url=where, embedder=emb, posture="none")
    if engine == "sqlite":
        s2 = SQLiteStorage(path=where, embedder=None, posture="none")
    else:
        s2 = PostgresStorage(url=where, embedder=None, posture="none")
    c = Count()
    event.listen(s.engine.sync_engine, "before_cursor_execute", c.before)
    event.listen(s2.engine.sync_engine, "before_cursor_execute", c.before)
    sysauth = Authority.system()
    await s.stat(path=Path(COMMON), authority=sysauth)
    for r in rungs:
        who = Authority.of(Principal(principal(r)))
        calls = {
            "search": lambda: s.search(query=WORDS, limit=10, authority=who),
            "lexical": lambda: s2.search(query=WORDS, limit=10, authority=who),
            "grep": lambda: s.grep(pattern="zephyr", authority=who),
            "glob": lambda: s.glob(patterns=(f"{COMMON}/*.txt",), limit=100, authority=who),
            "ls": lambda: s.ls(path=Path(COMMON), limit=100, authority=who),
            "stat": lambda: s.stat(path=Path(COMMON + "/c00.txt"), authority=who),
            "traverse": lambda: s.traverse(method="outbound", path=Path(COMMON + "/c00.txt"), depth=2, limit=10, authority=who),
        }
        for v in verbs:
            await calls[v]()  # warm
            c.reset()
            t = time.perf_counter()
            out = await calls[v]()
            dt = time.perf_counter() - t
            rows = list(getattr(out, "rows", None) or getattr(out, "hits", None) or getattr(out, "nodes", None) or [])
            fp = hashlib.sha256(json.dumps([str(getattr(x, "path", x)) + ":" + str(round(getattr(x, "score", 0) or 0, 6)) for x in rows]).encode()).hexdigest()[:10]
            print(json.dumps({"rung": r, "verb": v, "stmts": c.n, "kb_sent": round(c.bytes / 1024, 1), "max_params": c.maxp,
                              "rows": len(rows), "paths": [str(x.path) for x in rows][:12], "fp": fp,
                              "trunc": getattr(out, "truncations", None) or getattr(out, "truncated", None),
                              "errors": [str(e)[:120] for e in (getattr(out, "errors", None) or [])][:2], "s": round(dt, 3)}))
            if "-v" in sys.argv[5:]:
                for q in c.sql:
                    print("   ", q)
    await s.close()
    await s2.close()


asyncio.run(main())
