"""Router-served directory reads, batches, rights questions, and stale warnings beneath ``/mcp``.

Every point, listing, and batched read verb targeting ``/mcp`` or a path beneath
it delegates here from ``vfs.base`` after outer admission (closed check, path
grammar, root mount capabilities and masks, cursor check, hop budget, and host
policies). Rights are proven against the root storage via ``rungs_at`` at
``/.vfs/mcp/...`` in at most two questions per call (one for a point read of a
leaf or a leaf batch, zero for the system actor). This module imports no SDK.

This module is not public.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from vfs import deadline as vfs_deadline
from vfs.mcp_servers.pool import PoolRefusal
from vfs.mcp_servers.registry import CallerServers
from vfs.mcp_servers.snapshot import (
    SERVER_SUBDIRS,
    PromptEntry,
    ResourceEntry,
    ResourceReadResult,
    ServerSnapshot,
    ToolEntry,
)
from vfs.models import EntryRow, Node
from vfs.models.entry import CALLER_FIELDS
from vfs.ops import VERB_RUNGS, ByteRange, Op, Rung
from vfs.paths import Path, seam_address
from vfs.results import (
    ErrorKind,
    Graph,
    ResultError,
    Rows,
    Severity,
    as_answer,
    classified,
    refused,
)
from vfs.shell.host import active_line_budget
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.slicing import cut_row
from vfs.views import (
    BARE_FIELDS,
    ask_rungs,
    bare_directory,
    dedup_seams,
    row_ceiling_warning,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.mcp_servers.owner import ServerSource
    from vfs.mcp_servers.registry import CallerOwner
    from vfs.mounts import Mount
    from vfs.results import A

# Face and seam addresses of the /mcp view head.
MCP_HEAD: Final = Path("/mcp")
MCP_SEAM_HEAD: Final = seam_address(MCP_HEAD)

# Minimum slice width for the first rights question of a paged listing beneath /mcp.
MCP_SLICE: Final = 256
# The fixed words of the record a listing or a search from above carries for a server it did not open.
ABOVE_DETAIL: Final = (
    "a listing from above does not open a server that acts as its caller; list the server's own directory"
)
SEARCH_DETAIL: Final = "a search does not open a server that acts as its caller; read the server's own directory first"

_LIST_RANK: Final = LEVEL_RANK["list"]
_READ_RANK: Final = LEVEL_RANK["read"]
_CONTRIBUTE_RANK: Final = LEVEL_RANK["contribute"]


# ---------------------------------------------------------------------------
# Shared directory records and helpers (used here and by fanout.py)
# ---------------------------------------------------------------------------


class ParsedMcpPath(NamedTuple):
    """Structured decomposition of a face path strictly beneath ``/mcp``."""

    level: Literal["server", "subdir", "leaf"]
    server: str
    subdir: str
    leaf: str
    face: Path
    seam: Path
    requested: Path
    deeper: bool


class LeafRef(NamedTuple):
    """Unified view of any leaf inside a server snapshot."""

    kind: Literal["tool", "prompt", "index", "resource"]
    face: Path
    seam: Path
    entry: ToolEntry | PromptEntry | ResourceEntry | None
    snapshot: ServerSnapshot


class RungsRefusalError(Exception):
    """Raised internally when the root storage cannot answer ``rungs_at``."""

    def __init__(self, errors: list[ResultError]) -> None:
        super().__init__()
        self.errors = errors


def parse_mcp_path(path: Path) -> ParsedMcpPath:
    """Decompose a face path strictly beneath ``/mcp`` into server, subdir, leaf, and depth flags."""
    parts = path.split("/")[1:]
    assert len(parts) >= 2 and parts[0] == "mcp"
    server = parts[1]
    if len(parts) == 2:
        face = Path(f"/mcp/{server}")
        return ParsedMcpPath("server", server, "", "", face, seam_address(face), path, False)
    subdir = parts[2]
    if len(parts) == 3:
        face = Path(f"/mcp/{server}/{subdir}")
        return ParsedMcpPath("subdir", server, subdir, "", face, seam_address(face), path, False)
    leaf = parts[3]
    face = Path(f"/mcp/{server}/{subdir}/{leaf}")
    return ParsedMcpPath("leaf", server, subdir, leaf, face, seam_address(face), path, len(parts) > 4)


def leaf_ask_seam(parsed: ParsedMcpPath) -> Path:
    """Return the seam queried for a 4+-segment path, clamping deeper segments under fixed subdirs to the leaf."""
    return parsed.seam if parsed.subdir in SERVER_SUBDIRS else seam_address(parsed.requested)


async def ask_mcp_rungs(mount: Mount, seam_paths: Sequence[Path], who: Authority) -> dict[Path, Rung]:
    """Query *mount*'s root storage via ``rungs_at``, raising :class:`RungsRefusalError` on refusal."""
    answered = await ask_rungs(mount.storage, mount.path, mount.declared_caps, seam_paths, who)
    if isinstance(answered, list):
        raise RungsRefusalError(answered)
    return answered


def stale_warning(snap: ServerSnapshot) -> ResultError:
    """Build the warning attached when a server's cached list is stale."""
    return classified(
        ErrorKind.backend_unavailable,
        snap.server_dir,
        severity=Severity.warning,
        detail=f"the list shown for {snap.server} is the last one read; the server could not be reached",
    )


