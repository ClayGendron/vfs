"""Time each call of a mount in a file while the kernel store's writer is held."""
import asyncio, pathlib, sqlite3, tempfile, time
from vfs.base import AsyncVirtualFileSystem
from vfs.storage.backends.sqlite import SQLiteStorage
async def main():
    with tempfile.TemporaryDirectory() as d:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(pathlib.Path(d)/"knowledge.db")))
        assert (await fs.write(path="/a.txt", content="a needle here")).success
        await fs._kernel_store.drain()
        files=[p for p in pathlib.Path(d).iterdir() if p.suffix not in ('.db-wal','.db-shm') and not p.name.endswith(('-wal','-shm'))]
        print([p.name for p in files])
        held=sqlite3.connect(files[0], isolation_level=None); held.execute("BEGIN IMMEDIATE")
        for name, call in (("read",lambda:fs.read("/a.txt")),("read again",lambda:fs.read("/a.txt")),("grep",lambda:fs.grep("needle")),("glob",lambda:fs.glob("**")),("search",lambda:fs.search("needle"))):
            t=time.perf_counter(); r=await call(); print(name, r.success, f"{time.perf_counter()-t:.3f} s")
        held.execute("ROLLBACK"); held.close()
        await fs.close()
asyncio.run(main())
