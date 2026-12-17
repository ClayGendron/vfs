"""Server-side grant span and road materialization for high-share callers.

Callers holding more than :data:`SPAN_MATERIALIZE_THRESHOLD` normalized path
spans project their per-rung spans into ``vfs_rights_spans`` and their
grant-root ancestor edges into ``vfs_rights_roads``, finalized atomically by a
commit-marker row in ``vfs_rights_span_state`` keyed on
``(principal_id, stamp, keeps_folders)``.

Reads never write: a read verb checks whether the caller's current stamp is
already materialized and joins the materialized tables when present, falling
back transparently to inline predicates otherwise. Materialization itself runs
out-of-band in background host tasks or during ``rebuild`` maintenance, and
stale revisions are swept asynchronously during maintenance without locking
concurrent readers.

The cost of keeping the stored rows current is honest to state. A
rights change that moves a group's stamp moves every member's, so each
stored member's rows are written again: one grant to a group of a
hundred members holding a thousand grants each was measured inserting
about 600,000 rows. The queue of callers to write is capped, and a
caller past the cap is read inline until it reads again. Writing what a
change touched, rather than every member's whole projection, is the
direction to take.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import (
    and_,
    bindparam,
    case,
    collate,
    delete,
    func,
    literal,
    literal_column,
    or_,
    select,
    tuple_,
    union,
    union_all,
)

from vfs.paths import ROOT, TMP_ROOT
from vfs.storage.backends.database.descent import descendant_bounds, liveness_filters, outside_tmp
from vfs.storage.backends.database.dialects import chunked, rows_per_statement, upsert_constructor
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.grants import GRANTABLE_LEVELS, LEVEL_RANK, GrantLevel, Pieces, ancestors_and_self

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import ColumnElement, FromClause, Select, Table
    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Resolution

# Minimum normalized list-rung pieces before a caller's spans are materialized server-side.
SPAN_MATERIALIZE_THRESHOLD: Final = 32

# Maximum distinct children discovered per skip-scan branch before falling back to a parent scan.
SKIP_SCAN_CAP: Final = 256

# Tag embedded in background materialization SQL comments and SQLite BEGIN statements.
RIGHTS_MATERIALIZATION_NAME: Final = "vfs_rights_materialization"

# Internal projected labels carried on candidate rows from visible_children_select / road_hint_column.
ROAD_CONFIRMED_COL: Final = "_vfs_road_confirmed"
OVERFLOW_COL: Final = "_vfs_skip_overflow"
ROAD_HINT_COL: Final = "_vfs_road_hint"

_MAX_RANK: Final = max(LEVEL_RANK.values())

Committer = Callable[[Callable[["AsyncSession"], Awaitable[None]]], Awaitable[None]]
"""Runs one slice of work in a writer transaction of its own and commits it."""

_STATE_RANK_COLUMNS: Final[tuple[tuple[GrantLevel, str], ...]] = (
    ("list", "list_rank"),
    ("read", "read_rank"),
    ("add", "add_rank"),
    ("contribute", "contribute_rank"),
    ("read_write", "read_write_rank"),
)


class MaterializedSpans(NamedTuple):
    """A committed server-side projection of one single-subject caller's grant spans and roads."""

    principal_id: str
    stamp: int
    keeps_folders: int
    rung_ranks: tuple[tuple[GrantLevel, int], ...]

    def rank_for(self, level: GrantLevel) -> int:
        """Canonical stored ``level_rank`` in ``vfs_rights_spans`` for *level*, or ``0`` when empty."""
        for rung, rank in self.rung_ranks:
            if rung == level:
                return rank
        return 0  # pragma: no cover - every GrantLevel is always stored in rung_ranks


def should_materialize(resolution: Resolution) -> bool:
    """Whether *resolution* exceeds :data:`SPAN_MATERIALIZE_THRESHOLD` and benefits from server-side tables."""
    if resolution.whole:
        return False
    list_pieces = resolution.at("list").span_pieces()
    return len(list_pieces.points) + len(list_pieces.opens) > SPAN_MATERIALIZE_THRESHOLD