def subdir_leaves(snap: ServerSnapshot, subdir: str) -> list[LeafRef]:
    """Return the sorted leaves inside *subdir* of *snap*."""
    if subdir == "tools":
        return [LeafRef("tool", (entry := snap.tools[name]).face, entry.seam, entry, snap) for name in snap.tool_names]
    if subdir == "prompts":
        return [
            LeafRef("prompt", (entry := snap.prompts[name]).face, entry.seam, entry, snap) for name in snap.prompt_names
        ]
    items: list[LeafRef] = [
        LeafRef("resource", (entry := snap.resources[rid]).face, entry.seam, entry, snap) for rid in snap.resource_ids
    ]
    items.append(LeafRef("index", snap.index_face, snap.index_seam, None, snap))
    items.sort(key=lambda leaf: leaf.face)
    return items


def find_leaf(snap: ServerSnapshot, subdir: str, leaf_name: str) -> LeafRef | None:
    """Look up a single leaf by *subdir* and *leaf_name* in *snap*, or return ``None``."""
    if subdir == "tools":
        entry = snap.tools.get(leaf_name)
        return LeafRef("tool", entry.face, entry.seam, entry, snap) if entry is not None else None
    if subdir == "prompts":
        entry = snap.prompts.get(leaf_name)
        return LeafRef("prompt", entry.face, entry.seam, entry, snap) if entry is not None else None
    if subdir == "resources":
        if leaf_name == "index":
            return LeafRef("index", snap.index_face, snap.index_seam, None, snap)
        res = snap.resources.get(leaf_name)
        return LeafRef("resource", res.face, res.seam, res, snap) if res is not None else None
    return None


def dir_visible(snap: ServerSnapshot, rungs: Mapping[Path, Rung], who: Authority) -> bool:
    """Whether ``/mcp/<server>`` is visible to *who* given resolved *rungs*."""
    if who.is_anonymous:
        return LEVEL_RANK[rungs[snap.server_seam]] >= _LIST_RANK
    if any(LEVEL_RANK[rungs[seam]] >= _LIST_RANK for seam in snap.dir_seams()):
        return True
    return any(LEVEL_RANK[rungs[seam]] >= _LIST_RANK for seam in snap.all_leaf_seams if seam in rungs)


def subdir_visible(snap: ServerSnapshot, subdir: str, rungs: Mapping[Path, Rung], who: Authority) -> bool:
    """Whether ``/mcp/<server>/<subdir>`` is visible to *who* given resolved *rungs*."""
    seam = snap.subdir_seam(subdir)
    if LEVEL_RANK[rungs[seam]] >= _LIST_RANK:
        return True
    if who.is_anonymous:
        return False
    return any(LEVEL_RANK[rungs[leaf]] >= _LIST_RANK for leaf in snap.subdir_leaf_seams(subdir) if leaf in rungs)


class UnopenedServer(NamedTuple):
    """A server that acts as its caller and with which the caller holds no live connection.

    Only its four directories are known, so only the rungs at them decide what a listing shows of it.
    """

    server: str
    server_dir: Path
    subdirs: tuple[tuple[str, Path], ...]

    @property
    def server_seam(self) -> Path:
        """The seam of the server's own directory."""
        return seam_address(self.server_dir)

    def dir_seams(self) -> tuple[Path, ...]:
        """The seams of the server's four directories."""
        return (self.server_seam, *(seam_address(face) for _sub, face in self.subdirs))


def unopened_servers(servers: Mapping[str, ServerSource]) -> list[UnopenedServer]:
    """The servers acting as their caller that *servers* holds no live connection to, in order of name."""
    if not isinstance(servers, CallerServers):
        return []
    return [_unopened(name) for name in servers.unopened()]


def unopened_visible(server: UnopenedServer, rungs: Mapping[Path, Rung], who: Authority) -> bool:
    """Whether *who* is shown *server*'s row, by the rungs at its four directories alone."""
    seams = (server.server_seam,) if who.is_anonymous else server.dir_seams()
    return any(LEVEL_RANK[rungs[seam]] >= _LIST_RANK for seam in seams)


def unopened_rows(server: UnopenedServer, rungs: Mapping[Path, Rung], *, subdirs: bool) -> list[EntryRow]:
    """The directory rows of *server* the rungs alone decide: its own, and with *subdirs* each one granted."""
    rows = [bare_directory(server.server_dir)]
    if subdirs:
        rows.extend(
            bare_directory(face) for _sub, face in server.subdirs if LEVEL_RANK[rungs[seam_address(face)]] >= _LIST_RANK
        )
    return rows


def unopened_record(server: UnopenedServer, detail: str) -> ResultError:
    """The one record that says a broad read did not open *server* and so left its rows out."""
    return classified(ErrorKind.truncated, server.server_dir, severity=Severity.warning, detail=detail)


async def open_for_read(
    servers: CallerServers,
    mount: Mount,
    parsed: ParsedMcpPath,
    path: Path,
    who: Authority,
    default_deadline_ms: int,
) -> CallerOwner | PoolRefusal | None:
    """Open the caller's connection for a first read at or beneath a server that acts as its caller.

    The rung at the path read is asked first; below ``list`` nothing opens and the read answers as
    an unconnected name does. The store, room and the open spend one bound, made at the read's entry.
    """
    deadline = effective_mcp_deadline(default_deadline_ms)
    seam = leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(path)
    rungs = await ask_mcp_rungs(mount, (seam,), who)
    if LEVEL_RANK[rungs[seam]] < _LIST_RANK:
        return None
    return await servers.open(parsed.server, deadline)


@dataclass(frozen=True, slots=True)
class McpHeadTarget:
    """The ``/mcp`` head, admitted for the verb."""


@dataclass(frozen=True, slots=True)
class McpServerTarget:
    """A ``/mcp/<server>`` directory the caller may see."""

    owner: ServerSource
    snap: ServerSnapshot


@dataclass(frozen=True, slots=True)
class McpSubdirTarget:
    """A ``/mcp/<server>/<subdir>`` directory the caller may see."""

    owner: ServerSource
    snap: ServerSnapshot
    subdir: str


