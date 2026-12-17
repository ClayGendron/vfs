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
"""

from __future__ import annotations

from datetime import UTC, datetime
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


def parse_state_ranks(
    principal_id: str,
    stamp: int,
    keeps_folders: int,
    list_rank: int,
    read_rank: int,
    add_rank: int,
    contribute_rank: int,
    read_write_rank: int,
) -> MaterializedSpans:
    """Build a :class:`MaterializedSpans` handle from one ``vfs_rights_span_state`` row."""
    ranks: tuple[tuple[GrantLevel, int], ...] = (
        ("list", int(list_rank)),
        ("read", int(read_rank)),
        ("add", int(add_rank)),
        ("contribute", int(contribute_rank)),
        ("read_write", int(read_write_rank)),
    )
    return MaterializedSpans(principal_id, int(stamp), int(keeps_folders), ranks)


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


async def materialize_caller(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    *,
    principal_id: str,
    stamp: int,
    keeps_folders: bool,
    resolution: Resolution,
    tag: str | None = None,
) -> MaterializedSpans:
    """Idempotently persist *resolution*'s spans and roads under ``(principal_id, stamp, keeps_folders)``.

    Writes ``vfs_rights_spans`` and ``vfs_rights_roads`` first and inserts the
    ``vfs_rights_span_state`` commit marker last inside the caller's writer
    transaction, using ``ON CONFLICT DO NOTHING`` so concurrent workers never
    fail or block readers.
    """
    kf = 1 if keeps_folders else 0
    state = tables.caller_span_state
    probe = select(
        state.c.list_rank,
        state.c.read_rank,
        state.c.add_rank,
        state.c.contribute_rank,
        state.c.read_write_rank,
    ).where(
        state.c.principal_id == principal_id,
        state.c.stamp == stamp,
        state.c.keeps_folders == kf,
    )
    if tag is not None:
        probe = probe.prefix_with(f"/* {tag} */")
    existing = (await session.execute(probe)).one_or_none()
    if existing is not None:
        return parse_state_ranks(
            principal_id,
            stamp,
            kf,
            existing.list_rank,
            existing.read_rank,
            existing.add_rank,
            existing.contribute_rank,
            existing.read_write_rank,
        )

    mat, span_rows, road_rows = compile_materialized_rows(principal_id, stamp, kf, resolution)
    await _insert_ignore(session, tables.caller_spans, span_rows, profile, parameter_budget, tag=tag)
    await _insert_ignore(session, tables.caller_roads, road_rows, profile, parameter_budget, tag=tag)
    rank_values = {col: mat.rank_for(level) for level, col in _STATE_RANK_COLUMNS}
    state_row: dict[str, object] = {
        "principal_id": principal_id,
        "stamp": stamp,
        "keeps_folders": kf,
        **rank_values,
        "materialized_at": datetime.now(UTC),
    }
    await _insert_ignore(session, state, [state_row], profile, parameter_budget, tag=tag)
    return mat


async def sweep_stale_caller_spans(session: AsyncSession, tables: VFSTables) -> int:
    """Remove materialized span and road rows whose ``(principal_id, stamp)`` is no longer current.

    Runs inside an existing maintenance write transaction using pure server-side
    ``DELETE`` statements (zero rows transferred over the wire) so stale revisions
    are reclaimed asynchronously without blocking concurrent read verbs.
    """
    state = tables.caller_span_state
    spans = tables.caller_spans
    roads = tables.caller_roads
    revs = tables.principal_revisions
    closure = tables.principal_closure
    newer = state.alias("vfs_st_newer")

    def _is_stale(st: FromClause) -> ColumnElement[bool]:
        live_rev = (
            select(func.coalesce(func.max(revs.c.revision), 0))
            .where(
                or_(
                    revs.c.principal_id == st.c.principal_id,
                    revs.c.principal_id.in_(
                        select(closure.c.ancestor_id).where(closure.c.member_id == st.c.principal_id).correlate(st)
                    ),
                )
            )
            .correlate(st)
            .scalar_subquery()
        )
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
        return or_(st.c.stamp < live_rev, superseded)

    stale_state = state.alias("vfs_st_stale")
    for child in (spans, roads):
        has_stale = (
            select(literal_column("1"))
            .where(
                stale_state.c.principal_id == child.c.principal_id,
                stale_state.c.stamp == child.c.stamp,
                stale_state.c.keeps_folders == child.c.keeps_folders,
                _is_stale(stale_state),
            )
            .exists()
        )
        await session.execute(delete(child).where(has_stale))
    removed = cast("CursorResult[Any]", await session.execute(delete(state).where(_is_stale(state))))
    return int(removed.rowcount or 0)


def road_hint_column(entry: Table, tables: VFSTables, mat: MaterializedSpans) -> ColumnElement[Any]:
    """One keyed lookup proving *entry* is a live grant-road directory via its materialized ``sample_root``.

    A ``LIMIT 1`` scalar, not an ``EXISTS``: Postgres may hash an
    ``EXISTS``, which reads every road of the caller, and cannot hash this.
    """
    roads = tables.caller_roads
    probe = entry.alias("vfs_road_probe")
    return (
        select(literal_column("1"))
        .select_from(roads.join(probe, and_(probe.c.path == roads.c.sample_root, probe.c.deleted_at.is_(None))))
        .where(
            roads.c.principal_id == mat.principal_id,
            roads.c.stamp == mat.stamp,
            roads.c.keeps_folders == mat.keeps_folders,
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


async def _insert_ignore(
    session: AsyncSession,
    table: Table,
    rows: Sequence[dict[str, object]],
    profile: DialectProfile,
    parameter_budget: int,
    *,
    tag: str | None = None,
) -> None:
    """Chunked ``ON CONFLICT DO NOTHING`` insert into *table* within *parameter_budget*."""
    if not rows:
        return
    per_stmt = rows_per_statement(parameter_budget, rows)
    stmt = (
        upsert_constructor(profile)(table)
        .on_conflict_do_nothing()
        .execution_options(insertmanyvalues_page_size=per_stmt)
    )
    if tag is not None:
        stmt = stmt.prefix_with(f"/* {tag} */")
    for chunk in chunked(rows, per_stmt):
        await session.execute(stmt, list(chunk))
