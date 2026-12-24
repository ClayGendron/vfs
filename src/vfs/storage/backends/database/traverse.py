"""The graph walk — a frontier walk over ``vfs_edges``, one chunked statement per hop, every row judged.

The application holds the frontier, the visited set and the stop
condition; each hop is one statement per chunk of the frontier that
selects the frontier's edges in the walk's direction from ``vfs_edges``,
joined to the entries table on the far endpoint in the dialect's pinned
join, carrying the liveness term and the type filter, filtered by the
caller's row-level visibility predicate at ``list`` and judged row by
row before the far node joins the frontier. A node the caller may read
comes back whole; one it may only name comes back bare, and an edge
touching it carries its type and no measure. Under a partial named view
the row predicate also admits hidden directories in the same hop query
so directories on the road to a nameable row are checked in one batched
road probe per hop (the generic floor without a range source falls back
to the clause fan and a separate directories-only probe per chunk).

``inbound``, ``outbound`` and ``neighborhood`` are the same loop in
different directions. ``meet`` is the multi-source form: every node is
owned by the seed that reached it first (ties by seed input order), an
edge between differently owned nodes is a meeting, union-find joins the
components as meetings are accepted, and the walk stops when every seed
shares one component; the kept set is the bridge paths traced back to
their seeds, stripped of undirected leaves and, with ``minimal``, of
every non-articulation node.

Round trips grow with the depth reached: a walk of depth *d* issues the
seed fetch, at most *d* hops of one statement per frontier chunk (a walk
that follows both directions sends them as the two arms of one
``UNION ALL``; the generic floor keeps one per direction, one per clause
plus a road probe), and one induced-edge fetch over the returned nodes
the walk never expanded: one statement for the edges its hops did not
see where the nodes shown bind in one membership budget, one per
direction per chunk past it. The recursive statement that would fold the hops
into one is exponential on the engines that refuse ``UNION`` in a
recursive member and cannot stop early; it is the recorded acceleration
for the others, not the shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from pydantic_core import PydanticUndefined
from sqlalchemy import or_, select, union_all

from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.models import CONTENT_KINDS, EdgeRow, Node
from vfs.models.edge import RESERVED_EDGE_TYPE
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool, wall_truncation
from vfs.paths import METADATA_ROOT, Path, is_trash_path
from vfs.results import ErrorKind, Graph, ResultError, Severity, classified, refused
from vfs.storage.backends.database.descent import descendant_filter, rows_by_path, tombstone_side
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.ranges import pinned_join
from vfs.storage.backends.database.reads import BODY_FIELDS, DERIVED_FIELDS, LIST_FIELDS, vid_of
from vfs.storage.backends.database.rights import RIGHTS_FIELDS

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from sqlalchemy import Column
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql import ColumnElement, CompoundSelect, Select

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

# Why a seed at the meta root itself or in the trash view starts no walk.
SEED_DETAIL: Final = "traverse seeds must be live paths, never the meta root /.vfs or the trash view beneath it"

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
        classified(ErrorKind.invalid, seed, detail=SEED_DETAIL)
        for seed in seeds
        if seed == METADATA_ROOT or is_trash_path(seed)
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
        walk = await meet_walk(session, site, request, roots, view, deadline=deadline)
        if request.minimal or len(walk.nodes) >= MEASURE_OFFLOAD_ITEMS:
            kept = await call_offloaded(
                offload_pool(), lambda: prune(walk, roots, minimal=request.minimal, deadline=deadline)
            )
        else:
            kept = prune(walk, roots, minimal=request.minimal, deadline=deadline)
        walk.edges = {
            key: edge for key, edge in walk.edges.items() if edge.source_id in kept and edge.target_id in kept
        }
        walk.nodes = {entry_id: node for entry_id, node in walk.nodes.items() if entry_id in kept}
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


def frontier_budget(site: Site, request: GraphRequest, *, extra_binds: int = 0, arms: int = 1) -> int:
    """Frontier ids per hop statement: each arm's share of the membership budget net of its type lists and predicate."""
    share = site.membership_budget // arms
    return max(1, share - len(request.edge_types) - len(request.edge_types_not) - extra_binds)


