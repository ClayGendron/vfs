"""Glob patterns either side of the direct-child rule: rows, fingerprint, statements, VM steps (SQLite)."""
import asyncio
from sqlalchemy.util import await_only
import hashlib
import sys

from sqlalchemy import event

from vfs import Authority, Path, Principal
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

engine, where = sys.argv[1], sys.argv[2]
W = "/shapes/wide"
PATTERNS = [f"{W}/*", f"{W}/*5.txt", f"{W}/?0001*", f"{W}/[t]*", f"{W}/t*", f"{W}/target_*", f"{W}/f0000?.txt",
            f"{W}/*/x", f"{W}/a*/b", f"{W}/\\*a", f"{W}/*_owned.txt", f"{W}/{{t,f0000}}*", f"{W}/é*", f"{W}/T*",
            "/shapes/*/target_1.txt", "/shapes/ladder/*/f0000?.txt", "/*"]
WHO = [("system", Authority.system()), ("reader", Authority.of(Principal("shapes-reader"))), ("m01", Authority.of(Principal("ladder-m01"))), ("anon", Authority.anonymous() if hasattr(Authority, "anonymous") else Authority.of(Principal("nobody")))]


async def main():
    s = SQLiteStorage(path=where, posture="none") if engine == "sqlite" else PostgresStorage(url=where, posture="none")
    n = [0, 0]

    def before(*a):
        n[0] += 1

    event.listen(s.engine.sync_engine, "before_cursor_execute", before)
    if engine == "sqlite":
        def prog():
            n[1] += 100
            return 0

        def on_connect(dbapi, rec):
            await_only(dbapi._connection.set_progress_handler(prog, 100))

        event.listen(s.engine.sync_engine, "connect", on_connect)
    for name, who in WHO:
        for p in PATTERNS:
            await s.glob(patterns=(p,), limit=50, authority=who)
            n[0] = n[1] = 0
            out = await s.glob(patterns=(p,), limit=50, authority=who)
            paths = [str(r.path) for r in out.rows]
            fp = hashlib.sha256("\n".join(paths).encode()).hexdigest()[:8]
            print(f"{name:6} {p:34} rows={len(paths):3} fp={fp} stmts={n[0]} steps={n[1]} err={[str(e)[:50] for e in out.errors][:1]}")
    await s.close()


asyncio.run(main())