def _dedup_rungs(resolution: Resolution) -> tuple[tuple[tuple[GrantLevel, int], ...], list[tuple[int, Pieces]]]:
    """Compute canonical stored rung ranks and deduplicated non-empty ``Pieces`` for *resolution*."""
    rank_map: dict[GrantLevel, int] = {}
    unique_rungs: list[tuple[int, Pieces]] = []
    above = None
    above_rank = 0
    for level in reversed(GRANTABLE_LEVELS):
        rights = resolution.at(level)
        if above is not None and rights.restates(above):
            rank_map[level] = above_rank
            continue
        found = rights.span_pieces()
        if found.points or found.opens:
            stored_rank = int(LEVEL_RANK[level])
            unique_rungs.append((stored_rank, found))
        else:
            stored_rank = 0
        rank_map[level] = stored_rank
        above = rights
        above_rank = stored_rank
    return tuple((level, rank_map[level]) for level in GRANTABLE_LEVELS), unique_rungs


def materialized_handle(principal_id: str, stamp: int, keeps_folders: int, resolution: Resolution) -> MaterializedSpans:
    """Derive the deterministic :class:`MaterializedSpans` handle for *resolution* at *(principal_id, stamp)*."""
    rung_ranks, _ = _dedup_rungs(resolution)
    return MaterializedSpans(principal_id, int(stamp), int(keeps_folders), rung_ranks)


def stamp_with_materialized_bit(tables: VFSTables, rev_subq: FromClause) -> ColumnElement[Any]:
    """Encode ``rev`` as ``-(rev + 1)`` when ``vfs_rights_span_state`` is visible in the current snapshot."""
    state = tables.caller_span_state
    visible = (
        select(literal_column("1"))
        .where(
            state.c.principal_id == bindparam("st_pid"),
            state.c.stamp == rev_subq.c.rev,
            state.c.keeps_folders == bindparam("st_kf"),
        )
        .exists()
    )
    return case((visible, -(rev_subq.c.rev + 1)), else_=rev_subq.c.rev)


def decode_stamped_rev(raw: int) -> tuple[int, bool]:
    """Decode a signed revision produced by :func:`stamp_with_materialized_bit` into ``(stamp, is_visible)``."""
    if raw < 0:
        return -raw - 1, True
    return raw, False


def compile_materialized_rows(
    principal_id: str,
    stamp: int,
    keeps_folders: int,
    resolution: Resolution,
) -> tuple[MaterializedSpans, list[dict[str, object]], list[dict[str, object]]]:
    """Project *resolution* into deduplicated span rows, road rows, and its :class:`MaterializedSpans` handle."""
    rung_ranks, unique_rungs = _dedup_rungs(resolution)

    span_rows: list[dict[str, object]] = []
    for stored_rank, found in unique_rungs:
        span_rows.extend(
            {
                "principal_id": principal_id,
                "stamp": stamp,
                "keeps_folders": keeps_folders,
                "level_rank": stored_rank,
                "kind": "pt",
                "lo": point,
                "hi": "",
            }
            for point in found.points
        )
        span_rows.extend(
            {
                "principal_id": principal_id,
                "stamp": stamp,
                "keeps_folders": keeps_folders,
                "level_rank": stored_rank,
                "kind": "rng",
                "lo": lo,
                "hi": hi,
            }
            for lo, hi in found.opens
        )

    edges: dict[tuple[str, str], tuple[str, str]] = {}
    for root in resolution.at("list").sorted_roots():
        for ancestor in ancestors_and_self(root):
            if ancestor == ROOT:
                continue
            sep = ancestor.rfind("/")
            parent_path = ROOT if sep == 0 else ancestor[:sep]
            child_name = ancestor[sep + 1 :]
            edges.setdefault((parent_path, child_name), (ancestor, root))

    road_rows: list[dict[str, object]] = [
        {
            "principal_id": principal_id,
            "stamp": stamp,
            "keeps_folders": keeps_folders,
            "parent_path": parent_path,
            "child_name": child_name,
            "child_path": child_path,
            "sample_root": sample_root,
        }
        for (parent_path, child_name), (child_path, sample_root) in sorted(edges.items())
    ]

    mat = MaterializedSpans(
        principal_id=principal_id,
        stamp=stamp,
        keeps_folders=keeps_folders,
        rung_ranks=rung_ranks,
    )
    return mat, span_rows, road_rows


