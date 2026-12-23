"""Questions 1 to 3 and 10 on SQLite: the same read model, in statements SQLite can plan one way.

SQLite has no multirange and no LATERAL. The caller's grants are still read once per statement through the
closure, as an uncorrelated subquery SQLite evaluates once into a transient index; a candidate probes it with
its own path and with each ancestor below the scope. The visible set drives from the distinct granted prefixes
that no other granted prefix covers. The listing is the Postgres statement with `INDEXED BY` holding each walk.
Each statement runs on a database with no `sqlite_stat1` and on a copy after `ANALYZE`; a row prints the VM
steps of both and whether the query plan text is the same.

usage: sqlite_spikes.py <database without statistics> <database with statistics> [filter|enumerate|listing ...]
"""

from __future__ import annotations

import sqlite3
import sys

from sqlalchemy import func, select
from sqlalchemy.dialects import sqlite as sqlite_dialect

from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import SQLITE
from vfs.storage.backends.database.ranges import pinned_join, row_visible, visible_entries
from vfs.storage.grants import GrantRow, resolve

LEVELS = "('read', 'add', 'contribute', 'read_write')"
PRINCIPALS = "(SELECT :c AS id UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = :c)"
MINE = f"(SELECT g.path_prefix FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id WHERE g.level IN {LEVELS})"
MINE_SCOPED = f"(SELECT g.path_prefix FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id AND g.path_prefix >= :scope AND g.path_prefix < :scope || '0' WHERE g.level IN {LEVELS})"
# The ancestors of `{path}` strictly below position `{start}` (the scope's length; 0 for every ancestor), probed in `{mine}`.
WALK = """EXISTS (WITH RECURSIVE anc(pos) AS (
        SELECT {start} + instr(substr({path}, {start} + 2), '/') WHERE instr(substr({path}, {start} + 2), '/') > 0
        UNION ALL SELECT pos + instr(substr({path}, pos + 2), '/') FROM anc WHERE instr(substr({path}, pos + 2), '/') > 0)
    SELECT 1 FROM anc WHERE substr({path}, 1, anc.pos) IN {mine})"""
DIRECT = f"""EXISTS (WITH RECURSIVE anc(pos) AS (
        SELECT length(e.path) UNION ALL SELECT pos + instr(substr(e.path, pos + 2), '/') FROM anc WHERE 0 = 1
        UNION ALL SELECT instr(substr(e.path, 2), '/') WHERE instr(substr(e.path, 2), '/') > 0)
    SELECT 1 FROM anc CROSS JOIN {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id AND g.path_prefix = substr(e.path, 1, anc.pos) WHERE g.level IN {LEVELS})"""
PAGES = {"1k": ("/org/t00/p000/", "/org/t00/p0000", "/org/t00/p000"), "20k": ("/org/t00/", "/org/t000", "/org/t00")}


