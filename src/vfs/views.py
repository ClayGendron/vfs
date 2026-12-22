"""Router-served static root views (``/dev`` and ``/proc``) and shared view dispatch helpers.

A :term:`view` is one of the four reserved names at the root of the file system
(``dev``, ``mcp``, ``proc``, ``trash``) answered by the router and stored in no
storage. ``/dev`` lists the four shell streams (``null``, ``stderr``,
``stdin``, ``stdout``), serves empty content for ``/dev/null``, and refuses
reads of the other three outside a shell line. ``/proc`` is held and answers
``not_found`` until served. ``/mcp`` is served by ``vfs.mcp_servers``, and
``/trash`` is routed across each mount's trash view by ``vfs.base`` and
``vfs.listing``. ``/bin`` is no view: it is a directory of the root storage,
beside ``/home`` and ``/tmp``, that only the system writes.

This module is not public. ``vfs.base`` and ``vfs.mcp_servers`` share its
bare-row constructors, rights query helper, grep option record, and truncation
warnings.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Literal

from vfs.chain import judge_in_hand
from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.models import EntryRow
from vfs.offload import wall_truncation
from vfs.ops import GRANT_OPS, ByteRange, CaseMode, GrepOutputMode, Op, Rung
from vfs.paths import DEV_STREAMS, LISTED_VIEW_NAMES, ROOT, Path, view_name
from vfs.pattern_matching import ScopeChannel, compile_gates
from vfs.results import ErrorKind, Graph, Outcome, ResultError, Rows, Severity, Versions, as_answer, classified, refused
from vfs.storage import SupportsRungsAt, TransportError
from vfs.storage.grants import LEVEL_RANK

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from vfs.authority import Authority
    from vfs.paths import ObjectKind
    from vfs.results import A

# The fields carried by a bare row: path and kind alone.
BARE_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind"})
# What shrinks a ``glob`` that could not judge every candidate in time.
WALL_NARROW_HINT: Final = "narrow the pattern or its exclusions"
# The four shell stream names under /dev as a membership set.
_DEV_STREAM_SET: Final[frozenset[str]] = frozenset(DEV_STREAMS)
# Refusal text for reading stdin, stdout, or stderr outside a shell line.
_STREAM_LINE_ONLY: Final = "a stream belongs to a line of the shell"
# Why a ``rungs_at`` answer missing a path asked, or holding no rung for one, is refused.
_INCOMPLETE_RUNGS: Final = "incomplete rungs_at response"


# ---------------------------------------------------------------------------
# Bare rows, shared view options, rights, and truncation warnings
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GrepViewOptions:
    """Typed grep options forwarded from the router to a router-served view."""

    pattern: str
    case_mode: CaseMode = "sensitive"
    fixed_strings: bool = False
    word_regexp: bool = False
    invert_match: bool = False
    before_context: int = 0
    after_context: int = 0
    output_mode: GrepOutputMode = "lines"
    max_count: int | None = None


def bare_directory(path: Path) -> EntryRow:
    """Return a bare row that says a directory is at *path* and nothing more."""
    return EntryRow.model_validate({"path": path, "kind": "directory", "populated": BARE_FIELDS})


def bare_file(path: Path) -> EntryRow:
    """Return a bare row that says a file is at *path* and nothing more."""
    return EntryRow.model_validate({"path": path, "kind": "file", "populated": BARE_FIELDS})


# The three listed root views, merged as bare rows into ``ls /`` and ``tree /`` at zero statement cost.
LISTED_VIEW_ROWS: Final[tuple[EntryRow, ...]] = tuple(bare_directory(Path(f"/{name}")) for name in LISTED_VIEW_NAMES)
# The bare rows listed by ``ls /dev`` and ``tree /dev``, in byte order.
DEV_STREAM_ROWS: Final[tuple[EntryRow, ...]] = tuple(bare_file(Path(f"/dev/{name}")) for name in DEV_STREAMS)


def dedup_seams(seams: Iterable[Path]) -> list[Path]:
    """Return distinct seam paths preserving first-seen order."""
    ordered: list[Path] = []
    seen: set[Path] = set()
    for seam in seams:
        if seam not in seen:
            seen.add(seam)
            ordered.append(seam)
    return ordered


def read_budget_warning(limit: int) -> ResultError:
    """Truncation warning matching the router's wire read-byte ceiling message."""
    detail = f"batch read reached the {limit}-byte wire ceiling; read remaining paths in smaller batches or with range"
    return classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data={"read_bytes": limit})


def row_ceiling_warning(op: Op, cap: int) -> ResultError:
    """Truncation warning matching the database listing row ceiling message."""
    return classified(
        ErrorKind.truncated,
        severity=Severity.warning,
        detail=f"{op} reached the {cap}-row ceiling; narrow the path",
    )


