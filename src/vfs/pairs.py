"""Two-path pair coercion and cross-mount file copy orchestration.

A file ``copy`` across two mounts runs as a bounded, byte-paged verified
``read`` on the source mount and ``write`` on the destination mount, returning
``ops=("copy",)`` with one ``INFO cross_mount`` record per ``(src_mount,
dest_mount)`` pair that landed at least one file. ``move`` across mounts and
``copy`` of a directory across mounts stay refused with ``cross_mount``.

Before a policy is asked about such a copy, :func:`cross_copy_refusal`
proves the caller's rights on each group with the two judgements the
copy itself meets first, so a caller with no right is answered as the
copy would answer and never reaches the policy.

This module is private to ``vfs.base``.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol

from pydantic import ValidationError

from vfs.batching import byte_chunked
from vfs.deadline import current_verb_ceilings, internal_read
from vfs.models import MEASURED_BODY, BodyMetrics, Change, Entry, EntryRow, measure_body
from vfs.mounts import admits_refusal, invalid_path_error
from vfs.offload import offload_pool, offloaded_per_call
from vfs.ops import Op, TwoPathOperation
from vfs.paths import ROOT, Path, check_target_path, resolve_path
from vfs.permissions import PermissionLayer, check_writable_composed, reaches_beneath
from vfs.results import A, ErrorKind, ResultError, Rows, Severity, classified, stale_vid, validation_message
from vfs.storage import ResolvedPair
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.mounts import Mount
    from vfs.vid import VidOrAbsent

TRANSFER_PAGE_BYTES: Final = 8 * 1024 * 1024
"""Byte budget bounding one cross-mount copy page's peak body residency."""

_SIZING_COLUMNS: Final = frozenset({"kind", "source", "size_bytes", "mime_type", "version", "executable"})
_TEXT_COLUMNS: Final = frozenset({"content", "source", "mime_type", "version"})
_BYTES_COLUMNS: Final = frozenset({"data", "source", "mime_type", "version"})
_KIND_ONLY: Final = frozenset({"kind"})

MOVE_CROSS_DETAIL: Final = "a move stays within one mount; copy each file, then delete the source"
KEYED_CROSS_DETAIL: Final = "a keyed copy stays within one mount; send the pair without request_key"
DIR_CROSS_DETAIL: Final = "a directory does not cross a mount boundary; copy its files"


class Located(NamedTuple):
    """Mount path and mount-local path for one routed pair endpoint."""

    mount: Path
    rel: Path


class InMountGroup(NamedTuple):
    """All in-mount pairs targeting one mount."""

    mount: Mount
    pairs: list[ResolvedPair]


class CrossPair(NamedTuple):
    """One cross-mount copy pair carrying both kernel-global and mount-local paths."""

    src_full: Path
    src_rel: Path
    dest_full: Path
    dest_rel: Path


class CrossMountGroup(NamedTuple):
    """All pairs sharing one ordered ``(src_mount, dest_mount)`` boundary."""

    src_mount: Mount
    dest_mount: Mount
    pairs: list[CrossPair]


class TwoPathPlan(NamedTuple):
    """Validated in-mount and cross-mount groups plus endpoint sites for ``move`` or ``copy``."""

    in_groups: dict[Path, InMountGroup]
    cross_groups: dict[tuple[Path, Path], CrossMountGroup]
    sources: dict[Path, Located]
    dests: dict[Path, Located]


class _Body(NamedTuple):
    body: str | bytes
    mime_type: str | None


class GateEntry(Protocol):
    """Router gate callback matching ``AsyncVirtualFileSystem._gate_entry``."""

    def __call__(
        self,
        mount: Mount,
        op: Op,
        *,
        write_rels: Sequence[Path] = (),
        read_rels: Sequence[Path] = (),
        subtree: bool = False,
        extra_caps: Sequence[Op] = (),
    ) -> ResultError | None: ...