@dataclass(frozen=True, slots=True)
class McpLeafTarget:
    """A leaf beneath ``/mcp`` the caller may see, with the caller's rung on it."""

    owner: ServerSource
    snap: ServerSnapshot
    leaf: LeafRef
    rung: Rung


McpTarget = McpHeadTarget | McpServerTarget | McpSubdirTarget | McpLeafTarget


def anonymous_refusal(target: Path, rung: Rung, who: Authority, op: Op) -> ResultError | None:
    """Return ``unauthenticated`` at *target* when an anonymous *who* holds less than *op* needs, else ``None``."""
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[VERB_RUNGS[op].primary]:
        return classified(ErrorKind.unauthenticated, target)
    return None


def missing_target_error(target: Path, rung: Rung, who: Authority, op: Op) -> ResultError:
    """Answer a path naming no server or subdirectory: ``unauthenticated`` below the verb's rung, else ``not_found``."""
    return anonymous_refusal(target, rung, who, op) or classified(ErrorKind.not_found, target)


def classify_mcp_target(
    target: Path,
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    rungs: Mapping[Path, Rung],
    who: Authority,
    op: Op,
) -> McpTarget | ResultError:
    """Decide what *who* sees at *target* for *op* from resolved *rungs*: the target, or the error to answer.

    The one owner of ``/mcp`` visibility for a named path, shared by point, batched and fan-out reads.
    Checks run in a fixed order: the anonymous rung, then visibility, then a path beneath a leaf.
    """
    if target == MCP_HEAD:
        if who.is_anonymous and (refusal := anonymous_refusal(MCP_HEAD, rungs[MCP_SEAM_HEAD], who, op)) is not None:
            return refusal
        return McpHeadTarget()

    parsed = parse_mcp_path(target)
    pair = snaps.get(parsed.server)
    if pair is None:
        ask = leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(target)
        return missing_target_error(target, rungs[ask], who, op)
    owner, snap = pair
    if parsed.level == "server":
        if (refusal := anonymous_refusal(target, rungs[snap.server_seam], who, op)) is not None:
            return refusal
        if not dir_visible(snap, rungs, who):
            return classified(ErrorKind.not_found, target)
        return McpServerTarget(owner, snap)
    if parsed.level == "subdir":
        if parsed.subdir not in SERVER_SUBDIRS:
            return missing_target_error(target, rungs[seam_address(target)], who, op)
        if (refusal := anonymous_refusal(target, rungs[snap.subdir_seam(parsed.subdir)], who, op)) is not None:
            return refusal
        if not subdir_visible(snap, parsed.subdir, rungs, who):
            return classified(ErrorKind.not_found, target)
        return McpSubdirTarget(owner, snap, parsed.subdir)

    leaf = find_leaf(snap, parsed.subdir, parsed.leaf)
    rung = rungs[leaf_ask_seam(parsed)]
    if (refusal := anonymous_refusal(target, rung, who, op)) is not None:
        return refusal
    if LEVEL_RANK[rung] < _LIST_RANK or leaf is None:
        return classified(ErrorKind.not_found, target)
    if parsed.deeper:
        return classified(ErrorKind.wrong_kind, leaf.face, detail="file")
    return McpLeafTarget(owner, snap, leaf, rung)


def project_fields(
    face: Path,
    available: Mapping[str, Any],
    columns: frozenset[str] | None,
) -> tuple[dict[str, Any], set[str]]:
    """Project *available* file fields onto *columns* (always retaining ``path`` and ``kind``)."""
    fields: dict[str, Any] = {"path": face, "kind": "file"}
    populated = set(BARE_FIELDS)
    if columns is None:
        fields.update(available)
        populated.update(available)
    else:
        for key, value in available.items():
            if key in columns:
                fields[key] = value
                populated.add(key)
    return fields, populated


def manual_text_and_bytes(leaf: LeafRef) -> tuple[str, bytes]:
    """Return the pre-rendered UTF-8 text and bytes of a tool manual, prompt manual, or resources index."""
    if leaf.kind == "index":
        return leaf.snapshot.index_text, leaf.snapshot.index_bytes
    assert isinstance(leaf.entry, (ToolEntry, PromptEntry))
    return leaf.entry.manual, leaf.entry.manual_bytes


def leaf_row(
    leaf: LeafRef,
    rung: Rung,
    *,
    op: Op,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None = None,
) -> EntryRow:
    """Shape one visible leaf row according to *rung*, *op*, *columns*, and optional *byte_range*."""
    wants_caller = op in ("stat", "ls") and columns is not None and bool(columns & CALLER_FIELDS)
    if LEVEL_RANK[rung] < _READ_RANK:
        fields: dict[str, Any] = {"path": leaf.face, "kind": "file"}
        populated = set(BARE_FIELDS)
        if wants_caller:
            fields["can_read"] = False
            fields["can_write"] = False
            populated |= CALLER_FIELDS
        fields["populated"] = frozenset(populated)
        return EntryRow.model_validate(fields)

    if leaf.kind == "resource":
        assert isinstance(leaf.entry, ResourceEntry)
        available: dict[str, Any] = {"executable": False}
        if leaf.entry.mime_type is not None:
            available["mime_type"] = leaf.entry.mime_type
        if leaf.entry.size_bytes is not None:
            available["size_bytes"] = leaf.entry.size_bytes
        fields, populated = project_fields(leaf.face, available, columns)
        if wants_caller:
            fields["can_read"] = True
            fields["can_write"] = False
            populated |= CALLER_FIELDS
        fields["populated"] = frozenset(populated)
        return EntryRow.model_validate(fields)

    text, text_bytes = manual_text_and_bytes(leaf)
    available = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(text_bytes),
        "executable": is_executable_leaf(leaf, rung),
    }
    fields, populated = project_fields(leaf.face, available, columns)
    if (columns is None and op == "read") or (columns is not None and "content" in columns):
        fields["content"] = text
        populated.add("content")
    if wants_caller:
        fields["can_read"] = True
        fields["can_write"] = False
        populated |= CALLER_FIELDS
    fields["populated"] = frozenset(populated)
    row = EntryRow.model_validate(fields)
    if op == "read" and byte_range is not None:
        row = cut_row(row, byte_range, account=False, verified=False)
    return row