def arms_together(site: Site, request: GraphRequest, *, extra_binds: int = 0) -> int:
    """The directions one hop statement carries: both where the view folds into one predicate and both arms fit.

    The generic floor without a range source fans the view into clauses,
    so it keeps one statement per direction; so does a type list too long
    to bind twice.
    """
    arms = len(request.directions)
    if arms == 1 or site.profile.range_source is None:
        return 1
    room = site.membership_budget // arms - len(request.edge_types) - len(request.edge_types_not) - extra_binds
    return arms if room >= 1 else 1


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
    """The edges leaving one frontier *chunk* in *direction*, joined to their live far endpoint in the pinned join.

    A far endpoint beneath the meta root is reached by an authored edge
    and never by an ``fs`` edge, and the meta root itself never: an ``fs``
    walk keeps out of ``/.vfs`` as every scan does, and an edge the
    kernel made to a tool's anchor is followed as any edge is.
    """
    edges, entry = site.tables.edges, site.tables.entry
    near, far = _endpoints(site, direction)
    return (
        select(edges.c.source_id, edges.c.target_id, edges.c.edge_type, edges.c.weight, edges.c.distance, *columns)
        .select_from(pinned_join(edges, entry, entry.c.entry_id == far, site.profile))
        .where(
            membership(near, chunk, site.profile),
            tombstone_side(entry, trashed=False),
            entry.c.path != METADATA_ROOT,
            or_(edges.c.edge_type != RESERVED_EDGE_TYPE, ~descendant_filter(entry, METADATA_ROOT, site.profile)),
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
    partial named view) and every row passes ``holds`` at ``list``. Both
    directions of a frontier chunk go as one statement; a level sends one
    per chunk, then one batched road probe if a hidden directory reached
    must be confirmed. Dialects without a range source fall back to one
    statement per direction, the clause fan and the separate
    directories-only probe.
    """
    entry = site.tables.entry
    fields = sorted((request.fetched - BODY_FIELDS - DERIVED_FIELDS) | RIGHTS_FIELDS)
    columns: list[ColumnElement[object]] = [entry.c.entry_id, *(entry.c[name] for name in fields)]
    extra_binds = view.filter_binds(include_directories=True) if view is not None else 0
    arms = arms_together(site, request, extra_binds=extra_binds)
    chunk_size = frontier_budget(site, request, extra_binds=extra_binds, arms=arms)
    groups = [request.directions] if arms > 1 else [(direction,) for direction in request.directions]
    rows: list[HopRow] = []
    hidden_dirs: list[RowMapping] = []
    for directions in groups:
        for chunk in chunked(frontier, chunk_size):
            if deadline is not None and deadline.expired():
                return rows
            statements, road_folded = _hop_statements(site, request, directions, chunk, columns, view)
            for statement in statements:
                if deadline is not None and deadline.expired():
                    return rows
                for mapping in (await session.execute(statement)).mappings():
                    if view is None or view.holds(mapping, "list"):
                        rows.append(_hop_row(mapping, _node_of(mapping, view, 0)))
                    elif road_folded and view.derives_road and mapping["kind"] == "directory":
                        hidden_dirs.append(mapping)
            if not road_folded and view is not None and view.derives_road:
                if deadline is not None and deadline.expired():
                    return rows
                for direction in directions:
                    rows.extend(await _road_rows(session, site, request, direction, chunk, view))
    if hidden_dirs and view is not None:
        if deadline is not None and deadline.expired():
            return rows
        road = await view.road(session, {mapping["path"] for mapping in hidden_dirs})
        rows.extend(_hop_row(mapping, _bare_node(mapping, 0)) for mapping in hidden_dirs if mapping["path"] in road)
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
        new: list[str] = []
        claims = sorted(
            rows, key=lambda r: (owner[r.near_id], r.edge.edge_type, walk.nodes[r.near_id].path, r.far.path)
        )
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
        level += 1
        if new:
            walk.depth_reached = level
        if boundary:
            break
        frontier = new
    walk.components = union.components
    walk.parent = parent
    return walk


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
    """The selected edges among the kept nodes that the walk's hops did not see: those leaving an unexpanded node.

    No join: both endpoints are kept nodes, already live and already
    admitted. A walk that follows both directions saw every edge of the
    nodes it expanded, so only the edges among the unexpanded are left;
    one direction leaves the edges from the unexpanded to any kept node.
    Where both lists bind within one membership budget, the fetch is one
    statement that filters both endpoints in SQL, so its rows are edges
    the answer returns. Past that, as a walk with no limit can keep, it is
    one statement per direction per chunk of the unexpanded, the far
    endpoint judged against *kept* here. Stops early and signals ``True``
    when *deadline* expires between statements.
    """
    if not unexpanded:
        return [], False
    edges = site.tables.edges
    columns = (edges.c.source_id, edges.c.target_id, edges.c.edge_type, edges.c.weight, edges.c.distance)
    near_ids, profile = sorted(unexpanded), site.profile
    far_ids = near_ids if len(request.directions) > 1 else sorted(kept)
    types = len(request.edge_types) + len(request.edge_types_not)
    if types + len(near_ids) + len(far_ids) <= site.membership_budget:
        near, far = _endpoints(site, request.directions[0])
        terms = [membership(near, near_ids, profile), membership(far, far_ids, profile)]
        statements = [select(*columns).where(*terms, *type_filter(site, request))]
    else:
        statements = [
            select(*columns).where(
                membership(_endpoints(site, direction)[0], chunk, profile), *type_filter(site, request)
            )
            for direction in request.directions
            for chunk in chunked(near_ids, frontier_budget(site, request))
        ]
    found: list[WalkEdge] = []
    for statement in statements:
        if deadline is not None and deadline.expired():
            return found, True
        for mapping in (await session.execute(statement)).mappings():
            edge = _edge_of(mapping)
            # SQL filtered both ends on the single statement; on the chunked ones this judges
            # the far end, and holds only edges among kept nodes, however many rows arrive.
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


def _hop_statements(
    site: Site,
    request: GraphRequest,
    directions: Sequence[Direction],
    chunk: Sequence[str],
    columns: Sequence[ColumnElement[object]],
    view: Visibility | None,
) -> tuple[list[Select[Any] | CompoundSelect], bool]:
    """One chunk's hop over *directions*, each arm filtered by *view*; two arms go as one statement.

    A row names its arm without a column: the far node it joined is the
    edge's target on the outbound arm and its source on the inbound one.
    Returns the view's ``road_folded`` flag beside the statements; two arms
    are only ever asked of a view that folds into one predicate.
    """
    arms: list[Select[Any]] = []
    road_folded = True
    for direction in directions:
        stmt = hop_statement(site, request, direction, chunk, columns)
        statements, road_folded = (
            view.filter_rows(stmt, include_directories=True) if view is not None else ([stmt], True)
        )
        arms.extend(statements)
    return ([union_all(*arms)] if len(directions) > 1 else list(arms)), road_folded


def _hop_row(mapping: RowMapping, far: WalkNode) -> HopRow:
    """The hop row of *mapping*: its near end is the edge's other end from the far node it joined."""
    near_id = mapping["source_id"] if mapping["entry_id"] == mapping["target_id"] else mapping["target_id"]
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
    return [_hop_row(mapping, _bare_node(mapping, 0)) for mapping in hidden if mapping["path"] in road]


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
