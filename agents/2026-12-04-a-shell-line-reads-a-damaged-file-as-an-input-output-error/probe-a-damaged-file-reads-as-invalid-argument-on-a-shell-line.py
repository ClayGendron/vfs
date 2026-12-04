"""A shell line that reads a file whose body fails its recorded hash, on a SQLite file mount.

Run: ``uv run python <this file>``. Prints, for ``cat`` of a damaged file and of a missing one, what the
line wrote to standard error, its exit status and the facts it kept.
"""

from __future__ import annotations

import asyncio
import tempfile

from sqlalchemy import text

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.storage.backends.database import DatabaseStorage

PLANT = (
    "UPDATE vfs_content SET content = 'planted' "
    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/f.md')"
)
AGENT = Authority.of(Principal("agent"))


async def main() -> None:
    folder = tempfile.mkdtemp()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/probe.db")
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=Authority.system())
    assert (await fs.write(path="/f.md", content="the body vfs wrote")).success
    async with storage._host.session_factory() as session:
        await session.execute(text(PLANT))
        await session.commit()
    read = await fs.read(path="/f.md", authority=AGENT)
    print("read:", [(error.kind, error.retryable) for error in read.errors])
    for line in ("cat /f.md; echo status=$?", "cat /nope.md; echo status=$?"):
        result = await fs.cli(line, authority=AGENT)
        facts = [(error.kind, error.severity, error.retryable, error.message) for error in result.errors]
        print(repr(line), "stderr:", repr(result.stderr), "stdout:", repr(result.stdout), "facts:", facts)
    await storage.close()


asyncio.run(main())