async def is_materialized(
    session: AsyncSession, tables: VFSTables, principal_id: str, stamp: int, keeps_folders: bool
) -> bool:
    """Whether the state row of ``(principal_id, stamp, keeps_folders)`` is committed in *session*'s snapshot."""
    state = tables.caller_span_state
    probe = select(literal_column("1")).where(*_state_key(state, principal_id, stamp, 1 if keeps_folders else 0))
    return (await session.execute(probe)).first() is not None


async def materialize_caller(
    commit: Committer,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    *,
    principal_id: str,
    stamp: int,
    keeps_folders: bool,
    resolution: Resolution,
) -> MaterializedSpans:
    """Idempotently persist *resolution*'s spans and roads under ``(principal_id, stamp, keeps_folders)``.

    Each statement is one slice, the rows one insert carries within
    *parameter_budget*, and *commit* runs each in a writer transaction of
    its own, so a lock is held for one slice. The spans and roads land
    first and the ``vfs_rights_span_state`` row last: a reader joins the
    stored rows only once that row is committed, so a writer stopped
    between slices is never read, and a later one fills the rest.
    """
    kf = 1 if keeps_folders else 0
    mat, span_rows, road_rows = compile_materialized_rows(principal_id, stamp, kf, resolution)
    rank_values = {col: mat.rank_for(level) for level, col in _STATE_RANK_COLUMNS}
    state_row: dict[str, object] = {
        "principal_id": principal_id,
        "stamp": stamp,
        "keeps_folders": kf,
        **rank_values,
        "materialized_at": datetime.now(UTC),
    }
    for table, rows in ((tables.caller_spans, span_rows), (tables.caller_roads, road_rows)):
        if rows:
            stmt = _insert_ignore(table, profile)
            for chunk in chunked(rows, rows_per_statement(parameter_budget, rows)):
                await commit(partial(_execute, stmt, list(chunk)))
    await commit(partial(_execute, _insert_ignore(tables.caller_span_state, profile), [state_row]))
    return mat


async def sweep_stale_slice(session: AsyncSession, tables: VFSTables, parameter_budget: int) -> int:
    """Remove one slice of one stale stamp's stored rows; how many rows went, ``0`` once no stamp is stale.

    A stamp is stale once the caller's own stamp has moved past it or a
    newer stamp of the caller is stored; no reader joins it again. Its
    spans, then its roads, go in slices of the rows one insert of the
    table carries, and its state row last, so a pass cut short leaves the
    stamp stale and the next pass finds it. Once no state row is stale,
    rows below their caller's live stamp have none: a writer stopped
    before its state row left them, and they go the same way. Rows at the
    live stamp stay, since a writer may be filling them. The caller runs
    each slice in a transaction of its own.
    """
    state = tables.caller_span_state
    stale = (await session.execute(select(*_key_columns(state)).where(_is_stale(tables, state)).limit(1))).first()
    if stale is None:
        for child in (tables.caller_spans, tables.caller_roads):
            if (orphan := (await session.execute(_orphaned(tables, child))).first()) is not None:
                key = (child.c.principal_id == orphan.principal_id, child.c.stamp == orphan.stamp)
                return await _delete_slice(session, child, key, parameter_budget)
        return 0
    principal_id, stamp, kf = stale
    for child in (tables.caller_spans, tables.caller_roads):
        if removed := await _delete_slice(session, child, _state_key(child, principal_id, stamp, kf), parameter_budget):
            return removed
    await session.execute(delete(state).where(*_state_key(state, principal_id, stamp, kf)))
    return 1


