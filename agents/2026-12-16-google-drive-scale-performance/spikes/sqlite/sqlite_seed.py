"""Seed the SQLite spike corpus: the Postgres seed's shapes at a fifth of its size, in the real vfs tables.

200,000 org files at depth 5, 2,500 private homes of 40 files, 10,000 public files; one lexical document per
file. Grants: 200,000 rows of 400 unrelated principals; the ladder of direct callers; callers whose grants are
split over 1 to 200 groups; a caller whose grants nest; drive-style sharers. No statistics are gathered here.

usage: sqlite_seed.py <sqlite file made by mkschema.py>
"""

from __future__ import annotations

import hashlib
import sqlite3
import sys

ORG_FILES = 200_000
SPLITS = [(1, 10), (5, 10), (30, 10), (200, 10), (1, 1000), (5, 1000), (30, 1000), (200, 1000), (30, 10000), (200, 10000)]
COMMON = "/org/t00/p000/d00"


def orgfile(i: int) -> str:
    i %= ORG_FILES
    return f"/org/t{i // 20000:02d}/p{i // 1000 % 20:03d}/d{i // 50 % 20:02d}/f{i % 50:02d}.txt"


def entry_id(path: str) -> bytes:
    return hashlib.md5(path.encode()).digest()


def entries() -> list[tuple[str, str, str | None, int]]:
    rows: list[tuple[str, str, str | None, int]] = [("/org", "directory", None, 0), ("/users", "directory", None, 0), ("/pub", "directory", None, 2)]
    for t in range(10):
        rows.append((f"/org/t{t:02d}", "directory", None, 0))
        for p in range(20):
            rows.append((f"/org/t{t:02d}/p{p:03d}", "directory", None, 0))
            rows.extend((f"/org/t{t:02d}/p{p:03d}/d{d:02d}", "directory", None, 0) for d in range(20))
    rows.extend((orgfile(i), "file", None, 0) for i in range(ORG_FILES))
    for u in range(2500):
        owner = f"u{u:04d}"
        rows.append((f"/users/{owner}", "directory", owner, 0))
        for sub in ("docs", "misc", "notes", "src"):
            rows.append((f"/users/{owner}/{sub}", "directory", owner, 0))
            rows.extend((f"/users/{owner}/{sub}/n{f}.md", "file", owner, 0) for f in range(10))
    for k in range(50):
        rows.append((f"/pub/k{k:02d}", "directory", None, 2))
        rows.extend((f"/pub/k{k:02d}/w{f:04d}.md", "file", None, 2) for f in range(200))
    return sorted(rows)


def grants() -> dict[tuple[str, str], str]:
    rows: dict[tuple[str, str], str] = {}
    for x in range(400):
        who = f"x{x:04d}"
        for k in range(497):
            rows[(who, orgfile(x * 7919 + k * 2011))] = "read"
        for shared in ("/org/t00", "/org/t00/p000", COMMON):
            rows[(who, shared)] = "read"
    for n in (1, 10, 100, 1000, 10000):
        rows[(f"c{n}", COMMON)] = "read"
        for k in range(n - 1):
            rows[(f"c{n}", orgfile(1000 + k * (198000 // n)))] = "read"
    for groups, n in SPLITS:
        for k in range(n):
            who = f"m{groups}_{n}" if k % (groups + 1) == 0 else f"group:m{groups}_{n}:{k % (groups + 1)}"
            rows[(who, COMMON if k == n - 1 else orgfile(1000 + k * (198000 // n) + 7))] = "read"
    rows.update({("nest", "/org/t01"): "read", ("nest", "/org/t01/p001"): "read_write", ("nest", "/org/t01/p001/d01"): "list"})
    rows.update({("group:nest", "/org/t01/p002"): "read", ("group:nest", "/org"): "list", ("group:nest", "/org/t01/p001/d01/f03.txt"): "read_write"})
    for k in range(500):
        rows[("nest", orgfile(40000 + k * 199))] = "read"
        if k % 2 == 0:
            rows[("group:nest", orgfile(40000 + k * 199))] = "read"
    for who, n in (("u0010", 50), ("u0011", 250), ("u0012", 1000)):
        for k in range(n):
            rows[(who, f"/users/u{100 + k * 2:04d}/docs/n{k % 10}.md")] = "read"
    return rows


def main(target: str) -> None:
    conn = sqlite3.connect(target)
    root = conn.execute("SELECT entry_id FROM vfs_entries WHERE path = '/'").fetchone()[0]
    conn.executemany(
        "INSERT INTO vfs_entries (entry_id, parent_id, path, name, kind, lines, size_bytes, executable, chunked, encoded, indexable,"
        " source, owner_id, everyone_level, name_generation, version, ext) VALUES (?, ?, ?, ?, ?, 1, 20, 0, ?, 1, ?, 'text', ?, ?, 0, 1, ?)",
        (
            (entry_id(path), root if path.count("/") == 1 else entry_id(path.rsplit("/", 1)[0]), path, path.rsplit("/", 1)[1], kind,
             kind == "file", kind == "file", owner, level, path.rsplit(".", 1)[1] if kind == "file" else None)
            for path, kind, owner, level in entries()
        ),
    )
    conn.execute("INSERT INTO vfs_lex_docs (epoch, chunk_id, entry_id, dl) SELECT 1, e.id, e.entry_id, 10 + (e.id % 90) FROM vfs_entries e WHERE e.kind = 'file'")
    conn.executemany(
        "INSERT INTO vfs_grants (principal_id, path_prefix, level, granted_by, granted_at, revision) VALUES (?, ?, ?, 'system', '2026-12-17 00:00:00', 1)",
        ((who, prefix, level) for (who, prefix), level in sorted(grants().items())),
    )
    closure = [(f"m{groups}_{n}", f"group:m{groups}_{n}:{i}") for groups, n in SPLITS for i in range(1, groups + 1)]
    closure.append(("nest", "group:nest"))
    closure.extend((f"x{x:04d}", f"group:x{x % 50}") for x in range(400))
    conn.executemany("INSERT INTO vfs_principal_closure (member_id, ancestor_id) VALUES (?, ?)", closure)
    conn.commit()
    print("entries", conn.execute("SELECT count(*) FROM vfs_entries").fetchone()[0], "grants", conn.execute("SELECT count(*), count(DISTINCT principal_id) FROM vfs_grants").fetchone())
    conn.close()


main(sys.argv[1])
