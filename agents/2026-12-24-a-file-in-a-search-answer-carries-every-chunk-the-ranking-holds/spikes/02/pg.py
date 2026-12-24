"""The five-file worst case on Postgres, in a database made and dropped here."""
import asyncio, asyncpg
import worst as w
from vfs.storage.backends.database import DatabaseStorage

async def main():
    admin = await asyncpg.connect("postgresql://vfs:vfs@localhost:15419/vfs")
    await admin.execute("DROP DATABASE IF EXISTS cap_study_02"); await admin.execute("CREATE DATABASE cap_study_02")
    own = await asyncpg.connect("postgresql://vfs:vfs@localhost:15419/cap_study_02"); await own.execute("CREATE EXTENSION vector"); await own.close()
    try:
        await w.case("Postgres, five 2 MiB files", {f"/big{s}.md": w.body(s, w.TWO_MIB - 100, 2000) for s in range(5)}, url="postgresql+asyncpg://vfs:vfs@localhost:15419/cap_study_02")
    finally:
        await admin.execute("DROP DATABASE cap_study_02 WITH (FORCE)"); await admin.close()
asyncio.run(main())
