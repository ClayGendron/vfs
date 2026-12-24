"""Scoped ``glob``, ``grep``, and ``search`` fanout beneath ``/mcp``.

Every fanout read proves directory and leaf rights in at most two ``rungs_at``
questions per call, and one more for each unopened server that acts as its caller
and that the roots of a ``glob`` or ``grep`` name. It evaluates per-root anonymous
blocks independently across sibling roots, and never touches live
``resources/read`` during ``grep``.

This module is not public.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, Final

from vfs import deadline as vfs_deadline
from vfs.chain import judge_in_hand
from vfs.listing import PathFilters
from vfs.manual_search import SEARCH_WALL_HINT, HeadSearch, ManualPart, ServerBudget, rank_parts
from vfs.mcp_servers.directory import (
    ABOVE_DETAIL,
    MCP_HEAD,
    MCP_SEAM_HEAD,
    SEARCH_DETAIL,
    LeafRef,
    McpHeadTarget,
    McpServerTarget,
    McpSubdirTarget,
    RungsRefusalError,
    ask_mcp_rungs,
    classify_mcp_target,
    dir_visible,
    effective_mcp_deadline,
    is_executable_leaf,
    leaf_ask_seam,
    leaf_row,
    manual_text_and_bytes,
    parse_mcp_path,
    project_fields,
    stale_warning,
    subdir_leaves,
    subdir_visible,
    unopened_record,
    unopened_rows,
    unopened_servers,
    unopened_visible,
)
from vfs.mcp_servers.pool import OPEN_TIMEOUT_DETAIL, PoolRefusal
from vfs.mcp_servers.registry import CallerServers
from vfs.mcp_servers.snapshot import SERVER_SUBDIRS, ServerSnapshot
from vfs.models import EntryRow, GrepHit
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool, wall_truncation
from vfs.ops import VERB_RUNGS, GrepOutputMode, Op, Rung
from vfs.paths import ObjectKind, Path, seam_address
from vfs.pattern_matching import (
    PatternError,
    ScopeChannel,
    compile_gates,
    compile_verifier,
    match_texts,
)
from vfs.results import ErrorKind, Ranking, ResultError, Rows, as_answer, classified, refused
from vfs.storage.grants import LEVEL_RANK
from vfs.views import (
    WALL_NARROW_HINT,
    GrepViewOptions,
    bare_directory,
    bare_file,
    dedup_seams,
    row_ceiling_warning,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.mcp_servers.directory import UnopenedServer
    from vfs.mcp_servers.owner import ServerSource
    from vfs.mounts import Mount
    from vfs.results import A

# Guidance on grep wall-time truncation over server manuals and indexes.
_GREP_WALL_HINT: Final = "narrow the pattern or add globs to match fewer server manuals"
_LIST_RANK: Final = LEVEL_RANK["list"]
_READ_RANK: Final = LEVEL_RANK["read"]
_RUN_RANK: Final = LEVEL_RANK[VERB_RUNGS["exec"].primary]


# ---------------------------------------------------------------------------
# Entry point: scoped glob, grep, and search beneath /mcp
# ---------------------------------------------------------------------------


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
    grep_options: GrepViewOptions | None = None,
    default_deadline_ms: int = 30_000,
) -> A:
    """Answer a scoped ``glob`` or ``grep`` aimed at ``/mcp`` or beneath it, as :func:`answer_mcp_search` a search.

    A ``glob`` or ``grep`` rooted at or beneath a server that acts as its caller opens the caller's
    connection first, as a first read does; one rooted at ``/mcp`` opens nothing. One deadline, made
    here, bounds the opens of every server the roots name.
    """
    try:
        if isinstance(servers, CallerServers):
            deadline = effective_mcp_deadline(default_deadline_ms)
            refusals, roots = await _open_beneath(servers, mount, roots, who, deadline)
            if not roots:
                return refused(op, *refusals, answer=answer)
        else:
            refusals = []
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
                    refusals=refusals,
                ),
                answer,
            )
        assert op == "grep" and grep_options is not None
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
                refusals=refusals,
            ),
            answer,
        )
    except RungsRefusalError as exc:
        return refused(op, *exc.errors, answer=answer)


# ---------------------------------------------------------------------------
# Ranked search over the servers' tool manuals
# ---------------------------------------------------------------------------


async def answer_mcp_search(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    roots: Sequence[Path],
    *,
    above: bool,
    who: Authority,
    filters: PathFilters,
    search: HeadSearch,
    budgets: Mapping[str, ServerBudget],
) -> Ranking:
    """Rank the manuals of the servers' tools the caller may read, for a search rooted at *roots* or above.

    *above* says the search also reaches the servers from ``/``, by naming it or by naming no path. Only
    the snapshots held are read: no connection is opened, and a server that acts as its caller is read
    through the caller's own live connection alone. The *roots* are proven first, by at most two
    ``rungs_at`` questions, and none where there are none. A root that is refused is an error for that
    root, and the search goes on with the others. Only an anonymous caller refused at a root for want of
    a name is answered the refusals alone, as a search of stored files answers it. The filters are then
    judged as a ``grep`` judges them, and one more ``rungs_at`` asks the caller's rung at every tool left.
    A tool below ``read`` is no document of the ranking. A server whose walk is due is asked to walk, and
    not waited for; a server that answered with a stale list carries its warning.
    """
    try:
        roots, errors = await _validate_search_roots(servers, mount, roots, who) if roots else ([], [])
        if not (roots or above) or any(error.kind is ErrorKind.unauthenticated for error in errors):
            return Ranking(ops=("search",), errors=errors)
        snaps = {name: (owner, owner.snapshot) for name, owner in sorted(servers.items())}
        whole = above or MCP_HEAD in roots
        chosen = _search_candidates(snaps, roots, whole=whole)
        if chosen and (filters.admissions or filters.exclusions or filters.ext or filters.ext_not):
            faces = [leaf.face for _name, leaf in chosen]
            deadline = vfs_deadline.Deadline.after(vfs_deadline.WALL_TIME_BUDGET)
            kept, completed = await _judge_faces(faces, roots, filters, deadline, above=above)
            if not completed:
                errors.append(wall_truncation(SEARCH_WALL_HINT))
            passed = frozenset(kept)
            chosen = [(name, leaf) for name, leaf in chosen if leaf.face in passed]
        if not chosen:
            return Ranking(ops=("search",), errors=errors)
        seams = [leaf.seam for _name, leaf in chosen]
        if who.is_anonymous:
            seams += [
                MCP_SEAM_HEAD,
                *(seam for name in {n for n, _ in chosen} for seam in _anonymous_seams(snaps, name)),
            ]
        rungs = await ask_mcp_rungs(mount, dedup_seams(seams), who)
    except RungsRefusalError as exc:
        return refused("search", *exc.errors)
    except Exception as exc:
        failed = classified(ErrorKind.unavailable, MCP_HEAD, detail=f"the rights question failed: {type(exc).__name__}")
        return refused("search", failed)
    named = frozenset(roots)
    parts: list[ManualPart] = []
    searched: list[tuple[ServerSource, ServerSnapshot]] = []
    for name in dict.fromkeys(name for name, _leaf in chosen):
        owner, snap = snaps[name]
        index = snap.search_index.index
        assert index is not None
        every = _shown_every_tool(snap, named, rungs, who, whole=whole)
        readable = {
            index.positions[leaf.face]: LEVEL_RANK[rungs[leaf.seam]] >= _RUN_RANK
            for leaf_name, leaf in chosen
            if leaf_name == name and LEVEL_RANK[rungs[leaf.seam]] >= _READ_RANK and (every or leaf.face in named)
        }
        if not readable:
            continue
        budget = budgets.get(name)
        if budget is not None and not (isinstance(servers, CallerServers) and servers.acts_as_caller(name)):
            budget.vectors.keep_for(index)
        tools = tuple((tool, snap.tools[tool].facts) for tool in snap.tool_names)
        pending = partial(budget.pending, tools, snap.search_index) if budget is not None else dict
        parts.append(ManualPart(index, readable, None if budget is None else budget.vectors, pending))
        searched.append((owner, snap))
    found = await rank_parts(parts, search, errors=errors)
    hit = {row.path for row in found.rows}
    ranked = [
        (owner, snap) for owner, snap in searched if any(snap.tools[tool].face in hit for tool in snap.tool_names)
    ]
    for owner, _snap in ranked:
        owner.maybe_refresh()
    stale = [stale_warning(snap) for owner, snap in ranked if owner.is_stale]
    return found.model_copy(update={"errors": [*found.errors, *stale]}) if stale else found


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _search_candidates(
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]], roots: Sequence[Path], *, whole: bool
) -> list[tuple[str, LeafRef]]:
    """The tools a search at *roots* may rank, each with its server's name; every tool where *whole*."""
    chosen: dict[Path, tuple[str, LeafRef]] = {}
    for name, (_owner, snap) in snaps.items():
        leaves = subdir_leaves(snap, "tools")
        if whole:
            chosen.update((leaf.face, (name, leaf)) for leaf in leaves)
            continue
        for root in roots:
            parsed = parse_mcp_path(root)
            if parsed.server != name or parsed.deeper or (parsed.level != "server" and parsed.subdir != "tools"):
                continue
            picked = leaves if parsed.level != "leaf" else [leaf for leaf in leaves if leaf.face == parsed.face]
            chosen.update((leaf.face, (name, leaf)) for leaf in picked)
    return list(chosen.values())


