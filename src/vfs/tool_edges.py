"""Edges at a tool's path: which ends name a tool, what a tool end needs, and how a walk shows a tool.

A tool is no stored row, and an edge is two row ids. So the kernel gives
a tool path an anchor, one empty file at the tool's seam address in the
root storage, and hands the storage each tool end at that address. The
proof that the caller may name the end is the kernel's, by the rung it
holds at the tool's path, and comes first: a refusal here writes no
anchor and calls no storage. A walk reaches an anchor as any row; the
kernel then shows the tool's own row in its place, by the caller's rung,
and removes a tool the caller may not list with all it alone reached.
A tool is a host's registered tool or a word vfs ships, at ``/bin/<name>``,
or a connected server's tool, at ``/mcp/<server>/tools/<name>``.

    end_in_view(Path("/bin/publish"))      # Path("/.vfs/bin/publish"), a tool end
    end_in_view(Path("/mcp/gh/tools/x"))   # Path("/.vfs/mcp/gh/tools/x"), a server's tool end
    end_in_view(Path("/bin"))              # invalid: an edge inside /bin or /mcp names a tool
    end_in_view(Path("/docs/a.md"))        # None, a file end
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Final, Literal, NamedTuple

from vfs.catalogue import ShippedWord, tool_rungs, tool_stat_row
from vfs.mcp_servers.directory import effective_mcp_deadline, parse_mcp_path, server_tool, tool_leaf_row
from vfs.mcp_servers.pool import OPEN_TIMEOUT_DETAIL, PoolRefusal
from vfs.models import EdgeRow, Entry, Node
from vfs.paths import METADATA_ROOT, Path, face_address, seam_address, view_name
from vfs.result_errors import TARGET_KEY
from vfs.results import ErrorKind, Graph, ResultError, Rows, classified
from vfs.storage.grants import LEVEL_RANK
from vfs.views import ask_rungs, root_rights_mode

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.catalogue import Catalogue
    from vfs.mcp_servers.registry import CallerServers
    from vfs.models import EdgeChange
    from vfs.mounts import Mount
    from vfs.ops import Rung

# ---------------------------------------------------------------------------
# Module constants and shared types
# ---------------------------------------------------------------------------

TOOL_END_DETAIL: Final = "an edge inside /bin or /mcp names a tool"
"""Why an end inside a view that is no tool's path is refused."""

# The views whose paths are no end but a tool's; the trash view is refused in its own words first.
_TOOLLESS_VIEWS: Final[frozenset[str]] = frozenset({"bin", "dev", "mcp", "proc"})

Position = Literal["source", "target"]


class Tools(NamedTuple):
    """Where the kernel finds a tool, for one caller: its catalogue of ``/bin`` and the servers that caller reads.

    *servers* maps a static server to its owner and a server that acts as its
    caller to that caller's own live connection, so a tool of one is proven and
    shown against the calling caller's own snapshot alone. *open_ms* bounds the
    wait for the caller's open where an end or a seed names such a server's tool.
    """

    catalogue: Catalogue
    servers: CallerServers
    open_ms: int


class ToolEnd(NamedTuple):
    """One end of an edge at a tool's path: the address the caller named, its seam address, and its place."""

    face: Path
    seam: Path
    position: Position


# ---------------------------------------------------------------------------
# Which ends name a tool
# ---------------------------------------------------------------------------


def end_in_view(full: Path) -> Path | ResultError | None:
    """The seam address of a tool end, the refusal of any other end inside a view, or ``None`` for a file's end.

    A tool's path is ``/bin/<name>``, one segment beneath the head, or
    ``/mcp/<server>/tools/<name>``. A head, a server's directory or one of
    its three, a prompt, a resource, the resources' index, a path beneath
    a tool, and every path of ``/dev`` and ``/proc`` are refused.
    """
    if view_name(full) not in _TOOLLESS_VIEWS:
        return None
    seam = tool_seam(full)
    return classified(ErrorKind.invalid, full, detail=TOOL_END_DETAIL) if seam is None else seam


def tool_seam(full: Path) -> Path | None:
    """The seam address of *full* when it is a tool's path, ``/bin/<name>`` or ``/mcp/<server>/tools/<name>``."""
    view = view_name(full)
    if (view == "bin" and full.count("/") == 2) or (view == "mcp" and _server_tool_shape(full)):
        return seam_address(full)
    return None


# ---------------------------------------------------------------------------
# The proof of a tool end
# ---------------------------------------------------------------------------


