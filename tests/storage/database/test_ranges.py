"""The three-seek statement's SQL, rendered per dialect without a server.

The engine legs run each spelling for real (the grants contract); these
pin the rendered shape on every leg's run, so a spelling that drifts —
a join keyword lost, a hint dropped, a collation missing — fails here
too. Row-exact parity on a live engine is ``test_rights.py``'s.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.sql.elements import True_

from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE
from vfs.storage.backends.database.ranges import (
    VISIBLE_ALIAS,
    GrantsRead,
    hole_free,
    in_pieces,
    in_pieces_counted,
    range_counts,
    row_visible,
    visible_entries,
    visible_entries_through,
)
from vfs.storage.grants import LEVEL_RANK, Pieces, Ranges

if TYPE_CHECKING:
    from sqlalchemy import CompoundSelect, Table
    from sqlalchemy.engine import Dialect

    from vfs.storage.backends.database.dialects import DialectProfile

TABLES = build_vfs_tables()
ENTRY = TABLES.entry
ANN = GrantsRead(TABLES.grants, TABLES.principal_closure, "ann", ("read", "add", "contribute", "read_write"))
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
    # Joined as a plain subquery, SQLite pushes the outer table into every
    # branch and scans the ranges per row; the fence computes it once.
    sql = _render(Ranges(BOTH, ()), SQLITE, sqlite.dialect())
    assert sql.startswith(f"WITH {VISIBLE_ALIAS} AS MATERIALIZED \n(SELECT"), sql
    for profile, dialect, _ in SPELLINGS[1:]:
        other = _render(Ranges(BOTH, ()), profile, dialect)
        assert "MATERIALIZED" not in other and not other.startswith("WITH") and f"{VISIBLE_ALIAS}.entry_id" in other


def test_a_caller_without_pieces_is_the_everyone_branch_alone() -> None:
    sql = _render(Ranges(NONE, ()), POSTGRESQL, postgresql.dialect())
    assert "UNION" not in sql and "unnest" not in sql
    assert f"AS {VISIBLE_ALIAS}" in sql and "vfs_entries.everyone_level >= " in sql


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


@pytest.mark.parametrize(("profile", "dialect"), [(s[0], s[1]) for s in SPELLINGS], ids=[s[0].name for s in SPELLINGS])
def test_a_scope_narrows_every_branch_beside_a_hole(profile: DialectProfile, dialect: Dialect) -> None:
    """Guards a branch of the visible set that loses its scope while a posture change is in flight.

    Such a branch returns every row the caller holds in the region being relabelled, whatever subtree was
    asked, and only the statement joined to the set and the judgement of each row stand after it. Every
    kind of branch is staged: everyone's, the spans', an owner's, and the two that lie inside the hole.
    """
    inside = Pieces(("/h/s",), (("/h/", "/h0"),))
    ranges = Ranges(BOTH, (("ann", BOTH),), HOLE, inside, (("ann", inside),))
    visible = visible_entries(ENTRY, ranges, LEVEL_RANK["read"], profile, "/h/scoped").element
    # A common table expression wraps the union once more than a subquery does.
    union = cast("CompoundSelect[Any]", getattr(visible, "element", visible))
    branches = [str(b.compile(dialect=dialect, compile_kwargs={"literal_binds": True})) for b in union.selects]
    assert len(branches) == 9
    scope = "vfs_entries.path > '/h/scoped/' AND vfs_entries.path < '/h/scoped0'"
    assert [branch for branch in branches if scope not in branch] == []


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


# ---------------------------------------------------------------------------
# A caller's grants read by the statement, as a range engine is sent it
# ---------------------------------------------------------------------------


def _through(
    read: GrantsRead, holes: Pieces = NONE, scope: str | None = None, entry: Table = ENTRY
) -> tuple[int, str, list[object]]:
    """The legs of the visible set *read* builds on PostgreSQL, its text, and the values sent with it."""
    visible = visible_entries_through(entry, read, holes, LEVEL_RANK["read"], POSTGRESQL, scope)
    compiled = select(visible.c.entry_id).compile(dialect=postgresql.dialect())
    return len(visible.element.selects), str(compiled), list(compiled.params.values())  # ty: ignore[missing-attribute]


def test_a_reading_statement_names_the_caller_and_is_sent_none_of_its_grants() -> None:
    """Guards the visible set of a caller of many grants: what it reads them through, and that nothing rides in.

    Three legs: the rows everyone holds, the caller's own, and the rows its grants cover. The grants are
    read once, through the closure, each principal's rows fenced; the entries they cover are read between
    each range's bounds inside a fence of their own; and the label of a row no index may lead is spelled
    so that none does. The values sent are the level asked and the caller, whatever it holds.
    """
    legs, text, values = _through(ANN)
    assert legs == 3 and set(values) == {2, "ann"}
    assert text.count("FROM vfs_grants") == 1 and text.count("FROM vfs_principal_closure") == 1
    assert (
        "vfs_grants.principal_id = who.id AND vfs_grants.level IN ('read', 'add', 'contribute', 'read_write')" in text
    )
    assert text.count("OFFSET 0") == 2 and text.count("JOIN LATERAL") == 2
    assert "range_agg(vfs_path_range(mine.prefix, mine.prefix, '[]'))" in text
    assert "vfs_path_range(rtrim(mine.prefix, '/') || '/', rtrim(mine.prefix, '/') || '0', '[)')" in text
    assert text.count("vfs_entries.everyone_level + 0 < ") == 2 and "vfs_entries.owner_id IS DISTINCT FROM" in text
    assert "WHERE upper_inc(granted.r) OR covered.path < " in text


def test_a_reading_statement_names_the_range_type_in_the_schema_of_its_mount() -> None:
    """Guards two mounts on one database: each reads its grants as ranges of the type its own schema holds."""
    mount = build_vfs_tables(schema="mount")
    _, text, _ = _through(ANN._replace(grants=mount.grants, closure=mount.principal_closure), entry=mount.entry)
    assert text.count("mount.vfs_path_range(") == 2 and " vfs_path_range(" not in text


def test_a_scoped_read_asks_the_grants_key_for_each_ancestor_and_never_for_a_list_of_them() -> None:
    """Guards a read of the whole grants table where the planner believes it small.

    Under a scope the prefixes beneath it are one range of the key, and the scope and each ancestor one
    point of it, asked a principal and a prefix at a time. A list of prefixes in one term is what a
    planner with no statistics answers by reading every row. A point nobody holds yields no value, and
    is dropped before a range is built from it.
    """
    _, text, values = _through(ANN, scope="/a/b")
    assert re.search(r"FROM unnest\(%\(\w+\)s::TEXT\[\]\) AS points\(at\)", text) and ["/a/b", "/a", "/"] in values
    assert "vfs_grants.path_prefix = points.at) AS prefix" in text and "WHERE held.prefix IS NOT NULL" in text
    assert "vfs_grants.path_prefix > " in text and "vfs_grants.path_prefix < " in text
    assert {"/a/b/", "/a/b0"} <= {value for value in values if isinstance(value, str)}
    assert "path_prefix = ANY" not in text and "path_prefix IN" not in text
    assert text.count("FROM vfs_principal_closure") == 1 and text.count("OFFSET 0") == 2
    _, unscoped, _ = _through(ANN)
    assert "points" not in unscoped and "IS NOT NULL" not in unscoped and "vfs_grants.path_prefix" in unscoped


def test_a_reading_statement_restates_the_pieces_the_final_rights_differ_by() -> None:
    """Guards the three differences between the final rights and the rows, each a leg or a term of its own.

    What a relabel in flight widens is two more legs, a point leg and a range leg, and the leg of the
    grants leaves those pieces out: no row is returned twice, and the grants are read once. A session's
    folder is two more, with no term but its pieces, because it is returned whoever owns its rows; the
    sealed region and the holes are a term on every leg they narrow.
    """
    plain, _, _ = _through(ANN)
    widened, text, _ = _through(ANN._replace(widened=BOTH))
    assert widened == plain + 2 and text.count("FROM vfs_grants") == 1 and text.count("range_agg(") == 2
    _, of_grants = text.split("range_agg(", 1)
    assert text.count("AND NOT (vfs_entries.path = ANY (") == of_grants.count("AND NOT (vfs_entries.path = ANY (") == 1
    joined, text, values = _through(ANN._replace(joined=BOTH))
    assert joined == plain + 2 and text.count("FROM vfs_grants") == 1
    assert re.search(r'vfs_entries\.path < \(anon_\d+\.hi COLLATE "C"\)\) AS visible$', text) and ["/a/"] in values
    sealed, text, values = _through(ANN._replace(sealed=HOLE))
    assert sealed == plain and text.count("NOT (EXISTS") == 4 and values.count(["/h"]) == 1
    holed, text, _ = _through(ANN, holes=HOLE)
    assert holed == plain and re.search(r"vfs_entries\.everyone_level \+ 0 < %\(\w+\)s OR NOT \(NOT \(EXISTS", text)


RESTATED = [
    pytest.param(ANN, id="rows"),
    pytest.param(ANN._replace(widened=BOTH), id="widened"),
    pytest.param(ANN._replace(sealed=HOLE), id="sealed"),
    pytest.param(ANN._replace(joined=BOTH), id="joined"),
    pytest.param(ANN._replace(widened=BOTH, sealed=HOLE, joined=MANY_CARVED_OPENS), id="all"),
]


@pytest.mark.parametrize("read", RESTATED)
def test_a_row_filter_that_reads_the_grants_counts_its_values_and_sends_no_span(read: GrantsRead) -> None:
    """Guards the row filter of a reading caller: its declared values are the ones bound, its spans are not.

    The spans handed over beside the read are the caller's resolved pieces, which a reading statement
    never binds. The restated pieces join in the resolver's order: the rows and the widened pieces, less
    the sealed ones, and then the joined ones.
    """
    spans = Pieces(("/never-sent",), (("/never-sent/", "/never-sent0"),))
    predicate, binds = row_visible(ENTRY, spans, [("ann", FULL)], NONE, LEVEL_RANK["read"], POSTGRESQL, read=read)
    compiled = select(ENTRY.c.entry_id).where(predicate).compile(dialect=postgresql.dialect())
    text, values = str(compiled), list(compiled.params.values())
    assert binds == len(values) and not any("never-sent" in str(value) for value in values)
    assert text.count("FROM vfs_grants") == 1 and text.count("FROM vfs_principal_closure") == 1
    assert "@> CAST(vfs_entries.path AS TEXT), false)" in text
    if read.sealed.points:
        assert re.search(r"\) AND NOT \(EXISTS .* AND NOT \(EXISTS", text, re.DOTALL) and "OR NOT (EXISTS" not in text
    if read.widened.points and read.sealed.points and read.joined.points:
        grants, widened = text.index("FROM vfs_grants"), text.index("vfs_entries.path = ANY")
        sealed, joined = text.index("AND NOT (EXISTS"), text.rindex(" OR ")
        assert grants < widened < sealed < joined
