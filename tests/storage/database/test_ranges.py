"""The three-seek statement's SQL, rendered per dialect without a server.

The engine legs run each spelling for real (the grants contract); these
pin the rendered shape on every leg's run, so a spelling that drifts —
a join keyword lost, a hint dropped, a collation missing — fails here
too. Row-exact parity on a live engine is ``test_rights.py``'s.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.sql.elements import True_

from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE
from vfs.storage.backends.database.ranges import (
    VISIBLE_ALIAS,
    hole_free,
    in_pieces,
    in_pieces_counted,
    range_counts,
    row_visible,
    visible_entries,
    visible_span_entries,
)
from vfs.storage.grants import LEVEL_RANK, Pieces, Ranges

if TYPE_CHECKING:
    from sqlalchemy.engine import Dialect

    from vfs.storage.backends.database.dialects import DialectProfile

TABLES = build_vfs_tables()
ENTRY = TABLES.entry
BOTH = Pieces(("/a",), (("/a/", "/a0"),))
NONE = Pieces((), ())

# Each profile, the dialect that renders it, and fragments its rendering must hold.
SPELLINGS: list[tuple[DialectProfile, Dialect, tuple[str, ...]]] = [
    (
        SQLITE,
        sqlite.dialect(),
        ("json_each(", "json_extract(", "AS pts CROSS JOIN vfs_entries ON", "AS rng CROSS JOIN vfs_entries ON"),
    ),
    (POSTGRESQL, postgresql.dialect(), ("unnest(", "::TEXT[]", 'COLLATE "C"', "(lo, hi) JOIN vfs_entries ON")),
]


def _render(ranges: Ranges, profile: DialectProfile, dialect: Dialect, scope: str | None = None) -> str:
    return str(select(visible_entries(ENTRY, ranges, LEVEL_RANK["read"], profile, scope)).compile(dialect=dialect))


@pytest.mark.parametrize(("profile", "dialect", "fragments"), SPELLINGS, ids=[s[0].name for s in SPELLINGS])
def test_each_dialect_renders_its_measured_spelling(
    profile: DialectProfile, dialect: Dialect, fragments: tuple[str, ...]
) -> None:
    sql = _render(Ranges(BOTH, (("ann", BOTH),)), profile, dialect)
    for fragment in fragments:
        assert fragment in sql, sql
    # The everyone branch, then two piece kinds for the arms and two for
    # ann's owner arm, every one on path: five disjoint branches.
    assert sql.count("UNION ALL") == 4 and " UNION SELECT" not in sql
    assert sql.count("vfs_entries.everyone_level >= ") == 1 and sql.count("vfs_entries.everyone_level < ") == 4
    assert "vfs_entries.path = " in sql and "vfs_entries.path > " in sql and "vfs_entries.path < " in sql
    assert "origin_path" not in sql and sql.count("vfs_entries.owner_id = ") == 2
    assert "LIKE" not in sql and "NOT EXISTS" not in sql


def test_sqlite_fences_the_visible_set_as_a_materialized_cte() -> None:
    # Both SQLite and Postgres materialize the visible CTE so outer tables
    # probe it once rather than pushing outer scans into every union branch;
    # an unfenced profile renders a plain derived table.
    for profile, dialect, _ in SPELLINGS:
        sql = _render(Ranges(BOTH, ()), profile, dialect)
        assert sql.startswith(f"WITH {VISIBLE_ALIAS} AS MATERIALIZED \n(SELECT"), sql
    unfenced = _render(Ranges(BOTH, ()), replace(POSTGRESQL, range_fence=None), postgresql.dialect())
    assert (
        "MATERIALIZED" not in unfenced and not unfenced.startswith("WITH") and f"{VISIBLE_ALIAS}.entry_id" in unfenced
    )


def test_a_caller_without_pieces_is_the_everyone_branch_alone() -> None:
    sql = _render(Ranges(NONE, ()), POSTGRESQL, postgresql.dialect())
    assert "UNION" not in sql and "unnest" not in sql
    assert f"WITH {VISIBLE_ALIAS} AS MATERIALIZED" in sql and "vfs_entries.everyone_level >= " in sql


def test_a_scope_narrows_every_branch_to_the_subtree() -> None:
    # Three branches, each carrying the scope's range.
    sql = _render(Ranges(BOTH, (("ann", NONE),)), SQLITE, sqlite.dialect(), scope="/a")
    assert sql.count("vfs_entries.path > ? AND vfs_entries.path < ?") == 3
    root = _render(Ranges(NONE, ()), SQLITE, sqlite.dialect(), scope="/")
    assert "vfs_entries.path > ? AND vfs_entries.path < ?" in root
    # A deleted row is judged where it sits: no scope changes the branch count.
    for scope in ("/", "/.vfs", "/.vfs/trash"):
        scoped = _render(Ranges(BOTH, ()), SQLITE, sqlite.dialect(), scope=scope)
        assert scoped.count("UNION ALL") == 2 and "origin_path" not in scoped, scope


# ---------------------------------------------------------------------------
# The in-flight holes
# ---------------------------------------------------------------------------


HOLE = Pieces(("/h",), (("/h/", "/h0"),))


@pytest.mark.parametrize(("profile", "dialect"), [(s[0], s[1]) for s in SPELLINGS], ids=[s[0].name for s in SPELLINGS])
def test_a_hole_excludes_the_everyone_leg_and_rides_the_spans_and_owner(
    profile: DialectProfile, dialect: Dialect
) -> None:
    # A posture row in flight: the everyone branch excludes the hole through
    # a NOT EXISTS over its unpacked pieces, and the spans' and owner arm's
    # parts inside it ride as branches admitted whatever the label says.
    ranges = Ranges(BOTH, (("ann", BOTH),), HOLE, Pieces(("/h/s",), ()), (("ann", Pieces((), (("/h/", "/h0"),))),))
    sql = _render(ranges, profile, dialect)
    assert "NOT EXISTS" in sql or "NOT (EXISTS" in sql
    # Everyone (minus the hole), then two arm kinds, one holed-arm point,
    # two owner kinds and one holed-owner range: seven branches joined disjoint.
    assert sql.count("UNION ALL") == 6 and " UNION SELECT" not in sql
    assert "origin_path" not in sql


def test_no_hole_keeps_the_predicate_simple_and_true() -> None:
    assert isinstance(hole_free(ENTRY.c.path, NONE, SQLITE), True_)
    sql = _render(Ranges(BOTH, ()), SQLITE, sqlite.dialect())
    assert "NOT EXISTS" not in sql


def test_the_generic_floor_spells_the_hole_as_a_literal_negation() -> None:
    clause = hole_free(ENTRY.c.path, HOLE, GENERIC)
    sql = str(clause.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True}))
    assert "NOT (" in sql and "vfs_entries.path = '/h'" in sql and "'/h/'" in sql and "EXISTS" not in sql


def test_range_counts_groups_each_range_by_its_bounds() -> None:
    sql = str(range_counts(ENTRY, [("/a/", "/a0"), ("/b/", "/b0")], POSTGRESQL).compile(dialect=postgresql.dialect()))
    assert "count(" in sql and "GROUP BY" in sql and "unnest(" in sql


MANY_PREFIX_OPENS = Pieces(tuple(f"/d{i}" for i in range(10)), tuple((f"/d{i}/", f"/d{i}0") for i in range(10)))
MANY_MIXED_OPENS = Pieces(
    ("/extra", *(f"/d{i}" for i in range(10))),
    (("/c/", "/c/sealed"), *((f"/d{i}/", f"/d{i}0") for i in range(10))),
)
MANY_CARVED_OPENS = Pieces(("/a",), tuple((f"/d{i}/", f"/d{i}/sealed") for i in range(10)))
FULL = Pieces(("/",), (("/", "0"),))


@pytest.mark.parametrize(("profile", "dialect"), [(s[0], s[1]) for s in SPELLINGS], ids=[s[0].name for s in SPELLINGS])
def test_in_pieces_unpacks_points_and_opens(profile: DialectProfile, dialect: Dialect) -> None:
    small_pred, small_binds = in_pieces_counted(ENTRY.c.path, BOTH, profile)
    small_compiled = select(ENTRY.c.entry_id).where(small_pred).compile(dialect=dialect)
    small = str(small_compiled)
    assert small_binds == len(small_compiled.params)
    assert "vfs_entries.path > " in small and "vfs_entries.path < " in small

    # Direct in_pieces wrapper matches in_pieces_counted[0].
    assert str(select(ENTRY.c.entry_id).where(in_pieces(ENTRY.c.path, BOTH, profile)).compile(dialect=dialect)) == small

    for pieces_set in (MANY_PREFIX_OPENS, MANY_MIXED_OPENS, MANY_CARVED_OPENS):
        pred, binds = in_pieces_counted(ENTRY.c.path, pieces_set, profile)
        compiled = select(ENTRY.c.entry_id).where(pred).compile(dialect=dialect)
        assert binds == len(compiled.params), (profile.name, pieces_set)

    prefix = str(
        select(ENTRY.c.entry_id).where(in_pieces(ENTRY.c.path, MANY_PREFIX_OPENS, profile)).compile(dialect=dialect)
    )
    assert "WITH RECURSIVE anc" in prefix and "EXISTS" in prefix
    carved = str(
        select(ENTRY.c.entry_id).where(in_pieces(ENTRY.c.path, MANY_CARVED_OPENS, profile)).compile(dialect=dialect)
    )
    assert "EXISTS" in carved and "WITH RECURSIVE anc" not in carved
    if profile.name == "sqlite":
        assert "vfs_entries.path IN (SELECT" in small
        assert "MATERIALIZED" in carved
    else:
        assert "vfs_entries.path = ANY" in small
        assert "unnest(" in carved


@pytest.mark.parametrize(("profile", "dialect"), [(s[0], s[1]) for s in SPELLINGS], ids=[s[0].name for s in SPELLINGS])
def test_row_visible_covers_owners_holes_spans_and_directories(profile: DialectProfile, dialect: Dialect) -> None:
    pred, binds = row_visible(
        ENTRY,
        BOTH,
        [("ann", FULL), ("team-a", FULL), ("bob", BOTH), ("team-b", BOTH), ("empty", NONE)],
        HOLE,
        LEVEL_RANK["list"],
        profile,
        include_directories=True,
    )
    compiled = select(ENTRY.c.entry_id).where(pred).compile(dialect=dialect)
    sql = str(compiled)
    assert binds == len(compiled.params)
    assert "vfs_entries.everyone_level >= " in sql
    assert "NOT (EXISTS" in sql or "NOT EXISTS" in sql
    assert "vfs_entries.kind = " in sql
    if profile.name == "sqlite":
        assert sql.count("vfs_entries.owner_id IN (SELECT") == 2
        assert "vfs_entries.path IN (SELECT" in sql
    else:
        assert sql.count("vfs_entries.owner_id = ANY") == 2
        assert "vfs_entries.path = ANY" in sql

    plain, plain_binds = row_visible(
        ENTRY, NONE, [("ann", FULL)], NONE, LEVEL_RANK["list"], profile, include_directories=False
    )
    plain_compiled = select(ENTRY.c.entry_id).where(plain).compile(dialect=dialect)
    plain_sql = str(plain_compiled)
    assert plain_binds == len(plain_compiled.params)
    assert "vfs_entries.owner_id = " in plain_sql and "vfs_entries.kind = " not in plain_sql
    assert "EXISTS" not in plain_sql and "IN (SELECT" not in plain_sql and "= ANY" not in plain_sql


def test_row_visible_counts_generic_floor_holes() -> None:
    pred, binds = row_visible(ENTRY, NONE, (), HOLE, LEVEL_RANK["list"], GENERIC, include_directories=False)
    compiled = select(ENTRY.c.entry_id).where(pred).compile(dialect=sqlite.dialect())
    assert binds == len(compiled.params)


@pytest.mark.parametrize(("profile", "dialect"), [(s[0], s[1]) for s in SPELLINGS], ids=[s[0].name for s in SPELLINGS])
def test_visible_span_entries_compiles_with_owners_holes_and_unfenced(
    profile: DialectProfile, dialect: Dialect
) -> None:
    """visible_span_entries seeks owners directly, uses path = ANY on Postgres, and honours holes and range_fence."""
    cte = visible_span_entries(
        ENTRY,
        BOTH,
        [("ann", FULL), ("bob", BOTH), ("empty", NONE)],
        HOLE,
        LEVEL_RANK["read"],
        profile,
        scope="/a",
    )
    sql = str(select(cte).compile(dialect=dialect))
    assert f"WITH {VISIBLE_ALIAS} AS MATERIALIZED" in sql
    assert sql.count("UNION ALL") == 4 and " UNION SELECT" not in sql
    assert "vfs_entries.owner_id = " in sql
    if profile.name == "postgresql":
        assert "vfs_entries.path = ANY" in sql
    else:
        assert "AS pts CROSS JOIN vfs_entries ON" in sql

    unfenced = visible_span_entries(
        ENTRY, BOTH, [("ann", FULL)], NONE, LEVEL_RANK["read"], replace(profile, range_fence=None)
    )
    unfenced_sql = str(select(unfenced).compile(dialect=dialect))
    assert "MATERIALIZED" not in unfenced_sql and not unfenced_sql.startswith("WITH")