class BusyGuard(Protocol):
    """Router busy check matching ``AsyncVirtualFileSystem._busy_guard``."""

    def __call__(self, full: Path, *, subtree: bool) -> ResultError | None: ...


class DispatchEntry(Protocol):
    """Router dispatch callback matching ``AsyncVirtualFileSystem._dispatch_entry``."""

    async def __call__(
        self, mount: Mount, op: Op, answer: type[A], *, authority: Authority | None = None, **kwargs: Any
    ) -> A: ...


# ---------------------------------------------------------------------------
# Pair coercion, planning, and cross-mount execution
# ---------------------------------------------------------------------------


def coerce_pairs(
    op: Literal["move", "copy"], src: str | None, dest: str | None, batch: object
) -> list[TwoPathOperation] | ResultError:
    """Turn single or batch move/copy inputs into :class:`TwoPathOperation` rows, or an ``invalid`` refusal."""
    if batch is not None:
        if isinstance(batch, (str, bytes)) or not isinstance(batch, Iterable):
            detail = f"{op} batch must be an iterable of (src, dest) pairs, got {type(batch).__name__}"
            return classified(ErrorKind.invalid, detail=detail)
        raw = list(batch)
    else:
        assert src is not None and dest is not None
        raw = [TwoPathOperation(src=src, dest=dest)]
    operations: list[TwoPathOperation] = []
    for item in raw:
        if isinstance(item, TwoPathOperation):
            operations.append(item)
        elif (
            isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[0], str) and isinstance(item[1], str)
        ):
            operations.append(TwoPathOperation(src=item[0], dest=item[1]))
        else:
            detail = f"{op} pair must be (src, dest) of two strings: {item!r}"
            return classified(ErrorKind.invalid, detail=detail)
    return operations


def gate_cross_copy(
    src_mount: Mount,
    dest_mount: Mount,
    pair: CrossPair,
    dest_layers: list[PermissionLayer],
) -> ResultError | None:
    """Gate source read and destination write endpoints of a cross-mount copy before dispatch."""
    if "read" not in src_mount.caps:
        return classified(ErrorKind.unsupported, src_mount.path, detail=_not_declared("read"))
    ok, reason = check_target_path(pair.src_rel, verb="copy", at_root=src_mount.path == ROOT)
    if not ok:
        return classified(ErrorKind.invalid, pair.src_full, detail=reason)
    if "copy" in dest_mount.deny_ops:
        return classified(ErrorKind.unsupported, dest_mount.path, detail=_not_declared("copy"))
    if "write" not in dest_mount.caps:
        return classified(ErrorKind.unsupported, dest_mount.path, detail=_not_declared("write"))
    ok, reason = check_target_path(pair.dest_rel, verb="copy", at_root=dest_mount.path == ROOT)
    if not ok:
        return classified(ErrorKind.invalid, pair.dest_full, detail=reason)
    return check_writable_composed(dest_layers, "copy", subtree=False)


