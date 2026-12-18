"""Overwrite batches of mixed and homogeneous sources, then read every old version back: pre-images must survive.

usage: preimage.py <url>
"""

import asyncio
import sys

from vfs import AsyncVirtualFileSystem, DatabaseStorage, Entry
from vfs.paths import Path

URL = sys.argv[1]
B1 = b"\x00\x01binary-one" * 50
B2 = b"\x00\x02binary-two" * 50


async def main():
    storage = DatabaseStorage(url=URL)
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        v1 = [Entry(path=Path("/t/a.txt"), content="alpha v1 é"), Entry(path=Path("/t/b.txt"), content="beta v1"),
              Entry(path=Path("/b/x.bin"), data=B1), Entry(path=Path("/m/sw.txt"), content="switch v1"),
              Entry(path=Path("/m/sw2.bin"), data=B1), Entry(path=Path("/t/e.txt"), content="")]
        assert (await fs.write(entries=v1, parents=True)).success
        # page all-text, page all-bytes, page mixed with source switches
        assert (await fs.write(entries=[Entry(path=Path("/t/a.txt"), content="alpha v2"),
                                        Entry(path=Path("/t/b.txt"), content="beta v2"),
                                        Entry(path=Path("/t/e.txt"), content="now full")])).success
        assert (await fs.write(entries=[Entry(path=Path("/b/x.bin"), data=B2)])).success
        assert (await fs.write(entries=[Entry(path=Path("/m/sw.txt"), data=B2),
                                        Entry(path=Path("/m/sw2.bin"), content="now text")])).success
        # after a text->bytes and bytes->text switch, overwrite again (homogeneous page of the new source)
        assert (await fs.write(entries=[Entry(path=Path("/m/sw.txt"), data=B1)])).success
        assert (await fs.write(entries=[Entry(path=Path("/m/sw2.bin"), content="text again")])).success
        for p in ("/t/a.txt", "/t/b.txt", "/t/e.txt", "/b/x.bin", "/m/sw.txt", "/m/sw2.bin"):
            vs = await fs.versions(path=p)
            for v in sorted(vs.rows, key=lambda r: r.version):
                r = await fs.read(path=p, version=v.version, columns=frozenset({"content", "data", "source", "content_hash"}))
                row = r.rows[0] if r.rows else None
                body = None if row is None else (row.data if row.data is not None else row.content)
                print(p, "v", v.version, "src", None if row is None else row.source,
                      repr(body)[:28] if body is not None else None, [str(e.kind) for e in r.errors])
            live = await fs.read(path=p, columns=frozenset({"content", "data", "source"}))
            print(p, "live", live.rows[0].source, repr(live.rows[0].data or live.rows[0].content)[:28])
        # stale body rows? count blobs/content per entry directly
        async with storage._host.engine.connect() as conn:
            from sqlalchemy import func, select
            t = storage._host.tables
            nb = (await conn.execute(select(func.count()).select_from(t.blobs))).scalar_one()
            nc = (await conn.execute(select(func.count()).select_from(t.content))).scalar_one()
            orphan_blobs = (await conn.execute(
                select(func.count()).select_from(t.blobs.join(t.entry, t.entry.c.entry_id == t.blobs.c.entry_id))
                .where(t.entry.c.source == "text"))).scalar_one()
            print("blobs", nb, "content", nc, "blob rows under text-source entries", orphan_blobs)
    finally:
        await fs.close()


asyncio.run(main())
