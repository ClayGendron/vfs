"""The per-generation flag of p07, run on a Postgres server through asyncpg. It reads three literal rows and no table,
so it writes nothing: the question is only whether substr and its two integer binds are accepted as SQLAlchemy sends them.

    uv run --no-sync python p08_the_flag_statement_on_postgres.py postgresql+asyncpg://vfs:vfs@localhost:54320/vfs
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import Integer, String, and_, case, column, func, select, values
from sqlalchemy.ext.asyncio import create_async_engine

HALF = "0123456789abcdef0123456789abcdef"


async def main() -> None:
    engine = create_async_engine(sys.argv[1])
    rows = values(column("epoch", Integer), column("format_version", Integer), column("options_hash", String(64)), name="e")
    rows = rows.data([(1, 4, HALF + "f" * 32), (2, 4, "f" * 32 + HALF), (3, 5, HALF + "0" * 32)])
    current = and_(rows.c.format_version == 4, func.substr(rows.c.options_hash, 1, 32) == HALF)
    statement = select(rows.c.epoch, case((current, 1), else_=0)).order_by(rows.c.epoch)
    async with engine.connect() as connection:
        version = (await connection.exec_driver_sql("show server_version")).scalar_one()
        print("server", version.split()[0], "; rows:", [tuple(row) for row in await connection.execute(statement)])
    await engine.dispose()


asyncio.run(main())