def is_executable_leaf(leaf: LeafRef, rung: Rung) -> bool:
    """Whether *leaf* is an executable MCP tool at the caller's *rung*."""
    return leaf.kind == "tool" and LEVEL_RANK[rung] >= _CONTRIBUTE_RANK


# ---------------------------------------------------------------------------
# A server's tool as the end of an edge
# ---------------------------------------------------------------------------


def server_tool(servers: Mapping[str, ServerSource], face: Path) -> LeafRef | None:
    """The tool a connected server's current snapshot lists at *face*, ``/mcp/<server>/tools/<name>``, or ``None``."""
    parsed = parse_mcp_path(face)
    owner = servers.get(parsed.server)
    if owner is None or parsed.level != "leaf" or parsed.subdir != "tools" or parsed.deeper:
        return None
    return find_leaf(owner.snapshot, "tools", parsed.leaf)


def tool_leaf_node(leaf: LeafRef, rung: Rung, columns: Collection[str] | None, depth: int) -> Node | None:
    """A walk's node for a server's *leaf* by *rung*, the row ``stat`` answers with *columns*; ``None`` below list."""
    if LEVEL_RANK[rung] < _LIST_RANK:
        return None
    row = leaf_row(leaf, rung, op="stat", columns=None if columns is None else frozenset(columns))
    values = {name: getattr(row, name) for name in row.populated}
    return Node.model_validate({**values, "populated": row.populated | {"depth"}, "depth": depth})


# ---------------------------------------------------------------------------
# Entry points: single reads and resource body shaping
# ---------------------------------------------------------------------------