def root_rights_mode(
    storage: object, declared_caps: frozenset[str]
) -> Literal["rungs_at", "no_grants", "unreadable_grants"]:
    """Classify a root storage for view rights: queryable via ``rungs_at``, grantless, or opaque grants."""
    if isinstance(storage, SupportsRungsAt):
        return "rungs_at"
    if declared_caps & GRANT_OPS:
        return "unreadable_grants"
    return "no_grants"


async def ask_rungs(
    storage: object,
    mount_path: Path,
    declared_caps: frozenset[str],
    seam_paths: Sequence[Path],
    who: Authority,
) -> dict[Path, Rung] | list[ResultError]:
    """Resolve *who*'s rung at each path in *seam_paths* via ``rungs_at``, or return classified errors.

    This is the one place a router-served view asks the rights question. An answer that leaves out
    a path asked, or maps one to something that is not a rung, breaks the ``rungs_at`` protocol and
    fails closed as ``unavailable``, so no caller indexes a mapping it cannot trust.
    """
    mode = root_rights_mode(storage, declared_caps)
    if mode == "unreadable_grants":
        detail = "the root storage keeps grants and cannot answer rungs_at"
        return [classified(ErrorKind.unsupported, mount_path, detail=detail)]
    if mode == "no_grants" or who.is_system:
        return dict.fromkeys(seam_paths, "read_write")
    if not seam_paths:
        return {}
    assert isinstance(storage, SupportsRungsAt)
    try:
        answered = await storage.rungs_at(paths=seam_paths, authority=who)
    except TransportError as exc:
        return [classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")]
    if not answered.success or answered.rungs is None:
        rebased = answered.with_mount(mount_path)
        return list(rebased.errors) or [classified(ErrorKind.unavailable, ROOT, detail="rungs_at failed")]
    rungs = answered.rungs
    if any(rungs.get(path) not in LEVEL_RANK for path in seam_paths):
        return [classified(ErrorKind.unavailable, ROOT, detail=_INCOMPLETE_RUNGS)]
    return rungs


# ---------------------------------------------------------------------------
# Point and listing answers for static views (/dev and /proc)
# ---------------------------------------------------------------------------


def answer_view_read(
    op: Op,
    answer: type[A],
    path: Path,
    *,
    columns: frozenset[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
) -> A:
    """Answer ``stat``, ``ls``, ``tree``, ``read``, ``versions``, or ``traverse`` for ``/dev`` or ``/proc``."""
    view = view_name(path)
    assert view in ("dev", "proc"), f"answer_view_read expects /dev or /proc, got {path}"
    if op == "traverse":
        return as_answer(Graph(ops=("traverse",)), answer)
    if view == "proc":
        return refused(op, classified(ErrorKind.not_found, path), answer=answer)
    return as_answer(_answer_dev(op, path, columns=columns, byte_range=byte_range, version=version), answer)


def answer_view_batch(
    op: Op,
    answer: type[A],
    paths: Sequence[Path],
    *,
    columns: frozenset[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
) -> A:
    """Answer a batched read verb over one or more ``/dev`` or ``/proc`` paths, merging per-path answers in order."""
    if op == "traverse":
        return as_answer(Graph(ops=("traverse",)), answer)
    parts = [
        answer_view_read(op, answer, path, columns=columns, byte_range=byte_range, version=version) for path in paths
    ]
    rows: list[Any] = []
    errors = []
    for part in parts:
        assert isinstance(part, Rows), "view read answers carry rows"
        rows.extend(part.rows)
        errors.extend(part.errors)
    if issubclass(answer, Versions):
        return as_answer(Versions(ops=(op,), rows=tuple(rows), errors=errors), answer)
    return as_answer(Rows[EntryRow](ops=(op,), rows=tuple(rows), errors=errors), answer)


async def answer_view_fanout(
    op: Op,
    answer: type[A],
    roots: Sequence[Path],
    *,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    fold: bool,
    kind: ObjectKind | None = None,
    max_count: int | None = None,
) -> A:
    """Answer a scoped ``glob``, ``grep``, or ``search`` whose roots lie inside ``/dev`` or ``/proc``."""
    errors = []
    root_rows: list[EntryRow] = []
    child_rows: list[EntryRow] = []
    seen_roots: set[Path] = set()
    seen_children: set[Path] = set()
    valid_roots: list[Path] = []
    for root in roots:
        view = view_name(root)
        assert view in ("dev", "proc"), f"answer_view_fanout expects /dev or /proc, got {root}"
        if view == "proc":
            errors.append(classified(ErrorKind.not_found, root))
            continue
        parts = root.split("/")[1:]
        if len(parts) == 1:
            valid_roots.append(root)
            if root not in seen_roots:
                seen_roots.add(root)
                root_rows.append(bare_directory(root))
            for row in DEV_STREAM_ROWS:
                if row.path not in seen_children:
                    seen_children.add(row.path)
                    child_rows.append(row)
        elif len(parts) == 2 and parts[1] in _DEV_STREAM_SET:
            valid_roots.append(root)
            if root not in seen_roots:
                seen_roots.add(root)
                root_rows.append(bare_file(root))
        elif len(parts) > 2 and parts[1] in _DEV_STREAM_SET:
            errors.append(classified(ErrorKind.wrong_kind, Path(f"/dev/{parts[1]}"), detail="file"))
        else:
            errors.append(classified(ErrorKind.not_found, root))

    if op != "glob" or not valid_roots:
        return answer(ops=(op,), errors=errors)

    deadline = Deadline.after(WALL_TIME_BUDGET)
    matched: dict[Path, EntryRow] = {}
    completed = True
    name_arms = tuple(arm for arm in admissions if "/" not in arm)
    if name_arms and root_rows:
        root_gates = compile_gates(name_arms, exclusions, ext=ext, ext_not=ext_not, fold=fold)
        kept_roots, ok = await judge_in_hand(root_gates, root_rows, deadline)
        completed = completed and ok
        for row in kept_roots:
            matched[row.path] = row
    if child_rows:
        scope = ScopeChannel(roots=tuple(valid_roots), arms=admissions, arms_not=exclusions)
        child_gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope, fold=fold)
        kept_children, ok = await judge_in_hand(child_gates, child_rows, deadline)
        completed = completed and ok
        for row in kept_children:
            matched.setdefault(row.path, row)

    rows = [row for row in sorted(matched.values(), key=lambda r: r.path) if kind is None or row.kind == kind]
    if max_count is not None:
        rows = rows[:max_count]
    if not completed:
        errors.append(wall_truncation(WALL_NARROW_HINT))
    return as_answer(Rows[EntryRow](ops=("glob",), rows=tuple(rows), errors=errors), answer)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _answer_dev(
    op: Op,
    path: Path,
    *,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None,
    version: int | None,
) -> Outcome:
    """Answer a point or listing read at ``/dev`` or beneath it."""
    parts = path.split("/")[1:]
    if len(parts) == 1:
        if op == "stat":
            return Rows[EntryRow](ops=("stat",), rows=(bare_directory(path),))
        if op in ("ls", "tree"):
            return Rows[EntryRow](ops=(op,), rows=DEV_STREAM_ROWS)
        if op == "versions":
            return refused("versions", classified(ErrorKind.wrong_kind, path, detail="directory"), answer=Versions)
        return refused(op, classified(ErrorKind.wrong_kind, path, detail="directory"))

    stream = parts[1]
    if stream not in _DEV_STREAM_SET:
        err = classified(ErrorKind.not_found, path)
        return refused("versions", err, answer=Versions) if op == "versions" else refused(op, err)
    if len(parts) > 2:
        err = classified(ErrorKind.wrong_kind, Path(f"/dev/{stream}"), detail="file")
        return refused("versions", err, answer=Versions) if op == "versions" else refused(op, err)
    if op in ("stat", "ls", "tree"):
        return Rows[EntryRow](ops=(op,), rows=(bare_file(path),))
    if op == "versions":
        return refused("versions", classified(ErrorKind.not_found, path), answer=Versions)
    if stream != "null":
        return refused(op, classified(ErrorKind.invalid, path, detail=_STREAM_LINE_ONLY))
    if version is not None:
        return refused("read", classified(ErrorKind.not_found, path))
    return Rows[EntryRow](ops=("read",), rows=(_dev_null_row(columns=columns, byte_range=byte_range),))


def _dev_null_row(*, columns: frozenset[str] | None, byte_range: ByteRange | None) -> EntryRow:
    """Build the empty-file row returned by ``read /dev/null``, respecting *columns* and *byte_range*."""
    fields: dict[str, Any] = {
        "path": Path("/dev/null"),
        "kind": "file",
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": 0,
        "content": "",
    }
    if columns is not None:
        wanted = columns | {"path", "kind"}
        filtered: dict[str, Any] = {k: v for k, v in fields.items() if k in wanted}
        if "data" in wanted:
            filtered["data"] = b""
        fields = filtered
    if byte_range is not None:
        fields["range_start"] = byte_range.offset
        fields["range_length"] = 0
        fields["range_verified"] = False
    return EntryRow.model_validate(fields)