def _anonymous_seams(snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]], name: str) -> tuple[Path, Path]:
    """The two directories an anonymous caller must read to be shown a server's tools."""
    snap = snaps[name][1]
    return (snap.server_seam, snap.subdir_seam("tools"))


def _shown_every_tool(
    snap: ServerSnapshot, roots: Collection[Path], rungs: Mapping[Path, Rung], who: Authority, *, whole: bool
) -> bool:
    """Whether a directory the search names shows *who* every tool of *snap*: always, for a named caller.

    An anonymous caller must read each directory from the one named down to ``tools``, as a ``grep`` of it
    asks. *whole* names ``/mcp`` itself. A tool named by its own path is not judged here.
    """
    if not who.is_anonymous:
        return True
    tools = snap.subdir_seam("tools")
    roads: list[tuple[Path, ...]] = []
    if whole:
        roads.append((MCP_SEAM_HEAD, snap.server_seam, tools))
    if snap.server_dir in roots:
        roads.append((snap.server_seam, tools))
    if snap.subdir_dir("tools") in roots:
        roads.append((tools,))
    return any(all(LEVEL_RANK[rungs[seam]] >= _READ_RANK for seam in road) for road in roads)


async def _judge_faces(
    faces: Sequence[Path],
    roots: Sequence[Path],
    filters: PathFilters,
    deadline: vfs_deadline.Deadline,
    *,
    above: bool = False,
) -> tuple[list[Path], bool]:
    """The *faces* a ``grep`` or a ``search`` of *roots* keeps, as of stored files, and whether all were judged.

    A pattern with a ``/`` is matched from each root, and from ``/`` where the call names that too (*above*).
    A face that is itself a root is kept when the filters pass its whole path.
    """
    admissions, exclusions, ext, ext_not, _fold = filters
    arms = admissions or ("**",)
    rows = [bare_file(face) for face in faces]
    named = frozenset(roots)
    directories = tuple(named.difference(faces))
    scope = ScopeChannel(roots=directories, arms=arms, arms_not=exclusions) if directories else None
    if above or scope is None:
        gates = compile_gates(arms, exclusions, ext=ext, ext_not=ext_not, scope=scope)
        kept, judged = await judge_in_hand(gates, rows, deadline)
        return [row.path for row in kept], judged
    beneath, judged = await judge_in_hand(compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope), rows, deadline)
    whole_path = compile_gates(arms, exclusions, ext=ext, ext_not=ext_not)
    own, own_judged = await judge_in_hand(whole_path, [row for row in rows if row.path in named], deadline)
    # An exclusion matched from a directory root bars a face named beside it, as one matched at its whole path does.
    shut = compile_gates((), (), scope=ScopeChannel(roots=directories, arms=exclusions))
    barred, all_barred = await judge_in_hand(shut, own if exclusions else [], deadline)
    passed = {row.path for row in own}.difference(row.path for row in barred) if all_barred else set[Path]()
    passed.update(row.path for row in beneath)
    return [face for face in faces if face in passed], judged and own_judged and all_barred