def plan_two_path(
    op: Literal["move", "copy"],
    operations: Sequence[TwoPathOperation],
    *,
    replace: bool,
    request_key: str | None,
    resolve_terminal: Callable[[Path], tuple[Mount, Path]],
    busy_guard: BusyGuard,
    gate_entry: GateEntry,
    permission_layers: Callable[[Path], list[PermissionLayer]],
    meta_guard: Callable[[Path], ResultError | None] | None = None,
) -> TwoPathPlan | ResultError:
    """Resolve, busy-check, gate, and group every move/copy pair before any storage is called."""
    in_groups: dict[Path, InMountGroup] = {}
    cross_groups: dict[tuple[Path, Path], CrossMountGroup] = {}
    seen_dests: set[Path] = set()
    cross_dests: set[Path] = set()
    sources: dict[Path, Located] = {}
    dests: dict[Path, Located] = {}
    for pair in operations:
        src_parsed = resolve_path(pair.src)
        if src_parsed.path is None:
            return invalid_path_error(src_parsed, pair.src)
        if meta_guard is not None and (meta := meta_guard(src_parsed.path)) is not None:
            return meta
        src = resolve_path(src_parsed.path, mutation=op == "move", verb=op)
        if src.path is None:
            return invalid_path_error(src, pair.src)
        dest_parsed = resolve_path(pair.dest)
        if dest_parsed.path is None:
            return invalid_path_error(dest_parsed, pair.dest)
        if meta_guard is not None and (meta := meta_guard(dest_parsed.path)) is not None:
            return meta
        dest = resolve_path(dest_parsed.path, mutation=True)
        if dest.path is None:
            return invalid_path_error(dest, pair.dest)
        src_full, dest_full = src.path, dest.path

        if op == "move" and (busy := busy_guard(src_full, subtree=True)) is not None:
            return busy
        if (busy := busy_guard(dest_full, subtree=True)) is not None:
            return busy

        src_mount, src_rel = resolve_terminal(src_full)
        dest_mount, dest_rel = resolve_terminal(dest_full)
        same_mount = src_mount.path == dest_mount.path
        if not same_mount:
            if op == "move":
                return classified(ErrorKind.cross_mount, src_full, target=dest_full, detail=MOVE_CROSS_DETAIL)
            if request_key is not None:
                return classified(ErrorKind.cross_mount, src_full, target=dest_full, detail=KEYED_CROSS_DETAIL)
            cross_pair = CrossPair(src_full, src_rel, dest_full, dest_rel)
            if (err := gate_cross_copy(src_mount, dest_mount, cross_pair, permission_layers(dest_full))) is not None:
                return err
        else:
            write_rels = (src_rel, dest_rel) if op == "move" else (dest_rel,)
            read_rels = () if op == "move" else (src_rel,)
            subtree = reaches_beneath(op, dest_rel, {})
            extra_caps: tuple[Op, ...] = ("delete",) if op == "move" and replace else ()
            if (
                err := gate_entry(
                    src_mount, op, write_rels=write_rels, read_rels=read_rels, subtree=subtree, extra_caps=extra_caps
                )
            ) is not None:
                return err

        if op == "copy" and dest_full in seen_dests and (not same_mount or dest_full in cross_dests):
            return (
                classified(ErrorKind.invalid, dest_full, detail="duplicate destination in copy batch")
                if replace
                else classified(ErrorKind.exists, dest_full, target=src_full)
            )
        seen_dests.add(dest_full)
        if not same_mount:
            cross_dests.add(dest_full)

        if same_mount:
            grp_in = in_groups.setdefault(src_mount.path, InMountGroup(src_mount, []))
            grp_in.pairs.append(ResolvedPair(src=src_rel, dest=dest_rel))
        else:
            key = (src_mount.path, dest_mount.path)
            grp_cross = cross_groups.setdefault(key, CrossMountGroup(src_mount, dest_mount, []))
            grp_cross.pairs.append(CrossPair(src_full, src_rel, dest_full, dest_rel))
        sources[src_full] = Located(src_mount.path, src_rel)
        dests[dest_full] = Located(dest_mount.path, dest_rel)
    return TwoPathPlan(in_groups, cross_groups, sources, dests)