async def answer_mcp_read(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    op: Op,
    answer: type[A],
    path: Path,
    *,
    who: Authority,
    columns: Collection[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
    max_depth: int | None = None,
    cursor: Cursor | None = None,
    default_deadline_ms: int = 30_000,
) -> A:
    """Answer ``stat``, ``ls``, ``tree``, ``read``, ``versions``, or ``traverse`` at or beneath ``/mcp``."""
    try:
        cols = frozenset(columns) if columns is not None else None
        if op == "traverse":
            return as_answer(await answer_traverse(mount, (path,), who), answer)

        if path == MCP_HEAD:
            if op == "ls":
                return as_answer(await _ls_head(servers, mount, who, cursor=cursor), answer)
            if op == "tree":
                return as_answer(
                    await _tree_head(servers, mount, who, columns=cols, max_depth=max_depth, cursor=cursor),
                    answer,
                )
            check = await ask_mcp_rungs(mount, (MCP_SEAM_HEAD,) if who.is_anonymous else (), who)
            if isinstance(head := classify_mcp_target(MCP_HEAD, {}, check, who, op), ResultError):
                return refused(op, head, answer=answer)
            if op == "stat":
                return as_answer(Rows[EntryRow](ops=("stat",), rows=(bare_directory(MCP_HEAD),)), answer)
            return refused(op, classified(ErrorKind.wrong_kind, MCP_HEAD, detail="directory"), answer=answer)

        parsed = parse_mcp_path(path)
        owner = servers.get(parsed.server)
        if owner is None and isinstance(servers, CallerServers) and servers.acts_as_caller(parsed.server):
            opened = await open_for_read(servers, mount, parsed, path, who, default_deadline_ms)
            if isinstance(opened, PoolRefusal):
                return refused(op, classified(opened.kind, path, detail=opened.detail), answer=answer)
            owner = opened
        snap = owner.snapshot if owner is not None else None

        if parsed.level == "server":
            return await _answer_server_dir(
                owner,
                snap,
                mount,
                op,
                answer,
                path,
                who=who,
                columns=cols,
                max_depth=max_depth,
                cursor=cursor,
            )
        if parsed.level == "subdir":
            return await _answer_subdir(
                owner,
                snap,
                parsed.subdir,
                mount,
                op,
                answer,
                path,
                who=who,
                columns=cols,
                cursor=cursor,
            )
        return await _answer_leaf(
            owner,
            snap,
            parsed,
            mount,
            op,
            answer,
            who=who,
            columns=cols,
            byte_range=byte_range,
            version=version,
            cursor=cursor,
            default_deadline_ms=default_deadline_ms,
        )
    except RungsRefusalError as exc:
        return refused(op, *exc.errors, answer=answer)


def resource_body_row(
    face: Path,
    body: ResourceReadResult,
    *,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None,
) -> EntryRow:
    """Shape a live ``resources/read`` reply into an ``EntryRow``, applying *columns* and *byte_range*."""
    available: dict[str, Any] = {"executable": False}
    if body.mime_type is not None:
        available["mime_type"] = body.mime_type
    if body.size_bytes is not None:
        available["size_bytes"] = body.size_bytes
    if body.text is not None:
        available["source"] = "text"
        fields, populated = project_fields(face, available, columns)
        if columns is None or "content" in columns:
            fields["content"] = body.text
            populated.add("content")
    else:
        assert body.data is not None
        available["source"] = "bytes"
        fields, populated = project_fields(face, available, columns)
        if columns is None or "data" in columns:
            fields["data"] = body.data
            populated.add("data")
    fields["populated"] = frozenset(populated)
    row = EntryRow.model_validate(fields)
    if byte_range is not None:
        row = cut_row(row, byte_range, account=False, verified=False)
    return row


def effective_mcp_deadline(default_deadline_ms: int) -> vfs_deadline.Deadline:
    """Return *default_deadline_ms* from now, or the active shell line's deadline where sooner."""
    own = vfs_deadline.Deadline.after(default_deadline_ms / 1000.0)
    active = active_line_budget()
    if active is not None and active.deadline.at is not None and (own.at is None or active.deadline.at < own.at):
        return active.deadline
    return own


async def answer_traverse(mount: Mount, paths: Sequence[Path], who: Authority) -> Graph:
    """Answer ``traverse`` on ``/mcp`` paths: empty graph after checking storage capability and anonymous posture."""
    seam_paths = dedup_seams(_traverse_seam(target) for target in paths) if who.is_anonymous else ()
    rungs = await ask_mcp_rungs(mount, seam_paths, who)
    if who.is_anonymous:
        need = VERB_RUNGS["traverse"].passing or VERB_RUNGS["traverse"].primary
        errors = [
            classified(ErrorKind.unauthenticated, target)
            for target in paths
            if LEVEL_RANK[rungs[_traverse_seam(target)]] < LEVEL_RANK[need]
        ]
        if errors:
            return refused("traverse", *errors, answer=Graph)
    return Graph(ops=("traverse",))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _traverse_seam(target: Path) -> Path:
    if target == MCP_HEAD:
        return MCP_SEAM_HEAD
    parsed = parse_mcp_path(target)
    return leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(target)


def _record_cursor(cursor: Cursor | None, key: Path | None) -> None:
    if cursor is not None:
        cursor.keys.append(key)


async def _ls_head(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    who: Authority,
    *,
    cursor: Cursor | None,
) -> Rows[EntryRow]:
    ordered = [(name, owner, owner.snapshot) for name, owner in sorted(servers.items())]
    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit
    remaining = [(name, owner, snap) for name, owner, snap in ordered if after is None or snap.server_dir > after]
    unopened = [u for u in unopened_servers(servers) if after is None or u.server_dir > after]

    if limit is not None:
        first_count = max(2 * limit, MCP_SLICE)
        slice1, rest = remaining[:first_count], remaining[first_count:]
    else:
        slice1, rest = remaining, []

    seams1: list[Path] = []
    if who.is_anonymous or ordered or unopened:
        seams1.append(MCP_SEAM_HEAD)
    for u in unopened:
        seams1.extend((u.server_seam,) if who.is_anonymous else u.dir_seams())
    for _name, _owner, snap in slice1:
        if who.is_anonymous:
            seams1.append(snap.server_seam)
        else:
            seams1.extend(snap.dir_seams())

    rungs = await ask_mcp_rungs(mount, dedup_seams(seams1), who)
    if who.is_anonymous and LEVEL_RANK[rungs[MCP_SEAM_HEAD]] < _LIST_RANK:
        _record_cursor(cursor, None)
        return refused("ls", classified(ErrorKind.unauthenticated, MCP_HEAD))

    if who.is_anonymous:
        visible = [(owner, snap) for _n, owner, snap in slice1 if LEVEL_RANK[rungs[snap.server_seam]] >= _LIST_RANK]
        if limit is not None and len(visible) < limit + 1 and rest:
            rungs2 = await ask_mcp_rungs(mount, [snap.server_seam for _n, _o, snap in rest], who)
            visible.extend(
                (owner, snap) for _n, owner, snap in rest if LEVEL_RANK[rungs2[snap.server_seam]] >= _LIST_RANK
            )
    else:
        decided1: list[tuple[ServerSource, ServerSnapshot, bool]] = []
        undecided_seams: list[Path] = []
        decided_yes_before_undecided = 0
        saw_undecided = False
        for _n, owner, snap in slice1:
            is_yes = any(LEVEL_RANK[rungs[s]] >= _LIST_RANK for s in snap.dir_seams())
            decided1.append((owner, snap, is_yes))
            if is_yes:
                if not saw_undecided:
                    decided_yes_before_undecided += 1
            else:
                saw_undecided = True
                undecided_seams.extend(snap.all_leaf_seams)

        need_q2 = bool(undecided_seams) or (
            limit is not None and len([x for x in decided1 if x[2]]) < limit + 1 and bool(rest)
        )
        if limit is not None and decided_yes_before_undecided >= limit + 1:
            need_q2 = False

        rungs_all = dict(rungs)
        if need_q2:
            seams2: list[Path] = list(undecided_seams)
            for _n, _o, snap in rest:
                seams2.extend(snap.dir_seams())
                seams2.extend(snap.all_leaf_seams)
            rungs2 = await ask_mcp_rungs(mount, dedup_seams(seams2), who)
            rungs_all.update(rungs2)

        visible = [
            (owner, snap)
            for _n, owner, snap in (*slice1, *(rest if need_q2 else ()))
            if dir_visible(snap, rungs_all, who)
        ]

    shown: list[tuple[Path, ServerSource | None]] = sorted(
        [(snap.server_dir, owner) for owner, snap in visible]
        + [(u.server_dir, None) for u in unopened if unopened_visible(u, rungs, who)],
        key=lambda item: item[0],
    )
    errors: list[ResultError] = []
    has_more = limit is not None and len(shown) > limit
    if limit is not None:
        page_items = shown[:limit]
    else:
        cap = vfs_deadline.current_row_ceiling()
        if cap is not None and len(shown) > cap:
            page_items = shown[:cap]
            errors.append(row_ceiling_warning("ls", cap))
        else:
            page_items = shown

    rows: list[EntryRow] = []
    for server_dir, owner in page_items:
        rows.append(bare_directory(server_dir))
        if owner is not None:
            owner.maybe_refresh()
            if owner.is_stale:
                errors.append(stale_warning(owner.snapshot))
    next_after = rows[-1].path if has_more and rows else None
    _record_cursor(cursor, next_after)
    return Rows[EntryRow](ops=("ls",), rows=tuple(rows), errors=errors, next_after=next_after)


async def _tree_head(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    who: Authority,
    *,
    columns: frozenset[str] | None,
    max_depth: int | None,
    cursor: Cursor | None,
) -> Rows[EntryRow]:
    ordered = [(name, owner, owner.snapshot) for name, owner in sorted(servers.items())]
    unopened = unopened_servers(servers)
    seams1: list[Path] = [MCP_SEAM_HEAD] if (who.is_anonymous or ordered or unopened) else []
    for _n, _o, snap in ordered:
        seams1.extend(snap.dir_seams())
    for u in unopened:
        seams1.extend(u.dir_seams())
    rungs1 = await ask_mcp_rungs(mount, dedup_seams(seams1), who)
    if who.is_anonymous and LEVEL_RANK[rungs1[MCP_SEAM_HEAD]] < _LIST_RANK:
        _record_cursor(cursor, None)
        return refused("tree", classified(ErrorKind.unauthenticated, MCP_HEAD))

    rungs_all = dict(rungs1)
    seams2: list[Path] = []
    need_leaves_for_rows = max_depth is None or max_depth >= 3
    for _n, _o, snap in ordered:
        if who.is_anonymous:
            if LEVEL_RANK[rungs1[snap.server_seam]] < _LIST_RANK:
                continue
            if need_leaves_for_rows:
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] >= _LIST_RANK:
                        seams2.extend(snap.subdir_leaf_seams(sub))
        else:
            if need_leaves_for_rows or not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in snap.dir_seams()):
                seams2.extend(snap.all_leaf_seams)
            elif max_depth is not None and max_depth >= 2:
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] < _LIST_RANK:
                        seams2.extend(snap.subdir_leaf_seams(sub))

    if seams2:
        rungs_all.update(await ask_mcp_rungs(mount, dedup_seams(seams2), who))

    all_rows: list[tuple[ServerSource | None, ServerSnapshot | None, EntryRow]] = []
    records: dict[Path, ResultError] = {}
    for u in unopened:
        if unopened_visible(u, rungs_all, who):
            subdirs = max_depth is None or max_depth >= 2
            all_rows.extend((None, None, row) for row in unopened_rows(u, rungs_all, subdirs=subdirs))
            if max_depth is None or max_depth >= 3:
                records[u.server_dir] = unopened_record(u, ABOVE_DETAIL)
    for _n, owner, snap in ordered:
        if not dir_visible(snap, rungs_all, who):
            continue
        all_rows.append((owner, snap, bare_directory(snap.server_dir)))
        if max_depth is None or max_depth >= 2:
            for sub in SERVER_SUBDIRS:
                if not subdir_visible(snap, sub, rungs_all, who):
                    continue
                all_rows.append((owner, snap, bare_directory(snap.subdir_dir(sub))))
                if max_depth is None or max_depth >= 3:
                    for leaf in subdir_leaves(snap, sub):
                        rung = rungs_all.get(leaf.seam, "none")
                        if LEVEL_RANK[rung] >= _LIST_RANK:
                            all_rows.append((owner, snap, leaf_row(leaf, rung, op="tree", columns=columns)))

    return _finalize_tree_rows(all_rows, cursor=cursor, records=records)


