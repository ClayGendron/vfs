"""Router-served directory reads, rights questions, stale warnings, and ``exec`` refusal beneath ``/mcp``.

Every read verb targeting ``/mcp`` or a path beneath it delegates here from
``vfs.base`` after outer admission (closed check, path grammar, root mount
capabilities and masks, cursor check, hop budget, and host policies). Rights
are proved against the root storage via ``rungs_at`` at ``/.vfs/mcp/...`` in at
most two questions per call (one for a point read of a leaf, zero for the
system actor). This module imports no SDK.

This module is not public.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from vfs import deadline as vfs_deadline
from vfs.chain import judge_in_hand
from vfs.mcp_servers.snapshot import (
    SERVER_SUBDIRS,
    PromptEntry,
    ResourceEntry,
    ResourceReadResult,
    ServerSnapshot,
    ToolEntry,
)
from vfs.models import EntryRow, GrepHit
from vfs.models.entry import CALLER_FIELDS
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool, wall_truncation
from vfs.ops import GRANT_OPS, VERB_RUNGS, ByteRange, CaseMode, GrepOutputMode, Op, Rung
from vfs.paths import ROOT, ObjectKind, Path, seam_address
from vfs.pattern_matching import PatternError, ScopeChannel, compile_gates, compile_verifier, match_texts
from vfs.results import (
    ErrorKind,
    Graph,
    ResultError,
    Rows,
    Severity,
    Versions,
    as_answer,
    classified,
    refused,
)
from vfs.results.execution import ExecStreams, run_of
from vfs.shell.host import active_line_budget
from vfs.storage import SupportsRungsAt, TransportError
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.slicing import cut_row
from vfs.views import BARE_FIELDS, WALL_NARROW_HINT, bare_directory

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.mcp_servers.owner import ServerSource
    from vfs.mounts import Mount
    from vfs.results import A

# Face and seam addresses of the /mcp view head.
MCP_HEAD: Final = Path("/mcp")
MCP_SEAM_HEAD: Final = seam_address(MCP_HEAD)

# Minimum slice width for the first rights question of a paged listing beneath /mcp.
MCP_SLICE: Final = 256

# Refusal words for exec at or beneath /mcp before remote execution lands.
_EXEC_UNSUPPORTED_DETAIL: Final = "a connected server's tool cannot be run yet"
# Guidance on grep wall-time truncation over server manuals and indexes.
_GREP_WALL_HINT: Final = "narrow the pattern or add globs to match fewer server manuals"
_LIST_RANK: Final = LEVEL_RANK["list"]
_READ_RANK: Final = LEVEL_RANK["read"]


@dataclass(frozen=True, slots=True)
class McpGrepOptions:
    """Typed grep options forwarded from the router for scoped ``grep`` beneath ``/mcp``."""

    pattern: str
    case_mode: CaseMode = "sensitive"
    fixed_strings: bool = False
    word_regexp: bool = False
    invert_match: bool = False
    before_context: int = 0
    after_context: int = 0
    output_mode: GrepOutputMode = "lines"
    max_count: int | None = None


def refuse_mcp_exec(full: Path) -> ExecStreams:
    """Refuse ``exec`` at or beneath ``/mcp`` with ``vfs.unsupported`` and exit status 126."""
    err = classified(ErrorKind.unsupported, full, detail=_EXEC_UNSUPPORTED_DETAIL)
    return ExecStreams((), run_of(refused("exec", err)))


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
            return as_answer(await _answer_traverse(mount, (path,), who), answer)

        if path == MCP_HEAD:
            if op == "ls":
                return as_answer(await _ls_head(servers, mount, who, cursor=cursor), answer)
            if op == "tree":
                return as_answer(
                    await _tree_head(servers, mount, who, columns=cols, max_depth=max_depth, cursor=cursor),
                    answer,
                )
            check = await _ask_rungs(mount, (MCP_SEAM_HEAD,) if who.is_anonymous else (), who)
            need = VERB_RUNGS[op].primary
            if who.is_anonymous and LEVEL_RANK[check[MCP_SEAM_HEAD]] < LEVEL_RANK[need]:
                return refused(op, classified(ErrorKind.unauthenticated, MCP_HEAD), answer=answer)
            if op == "stat":
                return as_answer(Rows[EntryRow](ops=("stat",), rows=(bare_directory(MCP_HEAD),)), answer)
            return refused(op, classified(ErrorKind.wrong_kind, MCP_HEAD, detail="directory"), answer=answer)

        parsed = _parse_mcp_path(path)
        owner = servers.get(parsed.server)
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
    except _RungsRefusalError as exc:
        return refused(op, *exc.errors, answer=answer)


async def answer_mcp_batch(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    op: Op,
    answer: type[A],
    paths: Sequence[Path],
    *,
    who: Authority,
    columns: Collection[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
    default_deadline_ms: int = 30_000,
) -> A:
    """Answer a batched read verb over one or more ``/mcp`` paths."""
    if op == "traverse":
        try:
            return as_answer(await _answer_traverse(mount, paths, who), answer)
        except _RungsRefusalError as exc:
            return refused("traverse", *exc.errors, answer=answer)
    budget = vfs_deadline.current_read_budget() if op == "read" else None
    row_cap = vfs_deadline.current_row_ceiling() if op == "ls" else None
    rows: list[Any] = []
    errors: list[ResultError] = []
    warned_servers: set[Path] = set()
    row_capped = False

    for target in paths:
        if (budget is not None and budget.truncated) or row_capped:
            break
        part = await answer_mcp_read(
            servers,
            mount,
            op,
            answer,
            target,
            who=who,
            columns=columns,
            byte_range=byte_range,
            version=version,
            default_deadline_ms=default_deadline_ms,
        )
        assert isinstance(part, Rows), "mcp read answers carry rows"
        for err in part.errors:
            if err.severity is Severity.warning and err.kind is ErrorKind.backend_unavailable and err.path is not None:
                if err.path in warned_servers:
                    continue
                warned_servers.add(err.path)
            errors.append(err)
        for row in part.rows:
            if budget is not None:
                size = _row_body_bytes(row)
                if not budget.charge(size):
                    errors.append(_read_budget_warning(budget.limit))
                    break
            if row_cap is not None and len(rows) >= row_cap:
                row_capped = True
                break
            rows.append(row)

    if row_capped and row_cap is not None:
        errors.append(_row_ceiling_warning(op, row_cap))
    if issubclass(answer, Versions):
        return as_answer(Versions(ops=(op,), rows=tuple(rows), errors=errors), answer)
    return as_answer(Rows[EntryRow](ops=(op,), rows=tuple(rows), errors=errors), answer)


async def answer_mcp_fanout(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    op: Op,
    answer: type[A],
    roots: Sequence[Path],
    *,
    who: Authority,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    fold: bool,
    kind: ObjectKind | None = None,
    max_count: int | None = None,
    cursor: Cursor | None = None,
    columns: frozenset[str] | None = None,
    grep_options: McpGrepOptions | None = None,
) -> A:
    """Answer a scoped ``glob``, ``grep``, or ``search`` aimed at ``/mcp`` or beneath it."""
    try:
        if op == "glob":
            return as_answer(
                await _answer_glob(
                    servers,
                    mount,
                    roots,
                    who=who,
                    admissions=admissions,
                    exclusions=exclusions,
                    ext=ext,
                    ext_not=ext_not,
                    fold=fold,
                    kind=kind,
                    max_count=max_count,
                    cursor=cursor,
                    columns=columns,
                ),
                answer,
            )
        if op == "grep":
            assert grep_options is not None
            return as_answer(
                await _answer_grep(
                    servers,
                    mount,
                    roots,
                    who=who,
                    options=grep_options,
                    admissions=admissions,
                    exclusions=exclusions,
                    ext=ext,
                    ext_not=ext_not,
                    columns=columns,
                ),
                answer,
            )
        # Scoped search over /mcp returns an empty Ranking after root checks until ranked tool search lands.
        errors = await _validate_search_roots(servers, mount, roots, who)
        return answer(ops=(op,), errors=errors)
    except _RungsRefusalError as exc:
        return refused(op, *exc.errors, answer=answer)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _ParsedMcpPath(NamedTuple):
    """Structured decomposition of a face path strictly beneath ``/mcp``."""

    level: Literal["server", "subdir", "leaf"]
    server: str
    subdir: str
    leaf: str
    face: Path
    seam: Path
    requested: Path
    deeper: bool


class _LeafRef(NamedTuple):
    """Unified view of any leaf inside a server snapshot."""

    kind: Literal["tool", "prompt", "index", "resource"]
    face: Path
    seam: Path
    entry: ToolEntry | PromptEntry | ResourceEntry | None
    snapshot: ServerSnapshot


class _RungsRefusalError(Exception):
    """Raised internally when the root storage cannot answer ``rungs_at``."""

    def __init__(self, errors: list[ResultError]) -> None:
        super().__init__()
        self.errors = errors


def _parse_mcp_path(path: Path) -> _ParsedMcpPath:
    parts = path.split("/")[1:]
    assert len(parts) >= 2 and parts[0] == "mcp"
    server = parts[1]
    if len(parts) == 2:
        face = Path(f"/mcp/{server}")
        return _ParsedMcpPath("server", server, "", "", face, seam_address(face), path, False)
    subdir = parts[2]
    if len(parts) == 3:
        face = Path(f"/mcp/{server}/{subdir}")
        return _ParsedMcpPath("subdir", server, subdir, "", face, seam_address(face), path, False)
    leaf = parts[3]
    face = Path(f"/mcp/{server}/{subdir}/{leaf}")
    return _ParsedMcpPath("leaf", server, subdir, leaf, face, seam_address(face), path, len(parts) > 4)


def _root_rights_mode(mount: Mount) -> Literal["rungs_at", "no_grants", "unreadable_grants"]:
    if isinstance(mount.storage, SupportsRungsAt):
        return "rungs_at"
    if mount.declared_caps & GRANT_OPS:
        return "unreadable_grants"
    return "no_grants"


async def _ask_rungs(mount: Mount, seam_paths: Sequence[Path], who: Authority) -> dict[Path, Rung]:
    mode = _root_rights_mode(mount)
    if mode == "unreadable_grants":
        detail = "the root storage keeps grants and cannot answer rungs_at"
        raise _RungsRefusalError([classified(ErrorKind.unsupported, mount.path, detail=detail)])
    if mode == "no_grants" or who.is_system:
        return dict.fromkeys(seam_paths, "read_write")
    if not seam_paths:
        return {}
    storage = mount.storage
    assert isinstance(storage, SupportsRungsAt)
    try:
        answered = await storage.rungs_at(paths=seam_paths, authority=who)
    except TransportError as exc:
        err = classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")
        raise _RungsRefusalError([err]) from None
    if not answered.success or answered.rungs is None:
        rebased = answered.with_mount(mount.path)
        errs = list(rebased.errors) or [classified(ErrorKind.unavailable, ROOT, detail="rungs_at failed")]
        raise _RungsRefusalError(errs)
    return answered.rungs


def _dedup(paths: Iterable[Path]) -> list[Path]:
    seen: set[Path] = set()
    ordered: list[Path] = []
    for p in paths:
        if p not in seen:
            seen.add(p)
            ordered.append(p)
    return ordered


def _stale_warning(snap: ServerSnapshot) -> ResultError:
    return classified(
        ErrorKind.backend_unavailable,
        snap.server_dir,
        severity=Severity.warning,
        detail=f"the list shown for {snap.server} is the last one read; the server could not be reached",
    )


def _server_dir_seams(snap: ServerSnapshot) -> tuple[Path, Path, Path, Path]:
    return (snap.server_seam, snap.prompts_seam, snap.resources_seam, snap.tools_seam)


def _subdir_seam(snap: ServerSnapshot, subdir: str) -> Path:
    if subdir == "prompts":
        return snap.prompts_seam
    if subdir == "resources":
        return snap.resources_seam
    return snap.tools_seam


def _subdir_dir(snap: ServerSnapshot, subdir: str) -> Path:
    if subdir == "prompts":
        return snap.prompts_dir
    if subdir == "resources":
        return snap.resources_dir
    return snap.tools_dir


def _subdir_leaf_seams(snap: ServerSnapshot, subdir: str) -> tuple[Path, ...]:
    if subdir == "prompts":
        return snap.prompts_leaf_seams
    if subdir == "resources":
        return snap.resources_leaf_seams
    return snap.tools_leaf_seams


def _subdir_leaves(snap: ServerSnapshot, subdir: str) -> list[_LeafRef]:
    if subdir == "tools":
        return [_LeafRef("tool", (entry := snap.tools[name]).face, entry.seam, entry, snap) for name in snap.tool_names]
    if subdir == "prompts":
        return [
            _LeafRef("prompt", (entry := snap.prompts[name]).face, entry.seam, entry, snap)
            for name in snap.prompt_names
        ]
    items: list[_LeafRef] = [
        _LeafRef("resource", (entry := snap.resources[rid]).face, entry.seam, entry, snap) for rid in snap.resource_ids
    ]
    items.append(_LeafRef("index", snap.index_face, snap.index_seam, None, snap))
    items.sort(key=lambda leaf: leaf.face)
    return items


def _find_leaf(snap: ServerSnapshot, subdir: str, leaf_name: str) -> _LeafRef | None:
    if subdir == "tools":
        entry = snap.tools.get(leaf_name)
        return _LeafRef("tool", entry.face, entry.seam, entry, snap) if entry is not None else None
    if subdir == "prompts":
        entry = snap.prompts.get(leaf_name)
        return _LeafRef("prompt", entry.face, entry.seam, entry, snap) if entry is not None else None
    if subdir == "resources":
        if leaf_name == "index":
            return _LeafRef("index", snap.index_face, snap.index_seam, None, snap)
        res = snap.resources.get(leaf_name)
        return _LeafRef("resource", res.face, res.seam, res, snap) if res is not None else None
    return None


def _dir_visible(snap: ServerSnapshot, rungs: Mapping[Path, Rung], who: Authority) -> bool:
    if who.is_anonymous:
        return LEVEL_RANK[rungs[snap.server_seam]] >= _LIST_RANK
    if any(LEVEL_RANK[rungs[seam]] >= _LIST_RANK for seam in _server_dir_seams(snap)):
        return True
    return any(LEVEL_RANK[rungs[seam]] >= _LIST_RANK for seam in snap.all_leaf_seams if seam in rungs)


def _subdir_visible(snap: ServerSnapshot, subdir: str, rungs: Mapping[Path, Rung], who: Authority) -> bool:
    seam = _subdir_seam(snap, subdir)
    if LEVEL_RANK[rungs[seam]] >= _LIST_RANK:
        return True
    if who.is_anonymous:
        return False
    return any(LEVEL_RANK[rungs[leaf]] >= _LIST_RANK for leaf in _subdir_leaf_seams(snap, subdir) if leaf in rungs)


def _leaf_row(
    leaf: _LeafRef,
    rung: Rung,
    *,
    op: Op,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None = None,
) -> EntryRow:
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
        fields, populated = _project_fields(leaf.face, available, columns)
        if wants_caller:
            fields["can_read"] = True
            fields["can_write"] = False
            populated |= CALLER_FIELDS
        fields["populated"] = frozenset(populated)
        return EntryRow.model_validate(fields)

    text, text_bytes = _manual_text_and_bytes(leaf)
    available = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(text_bytes),
        "executable": False,
    }
    fields, populated = _project_fields(leaf.face, available, columns)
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


def _resource_body_row(
    face: Path,
    body: ResourceReadResult,
    *,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None,
) -> EntryRow:
    available: dict[str, Any] = {"executable": False}
    if body.mime_type is not None:
        available["mime_type"] = body.mime_type
    if body.size_bytes is not None:
        available["size_bytes"] = body.size_bytes
    if body.text is not None:
        available["source"] = "text"
        fields, populated = _project_fields(face, available, columns)
        if columns is None or "content" in columns:
            fields["content"] = body.text
            populated.add("content")
    else:
        assert body.data is not None
        available["source"] = "bytes"
        fields, populated = _project_fields(face, available, columns)
        if columns is None or "data" in columns:
            fields["data"] = body.data
            populated.add("data")
    fields["populated"] = frozenset(populated)
    row = EntryRow.model_validate(fields)
    if byte_range is not None:
        row = cut_row(row, byte_range, account=False, verified=False)
    return row


def _project_fields(
    face: Path,
    available: Mapping[str, Any],
    columns: frozenset[str] | None,
) -> tuple[dict[str, Any], set[str]]:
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


def _manual_text_and_bytes(leaf: _LeafRef) -> tuple[str, bytes]:
    if leaf.kind == "index":
        return leaf.snapshot.index_text, leaf.snapshot.index_bytes
    assert isinstance(leaf.entry, (ToolEntry, PromptEntry))
    return leaf.entry.manual, leaf.entry.manual_bytes


def _effective_resource_deadline(default_deadline_ms: int) -> vfs_deadline.Deadline:
    active = active_line_budget()
    if active is not None:
        return active.deadline
    return vfs_deadline.Deadline.after(default_deadline_ms / 1000.0)


async def _answer_traverse(mount: Mount, paths: Sequence[Path], who: Authority) -> Graph:
    seam_paths = (
        _dedup(MCP_SEAM_HEAD if target == MCP_HEAD else seam_address(target) for target in paths)
        if who.is_anonymous
        else ()
    )
    rungs = await _ask_rungs(mount, seam_paths, who)
    if who.is_anonymous:
        need = VERB_RUNGS["traverse"].passing or VERB_RUNGS["traverse"].primary
        errors = [
            classified(ErrorKind.unauthenticated, target)
            for target in paths
            if LEVEL_RANK[rungs[MCP_SEAM_HEAD if target == MCP_HEAD else seam_address(target)]] < LEVEL_RANK[need]
        ]
        if errors:
            return refused("traverse", *errors, answer=Graph)
    return Graph(ops=("traverse",))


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

    if limit is not None:
        first_count = max(2 * limit, MCP_SLICE)
        slice1, rest = remaining[:first_count], remaining[first_count:]
    else:
        slice1, rest = remaining, []

    seams1: list[Path] = []
    if who.is_anonymous or ordered:
        seams1.append(MCP_SEAM_HEAD)
    for _name, _owner, snap in slice1:
        if who.is_anonymous:
            seams1.append(snap.server_seam)
        else:
            seams1.extend(_server_dir_seams(snap))

    rungs = await _ask_rungs(mount, _dedup(seams1), who)
    if who.is_anonymous and LEVEL_RANK[rungs[MCP_SEAM_HEAD]] < _LIST_RANK:
        _record_cursor(cursor, None)
        return refused("ls", classified(ErrorKind.unauthenticated, MCP_HEAD))

    if who.is_anonymous:
        visible = [(owner, snap) for _n, owner, snap in slice1 if LEVEL_RANK[rungs[snap.server_seam]] >= _LIST_RANK]
        if limit is not None and len(visible) < limit + 1 and rest:
            rungs2 = await _ask_rungs(mount, [snap.server_seam for _n, _o, snap in rest], who)
            visible.extend(
                (owner, snap) for _n, owner, snap in rest if LEVEL_RANK[rungs2[snap.server_seam]] >= _LIST_RANK
            )
    else:
        decided1: list[tuple[ServerSource, ServerSnapshot, bool]] = []
        undecided_seams: list[Path] = []
        decided_yes_before_undecided = 0
        saw_undecided = False
        for _n, owner, snap in slice1:
            is_yes = any(LEVEL_RANK[rungs[s]] >= _LIST_RANK for s in _server_dir_seams(snap))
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
                seams2.extend(_server_dir_seams(snap))
                seams2.extend(snap.all_leaf_seams)
            rungs2 = await _ask_rungs(mount, _dedup(seams2), who)
            rungs_all.update(rungs2)

        visible = [
            (owner, snap)
            for _n, owner, snap in (*slice1, *(rest if need_q2 else ()))
            if _dir_visible(snap, rungs_all, who)
        ]

    errors: list[ResultError] = []
    has_more = limit is not None and len(visible) > limit
    if limit is not None:
        page_items = visible[:limit]
    else:
        cap = vfs_deadline.current_row_ceiling()
        if cap is not None and len(visible) > cap:
            page_items = visible[:cap]
            errors.append(_row_ceiling_warning("ls", cap))
        else:
            page_items = visible

    rows: list[EntryRow] = []
    for owner, snap in page_items:
        rows.append(bare_directory(snap.server_dir))
        owner.maybe_refresh()
        if owner.is_stale:
            errors.append(_stale_warning(snap))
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
    seams1: list[Path] = [MCP_SEAM_HEAD] if (who.is_anonymous or ordered) else []
    for _n, _o, snap in ordered:
        seams1.extend(_server_dir_seams(snap))
    rungs1 = await _ask_rungs(mount, _dedup(seams1), who)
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
                    if LEVEL_RANK[rungs1[_subdir_seam(snap, sub)]] >= _LIST_RANK:
                        seams2.extend(_subdir_leaf_seams(snap, sub))
        else:
            if need_leaves_for_rows or not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in _server_dir_seams(snap)):
                seams2.extend(snap.all_leaf_seams)
            elif max_depth is not None and max_depth >= 2:
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs1[_subdir_seam(snap, sub)]] < _LIST_RANK:
                        seams2.extend(_subdir_leaf_seams(snap, sub))

    if seams2:
        rungs_all.update(await _ask_rungs(mount, _dedup(seams2), who))

    all_rows: list[tuple[ServerSource, ServerSnapshot, EntryRow]] = []
    for _n, owner, snap in ordered:
        if not _dir_visible(snap, rungs_all, who):
            continue
        all_rows.append((owner, snap, bare_directory(snap.server_dir)))
        if max_depth is None or max_depth >= 2:
            for sub in SERVER_SUBDIRS:
                if not _subdir_visible(snap, sub, rungs_all, who):
                    continue
                all_rows.append((owner, snap, bare_directory(_subdir_dir(snap, sub))))
                if max_depth is None or max_depth >= 3:
                    for leaf in _subdir_leaves(snap, sub):
                        rung = rungs_all.get(leaf.seam, "none")
                        if LEVEL_RANK[rung] >= _LIST_RANK:
                            all_rows.append((owner, snap, _leaf_row(leaf, rung, op="tree", columns=columns)))

    return _finalize_tree_rows(all_rows, cursor=cursor)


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

    seams1 = (snap.server_seam,) if (who.is_anonymous and op not in ("ls", "tree")) else _server_dir_seams(snap)
    rungs1 = await _ask_rungs(mount, seams1, who)
    need = VERB_RUNGS[op].primary
    if who.is_anonymous and LEVEL_RANK[rungs1[snap.server_seam]] < LEVEL_RANK[need]:
        _record_cursor(cursor, None)
        return refused(op, classified(ErrorKind.unauthenticated, path), answer=answer)

    rungs_all = dict(rungs1)
    seams2: list[Path] = []
    if not who.is_anonymous:
        if op in ("stat", "read", "versions"):
            if not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in _server_dir_seams(snap)):
                seams2.extend(snap.all_leaf_seams)
        elif op == "ls":
            for sub in SERVER_SUBDIRS:
                if LEVEL_RANK[rungs1[_subdir_seam(snap, sub)]] < _LIST_RANK:
                    seams2.extend(_subdir_leaf_seams(snap, sub))
        elif op == "tree":
            if (
                max_depth is None
                or max_depth >= 2
                or not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in _server_dir_seams(snap))
            ):
                seams2.extend(snap.all_leaf_seams)
            else:
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs1[_subdir_seam(snap, sub)]] < _LIST_RANK:
                        seams2.extend(_subdir_leaf_seams(snap, sub))
    elif op == "tree" and (max_depth is None or max_depth >= 2):
        for sub in SERVER_SUBDIRS:
            if LEVEL_RANK[rungs1[_subdir_seam(snap, sub)]] >= _LIST_RANK:
                seams2.extend(_subdir_leaf_seams(snap, sub))

    if seams2:
        rungs_all.update(await _ask_rungs(mount, _dedup(seams2), who))

    if not _dir_visible(snap, rungs_all, who):
        _record_cursor(cursor, None)
        return refused(op, classified(ErrorKind.not_found, path), answer=answer)

    if op == "stat":
        owner.maybe_refresh()
        errors = [_stale_warning(snap)] if owner.is_stale else []
        return as_answer(Rows[EntryRow](ops=("stat",), rows=(bare_directory(snap.server_dir),), errors=errors), answer)

    if op in ("read", "versions"):
        return refused(op, classified(ErrorKind.wrong_kind, path, detail="directory"), answer=answer)

    if op == "ls":
        visible_dirs = [
            bare_directory(_subdir_dir(snap, sub))
            for sub in SERVER_SUBDIRS
            if _subdir_visible(snap, sub, rungs_all, who)
        ]
        return as_answer(_paginate_server_rows("ls", owner, snap, visible_dirs, who=who, cursor=cursor), answer)

    # op == "tree"
    all_rows: list[tuple[ServerSource, ServerSnapshot, EntryRow]] = []
    for sub in SERVER_SUBDIRS:
        if not _subdir_visible(snap, sub, rungs_all, who):
            continue
        all_rows.append((owner, snap, bare_directory(_subdir_dir(snap, sub))))
        if max_depth is None or max_depth >= 2:
            for leaf in _subdir_leaves(snap, sub):
                rung = rungs_all.get(leaf.seam, "none")
                if LEVEL_RANK[rung] >= _LIST_RANK:
                    all_rows.append((owner, snap, _leaf_row(leaf, rung, op="tree", columns=columns)))
    return as_answer(_finalize_tree_rows(all_rows, cursor=cursor), answer)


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

    dir_seam = _subdir_seam(snap, subdir)
    dir_face = _subdir_dir(snap, subdir)
    if op in ("stat", "read", "versions"):
        rungs1 = await _ask_rungs(mount, (dir_seam,), who)
        need = VERB_RUNGS[op].primary
        if who.is_anonymous and LEVEL_RANK[rungs1[dir_seam]] < LEVEL_RANK[need]:
            return refused(op, classified(ErrorKind.unauthenticated, path), answer=answer)
        rungs_all = dict(rungs1)
        if not who.is_anonymous and LEVEL_RANK[rungs1[dir_seam]] < _LIST_RANK:
            leaf_seams = _subdir_leaf_seams(snap, subdir)
            if leaf_seams:
                rungs_all.update(await _ask_rungs(mount, leaf_seams, who))
        if not _subdir_visible(snap, subdir, rungs_all, who):
            return refused(op, classified(ErrorKind.not_found, path), answer=answer)
        if op == "stat":
            owner.maybe_refresh()
            errors = [_stale_warning(snap)] if owner.is_stale else []
            return as_answer(Rows[EntryRow](ops=("stat",), rows=(bare_directory(dir_face),), errors=errors), answer)
        return refused(op, classified(ErrorKind.wrong_kind, path, detail="directory"), answer=answer)

    leaves = _subdir_leaves(snap, subdir)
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
    rungs1 = await _ask_rungs(mount, _dedup(seams1), who)
    if who.is_anonymous and LEVEL_RANK[rungs1[dir_seam]] < _LIST_RANK:
        _record_cursor(cursor, None)
        return refused(op, classified(ErrorKind.unauthenticated, path), answer=answer)

    visible1 = [(leaf, rung) for leaf in slice1 if LEVEL_RANK[(rung := rungs1[leaf.seam])] >= _LIST_RANK]
    dir_open = LEVEL_RANK[rungs1[dir_seam]] >= _LIST_RANK
    need_for_page = limit is not None and len(visible1) < limit + 1 and bool(rest)
    need_for_road = (not who.is_anonymous) and (not dir_open) and (not visible1) and bool(earlier or rest)

    rungs_all = dict(rungs1)
    if need_for_page or need_for_road:
        seams2: list[Path] = [leaf.seam for leaf in rest]
        if need_for_road:
            seams2.extend(leaf.seam for leaf in earlier)
        rungs_all.update(await _ask_rungs(mount, _dedup(seams2), who))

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

    rows = [_leaf_row(leaf, rung, op=op, columns=columns) for leaf, rung in visible]
    return as_answer(
        _paginate_server_rows(op, owner, snap, rows, who=who, cursor=cursor, pre_filtered=True),
        answer,
    )


async def _answer_leaf(
    owner: ServerSource | None,
    snap: ServerSnapshot | None,
    parsed: _ParsedMcpPath,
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
    leaf = _find_leaf(snap, parsed.subdir, parsed.leaf) if snap is not None else None
    ask_seam = leaf.seam if leaf is not None else seam_address(parsed.requested)
    rungs = await _ask_rungs(mount, (ask_seam,), who)

    rung = rungs[ask_seam]
    need = VERB_RUNGS[op].primary
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[need]:
        _record_cursor(cursor, None)
        return refused(op, classified(ErrorKind.unauthenticated, parsed.requested), answer=answer)
    if LEVEL_RANK[rung] < _LIST_RANK or leaf is None or owner is None or snap is None:
        _record_cursor(cursor, None)
        return refused(op, classified(ErrorKind.not_found, parsed.requested), answer=answer)
    if parsed.deeper:
        _record_cursor(cursor, None)
        return refused(op, classified(ErrorKind.wrong_kind, leaf.face, detail="file"), answer=answer)

    if op == "versions":
        return refused("versions", classified(ErrorKind.not_found, leaf.face), answer=answer)

    if op == "read":
        if LEVEL_RANK[rung] < _READ_RANK:
            return refused("read", classified(ErrorKind.permission_denied, leaf.face), answer=answer)
        if version is not None:
            return refused("read", classified(ErrorKind.not_found, leaf.face), answer=answer)
        if leaf.kind == "resource":
            assert isinstance(leaf.entry, ResourceEntry)
            deadline = _effective_resource_deadline(default_deadline_ms)
            fetched = await owner.read_resource(leaf.entry.uri, deadline)
            if fetched.error_kind is not None:
                return refused("read", classified(fetched.error_kind, leaf.face, detail=fetched.detail), answer=answer)
            row = _resource_body_row(leaf.face, fetched, columns=columns, byte_range=byte_range)
            return as_answer(Rows[EntryRow](ops=("read",), rows=(row,)), answer)
        row = _leaf_row(leaf, rung, op="read", columns=columns, byte_range=byte_range)
        owner.maybe_refresh()
        errors = [_stale_warning(snap)] if owner.is_stale else []
        return as_answer(Rows[EntryRow](ops=("read",), rows=(row,), errors=errors), answer)

    row = _leaf_row(leaf, rung, op=op, columns=columns)
    _record_cursor(cursor, None)
    owner.maybe_refresh()
    errors = [_stale_warning(snap)] if owner.is_stale else []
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
    rungs = await _ask_rungs(mount, (seam,), who)
    _record_cursor(cursor, None)
    need = VERB_RUNGS[op].primary
    if who.is_anonymous and LEVEL_RANK[rungs[seam]] < LEVEL_RANK[need]:
        return refused(op, classified(ErrorKind.unauthenticated, path), answer=answer)
    return refused(op, classified(ErrorKind.not_found, path), answer=answer)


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
            errors.append(_row_ceiling_warning(op, cap))
        else:
            page = filtered
    if page:
        owner.maybe_refresh()
        if owner.is_stale:
            errors.append(_stale_warning(snap))
    elif who.is_system:
        owner.maybe_refresh()
    next_after = page[-1].path if has_more and page else None
    if cursor is not None:
        cursor.keys.append(next_after)
    return Rows[EntryRow](ops=(op,), rows=tuple(page), errors=errors, next_after=next_after)


def _finalize_tree_rows(
    entries: list[tuple[ServerSource, ServerSnapshot, EntryRow]],
    *,
    cursor: Cursor | None,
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
            errors.append(_row_ceiling_warning("tree", cap))
        else:
            page = filtered

    seen_servers: set[str] = set()
    rows: list[EntryRow] = []
    for owner, snap, row in page:
        rows.append(row)
        if snap.server not in seen_servers:
            seen_servers.add(snap.server)
            owner.maybe_refresh()
            if owner.is_stale:
                errors.append(_stale_warning(snap))

    next_after = rows[-1].path if has_more and rows else None
    if cursor is not None:
        cursor.keys.append(next_after)
    return Rows[EntryRow](ops=("tree",), rows=tuple(rows), errors=errors, next_after=next_after)


@dataclass(frozen=True, slots=True)
class _RootHead:
    """Validated ``/mcp`` fanout root."""


@dataclass(frozen=True, slots=True)
class _RootServer:
    """Validated ``/mcp/<server>`` fanout root."""

    owner: ServerSource
    snap: ServerSnapshot


@dataclass(frozen=True, slots=True)
class _RootSubdir:
    """Validated ``/mcp/<server>/<subdir>`` fanout root."""

    owner: ServerSource
    snap: ServerSnapshot
    subdir: str


@dataclass(frozen=True, slots=True)
class _RootLeaf:
    """Validated leaf fanout root beneath ``/mcp``."""

    owner: ServerSource
    snap: ServerSnapshot
    leaf: _LeafRef
    rung: Rung


def _classify_fanout_root(
    root: Path,
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    rungs: Mapping[Path, Rung],
    who: Authority,
    op: Op,
) -> _RootHead | _RootServer | _RootSubdir | _RootLeaf | ResultError:
    """Validate and classify one fanout root beneath ``/mcp`` against pre-fetched *rungs*."""
    need = LEVEL_RANK[VERB_RUNGS[op].primary]
    if root == MCP_HEAD:
        if who.is_anonymous and LEVEL_RANK[rungs[MCP_SEAM_HEAD]] < need:
            return classified(ErrorKind.unauthenticated, MCP_HEAD)
        return _RootHead()

    parsed = _parse_mcp_path(root)
    pair = snaps.get(parsed.server)
    if pair is None:
        return _missing_root_error(root, rungs[seam_address(root)], who, op)
    owner, snap = pair
    if parsed.level == "server":
        if who.is_anonymous and LEVEL_RANK[rungs[snap.server_seam]] < need:
            return classified(ErrorKind.unauthenticated, root)
        if not _dir_visible(snap, rungs, who):
            return classified(ErrorKind.not_found, root)
        return _RootServer(owner, snap)
    if parsed.level == "subdir":
        if parsed.subdir not in SERVER_SUBDIRS:
            return _missing_root_error(root, rungs[seam_address(root)], who, op)
        sub_seam = _subdir_seam(snap, parsed.subdir)
        if who.is_anonymous and LEVEL_RANK[rungs[sub_seam]] < need:
            return classified(ErrorKind.unauthenticated, root)
        if not _subdir_visible(snap, parsed.subdir, rungs, who):
            return classified(ErrorKind.not_found, root)
        return _RootSubdir(owner, snap, parsed.subdir)

    leaf = _find_leaf(snap, parsed.subdir, parsed.leaf)
    ask_seam = leaf.seam if leaf is not None else seam_address(root)
    rung = rungs[ask_seam]
    if who.is_anonymous and LEVEL_RANK[rung] < need:
        return classified(ErrorKind.unauthenticated, root)
    if LEVEL_RANK[rung] < _LIST_RANK or leaf is None:
        return classified(ErrorKind.not_found, root)
    if parsed.deeper:
        return classified(ErrorKind.wrong_kind, leaf.face, detail="file")
    return _RootLeaf(owner, snap, leaf, rung)


async def _answer_glob(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    fold: bool,
    kind: ObjectKind | None,
    max_count: int | None,
    cursor: Cursor | None,
    columns: frozenset[str] | None,
) -> Rows[EntryRow]:
    snaps: dict[str, tuple[ServerSource, ServerSnapshot]] = {
        name: (owner, owner.snapshot) for name, owner in sorted(servers.items())
    }
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="glob")

    errors: list[ResultError] = []
    valid_roots: list[Path] = []
    root_rows: list[tuple[ServerSource | None, ServerSnapshot | None, EntryRow]] = []
    child_rows: list[tuple[ServerSource, ServerSnapshot, EntryRow]] = []
    seen_roots: set[Path] = set()
    seen_children: set[Path] = set()

    for root in roots:
        target = _classify_fanout_root(root, snaps, rungs, who, "glob")
        if isinstance(target, ResultError):
            errors.append(target)
            continue
        if isinstance(target, _RootHead):
            valid_roots.append(MCP_HEAD)
            if MCP_HEAD not in seen_roots:
                seen_roots.add(MCP_HEAD)
                root_rows.append((None, None, bare_directory(MCP_HEAD)))
            for owner, snap in snaps.values():
                _append_server_descendants(
                    owner, snap, rungs, who, columns, seen_children, child_rows, include_server=True
                )
        elif isinstance(target, _RootServer):
            valid_roots.append(target.snap.server_dir)
            if target.snap.server_dir not in seen_roots:
                seen_roots.add(target.snap.server_dir)
                root_rows.append((target.owner, target.snap, bare_directory(target.snap.server_dir)))
            _append_server_descendants(
                target.owner, target.snap, rungs, who, columns, seen_children, child_rows, include_server=False
            )
        elif isinstance(target, _RootSubdir):
            sub_dir = _subdir_dir(target.snap, target.subdir)
            valid_roots.append(sub_dir)
            if sub_dir not in seen_roots:
                seen_roots.add(sub_dir)
                root_rows.append((target.owner, target.snap, bare_directory(sub_dir)))
            for leaf in _subdir_leaves(target.snap, target.subdir):
                rung = rungs.get(leaf.seam, "none")
                if LEVEL_RANK[rung] >= _LIST_RANK and leaf.face not in seen_children:
                    seen_children.add(leaf.face)
                    child_rows.append((target.owner, target.snap, _leaf_row(leaf, rung, op="glob", columns=columns)))
        else:
            valid_roots.append(target.leaf.face)
            if target.leaf.face not in seen_roots:
                seen_roots.add(target.leaf.face)
                root_rows.append(
                    (target.owner, target.snap, _leaf_row(target.leaf, target.rung, op="glob", columns=columns))
                )

    if not valid_roots:
        _record_cursor(cursor, None)
        return Rows[EntryRow](ops=("glob",), errors=errors)

    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit
    deadline = vfs_deadline.Deadline.after(vfs_deadline.WALL_TIME_BUDGET)
    matched: dict[Path, tuple[ServerSource | None, ServerSnapshot | None, EntryRow]] = {}
    completed = True
    name_arms = tuple(arm for arm in admissions if "/" not in arm)
    if name_arms and root_rows:
        root_gates = compile_gates(name_arms, exclusions, ext=ext, ext_not=ext_not, fold=fold)
        by_path = {row.path: (o, s, row) for o, s, row in root_rows}
        kept_roots, ok = await judge_in_hand(root_gates, [r for _o, _s, r in root_rows], deadline)
        completed = completed and ok
        for row in kept_roots:
            if (kind is None or row.kind == kind) and (after is None or row.path > after):
                matched[row.path] = by_path[row.path]
    if child_rows:
        scope = ScopeChannel(roots=tuple(valid_roots), arms=admissions, arms_not=exclusions)
        child_gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope, fold=fold)
        by_path = {row.path: (o, s, row) for o, s, row in child_rows}
        kept_children, ok = await judge_in_hand(child_gates, [r for _o, _s, r in child_rows], deadline)
        completed = completed and ok
        for row in kept_children:
            if (kind is None or row.kind == kind) and (after is None or row.path > after):
                matched.setdefault(row.path, by_path[row.path])

    ordered = [matched[p] for p in sorted(matched)]
    next_after: Path | None = None
    if cursor is not None:
        if limit is not None and len(ordered) > limit:
            ordered = ordered[:limit]
            next_after = ordered[-1][2].path
        cursor.keys.append(next_after)
    elif max_count is not None:
        ordered = ordered[:max_count]
    else:
        cap = vfs_deadline.current_row_ceiling()
        if cap is not None and len(ordered) > cap:
            ordered = ordered[:cap]
            errors.append(_row_ceiling_warning("glob", cap))
    if not completed:
        errors.append(wall_truncation(WALL_NARROW_HINT))

    seen_servers: set[str] = set()
    rows: list[EntryRow] = []
    for owner, snap, row in ordered:
        rows.append(row)
        if owner is not None and snap is not None and snap.server not in seen_servers:
            seen_servers.add(snap.server)
            owner.maybe_refresh()
            if owner.is_stale:
                errors.append(_stale_warning(snap))
    return Rows[EntryRow](ops=("glob",), rows=tuple(rows), errors=errors, next_after=next_after)


async def _answer_grep(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    options: McpGrepOptions,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    columns: frozenset[str] | None,
) -> Rows[GrepHit]:
    try:
        verifier = compile_verifier(
            options.pattern,
            fixed_strings=options.fixed_strings,
            word_regexp=options.word_regexp,
            case_mode=options.case_mode,
        )
    except PatternError as exc:
        return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))

    snaps: dict[str, tuple[ServerSource, ServerSnapshot]] = {
        name: (owner, owner.snapshot) for name, owner in sorted(servers.items())
    }
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="grep")

    errors: list[ResultError] = []
    candidates: dict[Path, tuple[ServerSource, _LeafRef, Rung]] = {}
    dir_roots: list[Path] = []

    for root in roots:
        target = _classify_fanout_root(root, snaps, rungs, who, "grep")
        if isinstance(target, ResultError):
            errors.append(target)
            continue
        if isinstance(target, _RootHead):
            dir_roots.append(MCP_HEAD)
            for owner, snap in snaps.values():
                _collect_grep_leaves(owner, snap, rungs, who, candidates)
        elif isinstance(target, _RootServer):
            dir_roots.append(target.snap.server_dir)
            _collect_grep_leaves(target.owner, target.snap, rungs, who, candidates)
        elif isinstance(target, _RootSubdir):
            dir_roots.append(_subdir_dir(target.snap, target.subdir))
            _collect_grep_leaves(target.owner, target.snap, rungs, who, candidates, only_subdir=target.subdir)
        elif target.leaf.kind != "resource" and LEVEL_RANK[target.rung] >= _READ_RANK:
            candidates[target.leaf.face] = (target.owner, target.leaf, target.rung)

    if not candidates:
        return Rows[GrepHit](ops=("grep",), errors=errors)

    deadline = vfs_deadline.Deadline.after(vfs_deadline.WALL_TIME_BUDGET)
    ordered_paths = sorted(candidates)
    if admissions or exclusions or ext or ext_not:
        probe_rows = [
            EntryRow.model_validate({"path": p, "kind": "file", "populated": BARE_FIELDS}) for p in ordered_paths
        ]
        if dir_roots:
            scope = ScopeChannel(roots=tuple(dir_roots), arms=admissions or ("**",), arms_not=exclusions)
            gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope)
        else:
            gates = compile_gates(admissions or ("**",), exclusions, ext=ext, ext_not=ext_not)
        kept, ok = await judge_in_hand(gates, probe_rows, deadline)
        if not ok:
            errors.append(wall_truncation(_GREP_WALL_HINT))
        ordered_paths = [row.path for row in kept]
        if not ordered_paths:
            return Rows[GrepHit](ops=("grep",), errors=errors)

    texts = [(path, _manual_text_and_bytes(candidates[path][1])[0]) for path in ordered_paths]

    def _run_match() -> tuple[list[Any], bool]:
        return match_texts(
            texts,
            verifier,
            invert=options.invert_match,
            before=options.before_context,
            after=options.after_context,
            mode=options.output_mode,
            cap=options.max_count,
            budget=deadline.remaining(),
        )

    if len(texts) >= MEASURE_OFFLOAD_ITEMS:
        verdicts, completed = await call_offloaded(offload_pool(), _run_match)
    else:
        verdicts, completed = _run_match()
    if not completed:
        errors.append(wall_truncation(_GREP_WALL_HINT))

    hits: list[GrepHit] = []
    seen_servers: set[str] = set()
    for path, verdict in zip(ordered_paths, verdicts, strict=True):
        if verdict is None:
            continue
        owner, leaf, _rung = candidates[path]
        hits.append(
            _grep_hit(
                leaf,
                lines=tuple(verdict.lines) if verdict.lines is not None else None,
                count=verdict.count,
                output_mode=options.output_mode,
                columns=columns,
            )
        )
        if leaf.snapshot.server not in seen_servers:
            seen_servers.add(leaf.snapshot.server)
            owner.maybe_refresh()
            if owner.is_stale:
                errors.append(_stale_warning(leaf.snapshot))

    return Rows[GrepHit](ops=("grep",), rows=tuple(hits), errors=errors)


async def _validate_search_roots(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    roots: Sequence[Path],
    who: Authority,
) -> list[ResultError]:
    snaps = {name: (owner, owner.snapshot) for name, owner in sorted(servers.items())}
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="search")
    errors: list[ResultError] = []
    for root in roots:
        target = _classify_fanout_root(root, snaps, rungs, who, "search")
        if isinstance(target, ResultError):
            errors.append(target)
    return errors


async def _collect_fanout_rungs(
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    op: Op,
) -> dict[Path, Rung]:
    """Prove all directory and leaf rights across *roots* in at most two ``rungs_at`` questions."""
    seams1: list[Path] = []
    seams2: list[Path] = []
    for root in roots:
        if root == MCP_HEAD:
            if who.is_anonymous or snaps:
                seams1.append(MCP_SEAM_HEAD)
            for _owner, snap in snaps.values():
                seams1.extend(_server_dir_seams(snap))
                seams2.extend(snap.all_leaf_seams)
            continue
        parsed = _parse_mcp_path(root)
        pair = snaps.get(parsed.server)
        if pair is None:
            seams1.append(seam_address(root))
            continue
        _owner, snap = pair
        if parsed.level == "server":
            seams1.extend(_server_dir_seams(snap))
            seams2.extend(snap.all_leaf_seams)
        elif parsed.level == "subdir":
            if parsed.subdir in SERVER_SUBDIRS:
                seams1.append(_subdir_seam(snap, parsed.subdir))
                seams2.extend(_subdir_leaf_seams(snap, parsed.subdir))
            else:
                seams1.append(seam_address(root))
        else:
            leaf = _find_leaf(snap, parsed.subdir, parsed.leaf)
            seams1.append(leaf.seam if leaf is not None else seam_address(root))

    rungs1 = await _ask_rungs(mount, _dedup(seams1), who)
    rungs_all = dict(rungs1)
    remaining = [s for s in _dedup(seams2) if s not in rungs_all]
    anon_head_blocked = (
        who.is_anonymous
        and MCP_HEAD in roots
        and LEVEL_RANK[rungs1[MCP_SEAM_HEAD]] < LEVEL_RANK[VERB_RUNGS[op].primary]
    )
    if remaining and not anon_head_blocked:
        rungs_all.update(await _ask_rungs(mount, remaining, who))
    return rungs_all


def _append_server_descendants(
    owner: ServerSource,
    snap: ServerSnapshot,
    rungs: Mapping[Path, Rung],
    who: Authority,
    columns: frozenset[str] | None,
    seen: set[Path],
    out: list[tuple[ServerSource, ServerSnapshot, EntryRow]],
    *,
    include_server: bool,
) -> None:
    if not _dir_visible(snap, rungs, who):
        return
    if include_server and snap.server_dir not in seen:
        seen.add(snap.server_dir)
        out.append((owner, snap, bare_directory(snap.server_dir)))
    for sub in SERVER_SUBDIRS:
        if not _subdir_visible(snap, sub, rungs, who):
            continue
        sub_dir = _subdir_dir(snap, sub)
        if sub_dir not in seen:
            seen.add(sub_dir)
            out.append((owner, snap, bare_directory(sub_dir)))
        for leaf in _subdir_leaves(snap, sub):
            rung = rungs.get(leaf.seam, "none")
            if LEVEL_RANK[rung] >= _LIST_RANK and leaf.face not in seen:
                seen.add(leaf.face)
                out.append((owner, snap, _leaf_row(leaf, rung, op="glob", columns=columns)))


def _collect_grep_leaves(
    owner: ServerSource,
    snap: ServerSnapshot,
    rungs: Mapping[Path, Rung],
    who: Authority,
    out: dict[Path, tuple[ServerSource, _LeafRef, Rung]],
    *,
    only_subdir: str | None = None,
) -> None:
    if only_subdir is None and who.is_anonymous and LEVEL_RANK[rungs.get(snap.server_seam, "none")] < _READ_RANK:
        return
    subdirs = (only_subdir,) if only_subdir is not None else SERVER_SUBDIRS
    for sub in subdirs:
        if who.is_anonymous and LEVEL_RANK[rungs.get(_subdir_seam(snap, sub), "none")] < _READ_RANK:
            continue
        for leaf in _subdir_leaves(snap, sub):
            if leaf.kind == "resource":
                continue
            rung = rungs.get(leaf.seam, "none")
            if LEVEL_RANK[rung] >= _READ_RANK:
                out[leaf.face] = (owner, leaf, rung)


def _grep_hit(
    leaf: _LeafRef,
    *,
    lines: tuple[Any, ...] | None,
    count: int | None,
    output_mode: GrepOutputMode,
    columns: frozenset[str] | None,
) -> GrepHit:
    text, text_bytes = _manual_text_and_bytes(leaf)
    available = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(text_bytes),
        "executable": False,
    }
    fields, populated = _project_fields(leaf.face, available, columns)
    if columns is not None and "content" in columns and output_mode == "lines":
        fields["content"] = text
        populated.add("content")
    if lines is not None:
        fields["lines"] = lines
        populated.add("lines")
    if count is not None:
        fields["count"] = count
        populated.add("count")
    fields["populated"] = frozenset(populated)
    return GrepHit.model_validate(fields)


def _missing_root_error(root: Path, rung: Rung, who: Authority, op: Op) -> ResultError:
    need = VERB_RUNGS[op].primary
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[need]:
        return classified(ErrorKind.unauthenticated, root)
    return classified(ErrorKind.not_found, root)


def _row_body_bytes(row: EntryRow) -> int:
    if row.data is not None:
        return len(row.data)
    if row.content is not None:
        return len(row.content.encode("utf-8"))
    return 0


def _read_budget_warning(limit: int) -> ResultError:
    detail = f"batch read reached the {limit}-byte wire ceiling; read remaining paths in smaller batches or with range"
    return classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data={"read_bytes": limit})


def _row_ceiling_warning(op: Op, cap: int) -> ResultError:
    return classified(
        ErrorKind.truncated,
        severity=Severity.warning,
        detail=f"{op} reached the {cap}-row ceiling; narrow the path",
    )
