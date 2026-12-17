"""Do the candidate statements give the resolver's answers? Random small worlds, both engines.

Each world is a tree of paths whose names use the bytes that sort around `/` (`-`, `.`, `0`), random owners and
everyone levels, and random grants at every level over the caller and its groups, nested and repeated. The
judge is the shipped pure resolver: `resolve(...)` then `Rights.admits(path, owner, everyone_level)`. Checked
per world and per needed level: the filter direction (all grants and scoped), and the enumerate direction,
which must also return no path twice. The scoped filter runs under a scope the caller's grants do not cover
whole, since a covered scope takes no rights term, and never under the root, which is the unscoped statement.

usage: fuzz_against_resolver.py <worlds> [seed]
"""

from __future__ import annotations

import asyncio
import random
import sqlite3
import sys

import asyncpg

from pgx import DSN
from rshape import mine
from sqlite_spikes import ENUMERATE as SQLITE_ENUMERATE
from sqlite_spikes import LEVELS as SQLITE_READ_LEVELS
from sqlite_spikes import MINE as SQLITE_MINE
from sqlite_spikes import MINE_SCOPED as SQLITE_MINE_SCOPED
from sqlite_spikes import WALK
from vfs.storage.grants import LEVEL_RANK, GrantRow, resolve

NAMES = ["a", "a-b", "a.b", "a0", "b", "ab", "0", "-"]
LADDER = ["list", "read", "add", "contribute", "read_write"]
CALLER = "caller"
DDL = [
    "CREATE TABLE vfs_entries (entry_id {key}, path TEXT {c} NOT NULL UNIQUE, owner_id TEXT, everyone_level INTEGER NOT NULL)",
    "CREATE TABLE vfs_grants (principal_id TEXT NOT NULL, path_prefix TEXT {c} NOT NULL, level TEXT NOT NULL, UNIQUE (principal_id, path_prefix))",
    "CREATE TABLE vfs_principal_closure (member_id TEXT NOT NULL, ancestor_id TEXT NOT NULL, PRIMARY KEY (member_id, ancestor_id))",
]
PG_LEGS = """SELECT e.path FROM vfs_entries e WHERE e.everyone_level >= $3
    UNION ALL SELECT e.path FROM vfs_entries e WHERE e.owner_id = $1 AND e.everyone_level < $3
    UNION ALL SELECT e.path FROM mine CROSS JOIN LATERAL unnest(mine.r) u(r) CROSS JOIN LATERAL (
        SELECT e.path, e.everyone_level, e.owner_id FROM vfs_entries e WHERE e.path >= lower(u.r) AND e.path < upper(u.r) OFFSET 0) e
        WHERE NOT upper_inc(u.r) AND e.everyone_level < $3 AND e.owner_id IS DISTINCT FROM $1
    UNION ALL SELECT e.path FROM mine CROSS JOIN LATERAL unnest(mine.r) u(r) CROSS JOIN LATERAL (
        SELECT e.path, e.everyone_level, e.owner_id FROM vfs_entries e WHERE e.path = lower(u.r) OFFSET 0) e
        WHERE upper_inc(u.r) AND e.everyone_level < $3 AND e.owner_id IS DISTINCT FROM $1"""


def world(rng: random.Random) -> tuple[list[tuple[str, str | None, int]], list[tuple[str, str, str]], list[str]]:
    paths = {"/"}
    frontier = ["/"]
    for _ in range(rng.randint(1, 4)):
        grown = []
        for parent in frontier:
            for name in rng.sample(NAMES, rng.randint(0, 3)):
                child = ("" if parent == "/" else parent) + "/" + name
                paths.add(child)
                grown.append(child)
        frontier = grown or frontier
    groups = [f"group:{i}" for i in range(rng.randint(0, 3))]
    owners = [None, CALLER, "other", *groups[:1]]
    entries = [(p, rng.choice(owners), rng.choice([0, 0, 0, 1, 2, 5])) for p in sorted(paths)]
    holders = [CALLER, *groups, "stranger"]
    places = sorted(paths) + ["/ghost", "/a/ghost/deep"]
    grants = {}
    for _ in range(rng.randint(0, 8)):
        grants[(rng.choice(holders), rng.choice(places))] = rng.choice(LADDER)
    return entries, [(who, prefix, level) for (who, prefix), level in grants.items()], groups


def expected(entries, grants, groups, need: str, scope: str | None = None) -> tuple[list[str], bool]:
    rights = resolve({CALLER: frozenset(groups)}, [GrantRow(*g) for g in grants], need)
    seen = [p for p, owner, level in entries if rights.admits(p, owner, level)]
    if scope is None:
        return seen, False
    under = [p for p in seen if p == scope or p.startswith(("" if scope == "/" else scope) + "/")]
    return under, rights.covers_subtree(scope)


