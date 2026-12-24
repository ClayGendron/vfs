"""What stands beside a stored database where another caller saves between a run's journal and the run's own save.

It drives `CallerFiles` as built, with no program, through the file calls SQLite makes in a transaction: open the
database and its journal, write and `sync` the journal, change the database. Carol saves the database after the
journal's `sync`. The run then either saves and is refused, or is stopped first, as a deadline or a spent budget stops
it: each file it holds open is closed with nothing saved.

    cd /home/user/vfs && timeout 60 env PYTHONPATH=. uv run --no-sync python <this file>
"""

import asyncio

from tests.support.caller_files import ANN, CAROL, Provider, body_of, put
from vfs import AsyncVirtualFileSystem

MAGIC = bytes.fromhex("d9d505f920a163d7")
DB = "/work/t.db"


async def case(name: str, *, stopped: bool) -> None:
    fs = AsyncVirtualFileSystem()
    await put(fs, DB, b"before")
    run = Provider(fs, ANN)
    database = await run.writing(DB, "r+")
    journal = await run.writing(f"{DB}-journal")
    await run.files.write(journal, MAGIC + b"before", offset=0)
    print(f"[{name}]")
    print("  sync of the journal:", await run.files.sync(journal))
    saved = await fs.write(path=DB, data=b"carols", authority=CAROL)
    print("  carol's save succeeds:", saved.success)
    await run.files.write(database, b"anns!!", offset=0)
    if not stopped:
        print("  sync of the database:", repr(await run.files.sync(database)))
    for what, handle in (("database", database), ("journal", journal)):
        print(f"  close of the {what}:", repr(await run.closed(handle, commit=not stopped)))
    print("  stored database:", await body_of(fs, DB))
    print("  stored journal begins with the magic:", (await body_of(fs, f"{DB}-journal")).startswith(MAGIC))
    print("  the run's warnings:", [str(error.kind) for error in run.files.evidence])
    await fs.close()


async def main() -> None:
    await case("the save is refused", stopped=False)
    await case("the run is stopped before its save", stopped=True)


asyncio.run(main())