async def cross_copy_refusal(
    group: CrossMountGroup,
    dispatch: DispatchEntry,
    who: Authority,
    *,
    replace: bool,
    src_vids: Mapping[Path, VidOrAbsent],
    dest_vids: Mapping[Path, VidOrAbsent],
    authority: Authority | None,
    note_mount: Callable[[str], None],
) -> Rows[Change] | None:
    """Return what *who*'s rights refuse of *group* before a file of it lands, or ``None`` when its first page may land.

    The proof is the two judgements the copy itself meets first: its
    sizing read of the source mount, and the destination mount's own
    judgement of the first page's ``write``, with the ``invalid`` of a
    destination in that page that can hold no file. A refusal is the answer
    :func:`copy_across_mounts` would give, so the caller reads the same
    words with a policy registered as without one: where a source's vid
    is not the one the call requires, that refusal is the source's
    ``conflict``, which the copy finds before it asks the destination. A
    later page the destination would refuse is left to the copy, which
    lands the pages before it as it does with no policy.

    Nothing is written. The cost is one sizing read and one judgement
    for the group, whatever its size; the copy sizes the group again.
    """
    sized, errors = await _size_group(group, dispatch, authority)
    if sized is None:
        return Rows[Change](ops=("copy",), errors=errors)
    stale = _stale_sources(group, sized, src_vids)
    page = next(_pages(group, sized))
    # The judgement reads an entry's path and kind, never its body, so an empty body stands for each file.
    empty = measure_body("")
    blanks: list[Entry] = []
    for pair in page:
        blank = _dest_entry(pair, {"content": ""}, empty)
        if isinstance(blank, ResultError):
            return Rows[Change](ops=("copy",), errors=[*errors, *(stale or [blank])])
        blanks.append(blank)
    write = _page_write(blanks, _page_vids(page, dest_vids), replace=replace)
    note_mount(str(group.dest_mount.path))
    refusal = await admits_refusal(group.dest_mount, "write", who, write)
    if refusal is None:
        return None
    return Rows[Change](ops=("copy",), errors=[*errors, *(stale or refusal.errors)])


async def copy_across_mounts(
    group: CrossMountGroup,
    dispatch: DispatchEntry,
    *,
    replace: bool,
    src_vids: Mapping[Path, VidOrAbsent],
    dest_vids: Mapping[Path, VidOrAbsent],
    authority: Authority | None,
) -> Rows[Change]:
    """Copy one ``(src_mount, dest_mount)`` group in ``TRANSFER_PAGE_BYTES`` pages."""
    sized, errors = await _size_group(group, dispatch, authority)
    if sized is None:
        return Rows[Change](ops=("copy",), errors=errors)

    if stale := _stale_sources(group, sized, src_vids):
        return Rows[Change](ops=("copy",), errors=[*errors, *stale])

    landed: list[Change] = []
    can_chmod = "chmod" in group.dest_mount.caps
    can_stat = "stat" in group.dest_mount.caps

    for page in _pages(group, sized):
        bodies, read_errors = await _read_page_bodies(
            group.src_mount, page, sized, dispatch, authority, src_vids=src_vids
        )
        errors.extend(read_errors)
        if bodies is None:
            break

        page_vids = _page_vids(page, dest_vids)
        absent_dests: set[Path] = set()
        if can_chmod and replace and can_stat:
            to_probe = [p for p in page if sized[p.src_full].executable is True and page_vids.get(p.dest_rel) != ABSENT]
            if to_probe:
                probed, probe_errors = await _probe_absent(dispatch, group.dest_mount, to_probe, authority)
                errors.extend(probe_errors)
                if probed is None:
                    break
                absent_dests = probed

        unique_srcs = list(dict.fromkeys(p.src_full for p in page))
        measured = await offloaded_per_call(
            offload_pool(), [bodies[src].body for src in unique_srcs], measure_body, size=len
        )
        metrics_by_src = dict(zip(unique_srcs, measured, strict=True))

        entries = _build_page_entries(
            page,
            sized=sized,
            bodies=bodies,
            metrics_by_src=metrics_by_src,
            page_vids=page_vids,
            absent_dests=absent_dests,
            can_chmod=can_chmod,
            replace=replace,
            errors=errors,
        )
        if entries is None:
            break

        write = _page_write(entries, page_vids, replace=replace)
        write_res = await dispatch(group.dest_mount, "write", Rows[Change], authority=authority, **write)
        landed.extend(write_res.rows)
        errors.extend(write_res.errors)
        if not write_res.success:
            break

    if landed:
        copied, total = len(landed), len(group.pairs)
        detail = f"{copied} of {total} pairs copied, each as a read of the source mount and a write of this one"
        errors.append(
            classified(
                ErrorKind.cross_mount,
                group.dest_mount.path,
                target=group.src_mount.path,
                source=group.dest_mount.path,
                severity=Severity.info,
                detail=detail,
                data={"copied": copied, "pairs": total},
            )
        )
    return Rows[Change](ops=("copy",), rows=tuple(landed), errors=errors)