async def _answer_server_dir(
    owner: ServerSource | None,
    snap: ServerSnapshot | None,
    mount: Mount,
    op: Op,
    answer: type[A],
    path: Path,
    *,
    who: Authority,
    columns: frozenset[str] | None,
    max_depth: int | None,
    cursor: Cursor | None,
) -> A:
    if owner is None or snap is None:
        return await _missing_path_answer(mount, op, answer, path, who=who, cursor=cursor)

    seams1 = (snap.server_seam,) if (who.is_anonymous and op not in ("ls", "tree")) else snap.dir_seams()
    rungs1 = await ask_mcp_rungs(mount, seams1, who)
    if (refusal := anonymous_refusal(path, rungs1[snap.server_seam], who, op)) is not None:
        _record_cursor(cursor, None)
        return refused(op, refusal, answer=answer)

    rungs_all = dict(rungs1)
    seams2: list[Path] = []
    if not who.is_anonymous:
        if op in ("stat", "read", "versions"):
            if not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in snap.dir_seams()):
                seams2.extend(snap.all_leaf_seams)
        elif op == "ls":
            for sub in SERVER_SUBDIRS:
                if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] < _LIST_RANK:
                    seams2.extend(snap.subdir_leaf_seams(sub))
        elif op == "tree":
            if (
                max_depth is None
                or max_depth >= 2
                or not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in snap.dir_seams())
            ):
                seams2.extend(snap.all_leaf_seams)
            else:
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] < _LIST_RANK:
                        seams2.extend(snap.subdir_leaf_seams(sub))
    elif op == "tree" and (max_depth is None or max_depth >= 2):
        for sub in SERVER_SUBDIRS:
            if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] >= _LIST_RANK:
                seams2.extend(snap.subdir_leaf_seams(sub))

    if seams2:
        rungs_all.update(await ask_mcp_rungs(mount, dedup_seams(seams2), who))

    seen = classify_mcp_target(path, {parse_mcp_path(path).server: (owner, snap)}, rungs_all, who, op)
    if isinstance(seen, ResultError):
        _record_cursor(cursor, None)
        return refused(op, seen, answer=answer)

    if op == "stat":
        owner.maybe_refresh()
        errors = [stale_warning(snap)] if owner.is_stale else []
        return as_answer(Rows[EntryRow](ops=("stat",), rows=(bare_directory(snap.server_dir),), errors=errors), answer)

    if op in ("read", "versions"):
        return refused(op, classified(ErrorKind.wrong_kind, path, detail="directory"), answer=answer)

    if op == "ls":
        visible_dirs = [
            bare_directory(snap.subdir_dir(sub)) for sub in SERVER_SUBDIRS if subdir_visible(snap, sub, rungs_all, who)
        ]
        return as_answer(_paginate_server_rows("ls", owner, snap, visible_dirs, who=who, cursor=cursor), answer)

    # op == "tree"
    all_rows: list[tuple[ServerSource, ServerSnapshot, EntryRow]] = []
    for sub in SERVER_SUBDIRS:
        if not subdir_visible(snap, sub, rungs_all, who):
            continue
        all_rows.append((owner, snap, bare_directory(snap.subdir_dir(sub))))
        if max_depth is None or max_depth >= 2:
            for leaf in subdir_leaves(snap, sub):
                rung = rungs_all.get(leaf.seam, "none")
                if LEVEL_RANK[rung] >= _LIST_RANK:
                    all_rows.append((owner, snap, leaf_row(leaf, rung, op="tree", columns=columns)))
    return as_answer(_finalize_tree_rows(all_rows, cursor=cursor, records={}), answer)