async def main() -> None:
    worlds = int(sys.argv[1])
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 138)
    pg = await asyncpg.connect(DSN)
    await pg.execute("DROP SCHEMA IF EXISTS rd138_fuzz CASCADE; CREATE SCHEMA rd138_fuzz; SET search_path = rd138_fuzz, public")
    for ddl in DDL:
        await pg.execute(ddl.format(c='COLLATE "C"', key="integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY"))
    lite = sqlite3.connect(":memory:")
    for ddl in DDL:
        lite.execute(ddl.format(c="", key="INTEGER PRIMARY KEY"))
    checks = failures = 0
    for number in range(worlds):
        entries, grants, groups = world(rng)
        await pg.execute("TRUNCATE vfs_entries, vfs_grants, vfs_principal_closure")
        await pg.executemany("INSERT INTO vfs_entries (path, owner_id, everyone_level) VALUES ($1, $2, $3)", entries)
        await pg.executemany("INSERT INTO vfs_grants VALUES ($1, $2, $3)", grants)
        await pg.executemany("INSERT INTO vfs_principal_closure VALUES ($1, $2)", [(CALLER, g) for g in groups])
        for table in ("vfs_entries", "vfs_grants", "vfs_principal_closure"):
            lite.execute(f"DELETE FROM {table}")
        lite.executemany("INSERT INTO vfs_entries (path, owner_id, everyone_level) VALUES (?, ?, ?)", entries)
        lite.executemany("INSERT INTO vfs_grants VALUES (?, ?, ?)", grants)
        lite.executemany("INSERT INTO vfs_principal_closure VALUES (?, ?)", [(CALLER, g) for g in groups])
        scope = rng.choice([p for p, _, _ in entries if p != "/"] or ["/ghost"])
        for need in ("list", "read", "read_write"):
            rank = int(LEVEL_RANK[need])
            levels = LADDER[LADDER.index(need):]
            want, _ = expected(entries, grants, groups, need)
            want_scoped, covered = expected(entries, grants, groups, need, scope)
            got: dict[str, list[str]] = {}
            head = "SELECT e.path FROM vfs_entries e WHERE e.everyone_level >= $3 OR e.owner_id = $1 OR "
            got["pg filter"] = [r[0] for r in await pg.fetch(head + f"{mine(False)} @> e.path::text", CALLER, levels, rank)]
            got["pg enumerate"] = [r[0] for r in await pg.fetch(f"WITH mine AS MATERIALIZED (SELECT {mine(False)} AS r) {PG_LEGS}", CALLER, levels, rank)]
            lite_levels = "(" + ", ".join(f"'{level}'" for level in levels) + ")"
            lite_head = f"SELECT e.path FROM vfs_entries e WHERE e.everyone_level >= {rank} OR e.owner_id IS :c OR "
            lite_mine = SQLITE_MINE.replace(SQLITE_READ_LEVELS, lite_levels)
            got["sqlite filter"] = [r[0] for r in lite.execute(lite_head + f"e.path IN {lite_mine} OR '/' IN {lite_mine} OR " + WALK.format(path="e.path", start="0", mine=lite_mine), {"c": CALLER})]
            enumerate_sql = SQLITE_ENUMERATE.replace(SQLITE_READ_LEVELS, lite_levels).replace(">= 2", f">= {rank}").replace("< 2", f"< {rank}")
            enumerate_sql = enumerate_sql.replace("SELECT e.entry_id", "SELECT e.path AS entry_id")
            enumerate_sql = enumerate_sql[: enumerate_sql.index("SELECT count(*), sum(d.dl)")] + "SELECT entry_id FROM visible"
            got["sqlite enumerate"] = [r[0] for r in lite.execute(enumerate_sql, {"c": CALLER})]
            for name, rows in got.items():
                checks += 1
                if sorted(rows) != sorted(want):
                    failures += 1
                    print(f"world {number} need={need} {name}: got {sorted(rows)} want {sorted(want)} grants={grants} groups={groups}")
            if not covered:
                within = "(e.path = $4 OR (e.path > $4 || '/' AND e.path < $4 || '0')) AND "
                pg_scoped = [r[0] for r in await pg.fetch(
                    f"SELECT e.path FROM vfs_entries e WHERE {within}(e.everyone_level >= $3 OR e.owner_id = $1 OR {mine(True).replace('$3', '$4')} @> e.path::text)", CALLER, levels, rank, scope)]
                lite_scoped_mine = SQLITE_MINE_SCOPED.replace(SQLITE_READ_LEVELS, lite_levels)
                lite_within = "(e.path = :scope OR (e.path > :scope || '/' AND e.path < :scope || '0')) AND "
                start = "length(:scope)"
                lite_scoped = [r[0] for r in lite.execute(
                    f"SELECT e.path FROM vfs_entries e WHERE {lite_within}(e.everyone_level >= {rank} OR e.owner_id IS :c OR e.path IN {lite_scoped_mine} OR "
                    + WALK.format(path="e.path", start=start, mine=lite_scoped_mine) + ")", {"c": CALLER, "scope": scope})]
                for name, rows in (("pg scoped filter", pg_scoped), ("sqlite scoped filter", lite_scoped)):
                    checks += 1
                    if sorted(rows) != sorted(want_scoped):
                        failures += 1
                        print(f"world {number} need={need} scope={scope} {name}: got {sorted(rows)} want {sorted(want_scoped)} grants={grants} groups={groups}")
        if failures > 5:
            break
    await pg.execute("DROP SCHEMA rd138_fuzz CASCADE")
    await pg.close()
    print(f"worlds={number + 1} checks={checks} failures={failures}")


asyncio.run(main())
