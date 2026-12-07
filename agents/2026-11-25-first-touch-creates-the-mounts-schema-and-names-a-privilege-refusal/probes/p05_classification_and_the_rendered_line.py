"""Today's classifier for 42501 and 3F000, the empty-data rule, and the line a never-retryable unavailable renders.

No server needed: the driver errors are built in the asyncpg adapter's shape, as the vector tests build theirs.

    uv run python agents/<work dir>/probes/p05_classification_and_the_rendered_line.py
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from sqlalchemy.dialects.postgresql.asyncpg import AsyncAdapt_asyncpg_dbapi
from sqlalchemy.exc import DBAPIError, ProgrammingError

from vfs.results import ErrorKind, Result, classified
from vfs.results.render import render_result
from vfs.storage.backends.database import DatabaseStorage


def asyncpg_error(state: str, words: str) -> DBAPIError:
    """The adapter's shape: class 42 is its ProgrammingError, any other server error its plain Error."""
    if state.startswith("42"):
        origin = AsyncAdapt_asyncpg_dbapi.ProgrammingError(words)
        origin.pgcode = origin.sqlstate = state  # ty: ignore[unresolved-attribute]
        return ProgrammingError("statement", None, origin)
    origin = AsyncAdapt_asyncpg_dbapi.Error(words)
    origin.pgcode = origin.sqlstate = state  # ty: ignore[unresolved-attribute]
    return DBAPIError("statement", None, origin)


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{Path(folder) / 'p.db'}")
        try:
            assert (await storage.first_touch()).success
            host = storage._host
            print("sqlite default_schema_name after first touch:", host._dialect.default_schema_name)
            for state, words, context in (
                ("42501", "permission denied for schema vfs", "write"),
                ("42501", "permission denied for schema vfs", "First touch"),
                ("3F000", 'schema "vfs" does not exist', "First touch"),
            ):
                error = host.classify_failure(asyncpg_error(state, words), context=context)
                print(f"classify_failure {state} {context!r}: kind={error.kind} retryable={error.retryable}")
        finally:
            await storage.close()
    print("classified(data={}).data:", classified(ErrorKind.unavailable, detail="x", data={}).data)
    refusal = classified(
        ErrorKind.unavailable,
        detail="this database role may not create the schema vfs_demo (permission denied for database vfs)",
        data={"schema": "vfs_demo", "privilege": "CREATE"},
    )
    print("retryable:", refusal.retryable)
    print("rendered:", render_result(Result(ops=("write",), errors=[refusal])))


if __name__ == "__main__":
    asyncio.run(main())
