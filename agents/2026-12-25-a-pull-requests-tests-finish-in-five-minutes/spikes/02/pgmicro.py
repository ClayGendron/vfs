"""Price each way to give a test its tables on Postgres: milliseconds of wall, one connection, against $URL."""
import asyncio, os, re, sys, time, statistics
from uuid import uuid4
import asyncpg
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine
sys.path.insert(0, os.getcwd())
from vfs.models.rows import build_vfs_tables
from vfs.models.kernel_rows import build_kernel_tables
from vfs.models.vector import NativeEmbeddingConfig
from vfs.storage.backends.postgres import PostgresStorage
from vfs.embedding import HashEmbeddingProvider

URL = os.environ["VFS_TEST_POSTGRES_URL"]
RAW = URL.replace("+asyncpg", "")
N = int(os.environ.get("ROUNDS", "20"))
def name(): return f"vfs_t_{uuid4().hex[:12]}"

async def timed(label, make, after=None):
    took = []
    for _ in range(N):
        t = time.perf_counter(); r = await make(); took.append((time.perf_counter() - t) * 1000)
        if after: await after(r)
    print(f"{label:<62} median {statistics.median(took):7.1f} ms  mean {statistics.mean(took):7.1f} ms", flush=True)

async def recorded(metadata, schema):
    sent = []
    e = create_async_engine(URL)
    async with e.begin() as c:
        await c.execute(text(f"CREATE SCHEMA {schema}"))
        def keep(conn, cur, st, p, ctx, m):
            if not st.lstrip().upper().startswith("SELECT"): sent.append(st)
        event.listen(c.sync_connection, "before_cursor_execute", keep)
        await c.run_sync(metadata.create_all)
    await e.dispose()
    return sent

async def main():
    emb = NativeEmbeddingConfig(dimension=HashEmbeddingProvider().dimension)
    first = name()
    tables = build_vfs_tables(schema=first, native_embedding=emb)
    ddl = await recorded(tables.metadata, first)
    print(f"{len(ddl)} statements, {sum(map(len, ddl))} characters, {len(tables.metadata.tables)} tables")
    raw = await asyncpg.connect(RAW)
    async def connect():
        c = await asyncpg.connect(RAW); return c
    await timed("a raw driver connection opened", connect, lambda c: c.close())
    async def engine():
        e = create_async_engine(URL)
        async with e.connect() as c: await c.execute(text("SELECT 1"))
        return e
    await timed("an engine made, connected, one SELECT", engine, lambda e: e.dispose())
    async def short(statement):
        e = create_async_engine(URL)
        async with e.begin() as c: await c.execute(text(statement))
        await e.dispose()
    async def create_short():
        s = name(); await short(f"CREATE SCHEMA {s}"); return s
    await timed("CREATE SCHEMA as _apply does, an engine of its own", create_short, lambda s: raw.execute(f"DROP SCHEMA {s}"))
    # today's create_all
    e = create_async_engine(URL)
    async with e.connect() as c: await c.execute(text("SELECT 1"))
    async def today():
        s = name(); t = build_vfs_tables(schema=s, native_embedding=emb)
        async with e.begin() as c:
            await c.execute(text(f"CREATE SCHEMA {s}")); await c.run_sync(t.metadata.create_all)
        return s
    kept = []
    async def keep(s): kept.append(s)
    await timed("today: tables built, compiled and sent one by one", today, keep)
    async def drop_short():
        s = kept.pop(); await short(f"DROP SCHEMA {s} CASCADE")
    await timed("DROP SCHEMA as _apply does, an engine of its own", drop_short)
    script = ";\n".join(ddl)
    async def replay():
        s = name()
        async with raw.transaction():
            await raw.execute(f"CREATE SCHEMA {s};\n" + script.replace(first, s))
        return s
    await timed("replay: the recorded text in one script", replay, keep)
    async def drop(): await raw.execute(f"DROP SCHEMA {kept.pop()} CASCADE")
    await timed("DROP SCHEMA on an open connection", drop)
    for _ in range(N): kept.append(await replay())
    t = time.perf_counter(); await raw.execute("DROP SCHEMA " + ", ".join(kept) + " CASCADE"); print(f"one DROP of {len(kept)} schemas{'':<40} {(time.perf_counter()-t)*1000/len(kept):.1f} ms each"); kept.clear()
    unl = script.replace("CREATE TABLE", "CREATE UNLOGGED TABLE")
    async def replay_u():
        s = name()
        async with raw.transaction(): await raw.execute(f"CREATE SCHEMA {s};\n" + unl.replace(first, s))
        return s
    await timed("replay with unlogged tables", replay_u, keep)
    while kept: await drop()
    # LIKE INCLUDING ALL
    names = [t.name for t in tables.metadata.sorted_tables]
    async def like():
        s = name()
        body = ";".join(f'CREATE TABLE {s}.{n} (LIKE {first}.{n} INCLUDING ALL)' for n in names)
        async with raw.transaction(): await raw.execute(f"CREATE SCHEMA {s};" + body)
        return s
    await timed("CREATE TABLE (LIKE ... INCLUDING ALL), no foreign keys", like, keep)
    while kept: await drop()
    # emptying
    s = await replay()
    rows = [r[0] for r in await raw.fetch("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE nspname=$1 AND relkind='r'", s)]
    async def trunc(): await raw.execute("TRUNCATE " + ", ".join(f"{s}.{n}" for n in rows) + " RESTART IDENTITY CASCADE")
    await timed("TRUNCATE every table", trunc)
    async def delete(): await raw.execute("; ".join(f"DELETE FROM {s}.{n}" for n in rows))
    await timed("DELETE FROM every (empty) table", delete)
    # template database
    await raw.execute("CREATE DATABASE vfs_tpl TEMPLATE vfs") if False else None
    adm = await asyncpg.connect(RAW.rsplit("/",1)[0] + "/postgres")
    await adm.execute("DROP DATABASE IF EXISTS vfs_tpl"); await adm.execute("CREATE DATABASE vfs_tpl")
    c = await asyncpg.connect(RAW.rsplit("/",1)[0] + "/vfs_tpl")
    await c.execute("CREATE EXTENSION vector"); await c.execute(f"CREATE SCHEMA {first};" + script); await c.close()
    for strat in ("WAL_LOG", "FILE_COPY"):
        made = []
        async def clone():
            d = "vfs_d_" + uuid4().hex[:12]; await adm.execute(f"CREATE DATABASE {d} TEMPLATE vfs_tpl STRATEGY {strat}"); made.append(d)
        await timed(f"CREATE DATABASE ... TEMPLATE, {strat}", clone)
        async def dropdb(): await adm.execute(f"DROP DATABASE {made.pop()}")
        await timed(f"DROP DATABASE after {strat}", dropdb)
    await adm.execute("DROP DATABASE vfs_tpl"); await adm.close()
    await raw.execute(f"DROP SCHEMA {first} CASCADE; DROP SCHEMA {s} CASCADE")
    await raw.close(); await e.dispose()
asyncio.run(main())
