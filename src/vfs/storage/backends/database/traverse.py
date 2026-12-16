"""The graph walk — recursive CTE traversal on SQLite and Postgres, with iterative fallback.

For bounded-depth walks on SQLite and Postgres, a single ``WITH RECURSIVE``
statement over the covering adjacency indexes (``ix_vfs_edges_fwd`` and
``ix_vfs_edges_rev``) computes the reachable subgraph and its induced edges
in one database round trip. The recursive step joins ``vfs_entries`` on the
far endpoint with the liveness predicate, type filter, and caller's
row-level visibility predicate (at ``list``) before emitting any neighbor
into the next frontier, so traversal never crosses a hidden intermediate
node. Under a partial named view, an auxiliary leg detects adjacent hidden
directories so road directories are verified in one batched road probe and
expanded if needed. A node the caller may read comes back whole; one it may
only name comes back bare, and an edge touching it carries its type and no
measure.

Unbounded walks (``depth=None``), deep walks, large seed batches, tight bind
budgets, CTE row-cap overflows, and dialects without a range source (the
generic floor) execute the iterative frontier loop: one chunked hop
statement per level (two for bidirectional walks) plus an induced-edge fetch
over unexpanded nodes.

``inbound``, ``outbound`` and ``neighborhood`` share the single-source/multi-seed
traversal shape. ``meet`` is the multi-source undirected form: every node is
owned by the seed that reached it first (ties by seed input order), an edge
between differently owned nodes is a meeting, union-find joins the components
as meetings are accepted, and the walk stops when every seed shares one
component; the kept set is the bridge paths traced back to their seeds,
stripped of undirected leaves and, with ``minimal``, of every
non-articulation node.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from pydantic_core import PydanticUndefined
from sqlalchemy import Integer, String, and_, bindparam, case, exists, func, literal, null, or_, select, true, union_all
from sqlalchemy import cast as sa_cast

from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.models import CONTENT_KINDS, EdgeRow, Node
from vfs.models.edge import RESERVED_EDGE_TYPE
from vfs.models.rows import BytewiseString
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool, wall_truncation
from vfs.paths import Path, is_meta_path
from vfs.results import ErrorKind, Graph, ResultError, Severity, classified, refused
from vfs.storage.backends.database.descent import liveness_filters, rows_by_path
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.reads import BODY_FIELDS, DERIVED_FIELDS, LIST_FIELDS, vid_of
from vfs.storage.backends.database.rights import RIGHTS_FIELDS
from vfs.storage.backends.database.rights_materialization import road_hint_column

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from sqlalchemy import Column
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql import ColumnElement, CompoundSelect, FromClause, Select

    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import VidMint

# ---------------------------------------------------------------------------
# Module constants and shared types
# ---------------------------------------------------------------------------

Direction = Literal["outbound", "inbound"]

# The directions each method follows: the arrow, the arrow reversed, or both.
DIRECTIONS: Final[dict[str, tuple[Direction, ...]]] = {
    "outbound": ("outbound",),
    "inbound": ("inbound",),
    "neighborhood": ("outbound", "inbound"),
    "meet": ("outbound", "inbound"),
}

# What a bare node carries: the ``list`` projection plus the walk's own field.
BARE_FIELDS: Final[frozenset[str]] = LIST_FIELDS | {"depth"}

TRAVERSE_OPS: Final = ("traverse",)

# Recursive CTE eligibility and memory bounds (overridden in tests to cover overflow fallback).
_CTE_DIALECTS: Final[frozenset[str]] = frozenset({"sqlite", "postgresql"})
_CTE_MAX_DEPTH: Final = 6
_CTE_MAX_SEEDS: Final = 64
_CTE_MEET_MAX_SEEDS: Final = 8
_CTE_ROW_CAP: int = 16_384
_CTE_FIXED_BINDS: Final = 36
_CTE_STMT_CACHE_MAX: int = 32
_CTE_STMT_CACHE_KEY: Final = "_vfs_cte_stmt_cache"

_NODE_DEFAULTS: Final[dict[str, Any]] = {
    name: field.default for name, field in Node.model_fields.items() if field.default is not PydanticUndefined
}
_EDGE_ROW_FIELDS: Final[frozenset[str]] = frozenset({"path", "source", "type", "target", "weight", "distance"})


class Site(NamedTuple):
    """The mount facts a walk reads: its tables, its dialect, its membership budget, the mint of its vids."""

    tables: VFSTables
    profile: DialectProfile
    membership_budget: int
    mint: VidMint


class GraphRequest(NamedTuple):
    """One call's parameters, gated and normalized by the backend."""

    method: str
    depth: int | None
    edge_types: tuple[str, ...]
    edge_types_not: tuple[str, ...]
    minimal: bool
    limit: int | None
    fetched: frozenset[str]

    @property
    def directions(self) -> tuple[Direction, ...]:
        return DIRECTIONS[self.method]


class WalkEdge(NamedTuple):
    """One stored edge as the walk saw it."""

    source_id: str
    target_id: str
    edge_type: str
    weight: float | None
    distance: float | None

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.source_id, self.target_id, self.edge_type)


class WalkNode(NamedTuple):
    """One reached node: its identity, its depth from the nearest seed, and whether the caller reads it whole."""

    entry_id: str
    path: str
    kind: str
    depth: int
    whole: bool
    mapping: RowMapping | None


class HopRow(NamedTuple):
    """One row a hop returned: the frontier node it left, the node it reached, the edge between them."""

    near_id: str
    far: WalkNode
    edge: WalkEdge


@dataclass
class Walk:
    """The state a walk accumulates: the nodes reached, every edge seen, the nodes whose hop ran."""

    nodes: dict[str, WalkNode]
    expanded: set[str] = field(default_factory=set)
    edges: dict[tuple[str, str, str], WalkEdge] = field(default_factory=dict)
    depth_reached: int = 0
    more: bool = False
    bridges: list[WalkEdge] = field(default_factory=list)
    parent: dict[str, tuple[str, WalkEdge]] = field(default_factory=dict)
    components: int = 1
    radius_spent: bool = False
    walled: bool = False

    def see(self, edge: WalkEdge) -> None:
        self.edges.setdefault(edge.key, edge)


# ---------------------------------------------------------------------------
# The verb
# ---------------------------------------------------------------------------


async def traverse_rows(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    seeds: Sequence[Path],
    view: Visibility | None,
) -> Graph:
    """The ``traverse`` answer for *seeds* under *view*: the nodes nearest first, and every edge among them."""
    invalid = [
        classified(ErrorKind.invalid, seed, detail="traverse seeds must be live paths outside /.vfs")
        for seed in seeds
        if is_meta_path(seed)
    ]
    if invalid:
        return refused("traverse", *invalid)
    deadline = Deadline.after(WALL_TIME_BUDGET)
    roots, seeds_walled = await resolve_seeds(session, site, request, seeds, view, deadline=deadline)
    if not roots:
        if seeds_walled:
            return Graph(
                ops=TRAVERSE_OPS,
                errors=[
                    wall_truncation("traverse reached the wall-time budget; lower depth or limit, or narrow edge_types")
                ],
            )
        return Graph(ops=TRAVERSE_OPS)
    if seeds_walled:
        walk = Walk({root.entry_id: root for root in roots}, more=True, walled=True)
    elif request.method == "meet":
        cte_edges: dict[tuple[str, str, str], WalkEdge] | None = None
        if _can_use_recursive_cte(site, request, roots, view):
            walk, cte_edges = await _cte_meet_walk(session, site, request, roots, view, deadline=deadline)
        else:
            walk = await meet_walk(session, site, request, roots, view, deadline=deadline)
        if request.minimal or len(walk.nodes) >= MEASURE_OFFLOAD_ITEMS:
            kept = await call_offloaded(
                offload_pool(), lambda: prune(walk, roots, minimal=request.minimal, deadline=deadline)
            )
        else:
            kept = prune(walk, roots, minimal=request.minimal, deadline=deadline)
        if cte_edges is not None:
            for edge in cte_edges.values():
                if edge.source_id in kept and edge.target_id in kept:
                    walk.see(edge)
            walk.expanded.update(kept)
        walk.edges = {
            key: edge for key, edge in walk.edges.items() if edge.source_id in kept and edge.target_id in kept
        }
        walk.nodes = {entry_id: node for entry_id, node in walk.nodes.items() if entry_id in kept}
    elif _can_use_recursive_cte(site, request, roots, view):
        walk = await _cte_frontier_walk(session, site, request, roots, view, deadline=deadline)
    else:
        walk = await frontier_walk(session, site, request, roots, view, deadline=deadline)
    return await observe(session, site, request, walk, roots, deadline=deadline)