class Counter:
    """The VM steps a connection ran, counted in tens through the progress handler."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.steps = 0
        conn.set_progress_handler(self._tick, 10)

    def _tick(self) -> int:
        self.steps += 10
        return 0


def measure(conn: sqlite3.Connection, counter: Counter, sql: str, args: dict[str, object]) -> tuple[int, list[tuple], str]:
    plan = " | ".join(row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql, args))
    counter.steps = 0
    rows = conn.execute(sql, args).fetchall()
    return counter.steps, rows, plan


def base_rights(conn: sqlite3.Connection, caller: str):
    ids = [caller] + [r[0] for r in conn.execute("SELECT ancestor_id FROM vfs_principal_closure WHERE member_id = ?", (caller,))]
    marks = ",".join("?" * len(ids))
    rows = conn.execute(f"SELECT principal_id, path_prefix, level FROM vfs_grants WHERE principal_id IN ({marks})", ids).fetchall()
    return resolve({caller: frozenset(ids[1:])}, [GrantRow(*r) for r in rows], "read")


def literal(stmt) -> str:
    return str(stmt.compile(dialect=sqlite_dialect.dialect(), compile_kwargs={"literal_binds": True}))


def filter_statements(conn: sqlite3.Connection, caller: str, page: str) -> dict[str, tuple[str, dict[str, object]]]:
    lo, hi, scope = PAGES[page]
    head = f"SELECT count(*) FROM vfs_entries e INDEXED BY ix_vfs_entries_live_path WHERE e.path > '{lo}' AND e.path < '{hi}' AND e.kind = 'file' AND e.deleted_at IS NULL AND "
    entry = build_vfs_tables().entry
    rights = base_rights(conn, caller)
    predicate, _ = row_visible(entry, rights.span_pieces(), rights.owner_road_pieces(), rights.hole_pieces(), rights.need, SQLITE)
    base = select(func.count()).select_from(entry).where(entry.c.path > lo, entry.c.path < hi, entry.c.kind == "file", entry.c.deleted_at.is_(None), predicate)
    args = {"c": caller, "scope": scope}
    own = "(e.everyone_level >= 2 OR e.owner_id IS :c OR "
    return {
        "base": (literal(base).replace("FROM vfs_entries", "FROM vfs_entries INDEXED BY ix_vfs_entries_live_path", 1), {}),
        "set": (head + own + f"e.path IN {MINE} OR '/' IN {MINE} OR " + WALK.format(path="e.path", start="0", mine=MINE) + ")", {"c": caller}),
        "set_scoped": (head + own + f"e.path IN {MINE_SCOPED} OR " + WALK.format(path="e.path", start="length(:scope)", mine=MINE_SCOPED) + ")", args),
        "seeks": (head + own + "0 OR " + DIRECT.replace("SELECT length(e.path) UNION ALL SELECT pos + instr(substr(e.path, pos + 2), '/') FROM anc WHERE 0 = 1\n        UNION ALL SELECT instr(substr(e.path, 2), '/') WHERE instr(substr(e.path, 2), '/') > 0", "SELECT length(e.path) UNION ALL SELECT CASE WHEN pos = length(e.path) THEN instr(substr(e.path, 2), '/') ELSE pos + instr(substr(e.path, pos + 2), '/') END FROM anc WHERE CASE WHEN pos = length(e.path) THEN instr(substr(e.path, 2), '/') ELSE instr(substr(e.path, pos + 2), '/') END > 0 AND pos + 0 < 2000") + ")", {"c": caller}),
    }


# One ordered pass keeps the prefixes no earlier prefix covers. With `/` mapped below every path byte, a prefix's
# subtree follows it at once, so a prefix is covered exactly when it sorts below the furthest subtree end seen so far.
# The root is carried as the empty prefix, so its subtree bounds are `/` and `0` like every other prefix's.
ENUMERATE = f"""WITH top(p) AS MATERIALIZED (
    SELECT p FROM (SELECT rtrim(g.path_prefix, '/') AS p, replace(rtrim(g.path_prefix, '/'), '/', char(1)) AS k,
            max(replace(rtrim(g.path_prefix, '/'), '/', char(1)) || char(2)) OVER (ORDER BY replace(rtrim(g.path_prefix, '/'), '/', char(1)) ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS reach
        FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id WHERE g.level IN {LEVELS})
    WHERE reach IS NULL OR k >= reach),
visible AS MATERIALIZED (
    SELECT e.entry_id FROM vfs_entries e WHERE e.everyone_level >= 2
    UNION ALL SELECT e.entry_id FROM vfs_entries e WHERE e.owner_id = :c AND e.everyone_level < 2
    UNION ALL SELECT e.entry_id FROM top CROSS JOIN vfs_entries e ON e.path = CASE WHEN top.p = '' THEN '/' ELSE top.p END WHERE e.everyone_level < 2 AND e.owner_id IS NOT :c
    UNION ALL SELECT e.entry_id FROM top CROSS JOIN vfs_entries e ON e.path > top.p || '/' AND e.path < top.p || '0' WHERE e.everyone_level < 2 AND e.owner_id IS NOT :c)
SELECT count(*), sum(d.dl) FROM visible CROSS JOIN vfs_lex_docs d INDEXED BY ix_vfs_lex_docs_entry ON d.entry_id = visible.entry_id WHERE d.epoch = 1"""


def enumerate_statements(conn: sqlite3.Connection, caller: str) -> dict[str, tuple[str, dict[str, object]]]:
    tables = build_vfs_tables()
    rights = base_rights(conn, caller)
    visible = visible_entries(tables.entry, rights.ranges(), rights.need, SQLITE)
    docs = tables.lex_docs
    on_visible = pinned_join(visible, docs, docs.c.entry_id == visible.c.entry_id, SQLITE)
    base = select(func.count(), func.sum(docs.c.dl)).select_from(on_visible).where(docs.c.epoch == 1)
    base = base.with_hint(docs, SQLITE.live_index_hint.format(index="ix_vfs_lex_docs_entry"), "sqlite")
    return {"base": (literal(base), {}), "closure": (ENUMERATE, {"c": caller})}


CHILD = "CASE WHEN instr(substr({p}, length(:d) + 2), '/') > 0 THEN substr({p}, 1, length(:d) + instr(substr({p}, length(:d) + 2), '/')) ELSE {p} END"
NEXT = "CASE WHEN instr(substr({p}, length(:d) + 2), '/') > 0 THEN substr({p}, 1, length(:d) + instr(substr({p}, length(:d) + 2), '/')) || '0' ELSE {p} END"
SHOWN = "(e.everyone_level >= 1 OR e.owner_id IS :c)"
OWN_PROBE = "EXISTS (SELECT 1 FROM vfs_entries o INDEXED BY ix_vfs_entries_owner_id WHERE o.owner_id = :c AND o.path > e.path || '/' AND o.path < e.path || '0' AND o.deleted_at IS NULL)"
OPEN_PROBE = "EXISTS (SELECT 1 FROM (SELECT 1 AS lvl UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 UNION ALL SELECT 5) l WHERE EXISTS (SELECT 1 FROM vfs_entries o INDEXED BY ix_vfs_entries_everyone_path WHERE o.everyone_level = l.lvl AND o.path > e.path || '/' AND o.path < e.path || '0' AND o.deleted_at IS NULL))"
LISTING = f"""WITH RECURSIVE hidden(n) AS MATERIALIZED (
    SELECT count(*) FROM vfs_entries e INDEXED BY ix_vfs_entries_live_children WHERE e.parent_id = :pid AND e.deleted_at IS NULL AND e.kind = 'directory' AND NOT {SHOWN}
), own(p, n) AS (
    SELECT (SELECT o.path FROM vfs_entries o INDEXED BY ix_vfs_entries_owner_id WHERE o.owner_id = :c AND o.path > :d || '/' AND o.path < :d || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), 1 FROM hidden WHERE hidden.n > 0
    UNION ALL
    SELECT (SELECT o.path FROM vfs_entries o INDEXED BY ix_vfs_entries_owner_id WHERE o.owner_id = :c AND o.path >= {NEXT.format(p="own.p")} AND o.path > own.p AND o.path < :d || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), own.n + 1
    FROM own, hidden WHERE own.p IS NOT NULL AND own.n <= hidden.n
), opened(lvl, p, n) AS (
    SELECT l.lvl, (SELECT o.path FROM vfs_entries o INDEXED BY ix_vfs_entries_everyone_path WHERE o.everyone_level = l.lvl AND o.path > :d || '/' AND o.path < :d || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), 1
    FROM (SELECT 1 AS lvl UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 UNION ALL SELECT 5) l, hidden WHERE hidden.n > 0
    UNION ALL
    SELECT opened.lvl, (SELECT o.path FROM vfs_entries o INDEXED BY ix_vfs_entries_everyone_path WHERE o.everyone_level = opened.lvl AND o.path >= {NEXT.format(p="opened.p")} AND o.path > opened.p AND o.path < :d || '0' AND o.deleted_at IS NULL ORDER BY o.path LIMIT 1), opened.n + 1
    FROM opened, hidden WHERE opened.p IS NOT NULL AND opened.n <= hidden.n
), granted(child, sample) AS (
    SELECT {CHILD.format(p="g.path_prefix")}, min(g.path_prefix) FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g
        ON g.principal_id = pr.id AND g.path_prefix > :d || '/' AND g.path_prefix < :d || '0' GROUP BY 1
), found(child, confirmed) AS MATERIALIZED (
    SELECT child, max(confirmed) FROM (
        SELECT granted.child AS child, EXISTS (SELECT 1 FROM vfs_entries x INDEXED BY ix_vfs_entries_live_path WHERE x.path = granted.sample AND x.deleted_at IS NULL) AS confirmed FROM granted
        UNION ALL SELECT {CHILD.format(p="own.p")}, 1 FROM own WHERE own.p IS NOT NULL
        UNION ALL SELECT {CHILD.format(p="opened.p")}, 1 FROM opened WHERE opened.p IS NOT NULL) GROUP BY child
), reach(own_stop, open_stop) AS MATERIALIZED (
    SELECT (SELECT max(own.p) FROM own, hidden WHERE own.n > hidden.n),
        (SELECT min(stop) FROM (SELECT max(opened.p) AS stop FROM opened, hidden WHERE opened.n > hidden.n GROUP BY opened.lvl))
)
SELECT count(*), sum(road) FROM (
    SELECT e.path, 0 AS road FROM vfs_entries e INDEXED BY ix_vfs_entries_live_children WHERE e.parent_id = :pid AND e.deleted_at IS NULL AND {SHOWN}
    UNION ALL
    SELECT e.path, 1 FROM found CROSS JOIN vfs_entries e INDEXED BY ix_vfs_entries_live_path ON e.path = found.child
        WHERE e.parent_id = :pid AND e.deleted_at IS NULL AND e.kind = 'directory' AND NOT {SHOWN}
    UNION ALL
    SELECT e.path, 1 FROM reach CROSS JOIN vfs_entries e INDEXED BY ix_vfs_entries_live_children ON e.parent_id = :pid
        WHERE (reach.own_stop IS NOT NULL OR reach.open_stop IS NOT NULL) AND e.deleted_at IS NULL AND e.kind = 'directory' AND NOT {SHOWN}
        AND e.path NOT IN (SELECT child FROM found)
        AND ((reach.own_stop IS NOT NULL AND e.path > reach.own_stop AND {OWN_PROBE}) OR (reach.open_stop IS NOT NULL AND e.path > reach.open_stop AND {OPEN_PROBE})))"""
# The base's work folded into one statement: every child read, each hidden directory probed for an owned or open row.
CHILDREN = f"""SELECT count(*), sum(road) FROM (
    SELECT e.path, CASE WHEN {SHOWN} THEN 0 ELSE 1 END AS road FROM vfs_entries e INDEXED BY ix_vfs_entries_live_children
    WHERE e.parent_id = :pid AND e.deleted_at IS NULL AND ({SHOWN} OR (e.kind = 'directory' AND (
        EXISTS (SELECT 1 FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id AND g.path_prefix > e.path || '/' AND g.path_prefix < e.path || '0')
        OR EXISTS (SELECT 1 FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id AND g.path_prefix = e.path)
        OR {OWN_PROBE} OR {OPEN_PROBE}))))"""
LISTINGS = [("/users", ["u0010", "u0012", "c1", "m200_10000"]), ("/users/u0005", ["u0005"]), ("/org/t00/p000", ["c1", "c10000", "m200_10000"]),
            ("/org", ["c10000", "nest"]), ("/pub", ["c1"]), ("/pub/k00", ["c1"])]


def report(name: str, blind: sqlite3.Connection, seen: sqlite3.Connection, counters: tuple[Counter, Counter], statements: dict[str, tuple[str, dict[str, object]]]) -> None:
    cells = []
    answers = set()
    for label, (sql, args) in statements.items():
        steps_blind, rows, plan_blind = measure(blind, counters[0], sql, args)
        steps_seen, rows_seen, plan_seen = measure(seen, counters[1], sql, args)
        answers.add((tuple(rows), tuple(rows_seen)))
        cells.append(f"{label}: {steps_blind}/{steps_seen} steps{'' if plan_blind == plan_seen else ' PLAN DIFFERS'}")
    print(f"{name:34s} {' | '.join(cells)} | rows={sorted(answers)[0][0][0]} agree={len(answers) == 1}", flush=True)


def main() -> None:
    blind, seen = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
    counters = (Counter(blind), Counter(seen))
    wanted = sys.argv[3:] or ["filter", "enumerate", "listing"]
    callers = ["c1", "c10", "c100", "c1000", "c10000", "m5_10", "m30_1000", "m200_10", "m200_10000", "nest"]
    if "filter" in wanted:
        for page in PAGES:
            for caller in callers:
                report(f"filter {page} {caller}", blind, seen, counters, filter_statements(blind, caller, page))
    if "enumerate" in wanted:
        for caller in [*callers, "u0012"]:
            report(f"enumerate {caller}", blind, seen, counters, enumerate_statements(blind, caller))
    if "listing" in wanted:
        for directory, names in LISTINGS:
            pid = blind.execute("SELECT entry_id FROM vfs_entries WHERE path = ?", (directory,)).fetchone()[0]
            for caller in names:
                args = {"c": caller, "pid": pid, "d": directory}
                report(f"listing {directory} {caller}", blind, seen, counters, {"children": (CHILDREN, args), "sources": (LISTING, args)})


if __name__ == "__main__":
    main()