def road_hint_column(entry: Table, tables: VFSTables, mat: MaterializedSpans) -> ColumnElement[Any]:
    """One keyed lookup proving *entry* is a live grant-road directory via its materialized ``sample_root``.

    A ``LIMIT 1`` scalar, not an ``EXISTS``: Postgres may hash an
    ``EXISTS``, which reads every road of the caller, and cannot hash this.
    It names the whole primary key, the entry's parent path and name, so
    every engine seeks one row whatever its statistics hold.
    """
    roads = tables.caller_roads
    probe = entry.alias("vfs_road_probe")
    cut = func.length(entry.c.path) - func.length(entry.c.name) - 1
    parent = case((cut <= 0, literal(ROOT)), else_=func.substr(entry.c.path, 1, cut))
    return (
        select(literal_column("1"))
        .select_from(roads.join(probe, and_(probe.c.path == roads.c.sample_root, probe.c.deleted_at.is_(None))))
        .where(
            roads.c.principal_id == mat.principal_id,
            roads.c.stamp == mat.stamp,
            roads.c.keeps_folders == mat.keeps_folders,
            roads.c.parent_path == parent,
            roads.c.child_name == entry.c.name,
            roads.c.child_path == entry.c.path,
        )
        .limit(1)
        .scalar_subquery()
        .label(ROAD_HINT_COL)
    )


