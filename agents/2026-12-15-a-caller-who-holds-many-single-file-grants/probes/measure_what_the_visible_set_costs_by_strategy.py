"""What computing a caller's visible set costs under the shipped statement and under each candidate strategy.

Run from the repository root after the baseline has run on the same world:

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_visible_set_costs_by_strategy.py sqlite many_grants_1m 1000000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_visible_set_costs_by_strategy.py postgres many_grants_1m 1000000

The visible set is what ``search``'s lexical leg joins its chunk rows to (``visible_entries``), so each
variant is timed twice: ``count(*)`` of the set alone, and the chunk count and length sum of the live
lexical epoch joined to it, the shape of ``_visible_corpus``. Every variant must give the same two
numbers as the shipped statement; the script says when one does not. The variants:

- ``shipped``: ``visible_entries`` built by the shipped code from the shipped compile of ben's rows;
- ``no complement``: the same pieces, with the owner branch as ``owner_id = :o`` deduplicated against
  the caller's own branches by ``UNION`` instead of carried as the complement of the spans;
- ``exact files``: as ``no complement``, with a grant on a file compiled as its exact path alone;
- ``grants join``: no pieces bound at all; the caller's grant rows joined to the entry table in SQL
  (one branch for exact paths, one for subtrees, the owner branch, deduplicated by ``UNION``);
- ``any array`` (Postgres only): ``exact files`` with the exact paths as ``path = ANY(:paths)``;
- ``share table``: a per-row share label, a side table ``(principal_id, entry_id)`` read by one index
  range, beside the one prefix grant on ``/home/ben`` as pieces.

The N subsets of ben's grants live in a probe-owned table ``probe_grants`` (principal ``b<N>``) and
the share label in ``probe_shares``, both created in the scratch database; no ``vfs_`` table is
written. The cold read of a caller's grant rows (``_grant_rows``' statement) is timed on the real
``vfs_grants`` for ben. Medians of five runs; ``EXPLAIN`` of the shipped and the grants-join statement
at the largest N. The script carries its own deadline.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import ARRAY, Text, bindparam, func, select, text
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.storage.backends.database.ranges import visible_entries
from vfs.storage.backends.database.rights import Resolution
from vfs.storage.grants import LEVEL_RANK, GrantRow, cover, normalise, pieces

DEADLINE_SECONDS = 2 * 3600
NS = tuple(int(n) for n in os.environ.get("PROBE_NS", "1000,10000,50000").split(","))
RUNS = 5
STATEMENT_TIMEOUT_S = 60
READ_LEVELS = ("read", "add", "contribute", "read_write")


async def timed(conn: Any, stmt: Any, params: dict[str, Any] | None = None) -> tuple[Any, tuple[Any, ...]]:
    """Median ms over the runs; a statement past the engine's statement timeout answers ``timeout`` and no row."""
    samples, row = [], ()
    for _ in range(RUNS):
        started = time.perf_counter()
        try:
            async with conn.begin_nested():
                row = tuple((await conn.execute(stmt, params or {})).one())
        except DBAPIError:
            return f"timeout > {STATEMENT_TIMEOUT_S} s", ()
        samples.append(time.perf_counter() - started)
    return round(statistics.median(samples) * 1000, 2), row