async def prove_tool_ends(
    tools: Tools, mount: Mount, op: Literal["mkedge", "rmedge"], ends: Sequence[ToolEnd], who: Authority
) -> list[ResultError]:
    """The refusals of *ends* by the rung *who* holds at each, from one rights question of them all.

    A source needs ``contribute`` and a target of ``mkedge`` needs
    ``list``, as at a file. A name no tool of the catalogue or of a server has,
    or one it may not list, answers ``not_found`` as one no tool has; a
    caller with no name below the rung answers ``unauthenticated``. The
    source of ``rmedge`` needs ``contribute`` alone, so an edge at a name
    no tool has now can still be removed.
    """
    rungs = await _rungs(mount, list(dict.fromkeys(end.seam for end in ends)), who)
    if isinstance(rungs, list):
        return rungs
    unopened = await _open_servers(tools, ends, rungs) if op == "mkedge" else {}
    refusals: list[ResultError] = []
    for end in ends:
        refusal = unopened.get(end.face) or _judged(tools, op, end, rungs[end.seam], who)
        if refusal is not None:
            refusals.append(refusal)
    return refusals


def held_seams(catalogue: Catalogue, mount: Mount, seams: Iterable[Path], who: Authority) -> frozenset[Path]:
    """The *seams* of words vfs ships, which a named caller holds by the catalogue, for a root that serves ``rungs_at``.

    Empty for a caller with no name, the system, and a root that keeps
    no grants or cannot read them: there the storage's own judgement
    reads what the kernel's question read.
    """
    if who.is_anonymous or who.is_system or root_rights_mode(mount.storage, mount.declared_caps) != "rungs_at":
        return frozenset()
    return frozenset(seam for seam in seams if _shipped(catalogue, seam))


# ---------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------


class _Placed(NamedTuple):
    """A walk's node beside the address the storage ordered it by, its seam address for a tool."""

    at: Path
    node: Node


async def prove_seeds(
    tools: Tools, mount: Mount, seeds: Sequence[ToolEnd], who: Authority
) -> dict[Path, Rung] | list[ResultError]:
    """The rung *who* holds at each seed at a tool, or the refusals of the seeds it may not name.

    A seed that names no tool, of the catalogue or of a server's list, or one below
    ``list``, is ``not_found`` as one no tool has; a caller with no name
    below ``list`` is ``unauthenticated``.
    """
    rungs = await _rungs(mount, list(dict.fromkeys(seed.seam for seed in seeds)), who)
    if isinstance(rungs, list):
        return rungs
    unopened = await _open_servers(tools, seeds, rungs)
    refusals: list[ResultError] = []
    for seed in seeds:
        hidden = LEVEL_RANK[rungs[seed.seam]] < LEVEL_RANK["list"]
        if (refusal := unopened.get(seed.face)) is not None:
            refusals.append(refusal)
        elif who.is_anonymous and hidden:
            refusals.append(classified(ErrorKind.unauthenticated, seed.face))
        elif hidden or not _registered(tools, seed.seam):
            refusals.append(classified(ErrorKind.not_found, seed.face))
    return refusals or rungs


async def shown_walk(
    tools: Tools,
    mount: Mount,
    graph: Graph,
    *,
    seeds: Collection[Path],
    proven: Mapping[Path, Rung],
    method: str,
    columns: Collection[str] | None,
    who: Authority,
) -> Graph:
    """*graph* with each anchor shown as its tool's row by the caller's rung, and every hidden one removed.

    *seeds* are the walk's starts at the face and *proven* the rungs the
    seeds at a tool were proven by. A node beneath the meta root that is
    no tool the caller may list is removed with its edges, and what is
    then no longer reached is removed too, each depth counted again. A
    walk that holds no such node asks nothing and is answered as it is.
    """
    anchors = [node for node in graph.nodes if _beneath_meta(node.path)]
    reached = {node.path for node in graph.nodes}
    lone = [seam for seam in proven if seam not in reached]
    if not anchors and not lone:
        return _errors_at_face(graph)
    rungs = dict(proven)
    asked = sorted({node.path for node in anchors} - rungs.keys())
    answered = await _rungs(mount, asked, who) if asked else {}
    if isinstance(answered, dict):
        rungs.update(answered)
    shown: dict[Path, Node] = {}
    for node in anchors:
        dressed = _tool_node(tools, node.path, rungs.get(node.path, "none"), columns, node.depth)
        if dressed is not None:
            shown[node.path] = dressed
    placed = [
        _Placed(node.path, shown.get(node.path, node))
        for node in graph.nodes
        if node.path in shown or not _beneath_meta(node.path)
    ]
    alone = [
        _Placed(seam, node) for seam in lone if (node := _tool_node(tools, seam, rungs[seam], columns, 0)) is not None
    ]
    if alone:
        placed = sorted([*placed, *alone], key=lambda one: (one.node.depth, one.at))
    nodes = [one.node for one in placed]
    bare = {face_address(seam) for seam in shown if LEVEL_RANK[rungs[seam]] < LEVEL_RANK["read"]}
    edges = [
        _edge_at_face(edge, bare)
        for edge in graph.edges
        if all(not _beneath_meta(end) or end in shown for end in (edge.source, edge.target))
    ]
    if len(shown) < len(anchors):
        nodes, edges = _walked_again(nodes, edges, seeds, method)
    return _errors_at_face(graph.model_copy(update={"nodes": tuple(nodes), "edges": tuple(edges)}))


