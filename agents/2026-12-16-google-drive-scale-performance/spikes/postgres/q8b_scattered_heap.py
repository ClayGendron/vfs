"""Question 8, Postgres: the per-statement read when a caller's grant rows are scattered through the heap.

The seed writes each principal's grants together, the kindest layout. Grants made one at a time over months
land anywhere. A copy of the grants table in random physical order shows that case, with the key as shipped and
with the level riding in it. The copy is vacuumed, so an index-only read can skip the heap, and dropped at the end.
"""

from __future__ import annotations

from pgx import connect, explain, run
from rshape import LEVELS, mine


async def main() -> None:
    conn = await connect()
    await conn.execute("DROP TABLE IF EXISTS rd_scattered")
    await conn.execute("CREATE TABLE rd_scattered AS SELECT * FROM vfs_grants ORDER BY md5(id::text)")
    await conn.execute("CREATE UNIQUE INDEX rd_scattered_key ON rd_scattered (principal_id, path_prefix)")
    await conn.execute("CREATE UNIQUE INDEX rd_scattered_level ON rd_scattered (principal_id, path_prefix) INCLUDE (level)")
    await conn.execute("VACUUM (ANALYZE) rd_scattered")
    for label, drop in (("key INCLUDE (level)", "rd_scattered_key"), ("key as shipped", "rd_scattered_level")):
        inner = conn.transaction()
        await inner.start()
        await conn.execute(f"DROP INDEX {drop}")
        for caller in ("c10", "c100", "c1000", "c10000"):
            sql = f"SELECT {mine(False)}".replace("vfs_grants", "rd_scattered")
            found = await explain(conn, sql, caller, LEVELS)
            scoped = await explain(conn, f"SELECT {mine(True)}".replace("vfs_grants", "rd_scattered"), caller, LEVELS, "/org/t00")
            print(f"{label:20s} {caller:7s} all: {found['blocks']}b {found['ms']:.2f}ms | scoped /org/t00: {scoped['blocks']}b")
        await inner.rollback()
    await conn.execute("DROP TABLE rd_scattered")
    await conn.close()


if __name__ == "__main__":
    run(main)
