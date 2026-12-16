"""Router-served root views: ``/dev``, ``/proc``, and empty heads before their parts register entries.

A :term:`view` is one of the five reserved names at the root of the file system
(``bin``, ``dev``, ``mcp``, ``proc``, ``trash``) answered by the router and
stored in no storage. ``/dev`` lists the four shell streams (``null``,
``stderr``, ``stdin``, ``stdout``), serves empty content for ``/dev/null``, and
refuses reads of the other three outside a shell line. ``/proc`` is held and
answers ``not_found`` until served. ``/bin``, ``/mcp`` and ``/trash`` answer as
empty directories here until their own subsystems supply entries.

This module is not public. ``vfs.base`` dispatches read verbs aimed at a view
path here after gating capabilities, cursor keys, hop budgets, and policies.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

from vfs.chain import judge_in_hand
from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.models import EntryRow
from vfs.offload import wall_truncation
from vfs.paths import DEV_STREAMS, LISTED_VIEW_NAMES, Path, view_name
from vfs.pattern_matching import ScopeChannel, compile_gates
from vfs.results import ErrorKind, Outcome, Rows, Versions, as_answer, classified, refused

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.ops import ByteRange, Op
    from vfs.paths import ObjectKind
    from vfs.results import A

# The fields carried by a bare row: path and kind alone.
BARE_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind"})
# The four shell stream names under /dev as a membership set.
_DEV_STREAM_SET: Final[frozenset[str]] = frozenset(DEV_STREAMS)
# The four views listed at the root, as a membership set.
_LISTED_VIEW_SET: Final[frozenset[str]] = frozenset(LISTED_VIEW_NAMES)
# Refusal text for reading stdin, stdout, or stderr outside a shell line.
_STREAM_LINE_ONLY: Final = "a stream belongs to a line of the shell"
# The bare rows listed by ``ls /dev`` and ``tree /dev``, in byte order.
DEV_STREAM_ROWS: Final[tuple[EntryRow, ...]] = tuple(
    EntryRow.model_validate({"path": Path(f"/dev/{name}"), "kind": "file", "populated": BARE_FIELDS})
    for name in DEV_STREAMS
)


# ---------------------------------------------------------------------------
# Point and listing answers for views
# ---------------------------------------------------------------------------


def bare_directory_row(path: Path) -> EntryRow:
    """Return a bare row for a directory at *path*."""
    return EntryRow.model_validate({"path": path, "kind": "directory", "populated": BARE_FIELDS})


def bare_file_row(path: Path) -> EntryRow:
    """Return a bare row for a file at *path*."""
    return EntryRow.model_validate({"path": path, "kind": "file", "populated": BARE_FIELDS})


def answer_view_read(
    op: Op,
    answer: type[A],
    path: Path,
    *,
    columns: frozenset[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
    max_depth: int | None = None,
) -> A:
    """Answer ``stat``, ``ls``, ``tree``, ``read``, or ``versions`` for one path in a root view."""
    view = view_name(path)
    assert view is not None, "answer_view_read expects a view path"
    if view == "proc":
        return refused(op, classified(ErrorKind.not_found, path), answer=answer)
    if view == "dev":
        return as_answer(
            _answer_dev(op, path, columns=columns, byte_range=byte_range, version=version, max_depth=max_depth),
            answer,
        )
    return as_answer(_answer_empty_view(op, path), answer)


def answer_view_batch(
    op: Op,
    answer: type[A],
    paths: Sequence[Path],
    *,
    columns: frozenset[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
) -> A:
    """Answer a batched read verb over one or more view paths, merging per-path answers in order."""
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
    """Answer a scoped ``glob``, ``grep``, or ``search`` whose roots lie inside root views."""
    errors = []
    candidates: list[EntryRow] = []
    seen: set[Path] = set()
    valid_roots: list[Path] = []
    for root in roots:
        view = view_name(root)
        assert view is not None
        if view == "proc":
            errors.append(classified(ErrorKind.not_found, root))
            continue
        if view == "dev":
            parts = root.split("/")[1:]
            if len(parts) == 1:
                valid_roots.append(root)
                for row in DEV_STREAM_ROWS:
                    if row.path not in seen:
                        seen.add(row.path)
                        candidates.append(row)
            elif len(parts) == 2 and parts[1] in _DEV_STREAM_SET:
                valid_roots.append(root)
                if root not in seen:
                    seen.add(root)
                    candidates.append(bare_file_row(root))
            elif len(parts) > 2 and parts[1] in _DEV_STREAM_SET:
                errors.append(classified(ErrorKind.wrong_kind, Path(f"/dev/{parts[1]}"), detail="file"))
            else:
                errors.append(classified(ErrorKind.not_found, root))
            continue
        if root.depth == 1 and view in _LISTED_VIEW_SET:
            valid_roots.append(root)
        else:
            errors.append(classified(ErrorKind.not_found, root))

    if op != "glob" or not candidates or not valid_roots:
        return answer(ops=(op,), errors=errors)

    scope = ScopeChannel(roots=tuple(valid_roots), arms=admissions, arms_not=exclusions)
    gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope, fold=fold)
    kept, completed = await judge_in_hand(gates, candidates, Deadline.after(WALL_TIME_BUDGET))
    rows = [row for row in kept if kind is None or row.kind == kind]
    if max_count is not None:
        rows = rows[:max_count]
    if not completed:
        errors.append(wall_truncation("narrow the pattern or its exclusions"))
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
    max_depth: int | None,
) -> Outcome:
    """Answer a point or listing read at ``/dev`` or beneath it."""
    parts = path.split("/")[1:]
    if len(parts) == 1:
        if op == "stat":
            return Rows[EntryRow](ops=("stat",), rows=(bare_directory_row(path),))
        if op in ("ls", "tree"):
            rows = () if op == "tree" and max_depth == 0 else DEV_STREAM_ROWS
            return Rows[EntryRow](ops=(op,), rows=rows)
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
        return Rows[EntryRow](ops=(op,), rows=(bare_file_row(path),))
    if op == "versions":
        return refused("versions", classified(ErrorKind.not_found, path), answer=Versions)
    if stream != "null":
        return refused(op, classified(ErrorKind.invalid, path, detail=_STREAM_LINE_ONLY))
    if version is not None:
        return refused("read", classified(ErrorKind.not_found, path))
    return Rows[EntryRow](ops=("read",), rows=(_dev_null_row(columns=columns, byte_range=byte_range),))


def _answer_empty_view(op: Op, path: Path) -> Outcome:
    """Answer a point or listing read at an empty listed view (``/bin``, ``/mcp``, ``/trash``)."""
    if path.depth == 1:
        if op == "stat":
            return Rows[EntryRow](ops=("stat",), rows=(bare_directory_row(path),))
        if op in ("ls", "tree"):
            return Rows[EntryRow](ops=(op,))
        if op == "versions":
            return refused("versions", classified(ErrorKind.wrong_kind, path, detail="directory"), answer=Versions)
        return refused(op, classified(ErrorKind.wrong_kind, path, detail="directory"))
    err = classified(ErrorKind.not_found, path)
    return refused("versions", err, answer=Versions) if op == "versions" else refused(op, err)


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
        fields["range_start"] = 0
        fields["range_length"] = 0
        fields["range_verified"] = False
    return EntryRow.model_validate(fields)