# ---------------------------------------------------------------------------
# The anchor
# ---------------------------------------------------------------------------


def anchor_entries(seams: Iterable[Path]) -> list[Entry]:
    """The empty files that stand for each tool path in *seams*, one a path, in path order."""
    return [Entry(path=seam, content="") for seam in sorted(set(seams))]


# ---------------------------------------------------------------------------
# The answer at the face
# ---------------------------------------------------------------------------


def at_face(result: Rows[EdgeChange], ends: Sequence[ToolEnd]) -> Rows[EdgeChange]:
    """*result* with every seam address put back at the tool's face address, and none naming the meta root.

    A refusal at ``/.vfs`` or at a directory above an anchor names the
    first tool end beneath it, so no answer to a face names ``/.vfs``.
    """
    rows = tuple(
        row.model_copy(
            update={
                "path": face_address(row.path),
                "source": face_address(row.source),
                "target": face_address(row.target),
            }
        )
        for row in result.rows
    )
    errors = [_error_at_face(error, ends) for error in result.errors]
    return result.model_copy(update={"rows": rows, "errors": errors})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _rungs(mount: Mount, seams: Sequence[Path], who: Authority) -> dict[Path, Rung] | list[ResultError]:
    """The rung *who* holds at each of *seams*; a root whose grants cannot be read refuses, a word vfs ships too."""
    if root_rights_mode(mount.storage, mount.declared_caps) == "unreadable_grants":
        return await ask_rungs(mount.storage, mount.path, mount.declared_caps, seams, who)
    return await tool_rungs(mount, seams, who)


async def _open_servers(tools: Tools, ends: Sequence[ToolEnd], rungs: Mapping[Path, Rung]) -> dict[Path, ResultError]:
    """Open the caller's connection to each server acting as its caller that an end it may list names, once each.

    An end at such a server's tool is a read of that path: below ``list``
    nothing opens. The servers are opened in order of name under one bound,
    and every end at a server whose open was refused answers that refusal.
    """
    servers = tools.servers
    named: dict[str, list[ToolEnd]] = {}
    for end in ends:
        if view_name(end.face) != "mcp":
            continue
        server = parse_mcp_path(end.face).server
        if server not in servers and servers.acts_as_caller(server):
            named.setdefault(server, []).append(end)
    refusals: dict[Path, ResultError] = {}
    deadline = effective_mcp_deadline(tools.open_ms) if named else None
    for server in sorted(named):
        assert deadline is not None
        if not any(LEVEL_RANK[rungs[end.seam]] >= LEVEL_RANK["list"] for end in named[server]):
            continue
        opened = (
            PoolRefusal(ErrorKind.timeout, 124, OPEN_TIMEOUT_DETAIL)
            if deadline.expired()
            else await servers.open(server, deadline)
        )
        if isinstance(opened, PoolRefusal):
            refusals |= {end.face: classified(opened.kind, end.face, detail=opened.detail) for end in named[server]}
    return refusals


def _shipped(catalogue: Catalogue, seam: Path) -> bool:
    """Whether *seam* is the seam address of a word vfs ships in *catalogue*."""
    entry = catalogue.entries.get(seam.rsplit("/", 1)[-1])
    return isinstance(entry, ShippedWord) and entry.seam == seam


def _judged(
    tools: Tools, op: Literal["mkedge", "rmedge"], end: ToolEnd, rung: Rung, who: Authority
) -> ResultError | None:
    """One tool end's refusal by the table of what its position needs, or ``None`` when the call goes on."""
    need: Rung = "contribute" if end.position == "source" else "list"
    held = LEVEL_RANK[rung]
    if held >= LEVEL_RANK[need] and (op == "rmedge" or _registered(tools, end.seam)):
        return None
    if who.is_anonymous and held < LEVEL_RANK[need]:
        return classified(ErrorKind.unauthenticated, end.face)
    if held < LEVEL_RANK["list"] or not _registered(tools, end.seam):
        return classified(ErrorKind.not_found, end.face)
    return classified(ErrorKind.permission_denied, end.face)


def _server_tool_shape(full: Path) -> bool:
    """Whether *full*, a path of ``/mcp``, has the shape of a server's tool, ``/mcp/<server>/tools/<name>``."""
    parts = full.split("/")
    return len(parts) == 5 and parts[3] == "tools"


