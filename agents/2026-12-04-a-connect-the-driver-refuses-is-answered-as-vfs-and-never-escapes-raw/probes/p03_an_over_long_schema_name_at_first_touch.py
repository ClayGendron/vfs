import asyncio, sys, uuid
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from vfs import PostgresStorage
from vfs.models import Entry
from vfs.paths import Path
URL = sys.argv[1]
async def main():
    name = f"vfs_t_{uuid.uuid4().hex[:12]}_" + "a" * 60
    s = PostgresStorage(url=URL, schema=name)
    for _ in range(2):
        r = await s.write(entries=[Entry(path=Path("/a.txt"), content="a")])
        print([(e.kind.value, e.retryable, e.data, e.message[:120]) for e in r.errors])
    await s.close()
    e = create_async_engine(URL)
    async with e.connect() as c:
        print("prefix schemas:", (await c.execute(text("SELECT nspname FROM pg_namespace WHERE starts_with(:n, nspname)"), {"n": name})).scalars().all())
    await e.dispose()
asyncio.run(main())
