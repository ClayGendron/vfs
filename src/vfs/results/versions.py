"""What ``versions`` answers with: body-start version rows newest first, with per-file continuation keys.

A :class:`Versions` answer holds :class:`~vfs.models.VersionRow` rows and
``next_versions``, a mapping from each file path that has another page to
its opaque ``"<version>.<vid>"`` continuation token.

Because one file has many versions at the same path, ``Versions`` keys set
algebra (``|``, ``&``, ``-``) and merges by ``(path, vid)`` rather than by
``path`` alone, so two pages of the same file keep every distinct version.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, Self

from pydantic import Field

from vfs.models import VersionRow
from vfs.paths import (
    ROOT,
    Path,
    is_face_trash_path,
    is_trash_path,
    rebase_face_overflows,
    rebase_face_path,
    rebase_overflows,
    unrebase_face_path,
)
from vfs.results.cut import Block, Body, checked_budget, cut_body
from vfs.results.envelope import Rows, S, _merged_envelope, _unaddressable
from vfs.results.kinds import Severity
from vfs.results.projection import resolve_projection, validate_projection
from vfs.results.render import escape_table_cell, is_bytes_sourced, more_lines, render_errors, render_placeholder
from vfs.vid import format_version_key

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Iterable, Sequence

    from vfs.results.envelope import ResultError

HISTORY_PAGE_ROWS: Final = 100
"""Default per-file page width for a single-path ``versions(path)`` call."""

HISTORY_BATCH_PAGE_ROWS: Final = 1
"""Default per-file page width for a batch ``versions(paths=[...])`` call."""

_HISTORY_HINT: Final = "set limit"
_NO_VERSIONS: Final = "(no versions)"


def format_diff_stats(added: int | None, removed: int | None) -> str:
    """Format text diff stats as ``+<added> -<removed>``, or ``-`` when unavailable."""
    if added is None or removed is None:
        return "-"
    return f"+{added} -{removed}"


def format_iso_utc(when: datetime | None) -> str:
    """Format a version timestamp in compact UTC ISO-8601 (``YYYY-MM-DDTHH:MM:SSZ``)."""
    if when is None:
        return "-"
    utc = when.astimezone(UTC) if when.tzinfo is not None else when.replace(tzinfo=UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# The answer of versions
# ---------------------------------------------------------------------------


class Versions(Rows[VersionRow]):
    """The answer of ``versions``: version rows newest first, plus per-file continuation keys."""

    next_versions: dict[Path, str] = Field(default_factory=dict)

    # -------------------------------------------------------------------
    # Set algebra — keyed by (path, vid) so one file keeps many versions
    # -------------------------------------------------------------------

    def _as_version_dict(self) -> dict[tuple[str, str | None], VersionRow]:
        out: dict[tuple[str, str | None], VersionRow] = {}
        for row in self.rows:
            out.setdefault(_version_key(row), row)
        return out

    def __and__(self, other: Rows[VersionRow]) -> Versions:
        self._one_row_type(other, "&")
        right = other._as_version_dict() if isinstance(other, Versions) else {_version_key(r): r for r in other.rows}
        merged = tuple(row.fused_with(right[_version_key(row)]) for row in self.rows if _version_key(row) in right)
        return Versions(ops=self._merged_ops(other), rows=merged, errors=self._combined_errors(other))

    def __or__(self, other: Rows[VersionRow]) -> Versions:
        self._one_row_type(other, "|")
        right = other._as_version_dict() if isinstance(other, Versions) else {_version_key(r): r for r in other.rows}
        left_keys = {_version_key(row) for row in self.rows}
        merged = [row.fused_with(right[_version_key(row)]) if _version_key(row) in right else row for row in self.rows]
        merged += [row for row in other.rows if _version_key(row) not in left_keys]
        return Versions(ops=self._merged_ops(other), rows=tuple(merged), errors=self._combined_errors(other))

    def __sub__(self, other: Rows[S]) -> Versions:
        if isinstance(other, Versions):
            right_keys = {_version_key(row) for row in other.rows}
            remaining = tuple(row for row in self.rows if _version_key(row) not in right_keys)
        else:
            right_paths = set(other.paths)
            remaining = tuple(row for row in self.rows if row.path not in right_paths)
        return Versions(ops=self.ops, rows=remaining, errors=self.errors)

    def filter(self, fn: Callable[[VersionRow], bool]) -> Versions:
        """Keep the rows *fn* accepts, preserving the envelope and ``next_versions``."""
        return Versions(
            ops=self.ops,
            rows=tuple(row for row in self.rows if fn(row)),
            errors=self.errors,
            next_versions=dict(self.next_versions),
        )

    # -------------------------------------------------------------------
    # Merge policy — disjoint mounts preserve next_versions
    # -------------------------------------------------------------------

    @classmethod
    def merge(
        cls,
        results: Iterable[Self],
        *,
        op: str | None = None,
    ) -> Self:
        branches = list(results)
        merged_ops, errors = _merged_envelope(branches, op)
        rows: list[VersionRow] = []
        at: dict[tuple[str, str | None], list[int]] = {}
        keys: dict[Path, str] = {}
        collided: set[Path] = set()
        for branch in branches:
            branch_dict = branch._as_version_dict()
            fresh = [row for row in branch.rows if _version_key(row) not in at]
            for key, row in branch_dict.items():
                for index in at.get(key, ()):
                    rows[index] = rows[index].fused_with(row)
            for row in fresh:
                at.setdefault(_version_key(row), []).append(len(rows))
                rows.append(row)
            for path, token in branch.next_versions.items():
                if path in keys:
                    collided.add(path)
                else:
                    keys[path] = token
        for path in collided:
            keys.pop(path, None)
        return cls(ops=merged_ops, rows=tuple(rows), errors=errors, next_versions=keys)

    def _demoted(self) -> Self:
        """A copy of this answer preserving ``next_versions`` with every fatal error demoted to a warning."""
        errors = [e.model_copy(update={"severity": Severity.warning}) if e.is_fatal else e for e in self.errors]
        return self.model_copy(update={"errors": errors})

    def reorder_by_paths(self, requested: Sequence[Path]) -> Self:
        """Order rows by first-occurrence position in *requested*, preserving order within each path."""
        order = {path: idx for idx, path in enumerate(dict.fromkeys(requested))}
        fallback = len(order)
        grouped: dict[Path, list[VersionRow]] = {}
        for row in self.rows:
            grouped.setdefault(row.path, []).append(row)
        ordered_paths = sorted(grouped, key=lambda p: order.get(p, fallback))
        ordered_rows = tuple(row for path in ordered_paths for row in grouped[path])
        ordered_keys = {path: self.next_versions[path] for path in ordered_paths if path in self.next_versions}
        return self.model_copy(update={"rows": ordered_rows, "next_versions": ordered_keys})

    # -------------------------------------------------------------------
    # Mount rebasing
    # -------------------------------------------------------------------

    def with_mount(self, mount: str) -> Self:
        if not mount:
            return self
        return self._rebase(Path(mount))

    def _drop_overlong(self) -> Self:
        return self._rebase(None)

    def _rebase(self, mount: Path | None) -> Self:
        errors: list[ResultError] = list(self.errors) if mount is None else [e.with_mount(mount) for e in self.errors]
        overflows = (
            (lambda path: rebase_overflows(ROOT, path))
            if mount is None
            else (lambda path: rebase_face_overflows(mount, path))
        )
        if mount is None:
            if not any(overflows(row.path) for row in self.rows) and not any(
                overflows(key) for key in self.next_versions
            ):
                return self
        elif (
            mount == "/"
            and not any(is_trash_path(row.path) or overflows(row.path) for row in self.rows)
            and not any(is_trash_path(key) or overflows(key) for key in self.next_versions)
        ):
            return self.model_copy(update={"errors": errors})
        rows: list[VersionRow] = []
        overflowed: set[Path] = set()
        for row in self.rows:
            if overflows(row.path):
                if row.path not in overflowed:
                    overflowed.add(row.path)
                    errors.append(_unaddressable(mount, {"local_path": str(row.path)}))
                continue
            rows.append(row if mount is None else row.with_mount(mount))
        next_versions: dict[Path, str] = {}
        for local_path, token in self.next_versions.items():
            if overflows(local_path):
                if local_path not in overflowed:
                    errors.append(_unaddressable(mount, {"next_versions": str(local_path)}))
                continue
            next_versions[local_path if mount is None else rebase_face_path(local_path, mount)] = token
        return self.model_copy(update={"rows": tuple(rows), "errors": errors, "next_versions": next_versions})

    def without_mount(self, mount: str) -> Self:
        if not mount:
            return self
        mount_path = Path(mount)
        errors = [e.without_mount(mount_path) for e in self.errors]
        if (
            mount_path == "/"
            and not any(is_face_trash_path(row.path) for row in self.rows)
            and not any(is_face_trash_path(path) for path in self.next_versions)
        ):
            return self.model_copy(update={"errors": errors})
        rows = tuple(row.without_mount(mount_path) for row in self.rows)
        next_versions = {unrebase_face_path(path, mount_path): token for path, token in self.next_versions.items()}
        return self.model_copy(update={"rows": rows, "errors": errors, "next_versions": next_versions})

    # -------------------------------------------------------------------
    # Text rendering with budget-safe continuation keys
    # -------------------------------------------------------------------

    def next_versions_after(self, shown: int) -> dict[Path, str]:
        """The continuation keys of this page once a budget leaves only its first *shown* rows.

        The keys are those of :meth:`next_versions_keeping` for the rows
        before *shown*, for a renderer that draws the rows in the order
        this answer holds them and cuts the page at its end.
        """
        return self.next_versions_keeping(range(shown))

    def next_versions_keeping(self, kept: Container[int]) -> dict[Path, str]:
        """The continuation keys of this page once a budget leaves only the rows at the *kept* indices.

        Each file is judged by its own rows, in the order this answer
        holds them, wherever a renderer drew them among the rows of other
        files. A file with every row kept keeps the key the storage gave.
        A file with a row left out resumes behind the last row of its
        leading run kept, and a file whose first row was left out has no
        key, since no key resumes it without a gap. Every renderer that
        cuts a page takes its keys from here. *kept* is asked once for
        each row, so a set or a range keeps this linear in the page.
        """
        last_kept: dict[Path, VersionRow] = {}
        cut: set[Path] = set()
        for index, row in enumerate(self.rows):
            if row.path in cut:
                continue
            if index in kept:
                last_kept[row.path] = row
            else:
                cut.add(row.path)
        keys: dict[Path, str] = {}
        for path, row in last_kept.items():
            if path in cut:
                if row.version is not None and row.vid is not None:
                    keys[path] = format_version_key(row.version, row.vid)
            elif path in self.next_versions:
                keys[path] = self.next_versions[path]
        return keys

    def to_str(
        self,
        *,
        projection: tuple[str, ...] | list[str] | None = None,
        budget: int | None = None,
        max_errors: int | None = None,
    ) -> str:
        """Render version rows as a Markdown table with continuation keys and errors."""
        proj = validate_projection(projection)
        limit = checked_budget(budget)
        rolled = self._errors_rolled_beyond(max_errors)
        err_text = render_errors(rolled.errors)
        if not self.success and not self.rows:
            return err_text
        if not self.rows:
            parts = [_NO_VERSIONS, *([err_text] if err_text else [])]
            return "\n\n".join(parts)

        resolved = resolve_projection(proj, self.op or "versions", self.rows)
        columns = _display_columns(resolved)
        header = "| " + " | ".join(columns) + " |"
        sep = "| " + " | ".join("---" for _ in columns) + " |"
        blocks = [Block(f"{header}\n{sep}", 0, ())]
        blocks.extend(Block(_render_row_line(row, columns), 1, (str(row.path),)) for row in self.rows)
        body = Body(blocks, "\n")
        more_full = more_lines(self.next_versions)
        whole = "\n\n".join(p for p in (body.text, more_full, err_text) if p)
        if limit is None or len(whole) <= limit:
            return whole
        return _cut_versions_body(body, self, err_text, limit, whole)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _version_key(row: VersionRow) -> tuple[str, str | None]:
    """Composite identity for a history row: path plus its version-bound vid."""
    return (str(row.path), row.vid)


def _cut_versions_body(body: Body, answer: Versions, err_text: str, limit: int, whole: str) -> str:
    """Fit the table body, marker and recomputed continuation keys inside *limit* without lengthening *whole*."""
    rows = answer.rows
    upper = min(len(rows) - 1, max(0, len(rows) - cut_body(body, max(0, limit - len(err_text))).rows_remaining))
    for k in range(upper, -1, -1):
        if k == 0:
            shown_text, removed, more = "", len(body.text), ""
        else:
            shown_text = "\n".join(block.text for block in body.blocks[: k + 1])
            removed = len(body.text) - len(shown_text)
            more = more_lines(answer.next_versions_after(k))
        marker = _truncation_marker(removed, len(rows) - k)
        text = f"{shown_text}\n{marker}" if shown_text else marker
        candidate = "\n\n".join(p for p in (text, more, err_text) if p)
        if len(candidate) <= limit or k == 0:
            return candidate if len(candidate) < len(whole) else whole
    return whole  # pragma: no cover - loop always visits k == 0


def _truncation_marker(removed: int, remaining: int) -> str:
    row_word = "row" if remaining == 1 else "rows"
    return f"[output truncated: {removed} characters removed, {remaining} {row_word} remaining; {_HISTORY_HINT}]"


def _display_columns(resolved: Sequence[str]) -> tuple[str, ...]:
    """Collapse adjacent ``lines_added`` + ``lines_removed`` into one readable ``diff`` column."""
    out: list[str] = []
    i = 0
    while i < len(resolved):
        if resolved[i] == "lines_added" and i + 1 < len(resolved) and resolved[i + 1] == "lines_removed":
            out.append("diff")
            i += 2
        else:
            out.append(resolved[i])
            i += 1
    return tuple(out)


def _render_row_line(row: VersionRow, columns: Sequence[str]) -> str:
    cells: list[str] = []
    for col in columns:
        if col == "diff":
            cells.append(format_diff_stats(row.lines_added, row.lines_removed))
        elif col == "created_at":
            cells.append(format_iso_utc(row.created_at))
        elif col == "version":
            cells.append(f"v{row.version}" if row.version is not None else "-")
        elif col == "size_bytes":
            cells.append(f"{row.size_bytes}B" if row.size_bytes is not None else "-")
        elif col == "subjects":
            cells.append(", ".join(row.subjects) if row.subjects else "-")
        elif col == "data" or (col == "content" and is_bytes_sourced(row)):
            cells.append(render_placeholder(row) if is_bytes_sourced(row) else "-")
        else:
            val = getattr(row, col, None)
            cells.append("-" if val is None else str(val))
    return "| " + " | ".join(escape_table_cell(c) for c in cells) + " |"