async def run_cross_groups(
    groups: Sequence[CrossMountGroup],
    dispatch: DispatchEntry,
    *,
    replace: bool,
    src_keyed: Mapping[Path, Mapping[Path, VidOrAbsent]],
    dest_keyed: Mapping[Path, Mapping[Path, VidOrAbsent]],
    authority: Authority | None,
    refused: Mapping[int, Rows[Change]],
) -> Rows[Change]:
    """Run all cross-mount copy groups sequentially so peak body residency stays at one page.

    *refused* holds, by a group's position, the answer its proof of rights
    already gave; that group is not run and its answer keeps its place.
    """
    results = [
        refused[position]
        if position in refused
        else await copy_across_mounts(
            group,
            dispatch,
            replace=replace,
            src_vids=src_keyed.get(group.src_mount.path, {}),
            dest_vids=dest_keyed.get(group.dest_mount.path, {}),
            authority=authority,
        )
        for position, group in enumerate(groups)
    ]
    return Rows[Change].merge(results, op="copy")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _not_declared(op: Op) -> str:
    return f"operation '{op}' is not declared by the storage mounted here"


def _dir_cross_mount(pair: CrossPair) -> ResultError:
    return classified(ErrorKind.cross_mount, pair.src_full, target=pair.dest_full, detail=DIR_CROSS_DETAIL)


def _is_dir_wrong_kind(error: ResultError) -> bool:
    return error.kind == ErrorKind.wrong_kind and (error.data or {}).get("kind") == "directory"


def _stale_sources(
    group: CrossMountGroup, sized: Mapping[Path, EntryRow], src_vids: Mapping[Path, VidOrAbsent]
) -> list[ResultError]:
    """The ``conflict`` of each source of *group* whose vid is not the one the call requires, once a source."""
    stale: list[ResultError] = []
    checked: set[Path] = set()
    for pair in group.pairs:
        if pair.src_full in checked or pair.src_rel not in src_vids:
            continue
        checked.add(pair.src_full)
        row = sized[pair.src_full]
        if src_vids[pair.src_rel] != row.vid:
            stale.append(stale_vid(pair.src_full, row.version, row.vid))
    return stale


def _pages(group: CrossMountGroup, sized: Mapping[Path, EntryRow]) -> Iterator[Sequence[CrossPair]]:
    """The pages a group is copied in: its pairs in order, cut where the sized bodies pass the page budget."""
    wire_cap = current_verb_ceilings().read_bytes
    page_budget = TRANSFER_PAGE_BYTES if wire_cap is None else min(TRANSFER_PAGE_BYTES, wire_cap)

    def size_of(pair: CrossPair) -> int:
        size = sized[pair.src_full].size_bytes
        return page_budget + 1 if size is None else size

    return iter(byte_chunked(group.pairs, size_of, page_budget))


def _page_vids(page: Sequence[CrossPair], dest_vids: Mapping[Path, VidOrAbsent]) -> dict[Path, VidOrAbsent]:
    """The destination vids the caller required of one page's pairs, by mount-local destination."""
    return {pair.dest_rel: dest_vids[pair.dest_rel] for pair in page if pair.dest_rel in dest_vids}


def _page_write(entries: list[Entry], page_vids: Mapping[Path, VidOrAbsent], *, replace: bool) -> dict[str, Any]:
    """The arguments of one page's destination ``write``, as the copy sends them and as its proof judges them."""
    return {
        "entries": entries,
        "if_absent": not replace,
        "parents": False,
        **({"if_vids": page_vids} if replace and page_vids else {}),
    }