async def _answer_subdir(
    owner: ServerSource | None,
    snap: ServerSnapshot | None,
    subdir: str,
    mount: Mount,
    op: Op,
    answer: type[A],
    path: Path,
    *,
    who: Authority,
    columns: frozenset[str] | None,
    cursor: Cursor | None,
) -> A:
    if owner is None or snap is None or subdir not in SERVER_SUBDIRS:
        return await _missing_path_answer(mount, op, answer, path, who=who, cursor=cursor)

    dir_seam = snap.subdir_seam(subdir)
    dir_face = snap.subdir_dir(subdir)
    if op in ("stat", "read", "versions"):
        rungs1 = await ask_mcp_rungs(mount, (dir_seam,), who)
        if (refusal := anonymous_refusal(path, rungs1[dir_seam], who, op)) is not None:
            return refused(op, refusal, answer=answer)
        rungs_all = dict(rungs1)
        if not who.is_anonymous and LEVEL_RANK[rungs1[dir_seam]] < _LIST_RANK:
            leaf_seams = snap.subdir_leaf_seams(subdir)
            if leaf_seams:
                rungs_all.update(await ask_mcp_rungs(mount, leaf_seams, who))
        seen = classify_mcp_target(path, {parse_mcp_path(path).server: (owner, snap)}, rungs_all, who, op)
        if isinstance(seen, ResultError):
            return refused(op, seen, answer=answer)
        if op == "stat":
            owner.maybe_refresh()
            errors = [stale_warning(snap)] if owner.is_stale else []
            return as_answer(Rows[EntryRow](ops=("stat",), rows=(bare_directory(dir_face),), errors=errors), answer)
        return refused(op, classified(ErrorKind.wrong_kind, path, detail="directory"), answer=answer)

    leaves = subdir_leaves(snap, subdir)
    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit
    earlier = [leaf for leaf in leaves if after is not None and leaf.face <= after]
    remaining = [leaf for leaf in leaves if after is None or leaf.face > after]

    if limit is not None:
        first_count = max(2 * limit, MCP_SLICE)
        slice1, rest = remaining[:first_count], remaining[first_count:]
    else:
        slice1, rest = remaining, []

    seams1 = [dir_seam, *(leaf.seam for leaf in slice1)]
    rungs1 = await ask_mcp_rungs(mount, dedup_seams(seams1), who)
    if (refusal := anonymous_refusal(path, rungs1[dir_seam], who, op)) is not None:
        _record_cursor(cursor, None)
        return refused(op, refusal, answer=answer)

    visible1 = [(leaf, rung) for leaf in slice1 if LEVEL_RANK[(rung := rungs1[leaf.seam])] >= _LIST_RANK]
    dir_open = LEVEL_RANK[rungs1[dir_seam]] >= _LIST_RANK
    need_for_page = limit is not None and len(visible1) < limit + 1 and bool(rest)
    need_for_road = (not who.is_anonymous) and (not dir_open) and (not visible1) and bool(earlier or rest)

    rungs_all = dict(rungs1)
    if need_for_page or need_for_road:
        seams2: list[Path] = [leaf.seam for leaf in rest]
        if need_for_road:
            seams2.extend(leaf.seam for leaf in earlier)
        rungs_all.update(await ask_mcp_rungs(mount, dedup_seams(seams2), who))

    visible = [
        (leaf, rung)
        for leaf in (*slice1, *(rest if (need_for_page or need_for_road) else ()))
        if LEVEL_RANK[(rung := rungs_all[leaf.seam])] >= _LIST_RANK
    ]
    has_road = (
        dir_open
        or bool(visible)
        or any(LEVEL_RANK[rungs_all[leaf.seam]] >= _LIST_RANK for leaf in earlier if leaf.seam in rungs_all)
    )
    if not who.is_anonymous and not has_road:
        _record_cursor(cursor, None)
        return refused(op, classified(ErrorKind.not_found, path), answer=answer)

    rows = [leaf_row(leaf, rung, op=op, columns=columns) for leaf, rung in visible]
    return as_answer(
        _paginate_server_rows(op, owner, snap, rows, who=who, cursor=cursor, pre_filtered=True),
        answer,
    )