# ---------------------------------------------------------------------------
# Seeds
# ---------------------------------------------------------------------------


async def resolve_seeds(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    seeds: Sequence[Path],
    view: Visibility | None,
    *,
    deadline: Deadline | None = None,
) -> tuple[list[WalkNode], bool]:
    """The seeds that resolve to live rows the caller may name, at depth 0, in input order, and whether the wall hit.

    A hidden directory is offered to the view's road, as ``read`` and
    ``tree`` offer theirs; one on the road is a bare node. Unknown,
    tombstoned and hidden seeds yield nothing and are indistinguishable.
    """
    entry = site.tables.entry
    fields = sorted((request.fetched - BODY_FIELDS - DERIVED_FIELDS) | RIGHTS_FIELDS | {"deleted_at"})
    columns: list[ColumnElement[object]] = [entry.c.entry_id, *(entry.c[name] for name in fields)]
    wanted = list(dict.fromkeys(str(seed) for seed in seeds))
    found: dict[str, RowMapping] = {}
    walled = False
    for chunk in chunked(wanted, site.membership_budget):
        if deadline is not None and deadline.expired():
            walled = True
            break
        found.update(
            await rows_by_path(session, entry, chunk, columns, site.profile, site.membership_budget, side="live")
        )
    resolved: dict[str, WalkNode] = {}
    doors: list[RowMapping] = []
    for path in wanted:
        mapping = found.get(path)
        if mapping is None:
            continue
        if view is None or view.holds(mapping, "list"):
            resolved[path] = _node_of(mapping, view, 0)
        elif mapping["kind"] == "directory" and view.derives_road:
            doors.append(mapping)
    if doors and view is not None:
        if deadline is not None and deadline.expired():
            walled = True
        else:
            road = await view.road(session, [mapping["path"] for mapping in doors])
            for mapping in doors:
                if mapping["path"] in road:
                    resolved[mapping["path"]] = _bare_node(mapping, 0)
    return [resolved[path] for path in wanted if path in resolved], walled


# ---------------------------------------------------------------------------
# The hop
# ---------------------------------------------------------------------------


def frontier_budget(site: Site, request: GraphRequest, *, extra_binds: int = 0) -> int:
    """Frontier ids per hop statement: membership budget net of type lists and visibility predicate binds."""
    return max(1, site.membership_budget - len(request.edge_types) - len(request.edge_types_not) - extra_binds)


def type_filter(site: Site, request: GraphRequest) -> list[ColumnElement[bool]]:
    """The edge-type terms: the named types, else every authored type (never ``fs``), minus the excluded."""
    edge_type = site.tables.edges.c.edge_type
    terms: list[ColumnElement[bool]] = []
    if request.edge_types:
        terms.append(membership(edge_type, sorted(set(request.edge_types)), site.profile))
    else:
        terms.append(edge_type != RESERVED_EDGE_TYPE)
    if request.edge_types_not:
        terms.append(~membership(edge_type, sorted(set(request.edge_types_not)), site.profile))
    return terms


def hop_statement(
    site: Site,
    request: GraphRequest,
    direction: Direction,
    chunk: Sequence[str],
    columns: Iterable[ColumnElement[object]],
) -> Select[Any]:
    """The edges leaving one frontier *chunk* in *direction*, joined to their live far endpoint in the pinned join."""
    edges, entry = site.tables.edges, site.tables.entry
    near, far = _endpoints(site, direction)
    return (
        select(edges.c.source_id, edges.c.target_id, edges.c.edge_type, edges.c.weight, edges.c.distance, *columns)
        .select_from(pinned_join(edges, entry, entry.c.entry_id == far, site.profile))
        .where(
            membership(near, chunk, site.profile),
            *liveness_filters(entry, site.profile, include_meta=False),
            *type_filter(site, request),
        )
    )


async def hop(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    frontier: Sequence[str],
    view: Visibility | None,
    *,
    deadline: Deadline | None = None,
) -> list[HopRow]:
    """Every selected edge leaving *frontier* whose far endpoint the caller may name, with that node.

    The statement filters reached far rows directly through the view's row
    predicate (folding hidden directories into the same query under a
    partial named view) and every row passes ``holds`` at ``list``. Hidden
    directories reached across the hop are checked in one batched road
    probe; dialects without a range source fall back to the clause fan
    plus the separate directories-only probe.
    """
    entry = site.tables.entry
    fields = sorted((request.fetched - BODY_FIELDS - DERIVED_FIELDS) | RIGHTS_FIELDS)
    columns: list[ColumnElement[object]] = [entry.c.entry_id, *(entry.c[name] for name in fields)]
    extra_binds = view.filter_binds(include_directories=True) if view is not None else 0
    chunk_size = frontier_budget(site, request, extra_binds=extra_binds)
    rows: list[HopRow] = []
    hidden_dirs: list[tuple[Direction, RowMapping]] = []
    for direction in request.directions:
        for chunk in chunked(frontier, chunk_size):
            if deadline is not None and deadline.expired():
                return rows
            stmt = hop_statement(site, request, direction, chunk, columns)
            statements, road_folded = (
                view.filter_rows(stmt, include_directories=True) if view is not None else ([stmt], True)
            )
            for statement in statements:
                if deadline is not None and deadline.expired():
                    return rows
                for mapping in (await session.execute(statement)).mappings():
                    if view is None or view.holds(mapping, "list"):
                        rows.append(_hop_row(mapping, direction, _node_of(mapping, view, 0)))
                    elif road_folded and view.derives_road and mapping["kind"] == "directory":
                        hidden_dirs.append((direction, mapping))
            if not road_folded and view is not None and view.derives_road:
                if deadline is not None and deadline.expired():
                    return rows
                rows.extend(await _road_rows(session, site, request, direction, chunk, view))
    if hidden_dirs and view is not None:
        if deadline is not None and deadline.expired():
            return rows
        road = await view.road(session, {mapping["path"] for _, mapping in hidden_dirs})
        rows.extend(
            _hop_row(mapping, direction, _bare_node(mapping, 0))
            for direction, mapping in hidden_dirs
            if mapping["path"] in road
        )
    return rows


# ---------------------------------------------------------------------------
# The walks
# ---------------------------------------------------------------------------


