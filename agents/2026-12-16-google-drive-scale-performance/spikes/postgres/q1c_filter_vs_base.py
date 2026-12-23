"""Question 1, Postgres: the filter direction against the base's bound predicate, on the same candidate pages.

The base's predicate is built by the shipped `row_visible` from the caller's resolved rights and rendered with
literal binds, which is what the base runs under `force_custom_plan`. Beside it: the per-statement set probed
with several spellings of a candidate's ancestors. Counts per shape: blocks, milliseconds, and the bytes of the
statement's bound values.
"""

from __future__ import annotations

import sys

from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from pgx import connect, explain, run, shape
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import POSTGRESQL
from vfs.storage.backends.database.ranges import row_visible
from vfs.storage.grants import GrantRow, resolve

LEVELS = ["read", "add", "contribute", "read_write"]
PAGES = {
    "1k": ("/org/t00/p000/", "/org/t00/p0000", "/org/t00/p000"),
    "20k": ("/org/t00/p00", "/org/t00/p02", "/org/t00"),
}
PRINCIPALS = "(SELECT $1::text AS id UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = $1)"
MINE = f"""(SELECT coalesce(jsonb_object_agg(g.path_prefix, 1), '{{}}'::jsonb) FROM {PRINCIPALS} p
    CROSS JOIN LATERAL (SELECT g.path_prefix FROM vfs_grants g WHERE g.principal_id = p.id AND g.level = ANY($2::text[]) OFFSET 0) g)"""
# Only the grants at or below the scope: the scope's own ancestors are judged once, outside the statement.
MINE_SCOPED = f"""(SELECT coalesce(jsonb_object_agg(g.path_prefix, 1), '{{}}'::jsonb) FROM {PRINCIPALS} p
    CROSS JOIN LATERAL (SELECT g.path_prefix FROM vfs_grants g WHERE g.principal_id = p.id
        AND g.path_prefix >= $3 AND g.path_prefix < $3 || '0' AND g.level = ANY($2::text[]) OFFSET 0) g)"""
PROBES = {
    # every ancestor, one generated row per path segment
    "parts": "{mine} ?| (ARRAY(SELECT array_to_string((string_to_array(e.path, '/'))[1:i], '/') FROM generate_series(2, array_length(string_to_array(e.path, '/'), 1)) i) || ARRAY['/'])",
    # the ancestors at or below the scope only: the segments past the scope's own
    "below": "{mine} ?| ARRAY(SELECT array_to_string((string_to_array(e.path, '/'))[1:i], '/') FROM generate_series($4::int, array_length(string_to_array(e.path, '/'), 1)) i)",
    # no generated rows: eight levels unrolled from the scope down, deeper ones through the generated form
    "unrolled": "{mine} ?| ARRAY[" + ", ".join(f"array_to_string((string_to_array(e.path, '/'))[1:$4::int + {k}], '/')" for k in range(8)) + "]",
    # the path itself only: what a caller holding only single-file grants needs
    "self": "{mine} ? e.path",
}


def page_sql(page: str, rights: str) -> str:
    lo, hi, _ = PAGES[page]
    return (
        f"SELECT count(*) FROM vfs_entries e WHERE e.path > '{lo}' AND e.path < '{hi}' AND e.kind = 'file'"
        f" AND e.deleted_at IS NULL AND (e.everyone_level >= 2 OR e.owner_id = $1 OR {rights})"
    )


async def base_sql(conn, caller: str, page: str) -> tuple[str, int]:
    """The base's statement for *caller* on *page*, literal binds, and the bytes its binds would send."""
    ids = [caller] + [r["ancestor_id"] for r in await conn.fetch("SELECT ancestor_id FROM vfs_principal_closure WHERE member_id = $1", caller)]
    rows = await conn.fetch("SELECT principal_id, path_prefix, level FROM vfs_grants WHERE principal_id = ANY($1::text[])", ids)
    rights = resolve({caller: frozenset(ids[1:])}, [GrantRow(r["principal_id"], r["path_prefix"], r["level"]) for r in rows], "read")
    entry = build_vfs_tables().entry
    predicate, _ = row_visible(entry, rights.span_pieces(), rights.owner_road_pieces(), rights.hole_pieces(), rights.need, POSTGRESQL)
    lo, hi, _ = PAGES[page]
    stmt = select(func.count()).select_from(entry).where(entry.c.path > lo, entry.c.path < hi, entry.c.kind == "file", entry.c.deleted_at.is_(None), predicate)
    compiled = stmt.compile(dialect=postgresql.dialect())
    sent = sum(len(str(v)) for value in compiled.params.values() for v in (value if isinstance(value, list) else [value]))
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})), sent


async def main() -> None:
    callers = sys.argv[1:] or ["c1", "c10", "c100", "c1000", "c10000", "m5_10", "m30_1000", "m200_10000", "nest"]
    conn = await connect()
    for page, (_, _, scope) in PAGES.items():
        depth = scope.count("/") + 1
        print(f"page {page} (scope {scope})")
        for caller in callers:
            sql, sent = await base_sql(conn, caller, page)
            base = await explain(conn, sql)
            line = f"  {caller:11s} base: blocks={base['blocks']:5d} ms={base['ms']:7.2f} binds={sent:7d}B |"
            for name, probe in PROBES.items():
                full = await explain(conn, page_sql(page, probe.format(mine=MINE)), *((caller, LEVELS) if "$4" not in probe else (caller, LEVELS, scope, depth)))  if "$4" not in probe else None
                scoped = await explain(conn, page_sql(page, probe.format(mine=MINE_SCOPED)) + (" AND $4::int IS NOT NULL" if "$4" not in probe else ""), caller, LEVELS, scope, depth)
                seen = await conn.fetchval(page_sql(page, probe.format(mine=MINE_SCOPED)) + (" AND $4::int IS NOT NULL" if "$4" not in probe else ""), caller, LEVELS, scope, depth)
                line += f" {name}: " + (f"{full['blocks']}b/{full['ms']:.1f}ms, " if full else "") + f"scoped {scoped['blocks']}b/{scoped['ms']:.1f}ms n={seen} |"
            print(line)
            if caller == callers[0]:
                print("     base plan:", shape(base["nodes"]))
    await conn.close()


if __name__ == "__main__":
    run(main)