async def _answer_leaf(
    owner: ServerSource | None,
    snap: ServerSnapshot | None,
    parsed: ParsedMcpPath,
    mount: Mount,
    op: Op,
    answer: type[A],
    *,
    who: Authority,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None,
    version: int | None,
    cursor: Cursor | None,
    default_deadline_ms: int,
) -> A:
    rungs = await ask_mcp_rungs(mount, (leaf_ask_seam(parsed),), who)
    snaps: dict[str, tuple[ServerSource, ServerSnapshot]] = {}
    if owner is not None and snap is not None:
        snaps[parsed.server] = (owner, snap)
    seen = classify_mcp_target(parsed.requested, snaps, rungs, who, op)
    if isinstance(seen, ResultError):
        _record_cursor(cursor, None)
        return refused(op, seen, answer=answer)
    assert isinstance(seen, McpLeafTarget)
    leaf, rung, owner, snap = seen.leaf, seen.rung, seen.owner, seen.snap

    if op == "versions":
        return refused("versions", classified(ErrorKind.not_found, leaf.face), answer=answer)

    if op == "read":
        if LEVEL_RANK[rung] < _READ_RANK:
            return refused("read", classified(ErrorKind.permission_denied, leaf.face), answer=answer)
        if version is not None:
            return refused("read", classified(ErrorKind.not_found, leaf.face), answer=answer)
        if leaf.kind == "resource":
            assert isinstance(leaf.entry, ResourceEntry)
            deadline = effective_mcp_deadline(default_deadline_ms)
            fetched = await owner.read_resource(leaf.entry.uri, deadline)
            if fetched.error_kind is not None:
                return refused("read", classified(fetched.error_kind, leaf.face, detail=fetched.detail), answer=answer)
            row = resource_body_row(leaf.face, fetched, columns=columns, byte_range=byte_range)
            return as_answer(Rows[EntryRow](ops=("read",), rows=(row,)), answer)
        row = leaf_row(leaf, rung, op="read", columns=columns, byte_range=byte_range)
        owner.maybe_refresh()
        errors = [stale_warning(snap)] if owner.is_stale else []
        return as_answer(Rows[EntryRow](ops=("read",), rows=(row,), errors=errors), answer)

    row = leaf_row(leaf, rung, op=op, columns=columns)
    _record_cursor(cursor, None)
    owner.maybe_refresh()
    errors = [stale_warning(snap)] if owner.is_stale else []
    return as_answer(Rows[EntryRow](ops=(op,), rows=(row,), errors=errors), answer)


async def _missing_path_answer(
    mount: Mount,
    op: Op,
    answer: type[A],
    path: Path,
    *,
    who: Authority,
    cursor: Cursor | None,
) -> A:
    seam = seam_address(path)
    rungs = await ask_mcp_rungs(mount, (seam,), who)
    _record_cursor(cursor, None)
    return refused(op, missing_target_error(path, rungs[seam], who, op), answer=answer)


def _paginate_server_rows(
    op: Op,
    owner: ServerSource,
    snap: ServerSnapshot,
    items: list[EntryRow],
    *,
    who: Authority,
    cursor: Cursor | None,
    pre_filtered: bool = False,
) -> Rows[EntryRow]:
    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit
    filtered = items if pre_filtered else [row for row in items if after is None or row.path > after]
    errors: list[ResultError] = []
    has_more = limit is not None and len(filtered) > limit
    if limit is not None:
        page = filtered[:limit]
    else:
        cap = vfs_deadline.current_row_ceiling()
        if cap is not None and len(filtered) > cap:
            page = filtered[:cap]
            errors.append(row_ceiling_warning(op, cap))
        else:
            page = filtered
    if page:
        owner.maybe_refresh()
        if owner.is_stale:
            errors.append(stale_warning(snap))
    elif who.is_system:
        owner.maybe_refresh()
    next_after = page[-1].path if has_more and page else None
    if cursor is not None:
        cursor.keys.append(next_after)
    return Rows[EntryRow](ops=(op,), rows=tuple(page), errors=errors, next_after=next_after)


def _finalize_tree_rows(
    entries: Sequence[tuple[ServerSource | None, ServerSnapshot | None, EntryRow]],
    *,
    cursor: Cursor | None,
    records: Mapping[Path, ResultError],
) -> Rows[EntryRow]:
    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit
    ordered = sorted(entries, key=lambda item: item[2].path)
    filtered = [item for item in ordered if after is None or item[2].path > after]
    errors: list[ResultError] = []
    has_more = limit is not None and len(filtered) > limit
    if limit is not None:
        page = filtered[:limit]
    else:
        cap = vfs_deadline.current_row_ceiling()
        if cap is not None and len(filtered) > cap:
            page = filtered[:cap]
            errors.append(row_ceiling_warning("tree", cap))
        else:
            page = filtered

    seen_servers: set[str] = set()
    rows: list[EntryRow] = []
    for owner, snap, row in page:
        rows.append(row)
        if owner is None or snap is None:
            record = records.get(Path("/".join(row.path.split("/")[:3])))
            if record is not None and record not in errors:
                errors.append(record)
            continue
        if snap.server not in seen_servers:
            seen_servers.add(snap.server)
            owner.maybe_refresh()
            if owner.is_stale:
                errors.append(stale_warning(snap))

    next_after = rows[-1].path if has_more and rows else None
    if cursor is not None:
        cursor.keys.append(next_after)
    return Rows[EntryRow](ops=("tree",), rows=tuple(rows), errors=errors, next_after=next_after)


def _unopened(name: str) -> UnopenedServer:
    server_dir = Path(f"/mcp/{name}")
    return UnopenedServer(name, server_dir, tuple((sub, Path(f"{server_dir}/{sub}")) for sub in SERVER_SUBDIRS))