async def frontier_walk(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    roots: Sequence[WalkNode],
    view: Visibility | None,
    *,
    deadline: Deadline | None = None,
) -> Walk:
    """The directed loop: one hop per level until the depth is spent, nothing new is reached, or ``limit`` is.

    A node's discovering edge is the first, by ``(far path, edge type,
    near path)``, that reached it at its depth. The early stop at ``limit``
    is exact: a hop adds only nodes one level deeper than every node found,
    and the cut order is ``(depth, path)``.
    """
    walk = Walk({root.entry_id: root for root in roots})
    frontier = [root.entry_id for root in roots]
    level = 0
    while frontier and (request.depth is None or level < request.depth):
        if deadline is not None and deadline.expired():
            walk.more = True
            walk.walled = True
            break
        rows = await hop(session, site, request, frontier, view, deadline=deadline)
        if deadline is not None and deadline.expired():
            walk.more = True
            walk.walled = True
            break
        walk.expanded.update(frontier)
        new: list[str] = []
        for row in sorted(rows, key=lambda r: (r.far.path, r.edge.edge_type, walk.nodes[r.near_id].path)):
            walk.see(row.edge)
            if row.far.entry_id not in walk.nodes:
                walk.nodes[row.far.entry_id] = row.far._replace(depth=level + 1)
                new.append(row.far.entry_id)
        frontier = new
        level += 1
        if new:
            walk.depth_reached = level
        if request.limit is not None and len(walk.nodes) >= request.limit:
            walk.more = bool(new) and (request.depth is None or level < request.depth)
            break
    return walk


def _step_meet_level(
    walk: Walk,
    owner: dict[str, int],
    parent: dict[str, tuple[str, WalkEdge]],
    union: _UnionFind,
    rows: Sequence[HopRow],
    level: int,
    boundary: bool,
) -> list[str]:
    """Claim newly reached nodes and accept meetings for one BFS level of ``meet``."""
    new: list[str] = []
    claims = sorted(rows, key=lambda r: (owner[r.near_id], r.edge.edge_type, walk.nodes[r.near_id].path, r.far.path))
    for row in claims:
        walk.see(row.edge)
        if row.far.entry_id in owner:
            continue
        if boundary:
            walk.radius_spent = True
            continue
        owner[row.far.entry_id] = owner[row.near_id]
        parent[row.far.entry_id] = (row.near_id, row.edge)
        walk.nodes[row.far.entry_id] = row.far._replace(depth=level + 1)
        new.append(row.far.entry_id)
    meetings = [
        row
        for row in rows
        if row.far.entry_id in owner and union.find(owner[row.near_id]) != union.find(owner[row.far.entry_id])
    ]
    meetings.sort(
        key=lambda r: (
            min(owner[r.near_id], owner[r.far.entry_id]),
            max(owner[r.near_id], owner[r.far.entry_id]),
            walk.nodes[r.edge.source_id].path,
            walk.nodes[r.edge.target_id].path,
        )
    )
    for row in meetings:
        if union.union(owner[row.near_id], owner[row.far.entry_id]):
            walk.bridges.append(row.edge)
    return new


async def meet_walk(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    roots: Sequence[WalkNode],
    view: Visibility | None,
    *,
    deadline: Deadline | None = None,
) -> Walk:
    """The multi-source undirected loop: owners, parents, meetings and bridges, stopping when the seeds join.

    Rows are claimed in ``(owner's seed index, edge type, near path, far
    path)`` order; meetings are accepted in ``(owners' indexes, source
    path, target path)`` order by union-find. When the radius is spent
    and the seeds are not yet joined, one boundary hop detects meetings
    without claiming, so seeds ``2·depth + 1`` edges apart still meet.
    """
    walk = Walk({root.entry_id: root for root in roots})
    owner = {root.entry_id: index for index, root in enumerate(roots)}
    parent: dict[str, tuple[str, WalkEdge]] = {}
    union = _UnionFind(len(roots))
    frontier = [root.entry_id for root in roots]
    level = 0
    while frontier and union.components > 1:
        if deadline is not None and deadline.expired():
            walk.more = True
            walk.walled = True
            break
        boundary = request.depth is not None and level >= request.depth
        rows = await hop(session, site, request, frontier, view, deadline=deadline)
        if deadline is not None and deadline.expired():
            walk.more = True
            walk.walled = True
            break
        walk.expanded.update(frontier)
        new = _step_meet_level(walk, owner, parent, union, rows, level, boundary)
        level += 1
        if new:
            walk.depth_reached = level
        if boundary:
            break
        frontier = new
    walk.components = union.components
    walk.parent = parent
    return walk


# ---------------------------------------------------------------------------
# Recursive CTE traversal
# ---------------------------------------------------------------------------


def _cte_view_filter(site: Site, view: Visibility | None) -> tuple[ColumnElement[bool] | None, int]:
    """Row-level visibility filter for recursive steps, folding materialized grant-road checks when present."""
    if view is None or view.rights.whole:
        return None, 0
    pred_info = view.row_predicate(include_directories=False)
    assert pred_info is not None
    pred, binds = pred_info
    if view.derives_road and view.materialized is not None:
        entry = site.tables.entry
        road_ok = and_(entry.c.kind == "directory", road_hint_column(entry, site.tables, view.materialized))
        return or_(pred, road_ok), binds + 4
    return pred, binds


def _can_use_recursive_cte(
    site: Site,
    request: GraphRequest,
    roots: Sequence[WalkNode],
    view: Visibility | None,
) -> bool:
    """Whether *request* qualifies for single-statement recursive CTE traversal."""
    if site.profile.name not in _CTE_DIALECTS or site.profile.range_source is None:
        return False
    if request.depth is None or request.depth < 1 or request.depth > _CTE_MAX_DEPTH:
        return False
    if request.method == "meet":
        if len(roots) < 2 or len(roots) > _CTE_MEET_MAX_SEEDS:
            return False
    elif not (1 <= len(roots) <= _CTE_MAX_SEEDS):
        return False
    if view is None or view.rights.whole:
        view_binds = 0
    elif view.materialized is not None:
        view_binds = 18 + 25 * len(view.rights.owner_road_pieces())
    else:
        _, view_binds = _cte_view_filter(site, view)
    type_binds = (len(request.edge_types) or 1) + len(request.edge_types_not)
    if site.profile.name == "postgresql":
        type_copies = 7 if request.method == "meet" else (5 if len(request.directions) == 2 else 3)
    else:
        type_copies = 4 if request.method == "meet" else 3
    seed_binds = 3 * len(roots) if request.method == "meet" and len(roots) == 2 else len(roots)
    view_copies = 2 if request.method == "meet" else 1
    return seed_binds + view_copies * view_binds + type_copies * type_binds + _CTE_FIXED_BINDS <= site.membership_budget


def _cte_row_cap(request: GraphRequest) -> int:
    """Upper bound on ``(entry_id, depth)`` rows emitted by the recursive CTE before iterative fallback."""
    if request.limit is None or request.depth is None or request.method == "meet":
        return _CTE_ROW_CAP
    return min(_CTE_ROW_CAP, max(2_048, (request.limit + 1) * (request.depth + 1) * 4))


def _cte_entry_columns(site: Site, request: GraphRequest) -> tuple[Column[Any], ...]:
    entry = site.tables.entry
    fields = sorted((request.fetched - BODY_FIELDS - DERIVED_FIELDS) | RIGHTS_FIELDS)
    return (entry.c.entry_id, *(entry.c[name] for name in fields))


def _null_for(col: Column[Any]) -> ColumnElement[Any]:
    # Cast NULL to plain String for BytewiseString so Postgres UNION ALL avoids collation-in-CAST syntax issues.
    col_type = String() if isinstance(col.type, BytewiseString) else col.type
    return sa_cast(null(), col_type).label(col.name)