def visible_children_select(
    entry: Table,
    tables: VFSTables,
    profile: DialectProfile,
    mat: MaterializedSpans,
    *,
    parent_path: str,
    parent_id: str | None,
    wanted_cols: Sequence[ColumnElement[Any]],
    sided: Sequence[ColumnElement[bool]],
    list_rank: int,
    owner_id: str | None,
    include_meta: bool,
    order_by_path: bool = False,
    skip_cap: int = SKIP_SCAN_CAP,
) -> Select[Any]:
    """Build one statement returning visible and road-candidate direct children of *parent_path*.

    Combines three bounded index-seek sources:
    1. Materialized grant and grant-road children from ``vfs_rights_roads``
       (with inline ``sample_root`` existence confirmation).
    2. Recursive skip-scan over ``ix_vfs_entries_owner_id (owner_id, path)``
       for *owner_id* (when provided).
    3. Recursive skip-scan over ``ix_vfs_entries_everyone_path (everyone_level, path)``
       for every level ``>= list_rank``.

    If either skip-scan reaches *skip_cap* distinct children, the projected
    ``_vfs_skip_overflow`` column evaluates to ``1`` so the caller falls back
    transparently to a sequential parent scan.
    """
    is_pg = profile.range_source == "unnest"
    pos_fn = func.strpos if is_pg else func.instr
    lo, hi = descendant_bounds(parent_path)
    start = len(lo) + 1

    def _c_text(expr: ColumnElement[Any]) -> ColumnElement[Any]:
        return collate(expr, "C") if is_pg else expr

    def _skip_filters(alias: FromClause) -> list[ColumnElement[bool]]:
        filters = list(liveness_filters(cast("Table", alias), profile, include_meta=include_meta, trashed=False))
        if mat.keeps_folders:
            filters.append(alias.c.path != TMP_ROOT)
            filters.extend(outside_tmp(alias, profile, keeps_folders=True))
        return filters

    def _direct_child(path_col: ColumnElement[Any]) -> ColumnElement[Any]:
        slash = pos_fn(func.substr(path_col, start), "/")
        return _c_text(case((slash > 0, func.substr(path_col, 1, start + slash - 2)), else_=path_col))

    def _is_descendant(path_col: ColumnElement[Any]) -> ColumnElement[Any]:
        slash = pos_fn(func.substr(path_col, start), "/")
        return case((slash > 0, literal_column("1")), else_=literal_column("0"))

    def _next_bound(path_col: ColumnElement[Any]) -> ColumnElement[Any]:
        slash = pos_fn(func.substr(path_col, start), "/")
        nxt = case((slash > 0, func.substr(path_col, 1, start + slash - 2).concat("0")), else_=path_col)
        return _c_text(nxt)

    roads = tables.caller_roads
    probe = entry.alias("vfs_vc_probe")
    road_confirmed = case(
        (
            select(literal_column("1"))
            .where(probe.c.path == roads.c.sample_root, probe.c.deleted_at.is_(None))
            .exists(),
            literal_column("1"),
        ),
        else_=literal_column("0"),
    )
    cand_legs: list[Select[Any]] = [
        select(
            _c_text(roads.c.child_path).label("child_path"),
            road_confirmed.label("confirmed"),
        ).where(
            roads.c.principal_id == mat.principal_id,
            roads.c.stamp == mat.stamp,
            roads.c.keeps_folders == mat.keeps_folders,
            roads.c.parent_path == parent_path,
        )
    ]
    overflow_checks: list[ColumnElement[bool]] = []

    if owner_id is not None:
        own_e0 = entry.alias("vfs_own_seed")
        own_e1 = entry.alias("vfs_own_step")
        own_first = (
            select(own_e0.c.path)
            .where(own_e0.c.owner_id == owner_id, own_e0.c.path > lo, own_e0.c.path < hi, *_skip_filters(own_e0))
            .order_by(own_e0.c.path)
            .limit(1)
            .scalar_subquery()
        )
        own_cte = select(own_first.label("p"), literal(1).label("depth")).cte("vfs_own_skip", recursive=True)
        own_next = (
            select(own_e1.c.path)
            .where(
                own_e1.c.owner_id == owner_id,
                own_e1.c.path >= _next_bound(own_cte.c.p),
                own_e1.c.path > own_cte.c.p,
                own_e1.c.path < hi,
                *_skip_filters(own_e1),
            )
            .order_by(own_e1.c.path)
            .limit(1)
            .correlate(own_cte)
            .scalar_subquery()
        )
        own_cte = own_cte.union_all(
            select(own_next.label("p"), (own_cte.c.depth + 1).label("depth"))
            .select_from(own_cte)
            .where(own_cte.c.p.is_not(None), own_cte.c.depth < skip_cap)
        )
        cand_legs.append(
            select(
                _direct_child(own_cte.c.p).label("child_path"),
                _is_descendant(own_cte.c.p).label("confirmed"),
            )
            .select_from(own_cte)
            .where(own_cte.c.p.is_not(None))
        )
        overflow_checks.append(
            select(literal_column("1"))
            .select_from(own_cte)
            .where(own_cte.c.p.is_not(None), own_cte.c.depth >= skip_cap)
            .exists()
        )

    lvls = union_all(*(select(literal(lvl).label("lvl")) for lvl in range(list_rank, _MAX_RANK + 1))).subquery(
        "vfs_ev_lvls"
    )
    ev_e0 = entry.alias("vfs_ev_seed")
    ev_first = (
        select(ev_e0.c.path)
        .where(ev_e0.c.everyone_level == lvls.c.lvl, ev_e0.c.path > lo, ev_e0.c.path < hi, *_skip_filters(ev_e0))
        .order_by(ev_e0.c.path)
        .limit(1)
        .correlate(lvls)
        .scalar_subquery()
    )
    open_cte = (
        select(lvls.c.lvl.label("lvl"), ev_first.label("p"), literal(1).label("depth"))
        .select_from(lvls)
        .cte("vfs_open_skip", recursive=True)
    )
    ev_e1 = entry.alias("vfs_ev_step")
    ev_next = (
        select(ev_e1.c.path)
        .where(
            ev_e1.c.everyone_level == open_cte.c.lvl,
            ev_e1.c.path >= _next_bound(open_cte.c.p),
            ev_e1.c.path > open_cte.c.p,
            ev_e1.c.path < hi,
            *_skip_filters(ev_e1),
        )
        .order_by(ev_e1.c.path)
        .limit(1)
        .correlate(open_cte)
        .scalar_subquery()
    )
    open_cte = open_cte.union_all(
        select(open_cte.c.lvl, ev_next.label("p"), (open_cte.c.depth + 1).label("depth"))
        .select_from(open_cte)
        .where(open_cte.c.p.is_not(None), open_cte.c.depth < skip_cap)
    )
    cand_legs.append(
        select(
            _direct_child(open_cte.c.p).label("child_path"),
            _is_descendant(open_cte.c.p).label("confirmed"),
        )
        .select_from(open_cte)
        .where(open_cte.c.p.is_not(None))
    )
    overflow_checks.append(
        select(literal_column("1"))
        .select_from(open_cte)
        .where(open_cte.c.p.is_not(None), open_cte.c.depth >= skip_cap)
        .exists()
    )

    cands = union_all(*cand_legs).subquery("vfs_vc_raw")
    dedup = (
        select(
            cands.c.child_path.label("child_path"),
            func.max(cands.c.confirmed).label("confirmed"),
        )
        .select_from(cands)
        .group_by(cands.c.child_path)
        .subquery("vfs_vc")
    )
    overflow_expr = case((or_(*overflow_checks), literal_column("1")), else_=literal_column("0"))
    join_conds: list[ColumnElement[bool]] = [entry.c.path == dedup.c.child_path, *sided]
    if parent_id is not None:
        join_conds.append(entry.c.parent_id == parent_id)
    order_col = entry.c.path if order_by_path else entry.c.name
    return (
        select(
            *wanted_cols,
            dedup.c.confirmed.label(ROAD_CONFIRMED_COL),
            overflow_expr.label(OVERFLOW_COL),
        )
        .select_from(pinned_join(dedup, entry, and_(*join_conds), profile))
        .order_by(order_col)
    )