def variants(engine: str) -> dict[str, str]:
    """The visible-set SQL of each custom variant; ``{body}`` is replaced by the counted statement."""
    pg = engine == "postgres"
    pts = "unnest(CAST(:pts AS text[])) AS pts(value)" if pg else "json_each(:pts) AS pts"
    rng = (
        "unnest(CAST(:lows AS text[]), CAST(:highs AS text[])) AS rng(lo, hi)"
        if pg
        else "(SELECT json_extract(value, '$[0]') AS lo, json_extract(value, '$[1]') AS hi FROM json_each(:rng)) AS rng"
    )
    join = "JOIN" if pg else "CROSS JOIN"
    c = ' COLLATE "C"' if pg else ""
    fence = "" if pg else "MATERIALIZED "
    everyone = "SELECT entry_id FROM vfs_entries WHERE everyone_level >= :r"
    owner = "SELECT entry_id FROM vfs_entries" + ("" if pg else " INDEXED BY ix_vfs_entries_owner_id") + " WHERE owner_id = :o AND everyone_level < :r"
    points = f"SELECT e.entry_id FROM {pts} {join} vfs_entries e ON e.path = pts.value{c} AND e.everyone_level < :r"
    opens = (
        f"SELECT e.entry_id FROM {rng} {join} vfs_entries e "
        f"ON e.path > rng.lo{c} AND e.path < rng.hi{c} AND e.everyone_level < :r"
    )
    levels = "('read', 'add', 'contribute', 'read_write')"
    pinned = "" if pg else " INDEXED BY sqlite_autoindex_probe_grants_1"
    g_exact = (
        f"SELECT e.entry_id FROM probe_grants g{pinned} {join} vfs_entries e ON e.path = g.path_prefix "
        f"WHERE g.principal_id = :p AND g.level IN {levels} AND e.everyone_level < :r"
    )
    g_tree = (
        f"SELECT e.entry_id FROM probe_grants g{pinned} {join} vfs_entries e "
        f"ON e.path > g.path_prefix || '/' AND e.path < g.path_prefix || '0' "
        f"WHERE g.principal_id = :p AND g.level IN {levels} AND e.everyone_level < :r"
    )
    shares = (
        f"SELECT s.entry_id FROM probe_shares s {join} vfs_entries e ON e.entry_id = s.entry_id "
        "WHERE s.principal_id = :p AND e.everyone_level < :r"
    )
    any_points = "SELECT entry_id FROM vfs_entries WHERE path = ANY(CAST(:pts AS text[])) AND everyone_level < :r"

    def cte(own: str) -> str:
        return f"WITH visible AS {fence}({everyone} UNION ALL SELECT entry_id FROM ({own}) AS own) "

    found = {
        "no complement": cte(f"{points} UNION ALL {opens} UNION {owner}"),
        "exact files": cte(f"{points} UNION ALL {opens} UNION {owner}"),
        "grants join": cte(f"{g_exact} UNION {g_tree} UNION {owner}"),
        "share table": cte(f"{shares} UNION ALL {opens} UNION ALL {points} UNION {owner}"),
    }
    if pg:
        found["any array"] = cte(f"{any_points} UNION ALL {opens} UNION {owner}")
    return found


def piece_params(engine: str, found: Any) -> dict[str, Any]:
    if engine == "postgres":
        return {"pts": list(found.points), "lows": [lo for lo, _ in found.opens], "highs": [hi for _, hi in found.opens]}
    return {"pts": json.dumps(list(found.points)), "rng": json.dumps([list(o) for o in found.opens])}


async def prepare_tables(conn: Any, engine: str, order: list[str]) -> None:
    c = ' COLLATE "C"' if engine == "postgres" else ""
    await conn.execute(text("DROP TABLE IF EXISTS probe_grants"))
    await conn.execute(text("DROP TABLE IF EXISTS probe_shares"))
    await conn.execute(
        text(f"CREATE TABLE probe_grants (principal_id VARCHAR(255) NOT NULL, path_prefix VARCHAR(1024){c} NOT NULL, "
             "level VARCHAR(16) NOT NULL, UNIQUE (principal_id, path_prefix))")
    )
    blob = "UUID" if engine == "postgres" else "BINARY(16)"
    await conn.execute(
        text(f"CREATE TABLE probe_shares (principal_id VARCHAR(255) NOT NULL, entry_id {blob} NOT NULL, "
             "level VARCHAR(16) NOT NULL, PRIMARY KEY (principal_id, entry_id))")
    )
    for n in NS:
        rows = [{"p": f"b{n}", "x": "/home/ben", "l": "read_write"}] + [{"p": f"b{n}", "x": p, "l": "read"} for p in order[:n]]
        for start in range(0, len(rows), 5_000):
            await conn.execute(text("INSERT INTO probe_grants VALUES (:p, :x, :l)"), rows[start : start + 5_000])
        await conn.execute(
            text("INSERT INTO probe_shares SELECT g.principal_id, e.entry_id, g.level FROM probe_grants g "
                 "JOIN vfs_entries e ON e.path = g.path_prefix AND e.deleted_at IS NULL "
                 "WHERE g.principal_id = :p AND g.path_prefix != '/home/ben'"),
            {"p": f"b{n}"},
        )
    await conn.execute(text("ANALYZE probe_grants" if engine == "postgres" else "ANALYZE"))
    if engine == "postgres":
        await conn.execute(text("ANALYZE probe_shares"))


