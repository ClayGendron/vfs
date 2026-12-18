import asyncio, sys
from sqlalchemy import select, type_coerce
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID
from vfs.models.rows import ULIDBytes, build_vfs_tables
async def main(url):
    t = build_vfs_tables()
    e = create_async_engine(url)
    async with e.connect() as c:
        rows = (await c.execute(select(t.entry.c.entry_id, type_coerce(t.entry.c.entry_id, ULIDBytes()), t.entry.c.parent_id, type_coerce(t.entry.c.parent_id, ULIDBytes())))).all()
    bad = sum(1 for a, b, p, q in rows if a != str(ULID.from_bytes(b)) or (p is None) != (q is None) or (p is not None and p != str(ULID.from_bytes(q))))
    print("entries", len(rows), "mismatch", bad)
    await e.dispose()
asyncio.run(main(sys.argv[1]))
