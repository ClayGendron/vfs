"""What a mount answers when CONNECT is withdrawn after its first touch and the pool must open a new connection."""
import asyncio, sys, uuid
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from vfs import PostgresStorage
from vfs.models import Entry
from vfs.paths import Path

URL = sys.argv[1]
DB = make_url(URL).database

async def owner(*stmts):
    e = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with e.connect() as c:
        for s in stmts: await c.execute(text(s))
    await e.dispose()

async def attempt(label, fn):
    try:
        out = await fn()
        print(f"{label}: RETURNED success={out.success} {[(e.kind.value, e.retryable, e.data, e.message[:150]) for e in out.errors]}")
    except BaseException as exc:  # noqa: BLE001
        print(f"{label}: RAISED {type(exc).__module__}.{type(exc).__name__} sqlstate={getattr(exc, 'sqlstate', None)!r}")

async def main():
    schema, role = f"vfs_t_{uuid.uuid4().hex[:12]}", f"vfs_r_{uuid.uuid4().hex[:12]}"
    await owner(f"CREATE SCHEMA {schema}", f"CREATE ROLE {role} LOGIN PASSWORD 'pw'",
                f"GRANT CONNECT ON DATABASE {DB} TO {role}", f"GRANT USAGE, CREATE ON SCHEMA {schema} TO {role}")
    storage = PostgresStorage(url=make_url(URL).set(username=role, password="pw"), schema=schema)
    try:
        await attempt("first write, CONNECT held", lambda: storage.write(entries=[Entry(path=Path("/a.txt"), content="a")]))
        await owner(f"REVOKE CONNECT ON DATABASE {DB} FROM {role}", f"REVOKE CONNECT ON DATABASE {DB} FROM PUBLIC")
        try:
            await attempt("read, pooled connection still open", lambda: storage.read(path="/a.txt"))
            await owner(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = '{role}'")
            await attempt("read, pool must reconnect (1st)", lambda: storage.read(path="/a.txt"))
            await attempt("read, pool must reconnect (2nd)", lambda: storage.read(path="/a.txt"))
            await attempt("write, pool must reconnect", lambda: storage.write(entries=[Entry(path=Path("/b.txt"), content="b")]))
        finally:
            await owner(f"GRANT CONNECT ON DATABASE {DB} TO PUBLIC")
    finally:
        await storage.close()
        await owner(f"DROP SCHEMA {schema} CASCADE", f"DROP OWNED BY {role}", f"DROP ROLE {role}")

asyncio.run(main())
