"""Create an empty vfs schema (the real DDL of the head under test) in one database.

usage: mkschema.py <postgres database name | sqlite file path>
"""

from __future__ import annotations

import asyncio
import os
import sys

from vfs import Path
from vfs.authority import Authority
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import DatabaseStorage


async def main(target: str) -> None:
    if target.endswith(".db"):
        url = f"sqlite+aiosqlite:///{target}"
    else:
        url = os.environ.get("RD138_SERVER", "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416") + f"/{target}"
    storage = DatabaseStorage(url=url, embedder=HashEmbeddingProvider(16), posture="none")
    listed = await storage.ls(path=Path("/"), authority=Authority.system())
    assert listed.success, listed.errors
    await storage.close()


asyncio.run(main(sys.argv[1]))
