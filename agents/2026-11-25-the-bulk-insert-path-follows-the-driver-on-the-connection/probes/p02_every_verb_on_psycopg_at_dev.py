"""Every verb a host calls, on a PostgresStorage built from a postgresql+psycopg URL, on dev's code unchanged.

Run from the repository root, with psycopg installed into the environment
and no project file changed:

    uv pip install "psycopg[binary]"
    PROBE_URL=postgresql+psycopg://vfs:vfs@localhost:54320/vfs_bulk uv run --no-sync python <this file>

Optional: PROBE_MODE=core pins the Postgres profile's bulk_insert to "core"
for the run, the state the spec's fix produces on this driver. Each step
prints its outcome; the schema is made first and dropped last.
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
import sys
from uuid import uuid4

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import dialects
from vfs.storage.backends.postgres import PostgresStorage

URL = os.environ.get("PROBE_URL", "postgresql+psycopg://vfs:vfs@localhost:54320/vfs_bulk")
MODE = os.environ.get("PROBE_MODE")
FILES = 10_000


def outcome(result: object) -> str:
    success = getattr(result, "success", None)
    errors = getattr(result, "errors", ())
    observations = getattr(result, "observations", ())
    first = errors[0] if errors else None
    detail = (
        f" error={getattr(first, 'kind', None)} retryable={getattr(first, 'retryable', None)} message={getattr(first, 'message', first)!s:.160}"
        if first
        else ""
    )
    return f"success={success} observations={len(observations)}{detail}"


async def schema(name: str, *, create: bool) -> None:
    engine = create_async_engine(URL)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {name}" if create else f"DROP SCHEMA {name} CASCADE"))
    finally:
        await engine.dispose()


async def main() -> int:
    if MODE is not None:
        pinned = dataclasses.replace(dialects.POSTGRESQL, bulk_insert=MODE)
        dialects.PROFILES["postgresql"] = pinned
    name = f"vfs_probe_{uuid4().hex[:10]}"
    await schema(name, create=True)
    storage = PostgresStorage(url=URL, schema=name, embedder=HashEmbeddingProvider())
    dialect = storage._host.engine.sync_engine.dialect
    print(
        f"dialect name={dialect.name} driver={dialect.driver} profile.bulk_insert={dialects.profile_for(dialect.name).bulk_insert}"
    )
    inserts: dict[str, int] = {}

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def count(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001, ARG001
        if statement.startswith("INSERT INTO"):
            table = statement.split()[2]
            key = f"{table} executemany={executemany}"
            inserts[key] = inserts.get(key, 0) + 1

    try:
        steps = [
            ("first touch (mkdir /a)", lambda: storage.mkdir(path=Path("/a"))),
            ("one-file write", lambda: storage.write(entries=[Entry(path=Path("/one.txt"), content="needle one")])),
            (
                f"{FILES}-file write",
                lambda: storage.write(
                    entries=[
                        Entry(path=Path(f"/lake/d{i // 500:02}/r{i:05}.json"), content=f'{{"n": {i}, "w": "needle"}}')
                        for i in range(FILES)
                    ],
                    parents=True,
                ),
            ),
            ("read", lambda: storage.read(path=Path("/one.txt"))),
            ("ls", lambda: storage.ls(path=Path("/lake/d00"))),
            ("glob", lambda: storage.glob(patterns=("/lake/d01/*.json",))),
            ("grep", lambda: storage.grep(pattern="needle", globs=("/one.txt",))),
            ("rebuild", lambda: storage.rebuild()),
            ("search", lambda: storage.search(query="needle", limit=5)),
        ]
        for label, step in steps:
            try:
                result = await step()
                print(f"{label}: {outcome(result)}")
            except Exception as exc:  # noqa: BLE001
                print(f"{label}: raised {type(exc).__name__}: {exc!s:.200}")
        print("INSERT statements seen by before_cursor_execute:", dict(sorted(inserts.items())))
    finally:
        await storage.close()
        await schema(name, create=False)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