def _insert_ignore(table: Table, profile: DialectProfile) -> Any:
    """An ``ON CONFLICT DO NOTHING`` insert into *table*."""
    return upsert_constructor(profile)(table).on_conflict_do_nothing()


async def _execute(stmt: Any, rows: list[dict[str, object]], session: AsyncSession) -> None:
    """Run *stmt* over *rows* in *session*: one slice of the background writer."""
    await session.execute(stmt, rows)


def _key_columns(table: FromClause) -> tuple[ColumnElement[Any], ...]:
    """The columns naming one stored stamp of one caller."""
    return (table.c.principal_id, table.c.stamp, table.c.keeps_folders)


def _state_key(table: FromClause, principal_id: str, stamp: int, keeps_folders: int) -> tuple[ColumnElement[bool], ...]:
    """The rows of *table* stored under one caller's stamp."""
    return (table.c.principal_id == principal_id, table.c.stamp == stamp, table.c.keeps_folders == keeps_folders)


def _is_stale(tables: VFSTables, st: FromClause) -> ColumnElement[bool]:
    """Whether the state row *st* names a stamp its caller has left: its own stamp moved on, or a newer one stored."""
    newer = tables.caller_span_state.alias("vfs_st_newer")
    superseded = (
        select(literal_column("1"))
        .where(
            newer.c.principal_id == st.c.principal_id,
            newer.c.keeps_folders == st.c.keeps_folders,
            newer.c.stamp > st.c.stamp,
        )
        .correlate(st)
        .exists()
    )
    return or_(st.c.stamp < _live_stamp(tables, st, st.c.principal_id), superseded)


def _live_stamp(tables: VFSTables, source: FromClause, principal: ColumnElement[Any]) -> ColumnElement[Any]:
    """The live stamp of the caller *principal* names, a column of *source*: the newest revision of it or its groups."""
    revs, closure = tables.principal_revisions, tables.principal_closure
    groups = select(closure.c.ancestor_id).where(closure.c.member_id == principal).correlate(source)
    return (
        select(func.coalesce(func.max(revs.c.revision), 0))
        .where(or_(revs.c.principal_id == principal, revs.c.principal_id.in_(groups)))
        .correlate(source)
        .scalar_subquery()
    )


def _orphaned(tables: VFSTables, child: Table) -> Select[Any]:
    """One caller and its oldest stamp in *child*, where that stamp is below the caller's live stamp.

    Driven from the callers, one seek of *child*'s key each, so the read
    grows with the callers and not with the rows stored.
    """
    revs, closure = tables.principal_revisions, tables.principal_closure
    who = union(select(revs.c.principal_id), select(closure.c.member_id)).subquery("vfs_who")
    oldest = (
        select(child.c.stamp)
        .where(child.c.principal_id == who.c.principal_id)
        .order_by(child.c.stamp)
        .limit(1)
        .correlate(who)
        .scalar_subquery()
    )
    live = _live_stamp(tables, who, who.c.principal_id)
    return select(who.c.principal_id, oldest.label("stamp")).where(oldest < live).limit(1)


async def _delete_slice(
    session: AsyncSession, child: Table, key: Sequence[ColumnElement[bool]], parameter_budget: int
) -> int:
    """Delete one slice of *child*'s rows under *key*, the rows one insert of the table carries; how many went."""
    doomed = select(*child.primary_key.columns).where(*key).limit(max(1, parameter_budget // len(child.columns)))
    result = await session.execute(delete(child).where(tuple_(*child.primary_key.columns).in_(doomed)))
    return int(cast("CursorResult[Any]", result).rowcount or 0)
