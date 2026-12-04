"""What a mount's first touch and the store's answer when the connect itself fails, for four SQLSTATEs."""
import asyncio, sys, uuid
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from vfs import PostgresStorage, RecordPlace
from vfs.kernel_store import KernelStore
from vfs.models import Entry
from vfs.paths import Path

URL = sys.argv[1]
DB = make_url(URL).database

async def owner(*stmts):
    e = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with e.connect() as c:
        for s in stmts: await c.execute(text(s))
    await e.dispose()

def describe(outcome):
    if isinstance(outcome, BaseException):
        return f"RAISED {type(outcome).__module__}.{type(outcome).__name__} sqlstate={getattr(outcome, 'sqlstate', None)!r}: {str(outcome)[:110]}"
    errs = [(e.kind.value, e.retryable, e.data, e.message[:110]) for e in outcome.errors]
    return f"RETURNED success={outcome.success} {errs}"

async def attempt(fn):
    try:
        return await fn()
    except BaseException as exc:  # noqa: BLE001
        return exc

async def case(label, url, schema):
    for verb in ("write", "first_touch"):
        storage = PostgresStorage(url=url, schema=schema)
        call = (lambda: storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])) if verb == "write" else storage.first_touch
        print(f"{label} | mount {verb}: {describe(await attempt(call))}")
        await storage.close()
    store = KernelStore(RecordPlace(url=url, label=schema, schema=schema))
    out = await attempt(lambda: store.commit(lambda t: t.execute(select(text('1')))))
    if out is None:
        print(f"{label} | store commit: RETURNED None")
    else:
        err = getattr(out, "error", None)
        extra = f" error={(err.kind.value, err.retryable, err.data, err.message[:110])}" if err is not None else ""
        print(f"{label} | store commit: {describe(out)}{extra}")
    await store.close()

async def main():
    hexes = uuid.uuid4().hex[:12]
    schema = f"vfs_t_{hexes}"
    r1, r2, r3 = (f"vfs_r_{uuid.uuid4().hex[:12]}" for _ in range(3))
    await owner(f"CREATE ROLE {r1} LOGIN PASSWORD 'pw'", f"CREATE ROLE {r2} LOGIN PASSWORD 'pw'",
                f"CREATE ROLE {r3} LOGIN PASSWORD 'pw' CONNECTION LIMIT 0")
    base = make_url(URL)
    try:
        await owner(f"REVOKE CONNECT ON DATABASE {DB} FROM PUBLIC")
        try:
            await case("42501 CONNECT refused", base.set(username=r1, password="pw"), schema)
        finally:
            await owner(f"GRANT CONNECT ON DATABASE {DB} TO PUBLIC")
        await case("28P01 wrong password", base.set(username=r2, password="not-it"), schema)
        await case("3D000 no such database", base.set(database=f"vfs_t_absent_{hexes}"), schema)
        await case("53300 connection limit 0", base.set(username=r3, password="pw"), schema)
    finally:
        await owner(*(f"DROP ROLE IF EXISTS {r}" for r in (r1, r2, r3)), f"DROP SCHEMA IF EXISTS {schema} CASCADE")

asyncio.run(main())
