"""Batched read dispatch beneath ``/mcp``: two ``rungs_at`` questions, one more per unopened caller server.

This module is not public.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from vfs import deadline as vfs_deadline
from vfs.mcp_servers.directory import (
    MCP_HEAD,
    MCP_SEAM_HEAD,
    McpHeadTarget,
    McpServerTarget,
    McpSubdirTarget,
    RungsRefusalError,
    answer_traverse,
    ask_mcp_rungs,
    classify_mcp_target,
    dir_visible,
    effective_mcp_deadline,
    leaf_ask_seam,
    leaf_row,
    parse_mcp_path,
    resource_body_row,
    stale_warning,
    subdir_leaves,
    subdir_visible,
    unopened_servers,
    unopened_visible,
)
from vfs.mcp_servers.pool import OPEN_TIMEOUT_DETAIL, PoolRefusal
from vfs.mcp_servers.registry import CallerServers
from vfs.mcp_servers.snapshot import SERVER_SUBDIRS, ResourceEntry, ServerSnapshot
from vfs.models import EntryRow
from vfs.paths import Path, seam_address
from vfs.results import ErrorKind, ResultError, Rows, Versions, as_answer, classified, refused
from vfs.storage.grants import LEVEL_RANK
from vfs.views import bare_directory, dedup_seams, read_budget_warning, row_ceiling_warning

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.mcp_servers.directory import UnopenedServer
    from vfs.mcp_servers.owner import ServerSource
    from vfs.mounts import Mount
    from vfs.ops import ByteRange, Op, Rung
    from vfs.results import A

_LIST_RANK: Final = LEVEL_RANK["list"]
_READ_RANK: Final = LEVEL_RANK["read"]


# ---------------------------------------------------------------------------
# Entry point: batched read verbs beneath /mcp
# ---------------------------------------------------------------------------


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
    """Answer a batched read verb over ``/mcp`` paths: two ``rungs_at`` questions, one more per unopened caller server.

    One deadline, made at the call's entry, bounds every resource body the batch fetches; a resource
    not reached before it passes is answered ``vfs.timeout`` and is not fetched. Before any path is
    answered, each server acting as its caller that the paths name, and with which the caller holds
    no live connection, is opened once, one at a time in order of name, under that same deadline.
    """
    deadline = effective_mcp_deadline(default_deadline_ms)
    try:
        if op == "traverse":
            return as_answer(await answer_traverse(mount, paths, who), answer)

        refusals: dict[Path, ResultError] = {}
        if isinstance(servers, CallerServers):
            refusals = await _open_named(servers, mount, paths, who, deadline)

        cols = frozenset(columns) if columns is not None else None
        snaps: dict[str, tuple[ServerSource, ServerSnapshot]] = {
            name: (owner, owner.snapshot) for name, owner in sorted(servers.items())
        }
        unopened = unopened_servers(servers) if op == "ls" and MCP_HEAD in paths else []
        rungs = await _collect_batch_rungs(snaps, mount, paths, op=op, who=who, unopened=unopened)

        budget = vfs_deadline.current_read_budget() if op == "read" else None
        row_cap = vfs_deadline.current_row_ceiling() if op == "ls" else None
        rows: list[EntryRow] = []
        errors: list[ResultError] = []
        warned_servers: set[Path] = set()
        row_capped = False

        def _touch_server(owner: ServerSource, snap: ServerSnapshot) -> None:
            owner.maybe_refresh()
            if owner.is_stale and snap.server_dir not in warned_servers:
                warned_servers.add(snap.server_dir)
                errors.append(stale_warning(snap))

        for target in paths:
            if (budget is not None and budget.truncated) or row_capped:
                break
            if (refusal := refusals.get(target)) is not None:
                errors.append(refusal)
                continue
            part_rows, part_errors, touched = await _materialize_batch_target(
                snaps,
                rungs,
                target,
                op=op,
                who=who,
                columns=cols,
                byte_range=byte_range,
                deadline=deadline,
                unopened=unopened,
            )
            errors.extend(part_errors)
            for row in part_rows:
                if budget is not None and not budget.charge(_row_body_bytes(row)):
                    errors.append(read_budget_warning(budget.limit))
                    break
                if row_cap is not None and len(rows) >= row_cap:
                    row_capped = True
                    break
                rows.append(row)
            for owner, snap in touched:
                _touch_server(owner, snap)

        if row_capped and row_cap is not None:
            errors.append(row_ceiling_warning(op, row_cap))
        if issubclass(answer, Versions):
            return as_answer(Versions(ops=(op,), errors=errors), answer)
        return as_answer(Rows[EntryRow](ops=(op,), rows=tuple(rows), errors=errors), answer)
    except RungsRefusalError as exc:
        return refused(op, *exc.errors, answer=answer)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _open_named(
    servers: CallerServers, mount: Mount, paths: Sequence[Path], who: Authority, deadline: vfs_deadline.Deadline
) -> dict[Path, ResultError]:
    """Open each unopened server acting as its caller that *paths* name, once; answer the paths it refused.

    The rungs are asked before *deadline* is read, so a server with no path at ``list`` or above is
    never named by a timeout: its paths answer as an unconnected name does.
    """
    named: dict[str, list[tuple[Path, Path]]] = {}
    for target in paths:
        if target == MCP_HEAD:
            continue
        parsed = parse_mcp_path(target)
        if parsed.server not in servers and servers.acts_as_caller(parsed.server):
            seam = leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(target)
            named.setdefault(parsed.server, []).append((target, seam))
    refusals: dict[Path, ResultError] = {}
    for name in sorted(named):
        rungs = await ask_mcp_rungs(mount, dedup_seams([seam for _path, seam in named[name]]), who)
        if not any(LEVEL_RANK[rungs[seam]] >= _LIST_RANK for _path, seam in named[name]):
            continue
        if deadline.expired():
            opened = PoolRefusal(ErrorKind.timeout, 124, OPEN_TIMEOUT_DETAIL)
        else:
            opened = await servers.open(name, deadline)
        if isinstance(opened, PoolRefusal):
            for target, _seam in named[name]:
                refusals[target] = classified(opened.kind, target, detail=opened.detail)
    return refusals


async def _collect_batch_rungs(
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    mount: Mount,
    paths: Sequence[Path],
    *,
    op: Op,
    who: Authority,
    unopened: Sequence[UnopenedServer],
) -> dict[Path, Rung]:
    """Prove every seam required by a batched read across *paths* in at most two ``rungs_at`` questions.

    An ``ls`` of ``/mcp`` asks the directories of each server in *unopened* as well.
    """
    seams1: list[Path] = []
    for target in paths:
        if target == MCP_HEAD:
            if op == "ls":
                if who.is_anonymous or snaps:
                    seams1.append(MCP_SEAM_HEAD)
                for _owner, snap in snaps.values():
                    if who.is_anonymous:
                        seams1.append(snap.server_seam)
                    else:
                        seams1.extend(snap.dir_seams())
                for u in unopened:
                    seams1.extend((u.server_seam,) if who.is_anonymous else u.dir_seams())
            elif who.is_anonymous:
                seams1.append(MCP_SEAM_HEAD)
            continue

        parsed = parse_mcp_path(target)
        pair = snaps.get(parsed.server)
        if pair is None:
            seams1.append(leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(target))
            continue
        _owner, snap = pair
        if parsed.level == "server":
            if who.is_anonymous and op != "ls":
                seams1.append(snap.server_seam)
            else:
                seams1.extend(snap.dir_seams())
        elif parsed.level == "subdir":
            if parsed.subdir not in SERVER_SUBDIRS:
                seams1.append(seam_address(target))
            elif op == "ls":
                seams1.append(snap.subdir_seam(parsed.subdir))
                seams1.extend(snap.subdir_leaf_seams(parsed.subdir))
            else:
                seams1.append(snap.subdir_seam(parsed.subdir))
        else:
            seams1.append(leaf_ask_seam(parsed))

    rungs = dict(await ask_mcp_rungs(mount, dedup_seams(seams1), who))
    if who.is_anonymous:
        return rungs

    seams2: list[Path] = []
    for target in paths:
        if target == MCP_HEAD:
            if op == "ls":
                for _owner, snap in snaps.values():
                    if not any(LEVEL_RANK[rungs[s]] >= _LIST_RANK for s in snap.dir_seams()):
                        seams2.extend(snap.all_leaf_seams)
            continue
        parsed = parse_mcp_path(target)
        pair = snaps.get(parsed.server)
        if pair is None:
            continue
        _owner, snap = pair
        if parsed.level == "server":
            if op == "ls":
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs[snap.subdir_seam(sub)]] < _LIST_RANK:
                        seams2.extend(snap.subdir_leaf_seams(sub))
            elif not any(LEVEL_RANK[rungs[s]] >= _LIST_RANK for s in snap.dir_seams()):
                seams2.extend(snap.all_leaf_seams)
        elif (
            parsed.level == "subdir"
            and parsed.subdir in SERVER_SUBDIRS
            and op != "ls"
            and LEVEL_RANK[rungs[snap.subdir_seam(parsed.subdir)]] < _LIST_RANK
        ):
            seams2.extend(snap.subdir_leaf_seams(parsed.subdir))

    remaining = [s for s in dedup_seams(seams2) if s not in rungs]
    if remaining:
        rungs.update(await ask_mcp_rungs(mount, remaining, who))
    return rungs


async def _materialize_batch_target(
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    rungs: Mapping[Path, Rung],
    target: Path,
    *,
    op: Op,
    who: Authority,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None,
    deadline: vfs_deadline.Deadline,
    unopened: Sequence[UnopenedServer],
) -> tuple[list[EntryRow], list[ResultError], list[tuple[ServerSource, ServerSnapshot]]]:
    """Build rows, errors, and touched servers for one target in a batch from pre-fetched *snaps* and *rungs*."""
    seen = classify_mcp_target(target, snaps, rungs, who, op)
    if isinstance(seen, ResultError):
        return [], [seen], []
    if isinstance(seen, McpHeadTarget):
        if op == "stat":
            return [bare_directory(MCP_HEAD)], [], []
        if op == "ls":
            visible = [(owner, snap) for owner, snap in snaps.values() if dir_visible(snap, rungs, who)]
            shown = [snap.server_dir for _owner, snap in visible]
            shown += [u.server_dir for u in unopened if unopened_visible(u, rungs, who)]
            return [bare_directory(path) for path in sorted(shown)], [], visible
        return [], [classified(ErrorKind.wrong_kind, MCP_HEAD, detail="directory")], []

    owner, snap = seen.owner, seen.snap
    if isinstance(seen, McpServerTarget):
        if op == "stat":
            return [bare_directory(snap.server_dir)], [], [(owner, snap)]
        if op == "ls":
            sub_rows = [
                bare_directory(snap.subdir_dir(sub)) for sub in SERVER_SUBDIRS if subdir_visible(snap, sub, rungs, who)
            ]
            touched = [(owner, snap)] if (sub_rows or who.is_system) else []
            return sub_rows, [], touched
        return [], [classified(ErrorKind.wrong_kind, target, detail="directory")], []

    if isinstance(seen, McpSubdirTarget):
        if op == "stat":
            return [bare_directory(snap.subdir_dir(seen.subdir))], [], [(owner, snap)]
        if op == "ls":
            leaf_rows = [
                leaf_row(leaf, rung, op="ls", columns=columns)
                for leaf in subdir_leaves(snap, seen.subdir)
                if LEVEL_RANK[(rung := rungs[leaf.seam])] >= _LIST_RANK
            ]
            touched = [(owner, snap)] if (leaf_rows or who.is_system) else []
            return leaf_rows, [], touched
        return [], [classified(ErrorKind.wrong_kind, target, detail="directory")], []

    leaf, rung = seen.leaf, seen.rung
    if op == "versions":
        return [], [classified(ErrorKind.not_found, leaf.face)], []
    if op == "read":
        if LEVEL_RANK[rung] < _READ_RANK:
            return [], [classified(ErrorKind.permission_denied, leaf.face)], []
        if leaf.kind == "resource":
            assert isinstance(leaf.entry, ResourceEntry)
            if deadline.expired():
                return [], [classified(ErrorKind.timeout, leaf.face, detail="the resource read timed out")], []
            fetched = await owner.read_resource(leaf.entry.uri, deadline)
            if fetched.error_kind is not None:
                return [], [classified(fetched.error_kind, leaf.face, detail=fetched.detail)], []
            return [resource_body_row(leaf.face, fetched, columns=columns, byte_range=byte_range)], [], []
        return [leaf_row(leaf, rung, op="read", columns=columns, byte_range=byte_range)], [], [(owner, snap)]
    return [leaf_row(leaf, rung, op=op, columns=columns)], [], [(owner, snap)]


def _row_body_bytes(row: EntryRow) -> int:
    if row.data is not None:
        return len(row.data)
    if row.content is not None:
        return len(row.content.encode("utf-8"))
    return 0
