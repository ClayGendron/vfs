"""Index the repository's own text files in one SQLite store with the deterministic hashing embedder."""
import asyncio, time
from common import *
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import DatabaseStorage

async def main():
    db = HERE / "repo.sqlite"
    db.unlink(missing_ok=True)
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{db}", embedder=HashEmbeddingProvider(64))
    files = repo_files()
    print("files", len(files), "bytes", sum(len(b.encode()) for b in files.values()))
    items = entries(files)
    for at in range(0, len(items), 1000):
        done = await storage.write(entries=items[at:at + 1000], parents=True)
        assert done.success, done.errors[:3]
    t = time.time(); built = await storage.rebuild(); print("rebuild", built.success, built.errors[:2], round(time.time() - t))
    from sqlalchemy import text
    async with storage._host.engine.connect() as conn:
        for sql in ("select count(*), max(length(content)), avg(length(content)), sum(embedding is not null) from vfs_chunks",
                    "select max(n), avg(n) from (select count(*) n from vfs_chunks group by entry_id)"):
            print(sql, (await conn.execute(text(sql))).all())
        per = sorted(r[0] for r in await conn.execute(text("select count(*) n from vfs_chunks group by entry_id")))
        print("chunks a file:", spread(per))
    await storage.close()
asyncio.run(main())