def _cte_adj_step(
    site: Site,
    request: GraphRequest,
    source_rel: FromClause,
    near_col: ColumnElement[Any],
    *,
    alias_name: str,
) -> tuple[FromClause, ColumnElement[Any], list[ColumnElement[bool]]]:
    """Join *source_rel* across ``vfs_edges`` to ``vfs_entries`` in *request*'s directions using covering seeks."""
    edges, entry = site.tables.edges, site.tables.entry
    if len(request.directions) == 1:
        near_edge, far_edge = _endpoints(site, request.directions[0])
        join_clause: FromClause = pinned_join(source_rel, edges, near_edge == near_col, site.profile)
        join_clause = pinned_join(join_clause, entry, entry.c.entry_id == far_edge, site.profile)
        return join_clause, far_edge, type_filter(site, request)
    if site.profile.name == "postgresql":
        fwd = select(edges.c.target_id.label("far_id")).where(
            edges.c.source_id == near_col, *type_filter(site, request)
        )
        rev = select(edges.c.source_id.label("far_id")).where(
            edges.c.target_id == near_col, *type_filter(site, request)
        )
        adj = union_all(fwd, rev).subquery(alias_name).lateral(alias_name)
        join_clause = source_rel.join(adj, true()).join(entry, entry.c.entry_id == adj.c.far_id)
        return join_clause, adj.c.far_id, []
    far_col: ColumnElement[Any] = case((edges.c.source_id == near_col, edges.c.target_id), else_=edges.c.source_id)
    join_clause = pinned_join(
        source_rel,
        edges,
        or_(edges.c.source_id == near_col, edges.c.target_id == near_col),
        site.profile,
    )
    join_clause = pinned_join(join_clause, entry, entry.c.entry_id == far_col, site.profile)
    return join_clause, far_col, type_filter(site, request)


def _cte_road_leg(
    site: Site,
    request: GraphRequest,
    reached: FromClause,
    edge_cols: tuple[Column[Any], ...],
    entry_cols: tuple[Column[Any], ...],
    max_depth: ColumnElement[int],
    *,
    include_boundary: bool,
) -> Select[Any]:
    """Auxiliary leg emitting adjacent live hidden directories with ``depth = -(r.depth + 1)``."""
    edges, entry = site.tables.edges, site.tables.entry
    rx = reached.alias("vfs_tr_rx")
    depth_cond = reached.c.depth <= max_depth if include_boundary else reached.c.depth < max_depth
    if len(request.directions) == 1:
        near_edge, far_edge = _endpoints(site, request.directions[0])
        road_join: FromClause = pinned_join(reached, edges, near_edge == reached.c.entry_id, site.profile)
        road_join = pinned_join(road_join, entry, entry.c.entry_id == far_edge, site.profile)
        not_reached = ~exists(select(literal(1)).where(rx.c.entry_id == far_edge))
        return (
            select((-(reached.c.depth + 1)).label("depth"), *edge_cols, *entry_cols)
            .select_from(road_join)
            .where(
                depth_cond,
                *type_filter(site, request),
                not_reached,
                entry.c.kind == "directory",
                *liveness_filters(entry, site.profile, include_meta=False),
            )
        )
    if site.profile.name == "postgresql":
        fwd = select(*edge_cols, edges.c.target_id.label("far_id")).where(
            edges.c.source_id == reached.c.entry_id, *type_filter(site, request)
        )
        rev = select(*edge_cols, edges.c.source_id.label("far_id")).where(
            edges.c.target_id == reached.c.entry_id, *type_filter(site, request)
        )
        adj = union_all(fwd, rev).subquery("vfs_tr_road_adj").lateral("vfs_tr_road_adj")
        adj_edges = (adj.c.source_id, adj.c.target_id, adj.c.edge_type, adj.c.weight, adj.c.distance)
        road_join = reached.join(adj, true()).join(entry, entry.c.entry_id == adj.c.far_id)
        not_reached = ~exists(select(literal(1)).where(rx.c.entry_id == adj.c.far_id))
        return (
            select((-(reached.c.depth + 1)).label("depth"), *adj_edges, *entry_cols)
            .select_from(road_join)
            .where(
                depth_cond,
                not_reached,
                entry.c.kind == "directory",
                *liveness_filters(entry, site.profile, include_meta=False),
            )
        )
    far_col: ColumnElement[Any] = case(
        (edges.c.source_id == reached.c.entry_id, edges.c.target_id), else_=edges.c.source_id
    )
    road_join = pinned_join(
        reached,
        edges,
        or_(edges.c.source_id == reached.c.entry_id, edges.c.target_id == reached.c.entry_id),
        site.profile,
    )
    road_join = pinned_join(road_join, entry, entry.c.entry_id == far_col, site.profile)
    not_reached = ~exists(select(literal(1)).where(rx.c.entry_id == far_col))
    return (
        select((-(reached.c.depth + 1)).label("depth"), *edge_cols, *entry_cols)
        .select_from(road_join)
        .where(
            depth_cond,
            *type_filter(site, request),
            not_reached,
            entry.c.kind == "directory",
            *liveness_filters(entry, site.profile, include_meta=False),
        )
    )


def _cte_output_legs(
    site: Site,
    request: GraphRequest,
    reached: FromClause,
    bounded: FromClause,
    max_depth: ColumnElement[int],
    row_cap: ColumnElement[int],
    view: Visibility | None,
    *,
    include_boundary_road: bool,
) -> tuple[list[Select[Any]], tuple[ColumnElement[Any], ...], tuple[ColumnElement[Any], ...]]:
    """Build the node, induced-edge, optional hidden-directory, and overflow sentinel legs."""
    edges, entry = site.tables.edges, site.tables.entry
    edge_cols = (edges.c.source_id, edges.c.target_id, edges.c.edge_type, edges.c.weight, edges.c.distance)
    entry_cols = _cte_entry_columns(site, request)
    null_edges = tuple(_null_for(col) for col in edge_cols)
    null_entries = tuple(_null_for(col) for col in entry_cols)
    node_leg = (
        select(reached.c.depth.label("depth"), *null_edges, *entry_cols)
        .select_from(pinned_join(reached, entry, entry.c.entry_id == reached.c.entry_id, site.profile))
        .where(reached.c.depth >= 1)
    )
    r1, r2 = reached.alias("vfs_tr_r1"), reached.alias("vfs_tr_r2")
    edge_join: FromClause = pinned_join(r1, edges, edges.c.source_id == r1.c.entry_id, site.profile)
    edge_join = pinned_join(edge_join, r2, r2.c.entry_id == edges.c.target_id, site.profile)
    edge_leg = (
        select(sa_cast(null(), Integer).label("depth"), *edge_cols, *null_entries)
        .select_from(edge_join)
        .where(*type_filter(site, request))
    )
    legs: list[Select[Any]] = [node_leg, edge_leg]
    if view is not None and not view.rights.whole and view.derives_road:
        legs.append(
            _cte_road_leg(
                site,
                request,
                reached,
                edge_cols,
                entry_cols,
                max_depth,
                include_boundary=include_boundary_road,
            )
        )
    overflow_leg = select(literal(0, Integer).label("depth"), *null_edges, *null_entries).where(
        select(func.count()).select_from(bounded).scalar_subquery() >= row_cap
    )
    legs.append(overflow_leg)
    return legs, null_edges, null_entries