def _registered(tools: Tools, seam: Path) -> bool:
    """Whether a tool of the catalogue, or one a connected server lists now, stands at *seam*."""
    if view_name(face := face_address(seam)) == "mcp":
        return server_tool(tools.servers, face) is not None
    entry = tools.catalogue.entries.get(seam.rsplit("/", 1)[-1])
    return entry is not None and entry.seam == seam


def _tool_node(tools: Tools, seam: Path, rung: Rung, columns: Collection[str] | None, depth: int) -> Node | None:
    """The walk's node for the tool at *seam* by *rung*: the row ``stat`` answers there, at *depth*.

    ``None`` where no tool stands there for the caller or it is hidden.
    """
    if view_name(face := face_address(seam)) != "mcp":
        row = tool_stat_row(tools.catalogue, seam, rung, columns)
    else:
        leaf = server_tool(tools.servers, face)
        row = None if leaf is None else tool_leaf_row(leaf, rung, columns)
    if row is None:
        return None
    values = {name: getattr(row, name) for name in row.populated}
    return Node.model_validate({**values, "populated": row.populated | {"depth"}, "depth": depth})


def _beneath_meta(path: Path) -> bool:
    """Whether *path* lies beneath the storage's meta root, where only an anchor is reached by a walk."""
    return path.startswith(METADATA_ROOT + "/")


def _edge_at_face(edge: EdgeRow, bare: Collection[Path]) -> EdgeRow:
    """*edge* with its ends at the face; one that touches a bare tool carries its type and no measure."""
    source, target = face_address(edge.source), face_address(edge.target)
    update: dict[str, object] = {"path": source, "source": source, "target": target}
    if source in bare or target in bare:
        update |= {"weight": None, "distance": None}
    return edge.model_copy(update=update)


def _walked_again(
    nodes: list[Node], edges: list[EdgeRow], seeds: Collection[Path], method: str
) -> tuple[list[Node], list[EdgeRow]]:
    """What is still reached from *seeds* over *edges*, in the direction of *method*, each at its new depth.

    Both ways for ``neighborhood`` and ``meet``; for ``meet``, a group of
    nodes joined by the edges left that holds fewer than two seeds is no
    meeting and is removed.
    """
    near: dict[Path, list[Path]] = {}
    for edge in edges:
        if method != "inbound":
            near.setdefault(edge.source, []).append(edge.target)
        if method != "outbound":
            near.setdefault(edge.target, []).append(edge.source)
    present = {node.path for node in nodes}
    starts = [seed for seed in dict.fromkeys(seeds) if seed in present]
    depth = dict.fromkeys(starts, 0)
    queue = deque(starts)
    while queue:
        here = queue.popleft()
        for there in near.get(here, ()):
            if there in present and there not in depth:
                depth[there] = depth[here] + 1
                queue.append(there)
    if method == "meet":
        depth = _met(depth, near, starts)
    kept = [node.model_copy(update={"depth": depth[node.path]}) for node in nodes if node.path in depth]
    return kept, [edge for edge in edges if edge.source in depth and edge.target in depth]


def _met(depth: dict[Path, int], near: Mapping[Path, list[Path]], starts: Sequence[Path]) -> dict[Path, int]:
    """The part of *depth* whose group, joined by *near*, holds two seeds or more."""
    group: dict[Path, int] = {}
    for index, start in enumerate(starts):
        if start in group:
            continue
        group[start] = index
        queue = deque([start])
        while queue:
            for there in near.get(queue.popleft(), ()):
                if there in depth and there not in group:
                    group[there] = index
                    queue.append(there)
    counts: dict[int, int] = {}
    for start in starts:
        counts[group[start]] = counts.get(group[start], 0) + 1
    return {path: hops for path, hops in depth.items() if counts.get(group[path], 0) > 1}


def _errors_at_face(graph: Graph) -> Graph:
    """*graph* with every error that names a path beneath the meta root named at the face instead."""
    if not graph.errors:
        return graph
    return graph.model_copy(update={"errors": [_error_at_face(error, ()) for error in graph.errors]})


def _error_at_face(error: ResultError, ends: Sequence[ToolEnd]) -> ResultError:
    """*error* with its path, its source and the target its data names each put at the face."""
    update: dict[str, object] = {"path": _face_of(error.path, ends), "source": _face_of(error.source, ends)}
    target = None if error.data is None else error.data.get(TARGET_KEY)
    if isinstance(target, str):
        assert error.data is not None
        update["data"] = {**error.data, TARGET_KEY: str(_face_of(Path(target), ends))}
    return error.model_copy(update=update)


def _face_of(path: Path | None, ends: Sequence[ToolEnd]) -> Path | None:
    """*path* at the face: an anchor or a directory above one names the first tool end there, else its face address."""
    if path is None or (path != METADATA_ROOT and not path.startswith(METADATA_ROOT + "/")):
        return path
    for end in ends:
        if end.seam == path or end.seam.startswith(path + "/"):
            return end.face
    return face_address(path)