def _executable_for(
    pair: CrossPair,
    *,
    source_executable: bool | None,
    can_chmod: bool,
    replace: bool,
    dest_vid: VidOrAbsent | None,
    absent_dests: set[Path],
) -> bool | None:
    """Resolve the ``executable`` bit to carry on a cross-mount destination write."""
    if not can_chmod or source_executable is not True:
        return None
    if not replace or dest_vid == ABSENT or pair.dest_full in absent_dests:
        return True
    return None


def _build_page_entries(
    page: Sequence[CrossPair],
    *,
    sized: Mapping[Path, EntryRow],
    bodies: Mapping[Path, _Body],
    metrics_by_src: Mapping[Path, BodyMetrics],
    page_vids: Mapping[Path, VidOrAbsent],
    absent_dests: set[Path],
    can_chmod: bool,
    replace: bool,
    errors: list[ResultError],
) -> list[Entry] | None:
    """Validate and construct destination :class:`Entry` payloads for one cross-mount page."""
    entries: list[Entry] = []
    for pair in page:
        metric = metrics_by_src[pair.src_full]
        fetched = bodies[pair.src_full]
        exe = _executable_for(
            pair,
            source_executable=sized[pair.src_full].executable,
            can_chmod=can_chmod,
            replace=replace,
            dest_vid=page_vids.get(pair.dest_rel),
            absent_dests=absent_dests,
        )
        fields: dict[str, Any] = {"executable": exe}
        fields["data" if isinstance(fetched.body, bytes) else "content"] = fetched.body
        if fetched.mime_type is not None:
            fields["mime_type"] = fetched.mime_type
        entry = _dest_entry(pair, fields, metric)
        if isinstance(entry, ResultError):
            errors.append(entry)
            return None
        entries.append(entry)
    return entries


def _dest_entry(pair: CrossPair, fields: Mapping[str, Any], measured: BodyMetrics) -> Entry | ResultError:
    """The destination entry of *pair* holding *fields*, or the ``invalid`` of a path or body no entry takes."""
    try:
        return Entry.model_validate({"path": str(pair.dest_rel), **fields}, context={MEASURED_BODY: measured})
    except ValidationError as exc:
        return classified(ErrorKind.invalid, pair.dest_full, detail=validation_message(exc))


async def _probe_absent(
    dispatch: DispatchEntry,
    dest_mount: Mount,
    pairs: Sequence[CrossPair],
    authority: Authority | None,
) -> tuple[set[Path] | None, list[ResultError]]:
    """Return the subset of *pairs*' global destination paths reported absent by a bodiless ``stat``."""
    stat_res = await dispatch(
        dest_mount, "stat", Rows[EntryRow], paths=[p.dest_rel for p in pairs], columns=_KIND_ONLY, authority=authority
    )
    if stat_res.success:
        present = {row.path for row in stat_res.rows}
        return {p.dest_full for p in pairs if p.dest_full not in present}, list(stat_res.errors)
    warnings = [err for err in stat_res.errors if not err.is_fatal]
    fatal = [err for err in stat_res.errors if err.is_fatal and err.kind != ErrorKind.not_found]
    if fatal:
        return None, [*warnings, *fatal]
    absent = {err.path for err in stat_res.errors if err.kind == ErrorKind.not_found and err.path is not None}
    return absent, warnings