async def explain(conn: Any, engine: str, sql: str, params: dict[str, Any]) -> list[str]:
    prefix = "EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) " if engine == "postgres" else "EXPLAIN QUERY PLAN "
    rows = (await conn.execute(text(prefix + sql), params)).all()
    return [" | ".join(str(v) for v in row) for row in rows]


async def main(engine: str, name: str, total: int) -> None:
    url = world.pg_url(name) if engine == "postgres" else world.sqlite_url(name)
    fs, storage = world.open_fs(url)
    host = storage._host
    entry, docs, profile = host.tables.entry, host.tables.lex_docs, host.profile
    order = world.shared_order(total)
    need = LEVEL_RANK["read"]
    print(f"# The visible set by strategy, {engine}, {name}\n")
    try:
        await fs.stat(path="/home", authority=world.SYSTEM)
        async with storage.engine.begin() as conn:
            await prepare_tables(conn, engine, order)
        async with storage.engine.connect() as conn:
            epochs = [row[0] for row in (await conn.execute(text("SELECT DISTINCT epoch FROM vfs_lex_docs"))).all()]
            print(f"- live lexical epochs: {epochs}")
            for n in NS:
                rows = [GrantRow("ben", "/home/ben", "read_write"), *(GrantRow("ben", p, "read") for p in order[:n])]
                rights = Resolution.compile({"ben": frozenset()}, rows, owner_floor=True, pending=()).at("read")
                ranges = rights.ranges()
                shipped = visible_entries(entry, ranges, rights.need, profile)
                count_shipped = select(func.count()).select_from(shipped)
                chunks_shipped = (
                    select(func.count(), func.coalesce(func.sum(docs.c.dl), 0))
                    .select_from(docs.join(shipped, shipped.c.entry_id == docs.c.entry_id))
                    .where(docs.c.epoch.in_(epochs))
                )
                for setting in profile.range_settings:
                    await conn.execute(text(setting))
                if engine == "postgres":
                    await conn.execute(text(f"SET statement_timeout = '{STATEMENT_TIMEOUT_S}s'"))
                count_ms, count_row = await timed(conn, count_shipped)
                chunk_ms, chunk_row = await timed(conn, chunks_shipped)
                compiled = count_shipped.compile(dialect=conn.dialect)
                bind_bytes = sum(len(json.dumps(v)) if not isinstance(v, str) else len(v) for v in compiled.params.values())
                print(f"\n## N = {n}\n")
                print(f"- shipped pieces: {len(ranges.arms.points)} points, {len(ranges.arms.opens)} opens, "
                      f"owner pieces {sum(len(p.points) + len(p.opens) for _, p in ranges.owners)}; bind bytes {bind_bytes}")
                print("\n| variant | count ms | chunks join ms | visible rows | chunks, length | bind bytes | agrees |")
                print("|---|---|---|---|---|---|---|")
                print(f"| shipped | {count_ms} | {chunk_ms} | {count_row[0] if count_row else '-'} | {chunk_row or '-'} | {bind_bytes} | - |")
                spans_files = normalise([*cover("/home/ben"), *((p, p + "\x00") for p in order[:n])])
                exact = pieces(spans_files)
                full = ranges.arms
                home_only = pieces(cover("/home/ben"))
                choices = {
                    "no complement": piece_params(engine, full),
                    "exact files": piece_params(engine, exact),
                    "grants join": {},
                    "share table": piece_params(engine, home_only),
                    "any array": piece_params(engine, exact),
                }
                base = {"r": need, "o": "ben", "p": f"b{n}"}
                for label, cte in variants(engine).items():
                    params = {**base, **choices[label]}
                    stmt = text(cte + "SELECT count(*) FROM visible")
                    joined = text(cte + "SELECT count(*), coalesce(sum(d.dl), 0) FROM vfs_lex_docs d JOIN visible v "
                                  "ON v.entry_id = d.entry_id WHERE d.epoch IN (" + ", ".join(str(e) for e in epochs) + ")")
                    if engine == "postgres":
                        arrays = [k for k in ("pts", "lows", "highs") if k in params]
                        stmt = stmt.bindparams(*(bindparam(k, type_=ARRAY(Text)) for k in arrays))
                        joined = joined.bindparams(*(bindparam(k, type_=ARRAY(Text)) for k in arrays))
                    c_ms, c_row = await timed(conn, stmt, params)
                    j_ms, j_row = await timed(conn, joined, params)
                    size = sum(len(v) if isinstance(v, str) else sum(len(x) for x in v) for k, v in params.items()
                               if k in ("pts", "rng", "lows", "highs"))
                    if count_row and c_row and chunk_row and j_row:
                        agrees: object = c_row[0] == count_row[0] and tuple(j_row) == tuple(chunk_row)
                    elif count_row and c_row:
                        agrees = f"count only: {c_row[0] == count_row[0]}"
                    else:
                        agrees = "n/a"
                    print(f"| {label} | {c_ms} | {j_ms} | {c_row[0] if c_row else '-'} | {j_row or '-'} | {size} | {agrees} |")
                    if n == NS[-1] and label == "grants join":
                        plan_params = params
                        plan_sql = cte + "SELECT count(*) FROM visible"
                read_ms, read_row = await timed(
                    conn, text("SELECT count(*) FROM (SELECT principal_id, path_prefix, level FROM probe_grants "
                               "WHERE principal_id IN (:p)) AS g"), {"p": f"b{n}"}
                )
                print(f"\n- the cold read of the caller's {read_row[0]} grant rows (count of the `_grant_rows` shape): {read_ms} ms")
            started = time.perf_counter()
            fetched = (await conn.execute(text(
                "SELECT principal_id, path_prefix, level FROM vfs_grants WHERE principal_id IN ('ben')"))).all()
            print(f"- fetching ben's {len(fetched)} real grant rows from vfs_grants to Python: "
                  f"{(time.perf_counter() - started) * 1000:.1f} ms")
            print(f"\n## Plans at N = {NS[-1]}\n")
            print("### shipped\n")
            raw = count_shipped.compile(dialect=conn.dialect)
            prefix = "EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) " if engine == "postgres" else "EXPLAIN QUERY PLAN "
            positional = tuple(raw.params[key] for key in raw.positiontup)
            try:
                async with conn.begin_nested():
                    found = await conn.exec_driver_sql(prefix + str(raw), positional)
                    plan = [" | ".join(str(v) for v in row) for row in found.all()]
            except DBAPIError:
                plan = [f"timeout > {STATEMENT_TIMEOUT_S} s"]
            print("```\n" + "\n".join(plan) + "\n```")
            print("\n### shipped, joined to the chunk rows (the `_visible_corpus` shape; planned, not run)\n")
            raw = chunks_shipped.compile(dialect=conn.dialect, compile_kwargs={"render_postcompile": True})
            positional = tuple(raw.params[key] for key in raw.positiontup)
            plain = "EXPLAIN (COSTS ON) " if engine == "postgres" else "EXPLAIN QUERY PLAN "
            found = await conn.exec_driver_sql(plain + str(raw), positional)
            print("```\n" + "\n".join(" | ".join(str(v) for v in row) for row in found.all()) + "\n```")
            print("\n### grants join\n")
            plan = await explain(conn, engine, plan_sql, plan_params)
            print("```\n" + "\n".join(plan) + "\n```")
    finally:
        await fs.close()


if __name__ == "__main__":
    engine_arg, name_arg, total_arg = sys.argv[1], sys.argv[2], int(sys.argv[3])
    asyncio.run(asyncio.wait_for(main(engine_arg, name_arg, total_arg), DEADLINE_SECONDS))