def _record_cursor(cursor: Cursor | None, key: Path | None) -> None:
    if cursor is not None:
        cursor.keys.append(key)


async def _collect_fanout_rungs(
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    op: Op,
    unopened: Sequence[UnopenedServer] = (),
) -> dict[Path, Rung]:
    """Prove all directory and leaf rights across *roots* in at most two ``rungs_at`` questions.

    At a root of ``/mcp`` the four directories of each server in *unopened* are asked as well.
    """
    seams1: list[Path] = []
    for root in roots:
        if root == MCP_HEAD:
            if unopened and who.is_anonymous:
                seams1.append(MCP_SEAM_HEAD)
            for u in unopened:
                seams1.extend(u.dir_seams())
            if op == "search":
                if who.is_anonymous:
                    seams1.append(MCP_SEAM_HEAD)
                continue
            if who.is_anonymous or snaps:
                seams1.append(MCP_SEAM_HEAD)
            for _owner, snap in snaps.values():
                seams1.extend(snap.dir_seams())
            continue
        parsed = parse_mcp_path(root)
        pair = snaps.get(parsed.server)
        if pair is None:
            seams1.append(leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(root))
            continue
        _owner, snap = pair
        if parsed.level == "server":
            if op == "search" and who.is_anonymous:
                seams1.append(snap.server_seam)
            else:
                seams1.extend(snap.dir_seams())
        elif parsed.level == "subdir":
            if parsed.subdir in SERVER_SUBDIRS:
                seams1.append(snap.subdir_seam(parsed.subdir))
            else:
                seams1.append(seam_address(root))
        else:
            seams1.append(leaf_ask_seam(parsed))

    rungs1 = await ask_mcp_rungs(mount, dedup_seams(seams1), who)
    rungs_all = dict(rungs1)

    need = LEVEL_RANK[VERB_RUNGS[op].primary]
    seams2: list[Path] = []
    for root in roots:
        if root == MCP_HEAD:
            if op == "search":
                continue
            if who.is_anonymous:
                if LEVEL_RANK[rungs1[MCP_SEAM_HEAD]] < need:
                    continue
                for _owner, snap in snaps.values():
                    if LEVEL_RANK[rungs1[snap.server_seam]] < need:
                        continue
                    for sub in SERVER_SUBDIRS:
                        if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] >= need:
                            seams2.extend(snap.subdir_leaf_seams(sub))
            else:
                for _owner, snap in snaps.values():
                    seams2.extend(snap.all_leaf_seams)
            continue

        parsed = parse_mcp_path(root)
        pair = snaps.get(parsed.server)
        if pair is None:
            continue
        _owner, snap = pair
        if parsed.level == "server":
            if who.is_anonymous:
                if op == "search" or LEVEL_RANK[rungs1[snap.server_seam]] < need:
                    continue
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] >= need:
                        seams2.extend(snap.subdir_leaf_seams(sub))
            elif op == "search":
                if not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in snap.dir_seams()):
                    seams2.extend(snap.all_leaf_seams)
            else:
                seams2.extend(snap.all_leaf_seams)
        elif parsed.level == "subdir" and parsed.subdir in SERVER_SUBDIRS:
            sub_seam = snap.subdir_seam(parsed.subdir)
            if who.is_anonymous:
                if op == "search" or LEVEL_RANK[rungs1[sub_seam]] < need:
                    continue
                seams2.extend(snap.subdir_leaf_seams(parsed.subdir))
            elif op == "search":
                if LEVEL_RANK[rungs1[sub_seam]] < _LIST_RANK:
                    seams2.extend(snap.subdir_leaf_seams(parsed.subdir))
            else:
                seams2.extend(snap.subdir_leaf_seams(parsed.subdir))

    remaining = [s for s in dedup_seams(seams2) if s not in rungs_all]
    if remaining:
        rungs_all.update(await ask_mcp_rungs(mount, remaining, who))
    return rungs_all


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
    refusals: list[ResultError],
) -> Rows[EntryRow]:
    snaps: dict[str, tuple[ServerSource, ServerSnapshot]] = {
        name: (owner, owner.snapshot) for name, owner in sorted(servers.items())
    }
    unopened = unopened_servers(servers)
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="glob", unopened=unopened)

    errors: list[ResultError] = list(refusals)
    valid_roots: list[Path] = []
    root_rows: list[tuple[ServerSource | None, ServerSnapshot | None, EntryRow]] = []
    child_rows: list[tuple[ServerSource | None, ServerSnapshot | None, EntryRow]] = []
    seen_roots: set[Path] = set()
    seen_children: set[Path] = set()

    for root in roots:
        target = classify_mcp_target(root, snaps, rungs, who, "glob")
        if isinstance(target, ResultError):
            errors.append(target)
            continue
        if isinstance(target, McpHeadTarget):
            valid_roots.append(MCP_HEAD)
            if MCP_HEAD not in seen_roots:
                seen_roots.add(MCP_HEAD)
                root_rows.append((None, None, bare_directory(MCP_HEAD)))
            for owner, snap in snaps.values():
                _append_server_descendants(
                    owner, snap, rungs, who, columns, seen_children, child_rows, include_server=True
                )
            for u in unopened:
                if unopened_visible(u, rungs, who) and u.server_dir not in seen_children:
                    rows = unopened_rows(u, rungs, subdirs=True)
                    seen_children.update(row.path for row in rows)
                    child_rows.extend((None, None, row) for row in rows)
                    errors.append(unopened_record(u, ABOVE_DETAIL))
        elif isinstance(target, McpServerTarget):
            valid_roots.append(target.snap.server_dir)
            if target.snap.server_dir not in seen_roots:
                seen_roots.add(target.snap.server_dir)
                root_rows.append((target.owner, target.snap, bare_directory(target.snap.server_dir)))
            _append_server_descendants(
                target.owner, target.snap, rungs, who, columns, seen_children, child_rows, include_server=False
            )
        elif isinstance(target, McpSubdirTarget):
            sub_dir = target.snap.subdir_dir(target.subdir)
            valid_roots.append(sub_dir)
            if sub_dir not in seen_roots:
                seen_roots.add(sub_dir)
                root_rows.append((target.owner, target.snap, bare_directory(sub_dir)))
            for leaf in subdir_leaves(target.snap, target.subdir):
                rung = rungs.get(leaf.seam, "none")
                if LEVEL_RANK[rung] >= _LIST_RANK and leaf.face not in seen_children:
                    seen_children.add(leaf.face)
                    child_rows.append((target.owner, target.snap, leaf_row(leaf, rung, op="glob", columns=columns)))
        else:
            valid_roots.append(target.leaf.face)
            if target.leaf.face not in seen_roots:
                seen_roots.add(target.leaf.face)
                root_rows.append(
                    (target.owner, target.snap, leaf_row(target.leaf, target.rung, op="glob", columns=columns))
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
            errors.append(row_ceiling_warning("glob", cap))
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
                errors.append(stale_warning(snap))
    return Rows[EntryRow](ops=("glob",), rows=tuple(rows), errors=errors, next_after=next_after)


async def _answer_grep(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    options: GrepViewOptions,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    columns: frozenset[str] | None,
    refusals: list[ResultError],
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
    unopened = unopened_servers(servers)
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="grep", unopened=unopened)

    errors: list[ResultError] = list(refusals)
    candidates: dict[Path, tuple[ServerSource, LeafRef, Rung]] = {}
    valid_roots: list[Path] = []

    for root in roots:
        target = classify_mcp_target(root, snaps, rungs, who, "grep")
        if isinstance(target, ResultError):
            errors.append(target)
            continue
        if isinstance(target, McpHeadTarget):
            valid_roots.append(MCP_HEAD)
            for owner, snap in snaps.values():
                _collect_grep_leaves(owner, snap, rungs, who, candidates)
            above = (unopened_record(u, ABOVE_DETAIL) for u in unopened if unopened_visible(u, rungs, who))
            errors.extend(record for record in above if record not in errors)
        elif isinstance(target, McpServerTarget):
            valid_roots.append(target.snap.server_dir)
            _collect_grep_leaves(target.owner, target.snap, rungs, who, candidates)
        elif isinstance(target, McpSubdirTarget):
            valid_roots.append(target.snap.subdir_dir(target.subdir))
            _collect_grep_leaves(target.owner, target.snap, rungs, who, candidates, only_subdir=target.subdir)
        elif target.leaf.kind != "resource" and LEVEL_RANK[target.rung] >= _READ_RANK:
            valid_roots.append(target.leaf.face)
            candidates[target.leaf.face] = (target.owner, target.leaf, target.rung)

    if not candidates:
        return Rows[GrepHit](ops=("grep",), errors=errors)

    deadline = vfs_deadline.Deadline.after(vfs_deadline.WALL_TIME_BUDGET)
    ordered_paths = sorted(candidates)
    if admissions or exclusions or ext or ext_not:
        filters = PathFilters(admissions, exclusions, ext, ext_not)
        ordered_paths, ok = await _judge_faces(ordered_paths, valid_roots, filters, deadline)
        if not ok:
            errors.append(wall_truncation(_GREP_WALL_HINT))
        if not ordered_paths:
            return Rows[GrepHit](ops=("grep",), errors=errors)

    texts = [(path, manual_text_and_bytes(candidates[path][1])[0]) for path in ordered_paths]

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
        owner, leaf, rung = candidates[path]
        hits.append(
            _grep_hit(
                leaf,
                rung,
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
                errors.append(stale_warning(leaf.snapshot))

    return Rows[GrepHit](ops=("grep",), rows=tuple(hits), errors=errors)


async def _validate_search_roots(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    roots: Sequence[Path],
    who: Authority,
) -> tuple[list[Path], list[ResultError]]:
    """The *roots* the caller may search, and the errors: each other root's, and a record per server not opened."""
    snaps = {name: (owner, owner.snapshot) for name, owner in sorted(servers.items())}
    unopened = {u.server: u for u in unopened_servers(servers)}
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="search", unopened=tuple(unopened.values()))
    proven: list[Path] = []
    errors: list[ResultError] = []
    records: dict[str, ResultError] = {}
    for root in roots:
        if root == MCP_HEAD:
            for u in unopened.values():
                if unopened_visible(u, rungs, who):
                    records.setdefault(u.server, unopened_record(u, ABOVE_DETAIL))
        else:
            parsed = parse_mcp_path(root)
            u = unopened.get(parsed.server)
            seam = leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(root)
            if u is not None and LEVEL_RANK[rungs[seam]] >= _LIST_RANK:
                records.setdefault(u.server, unopened_record(u, SEARCH_DETAIL))
                proven.append(root)
                continue
        target = classify_mcp_target(root, snaps, rungs, who, "search")
        if isinstance(target, ResultError):
            errors.append(target)
        else:
            proven.append(root)
    return proven, [*errors, *records.values()]


def _append_server_descendants(
    owner: ServerSource,
    snap: ServerSnapshot,
    rungs: Mapping[Path, Rung],
    who: Authority,
    columns: frozenset[str] | None,
    seen: set[Path],
    out: list[tuple[ServerSource | None, ServerSnapshot | None, EntryRow]],
    *,
    include_server: bool,
) -> None:
    if not dir_visible(snap, rungs, who):
        return
    if include_server and snap.server_dir not in seen:
        seen.add(snap.server_dir)
        out.append((owner, snap, bare_directory(snap.server_dir)))
    for sub in SERVER_SUBDIRS:
        if not subdir_visible(snap, sub, rungs, who):
            continue
        sub_dir = snap.subdir_dir(sub)
        if sub_dir not in seen:
            seen.add(sub_dir)
            out.append((owner, snap, bare_directory(sub_dir)))
        for leaf in subdir_leaves(snap, sub):
            rung = rungs.get(leaf.seam, "none")
            if LEVEL_RANK[rung] >= _LIST_RANK and leaf.face not in seen:
                seen.add(leaf.face)
                out.append((owner, snap, leaf_row(leaf, rung, op="glob", columns=columns)))


def _collect_grep_leaves(
    owner: ServerSource,
    snap: ServerSnapshot,
    rungs: Mapping[Path, Rung],
    who: Authority,
    out: dict[Path, tuple[ServerSource, LeafRef, Rung]],
    *,
    only_subdir: str | None = None,
) -> None:
    if only_subdir is None and who.is_anonymous and LEVEL_RANK[rungs.get(snap.server_seam, "none")] < _READ_RANK:
        return
    subdirs = (only_subdir,) if only_subdir is not None else SERVER_SUBDIRS
    for sub in subdirs:
        if who.is_anonymous and LEVEL_RANK[rungs.get(snap.subdir_seam(sub), "none")] < _READ_RANK:
            continue
        for leaf in subdir_leaves(snap, sub):
            if leaf.kind == "resource":
                continue
            rung = rungs.get(leaf.seam, "none")
            if LEVEL_RANK[rung] >= _READ_RANK:
                out[leaf.face] = (owner, leaf, rung)


def _grep_hit(
    leaf: LeafRef,
    rung: Rung,
    *,
    lines: tuple[Any, ...] | None,
    count: int | None,
    output_mode: GrepOutputMode,
    columns: frozenset[str] | None,
) -> GrepHit:
    text, text_bytes = manual_text_and_bytes(leaf)
    available = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(text_bytes),
        "executable": is_executable_leaf(leaf, rung),
    }
    fields, populated = project_fields(leaf.face, available, columns)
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


async def _open_beneath(
    servers: CallerServers, mount: Mount, roots: Sequence[Path], who: Authority, deadline: vfs_deadline.Deadline
) -> tuple[list[ResultError], list[Path]]:
    """Open the caller's connection to each server acting as its caller that a root lies at or beneath, once each.

    One ``rungs_at`` for each server asks the rung at every root beneath it, however many there are, and all
    the opens spend *deadline*. A root below ``list`` opens nothing and is kept, to be answered as an
    unconnected name is. A root whose open was refused is answered with that refusal and left out; both
    lists keep the order of *roots*.
    """
    named: dict[str, list[tuple[Path, Path]]] = {}
    for root in roots:
        if root == MCP_HEAD:
            continue
        parsed = parse_mcp_path(root)
        if parsed.server not in servers and servers.acts_as_caller(parsed.server):
            seam = leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(root)
            named.setdefault(parsed.server, []).append((root, seam))
    refusals: dict[Path, ResultError] = {}
    for server, beneath in named.items():
        rungs = await ask_mcp_rungs(mount, dedup_seams(seam for _root, seam in beneath), who)
        listed = [root for root, seam in beneath if LEVEL_RANK[rungs[seam]] >= _LIST_RANK]
        if not listed:
            continue
        if deadline.expired():
            opened = PoolRefusal(ErrorKind.timeout, 124, OPEN_TIMEOUT_DETAIL)
        else:
            opened = await servers.open(server, deadline)
        if isinstance(opened, PoolRefusal):
            refusals |= {root: classified(opened.kind, root, detail=opened.detail) for root in listed}
    return [refusals[root] for root in roots if root in refusals], [root for root in roots if root not in refusals]