async def _size_group(
    group: CrossMountGroup,
    dispatch: DispatchEntry,
    authority: Authority | None,
) -> tuple[dict[Path, EntryRow] | None, list[ResultError]]:
    """Run one bodiless sizing read over the group's deduplicated sources."""
    pairs_by_src: dict[Path, list[CrossPair]] = {}
    for pair in group.pairs:
        pairs_by_src.setdefault(pair.src_full, []).append(pair)
    unique_rels = list(dict.fromkeys(p.src_rel for p in group.pairs))
    sizing = await dispatch(
        group.src_mount, "read", Rows[EntryRow], paths=unique_rels, columns=_SIZING_COLUMNS, authority=authority
    )
    errors: list[ResultError] = []
    for err in sizing.errors:
        if _is_dir_wrong_kind(err) and err.path in pairs_by_src:
            errors.extend(_dir_cross_mount(p) for p in pairs_by_src[err.path])
        else:
            errors.append(err)
    sized: dict[Path, EntryRow] = {}
    for row in sizing.rows:
        if row.kind == "directory" and row.path in pairs_by_src:
            errors.extend(_dir_cross_mount(p) for p in pairs_by_src[row.path])
        else:
            sized[row.path] = row
    if not sizing.success or any(e.is_fatal for e in errors):
        return None, errors
    errors.extend(classified(ErrorKind.not_found, src_full) for src_full in pairs_by_src if src_full not in sized)
    if any(e.is_fatal for e in errors):
        return None, errors
    return sized, errors


async def _read_page_bodies(
    src_mount: Mount,
    page: Sequence[CrossPair],
    sized: Mapping[Path, EntryRow],
    dispatch: DispatchEntry,
    authority: Authority | None,
    *,
    src_vids: Mapping[Path, VidOrAbsent],
) -> tuple[dict[Path, _Body] | None, list[ResultError]]:
    """Fetch verified text and/or bytes bodies for *page*, checking drift and non-null bodies."""
    text_rels = list(dict.fromkeys(p.src_rel for p in page if sized[p.src_full].source != "bytes"))
    bytes_rels = list(dict.fromkeys(p.src_rel for p in page if sized[p.src_full].source == "bytes"))
    errors: list[ResultError] = []
    rows_by_path: dict[Path, EntryRow] = {}
    rel_by_full = {p.src_full: p.src_rel for p in page}
    for rels, cols in ((text_rels, _TEXT_COLUMNS), (bytes_rels, _BYTES_COLUMNS)):
        if not rels:
            continue
        with internal_read():
            res = await dispatch(src_mount, "read", Rows[EntryRow], paths=rels, columns=cols, authority=authority)
        for err in res.errors:
            if _is_dir_wrong_kind(err):
                detail = "source changed to a directory during copy"
                guarded = err.path is not None and rel_by_full.get(Path(err.path)) in src_vids
                errors.append(classified(ErrorKind.conflict, err.path, detail=detail, retryable=not guarded))
            else:
                errors.append(err)
        if not res.success:
            return None, errors
        for row in res.rows:
            rows_by_path[row.path] = row

    bodies: dict[Path, _Body] = {}
    for src_full in dict.fromkeys(p.src_full for p in page):
        row = rows_by_path.get(src_full)
        if row is None:
            errors.append(classified(ErrorKind.not_found, src_full))
            return None, errors
        sizing_row = sized[src_full]
        was_bytes = sizing_row.source == "bytes"
        if row.version != sizing_row.version or row.vid != sizing_row.vid or (row.source == "bytes") != was_bytes:
            required = src_vids.get(rel_by_full[src_full])
            if required is not None and row.vid != required:
                errors.append(stale_vid(src_full, row.version, row.vid))
                return None, errors
            drift: dict[str, object] = {}
            if row.version is not None:
                drift["version"] = row.version
            if row.vid is not None:
                drift["vid"] = row.vid
            errors.append(
                classified(
                    ErrorKind.conflict,
                    src_full,
                    detail="source changed during copy",
                    retryable=True,
                    data=drift or None,
                )
            )
            return None, errors
        body: str | bytes | None = row.data if was_bytes else row.content
        if body is None:
            errors.append(classified(ErrorKind.unavailable, src_full, detail="source returned no body during copy"))
            return None, errors
        bodies[src_full] = _Body(body, row.mime_type)
    return bodies, errors