def _build_cte_frontier_statement(
    site: Site,
    request: GraphRequest,
    root_pred: ColumnElement[bool],
    view: Visibility | None,
    max_depth: ColumnElement[int],
    row_cap: ColumnElement[int],
) -> CompoundSelect[Any]:
    entry = site.tables.entry
    view_pred, _ = _cte_view_filter(site, view)
    base = select(entry.c.entry_id.label("entry_id"), literal(0, Integer).label("depth")).where(root_pred)
    walk_cte = base.cte("vfs_tr_walk", recursive=True)
    step_join, _, step_where = _cte_adj_step(site, request, walk_cte, walk_cte.c.entry_id, alias_name="vfs_tr_adj")
    step_filters: list[ColumnElement[bool]] = [
        walk_cte.c.depth < max_depth,
        *step_where,
        *liveness_filters(entry, site.profile, include_meta=False),
    ]
    if view_pred is not None:
        step_filters.append(view_pred)
    step = (
        select(entry.c.entry_id.label("entry_id"), (walk_cte.c.depth + 1).label("depth"))
        .select_from(step_join)
        .where(*step_filters)
    )
    walk_cte = walk_cte.union(step)
    bounded = select(walk_cte.c.entry_id, walk_cte.c.depth).limit(row_cap).cte("vfs_tr_bounded")
    reached = (
        select(bounded.c.entry_id.label("entry_id"), func.min(bounded.c.depth).label("depth"))
        .group_by(bounded.c.entry_id)
        .cte("vfs_tr_reached")
    )
    legs, _, _ = _cte_output_legs(
        site, request, reached, bounded, max_depth, row_cap, view, include_boundary_road=False
    )
    return union_all(*legs)


def cte_frontier_statement(
    site: Site,
    request: GraphRequest,
    root_ids: Sequence[str],
    view: Visibility | None,
    row_cap: int,
) -> CompoundSelect[Any]:
    """Single ``WITH RECURSIVE`` statement for bounded ``outbound``, ``inbound``, or ``neighborhood`` walks."""
    assert request.depth is not None
    root_pred = membership(site.tables.entry.c.entry_id, root_ids, site.profile)
    return _build_cte_frontier_statement(
        site, request, root_pred, view, literal(request.depth, Integer), literal(row_cap, Integer)
    )


def _build_cte_meet_statement(
    site: Site,
    request: GraphRequest,
    root_pred: ColumnElement[bool],
    seed0: Any,
    view: Visibility | None,
    max_depth: ColumnElement[int],
    row_cap: ColumnElement[int],
    rad_marker: ColumnElement[int],
) -> CompoundSelect[Any]:
    entry = site.tables.entry
    view_pred, _ = _cte_view_filter(site, view)
    if seed0 is not None:
        seed_case = case((entry.c.entry_id == seed0, literal(0, Integer)), else_=literal(1, Integer))
        base = select(
            entry.c.entry_id.label("entry_id"),
            seed_case.label("seed_idx"),
            literal(0, Integer).label("depth"),
        ).where(root_pred)
        walk_cte = base.cte("vfs_tr_mwalk", recursive=True)
        step_join, _, step_where = _cte_adj_step(site, request, walk_cte, walk_cte.c.entry_id, alias_name="vfs_tr_adj")
        step_filters: list[ColumnElement[bool]] = [
            walk_cte.c.depth < max_depth,
            *step_where,
            *liveness_filters(entry, site.profile, include_meta=False),
        ]
        if view_pred is not None:
            step_filters.append(view_pred)
        step = (
            select(
                entry.c.entry_id.label("entry_id"),
                walk_cte.c.seed_idx.label("seed_idx"),
                (walk_cte.c.depth + 1).label("depth"),
            )
            .select_from(step_join)
            .where(*step_filters)
        )
        walk_cte = walk_cte.union(step)
        bounded = (
            select(walk_cte.c.entry_id, walk_cte.c.seed_idx, walk_cte.c.depth).limit(row_cap).cte("vfs_tr_mbounded")
        )
        dist = (
            select(
                bounded.c.entry_id.label("entry_id"),
                bounded.c.seed_idx.label("seed_idx"),
                func.min(bounded.c.depth).label("depth"),
            )
            .group_by(bounded.c.entry_id, bounded.c.seed_idx)
            .cte("vfs_tr_mdist")
        )
        d0, d1 = dist.alias("vfs_tr_d0"), dist.alias("vfs_tr_d1")
        cut = select(
            func.coalesce(
                select(func.min((d0.c.depth + d1.c.depth + 1) // 2))
                .select_from(d0.join(d1, d0.c.entry_id == d1.c.entry_id))
                .where(d0.c.seed_idx == 0, d1.c.seed_idx == 1)
                .scalar_subquery(),
                max_depth,
            ).label("stop_depth")
        ).cte("vfs_tr_mcut")
        all_reached = (
            select(dist.c.entry_id.label("entry_id"), func.min(dist.c.depth).label("depth"))
            .group_by(dist.c.entry_id)
            .cte("vfs_tr_mall")
        )
        reached = (
            select(all_reached.c.entry_id.label("entry_id"), all_reached.c.depth.label("depth"))
            .where(all_reached.c.depth <= select(cut.c.stop_depth).scalar_subquery())
            .cte("vfs_tr_mreached")
        )
    else:
        base = select(entry.c.entry_id.label("entry_id"), literal(0, Integer).label("depth")).where(root_pred)
        walk_cte = base.cte("vfs_tr_mwalk", recursive=True)
        step_join, _, step_where = _cte_adj_step(site, request, walk_cte, walk_cte.c.entry_id, alias_name="vfs_tr_adj")
        step_filters = [
            walk_cte.c.depth < max_depth,
            *step_where,
            *liveness_filters(entry, site.profile, include_meta=False),
        ]
        if view_pred is not None:
            step_filters.append(view_pred)
        step = (
            select(entry.c.entry_id.label("entry_id"), (walk_cte.c.depth + 1).label("depth"))
            .select_from(step_join)
            .where(*step_filters)
        )
        walk_cte = walk_cte.union(step)
        bounded = select(walk_cte.c.entry_id, walk_cte.c.depth).limit(row_cap).cte("vfs_tr_mbounded")
        reached = (
            select(bounded.c.entry_id.label("entry_id"), func.min(bounded.c.depth).label("depth"))
            .group_by(bounded.c.entry_id)
            .cte("vfs_tr_mreached")
        )
    legs, null_edges, null_entries = _cte_output_legs(
        site, request, reached, bounded, max_depth, row_cap, view, include_boundary_road=True
    )
    rx = reached.alias("vfs_tr_rcheck")
    rad_join, rad_far, rad_where = _cte_adj_step(site, request, reached, reached.c.entry_id, alias_name="vfs_tr_radj")
    rad_filters: list[ColumnElement[bool]] = [
        reached.c.depth == max_depth,
        *rad_where,
        ~exists(select(literal(1)).where(rx.c.entry_id == rad_far)),
        *liveness_filters(entry, site.profile, include_meta=False),
    ]
    if view_pred is not None:
        rad_filters.append(view_pred)
    radius_leg = select(rad_marker.label("depth"), *null_edges, *null_entries).where(
        exists(select(literal(1)).select_from(rad_join).where(*rad_filters))
    )
    legs.append(radius_leg)
    return union_all(*legs)


def cte_meet_statement(
    site: Site,
    request: GraphRequest,
    root_ids: Sequence[str],
    view: Visibility | None,
    row_cap: int,
) -> CompoundSelect[Any]:
    """Single ``WITH RECURSIVE`` statement for bounded multi-seed ``meet`` walks."""
    assert request.depth is not None
    root_pred = membership(site.tables.entry.c.entry_id, root_ids, site.profile)
    seed0 = root_ids[0] if len(root_ids) == 2 else None
    return _build_cte_meet_statement(
        site,
        request,
        root_pred,
        seed0,
        view,
        literal(request.depth, Integer),
        literal(row_cap, Integer),
        literal(-(request.depth + 2), Integer),
    )


def _cached_cte_exec(
    site: Site,
    request: GraphRequest,
    root_ids: Sequence[str],
    view: Visibility | None,
    row_cap: int,
) -> tuple[CompoundSelect[Any], dict[str, object] | None]:
    """Return a cached parameterized CTE statement + bind dict for 1-2 seed calls, else build directly."""
    assert request.depth is not None
    if len(root_ids) > 2:
        stmt = (
            cte_meet_statement(site, request, root_ids, view, row_cap)
            if request.method == "meet"
            else cte_frontier_statement(site, request, root_ids, view, row_cap)
        )
        return stmt, None
    fields = tuple(sorted((request.fetched - BODY_FIELDS - DERIVED_FIELDS) | RIGHTS_FIELDS))
    view_key = None if (view is None or view.rights.whole) else (view.rights, view.derives_road, view.materialized)
    key = (
        site.profile.name,
        request.method,
        len(root_ids),
        fields,
        request.edge_types,
        request.edge_types_not,
        view_key,
    )
    bucket: dict[tuple[Any, ...], CompoundSelect[Any]] = site.tables.entry.info.setdefault(_CTE_STMT_CACHE_KEY, {})
    stmt = bucket.get(key)
    if stmt is None:
        id_type = site.tables.entry.c.entry_id.type
        bp_r0 = bindparam("tr_r0", type_=id_type)
        if len(root_ids) == 1:
            root_pred: ColumnElement[bool] = site.tables.entry.c.entry_id == bp_r0
        else:
            bp_r1 = bindparam("tr_r1", type_=id_type)
            root_pred = site.tables.entry.c.entry_id.in_([bp_r0, bp_r1])
        bp_depth = bindparam("tr_max_depth", type_=Integer)
        bp_cap = bindparam("tr_row_cap", type_=Integer)
        if request.method == "meet":
            bp_rad = bindparam("tr_rad_marker", type_=Integer)
            stmt = _build_cte_meet_statement(site, request, root_pred, bp_r0, view, bp_depth, bp_cap, bp_rad)
        else:
            stmt = _build_cte_frontier_statement(site, request, root_pred, view, bp_depth, bp_cap)
        while len(bucket) >= _CTE_STMT_CACHE_MAX:
            bucket.pop(next(iter(bucket)))
        bucket[key] = stmt
    params: dict[str, object] = {"tr_r0": root_ids[0], "tr_max_depth": request.depth, "tr_row_cap": row_cap}
    if len(root_ids) == 2:
        params["tr_r1"] = root_ids[1]
    if request.method == "meet":
        params["tr_rad_marker"] = -(request.depth + 2)
    return stmt, params


def _build_frontier_walk(
    roots: Sequence[WalkNode],
    reached_nodes: dict[str, WalkNode],
    all_edges: dict[tuple[str, str, str], WalkEdge],
    expanded_ids: set[str],
    request: GraphRequest,
    *,
    max_level: int | None = None,
    walled: bool = False,
) -> Walk:
    """Replay level-by-level truncation so ``limit``, ``depth_reached``, and ``more`` match ``frontier_walk``."""
    assert request.depth is not None
    walk = Walk({root.entry_id: root for root in roots})
    by_depth: dict[int, list[WalkNode]] = {}
    for node in reached_nodes.values():
        if node.depth >= 1:
            by_depth.setdefault(node.depth, []).append(node)
    upper = request.depth if max_level is None else min(max_level, request.depth)
    for level in range(1, upper + 1):
        at_level = by_depth.get(level)
        if not at_level:
            break
        for node in at_level:
            walk.nodes[node.entry_id] = node
        walk.depth_reached = level
        if request.limit is not None and len(walk.nodes) >= request.limit:
            walk.more = level < request.depth
            break
    kept_ids = set(walk.nodes)
    for edge in all_edges.values():
        if edge.source_id in kept_ids and edge.target_id in kept_ids:
            walk.see(edge)
    walk.expanded = expanded_ids & kept_ids
    if walled:
        walk.more = True
        walk.walled = True
    return walk


async def _cte_frontier_walk(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    roots: Sequence[WalkNode],
    view: Visibility | None,
    *,
    deadline: Deadline | None = None,
) -> Walk:
    """Single-query recursive CTE walk for ``outbound``, ``inbound``, and ``neighborhood``."""
    assert request.depth is not None
    if deadline is not None and deadline.expired():
        return Walk({root.entry_id: root for root in roots}, more=True, walled=True)
    row_cap = _cte_row_cap(request)
    stmt, params = _cached_cte_exec(site, request, [root.entry_id for root in roots], view, row_cap)
    mappings = list((await session.execute(stmt, params)).mappings())
    if deadline is not None and deadline.expired():
        return Walk({root.entry_id: root for root in roots}, more=True, walled=True)
    reached_nodes: dict[str, WalkNode] = {root.entry_id: root for root in roots}
    all_edges: dict[tuple[str, str, str], WalkEdge] = {}
    road_candidates: dict[str, tuple[RowMapping, int, list[WalkEdge]]] = {}
    for mapping in mappings:
        depth = mapping["depth"]
        if depth is None:
            edge = _edge_of(mapping)
            all_edges.setdefault(edge.key, edge)
        elif depth == 0:
            return await frontier_walk(session, site, request, roots, view, deadline=deadline)
        elif depth > 0:
            assert (
                view is None
                or view.holds(mapping, "list")
                or (view.materialized is not None and mapping["kind"] == "directory")
            )
            reached_nodes[mapping["entry_id"]] = _node_of(mapping, view, depth)
        else:
            road_depth = -depth
            entry_id = mapping["entry_id"]
            edge = _edge_of(mapping)
            prev = road_candidates.get(entry_id)
            if prev is None:
                road_candidates[entry_id] = (mapping, road_depth, [edge])
            else:
                prev[2].append(edge)
                road_candidates[entry_id] = (mapping, min(prev[1], road_depth), prev[2])
    expanded_ids: set[str] = set(reached_nodes)
    if road_candidates and view is not None:
        if deadline is not None and deadline.expired():
            return _build_frontier_walk(
                roots, reached_nodes, all_edges, expanded_ids, request, max_level=0, walled=True
            )
        road_paths = await view.road(session, {cand[0]["path"] for cand in road_candidates.values()})
        if deadline is not None and deadline.expired():
            return _build_frontier_walk(
                roots, reached_nodes, all_edges, expanded_ids, request, max_level=0, walled=True
            )
        if road_paths:
            # Boundary CTE nodes were not expanded against newly admitted road nodes; leave them for induced_edges.
            expanded_ids = {eid for eid, node in reached_nodes.items() if node.depth < request.depth}
        pending_by_depth: dict[int, set[str]] = {}
        for entry_id, (mapping, road_depth, road_edges) in road_candidates.items():
            if mapping["path"] not in road_paths:
                continue
            reached_nodes[entry_id] = _bare_node(mapping, road_depth)
            for edge in road_edges:
                all_edges.setdefault(edge.key, edge)
            if road_depth < request.depth:
                pending_by_depth.setdefault(road_depth, set()).add(entry_id)
        for level in range(1, request.depth):
            if (
                request.limit is not None
                and sum(1 for n in reached_nodes.values() if n.depth <= level) >= request.limit
            ):
                break
            frontier = sorted(pending_by_depth.pop(level, ()))
            if not frontier:
                continue
            if deadline is not None and deadline.expired():
                return _build_frontier_walk(
                    roots, reached_nodes, all_edges, expanded_ids, request, max_level=level, walled=True
                )
            hop_rows = await hop(session, site, request, frontier, view, deadline=deadline)
            if deadline is not None and deadline.expired():
                return _build_frontier_walk(
                    roots, reached_nodes, all_edges, expanded_ids, request, max_level=level, walled=True
                )
            expanded_ids.update(frontier)
            for hrow in hop_rows:
                all_edges.setdefault(hrow.edge.key, hrow.edge)
                far_id = hrow.far.entry_id
                existing = reached_nodes.get(far_id)
                if existing is None or level + 1 < existing.depth:
                    reached_nodes[far_id] = hrow.far._replace(depth=level + 1)
                    if level + 1 < request.depth:
                        pending_by_depth.setdefault(level + 1, set()).add(far_id)
    return _build_frontier_walk(roots, reached_nodes, all_edges, expanded_ids, request)


async def _cte_meet_walk(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    roots: Sequence[WalkNode],
    view: Visibility | None,
    *,
    deadline: Deadline | None = None,
) -> tuple[Walk, dict[tuple[str, str, str], WalkEdge] | None]:
    """Single-query recursive CTE walk for bounded ``meet``, replaying exact ownership and bridges."""
    assert request.depth is not None
    if deadline is not None and deadline.expired():
        return Walk({root.entry_id: root for root in roots}, more=True, components=len(roots), walled=True), None
    row_cap = _cte_row_cap(request)
    stmt, params = _cached_cte_exec(site, request, [root.entry_id for root in roots], view, row_cap)
    mappings = list((await session.execute(stmt, params)).mappings())
    if deadline is not None and deadline.expired():
        return Walk({root.entry_id: root for root in roots}, more=True, components=len(roots), walled=True), None
    reached_nodes: dict[str, WalkNode] = {root.entry_id: root for root in roots}
    all_edges: dict[tuple[str, str, str], WalkEdge] = {}
    road_paths_to_check: set[str] = set()
    cte_radius_spent = False
    radius_marker = -(request.depth + 2)
    for mapping in mappings:
        depth = mapping["depth"]
        if depth is None:
            edge = _edge_of(mapping)
            all_edges.setdefault(edge.key, edge)
        elif depth == 0:
            return await meet_walk(session, site, request, roots, view, deadline=deadline), None
        elif depth > 0:
            assert (
                view is None
                or view.holds(mapping, "list")
                or (view.materialized is not None and mapping["kind"] == "directory")
            )
            reached_nodes[mapping["entry_id"]] = _node_of(mapping, view, depth)
        elif depth == radius_marker:
            cte_radius_spent = True
        else:
            road_paths_to_check.add(mapping["path"])
    if road_paths_to_check and view is not None:
        if deadline is not None and deadline.expired():
            return Walk({root.entry_id: root for root in roots}, more=True, components=len(roots), walled=True), None
        if await view.road(session, road_paths_to_check):
            return await meet_walk(session, site, request, roots, view, deadline=deadline), None
    incident: dict[str, list[tuple[str, WalkEdge]]] = {}
    for edge in all_edges.values():
        incident.setdefault(edge.source_id, []).append((edge.target_id, edge))
        incident.setdefault(edge.target_id, []).append((edge.source_id, edge))
    walk = Walk({root.entry_id: root for root in roots})
    owner = {root.entry_id: index for index, root in enumerate(roots)}
    parent: dict[str, tuple[str, WalkEdge]] = {}
    union = _UnionFind(len(roots))
    frontier = [root.entry_id for root in roots]
    level = 0
    while frontier and union.components > 1:
        boundary = level >= request.depth
        rows = [
            HopRow(near_id, reached_nodes[far_id], edge)
            for near_id in frontier
            for far_id, edge in incident.get(near_id, ())
            if far_id in reached_nodes
        ]
        walk.expanded.update(frontier)
        new = _step_meet_level(walk, owner, parent, union, rows, level, boundary)
        if boundary and cte_radius_spent:
            walk.radius_spent = True
        level += 1
        if new:
            walk.depth_reached = level
        if boundary:
            break
        frontier = new
    walk.components = union.components
    walk.parent = parent
    return walk, all_edges


def prune(walk: Walk, roots: Sequence[WalkNode], *, minimal: bool, deadline: Deadline | None = None) -> set[str]:
    """The kept ids of a meeting: seeds plus bridge paths, leaves stripped; *minimal* drops non-articulation nodes."""
    seeds = {root.entry_id for root in roots}
    kept = set(seeds)
    for bridge in walk.bridges:
        for end in (bridge.source_id, bridge.target_id):
            node = end
            while node not in seeds:
                kept.add(node)
                node = walk.parent[node][0]
    kept = _strip_leaves(walk, kept, seeds)
    while minimal:
        if deadline is not None and deadline.expired():
            walk.walled = True
            break
        adjacency = _adjacency(walk, kept)
        cut_points = _articulation_points(kept, adjacency)
        removable = sorted(
            (walk.nodes[node].path, node) for node in kept if node not in seeds and node not in cut_points
        )
        if not removable:
            break
        kept.discard(removable[0][1])
        kept = _strip_leaves(walk, kept, seeds)
    return kept


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------


async def induced_edges(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    unexpanded: Sequence[str],
    kept: set[str],
    *,
    deadline: Deadline | None = None,
) -> tuple[list[WalkEdge], bool]:
    """The selected edges of the kept nodes the walk never expanded, their far endpoint judged against *kept*.

    One membership list per statement, no join: both endpoints are kept
    nodes, already live and already admitted, so nothing else is needed.
    Stops early and signals ``True`` when *deadline* expires between chunks.
    """
    edges = site.tables.edges
    found: list[WalkEdge] = []
    for direction in request.directions:
        near, _far = _endpoints(site, direction)
        for chunk in chunked(sorted(unexpanded), frontier_budget(site, request)):
            if deadline is not None and deadline.expired():
                return found, True
            stmt = select(
                edges.c.source_id, edges.c.target_id, edges.c.edge_type, edges.c.weight, edges.c.distance
            ).where(membership(near, chunk, site.profile), *type_filter(site, request))
            for mapping in (await session.execute(stmt)).mappings():
                edge = _edge_of(mapping)
                if edge.source_id in kept and edge.target_id in kept:
                    found.append(edge)
    return found, False


async def observe(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    walk: Walk,
    roots: Sequence[WalkNode],
    *,
    deadline: Deadline | None = None,
) -> Graph:
    """The nodes in ``(depth, path)`` order cut at ``limit``, every selected edge among them, and the records."""
    ordered = sorted(walk.nodes.values(), key=lambda node: (node.depth, node.path))
    cut = request.limit is not None and len(ordered) > request.limit
    shown = ordered[: request.limit] if cut else ordered
    kept = {node.entry_id for node in shown}
    unexpanded = [entry_id for entry_id in kept if entry_id not in walk.expanded]
    extra, edges_walled = await induced_edges(session, site, request, unexpanded, kept, deadline=deadline)
    if edges_walled:
        walk.walled = True
    for edge in extra:
        walk.see(edge)
    among = [edge for edge in walk.edges.values() if edge.source_id in kept and edge.target_id in kept]
    among.sort(key=lambda edge: (walk.nodes[edge.source_id].path, edge.edge_type, walk.nodes[edge.target_id].path))
    nodes = tuple(_node_row(node, request.fetched, site.mint) for node in shown)
    edges = tuple(_edge_row(edge, walk.nodes) for edge in among)
    errors: list[ResultError] = []
    if walk.walled:
        errors.append(
            wall_truncation("traverse reached the wall-time budget; lower depth or limit, or narrow edge_types")
        )
    elif cut or walk.more:
        errors.append(
            classified(
                ErrorKind.truncated,
                severity=Severity.warning,
                detail=f"traverse returned the nearest {len(shown)} of at least {len(walk.nodes)} nodes; raise limit",
                data={"limit": request.limit, "nodes_found": len(walk.nodes), "depth_reached": walk.depth_reached},
            )
        )
    if walk.components > 1:
        data: dict[str, object] = {"seeds": len(roots), "components": walk.components}
        if walk.radius_spent:
            data["depth"] = request.depth
        errors.append(
            classified(
                ErrorKind.not_found,
                severity=Severity.info,
                detail=f"no path joins every seed: {len(roots)} seeds in {walk.components} components",
                data=data,
            )
        )
    return Graph(ops=TRAVERSE_OPS, nodes=nodes, edges=edges, errors=errors)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _endpoints(site: Site, direction: Direction) -> tuple[Column[object], Column[object]]:
    """The ``(near, far)`` edge columns for *direction*: the arrow as stored, or reversed."""
    edges = site.tables.edges
    if direction == "outbound":
        return edges.c.source_id, edges.c.target_id
    return edges.c.target_id, edges.c.source_id


def _hop_row(mapping: RowMapping, direction: Direction, far: WalkNode) -> HopRow:
    near_id = mapping["source_id"] if direction == "outbound" else mapping["target_id"]
    return HopRow(near_id, far, _edge_of(mapping))


def _edge_of(mapping: RowMapping) -> WalkEdge:
    return WalkEdge(
        mapping["source_id"], mapping["target_id"], mapping["edge_type"], mapping["weight"], mapping["distance"]
    )


def _node_of(mapping: RowMapping, view: Visibility | None, depth: int) -> WalkNode:
    """The node a judged row describes: whole where the caller reads it, bare where it only holds ``list``."""
    if view is None or view.reads(mapping):
        return WalkNode(mapping["entry_id"], mapping["path"], mapping["kind"], depth, True, mapping)
    return _bare_node(mapping, depth)


def _bare_node(mapping: RowMapping, depth: int) -> WalkNode:
    return WalkNode(mapping["entry_id"], mapping["path"], mapping["kind"], depth, False, None)


async def _road_rows(
    session: AsyncSession,
    site: Site,
    request: GraphRequest,
    direction: Direction,
    chunk: Sequence[str],
    view: Visibility,
) -> list[HopRow]:
    """The road probe: the hidden directories one frontier chunk reaches, those on the road as bare nodes."""
    entry = site.tables.entry
    columns = [entry.c.entry_id, entry.c.path, entry.c.kind, *(entry.c[name] for name in sorted(RIGHTS_FIELDS))]
    stmt = hop_statement(site, request, direction, chunk, columns).where(entry.c.kind == "directory")
    hidden = [mapping for mapping in (await session.execute(stmt)).mappings() if not view.holds(mapping, "list")]
    if not hidden:
        return []
    road = await view.road(session, {mapping["path"] for mapping in hidden})
    return [_hop_row(mapping, direction, _bare_node(mapping, 0)) for mapping in hidden if mapping["path"] in road]


def _node_row(node: WalkNode, fetched: frozenset[str], mint: VidMint) -> Node:
    """The answer's node: bare where the caller only names it, and always at its depth."""
    if node.mapping is None:
        values: dict[str, Any] = {"path": Path._brand(node.path), "kind": node.kind, "populated": BARE_FIELDS}
    else:
        values = {name: node.mapping[name] for name in fetched - BODY_FIELDS - DERIVED_FIELDS}
        values["path"] = Path._brand(node.path)
        if "vid" in fetched:
            values["vid"] = vid_of(mint, node.mapping)
        values["populated"] = (fetched - BODY_FIELDS) | {"depth"}
    kind = values.get("kind")
    if kind is not None and kind not in CONTENT_KINDS:
        values["size_bytes"] = None
        values["executable"] = None
    values["depth"] = node.depth
    return Node.model_construct(_fields_set=set(values), **{**_NODE_DEFAULTS, **values})


def _edge_row(edge: WalkEdge, nodes: dict[str, WalkNode]) -> EdgeRow:
    """The answer's edge; it carries its measures only when the caller reads both endpoints."""
    source, target = nodes[edge.source_id], nodes[edge.target_id]
    measured = source.whole and target.whole
    source_path = Path._brand(source.path)
    return EdgeRow.model_construct(
        _fields_set=set(_EDGE_ROW_FIELDS),
        path=source_path,
        source=source_path,
        type=edge.edge_type,
        target=Path._brand(target.path),
        weight=edge.weight if measured else None,
        distance=edge.distance if measured else None,
    )


def _adjacency(walk: Walk, kept: set[str]) -> dict[str, set[str]]:
    """The undirected neighbours of every kept node, over the edges the walk saw among them."""
    adjacency: dict[str, set[str]] = {node: set() for node in kept}
    for edge in walk.edges.values():
        if edge.source_id in kept and edge.target_id in kept and edge.source_id != edge.target_id:
            adjacency[edge.source_id].add(edge.target_id)
            adjacency[edge.target_id].add(edge.source_id)
    return adjacency


def _strip_leaves(walk: Walk, kept: set[str], seeds: set[str]) -> set[str]:
    """Remove non-seed nodes with at most one kept neighbour, to a fixed point in linear time."""
    kept = set(kept)
    adjacency = _adjacency(walk, kept)
    queue = [node for node in kept if node not in seeds and len(adjacency[node]) <= 1]
    while queue:
        node = queue.pop()
        kept.remove(node)
        for neighbor in adjacency.pop(node):
            neighbors = adjacency[neighbor]
            neighbors.discard(node)
            if neighbor not in seeds and len(neighbors) == 1:
                queue.append(neighbor)
    return kept


def _articulation_points(nodes: set[str], adjacency: dict[str, set[str]]) -> set[str]:
    """The nodes whose removal disconnects the undirected graph — an iterative lowpoint search."""
    discovered: dict[str, int] = {}
    low: dict[str, int] = {}
    points: set[str] = set()
    clock = 0
    for root in sorted(nodes):
        if root in discovered:
            continue
        discovered[root] = low[root] = clock
        clock += 1
        root_children = 0
        stack: list[tuple[str, str | None, list[str]]] = [(root, None, sorted(adjacency[root]))]
        while stack:
            node, parent, pending = stack[-1]
            if pending:
                nxt = pending.pop()
                if nxt == parent:
                    continue
                if nxt in discovered:
                    low[node] = min(low[node], discovered[nxt])
                    continue
                discovered[nxt] = low[nxt] = clock
                clock += 1
                if node == root:
                    root_children += 1
                stack.append((nxt, node, sorted(adjacency[nxt])))
                continue
            stack.pop()
            if stack:
                above = stack[-1][0]
                low[above] = min(low[above], low[node])
                if above != root and low[node] >= discovered[above]:
                    points.add(above)
        if root_children > 1:
            points.add(root)
    return points


class _UnionFind:
    """Disjoint sets over the seed indexes; ``union`` reports whether it joined two components."""

    def __init__(self, count: int) -> None:
        self._parent = list(range(count))
        self.components = count

    def find(self, index: int) -> int:
        while self._parent[index] != index:
            self._parent[index] = self._parent[self._parent[index]]
            index = self._parent[index]
        return index

    def union(self, left: int, right: int) -> bool:
        a, b = self.find(left), self.find(right)
        if a == b:
            return False
        if b < a:
            a, b = b, a
        self._parent[b] = a
        self.components -= 1
        return True
