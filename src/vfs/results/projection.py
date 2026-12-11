"""Projection — which fields of a row an operation fetches and renders.

A projection is an ordered tuple of field names of the rows an answer
holds (:data:`ROW_TYPES`). It does double duty: the renderer uses it to pick the columns shown in
text output, and the backends use it to narrow the SQL SELECT to just the
columns the caller will see. Two sentinels expand at resolve time —
``default`` (the function's default projection) and ``all`` (every field
populated on at least one row):

    resolve_projection(("default", "count"), "grep", rows)
    # → ("path", "lines", "count")

The function vocabulary lives here too: ``KNOWN_FUNCTIONS`` is the registry
of every operation name the renderer and projection table understand. An
unknown function is not an error — it resolves to ``FALLBACK_PROJECTION`` so
a newer server's result still renders on an older client.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs.models import Change, EdgeChange, EntryRow, GrepHit, Node, Row, SearchHit, VersionRow
from vfs.ops import GRANT_OPS, MUTATING_OPS

if TYPE_CHECKING:
    from collections.abc import Sequence

# ---------------------------------------------------------------------------
# Field and function vocabularies
# ---------------------------------------------------------------------------

ROW_TYPES: tuple[type[Row], ...] = (EntryRow, Change, GrepHit, SearchHit, Node, EdgeChange, VersionRow)
"""Every row an answer holds, a walk's nodes and edges with them.

A projection names a field of any of them, and a row without it reads
empty. An edge change holds every field of an edge."""
# Each field once, in the order ``all`` shows them. The mask is about the row and is no column.
_FIELD_ORDER: tuple[str, ...] = tuple(
    dict.fromkeys(name for row in ROW_TYPES for name in row.model_fields if name != "populated")
)
ROW_FIELDS: frozenset[str] = frozenset(_FIELD_ORDER)
RENDER_ONLY_FIELDS: frozenset[str] = frozenset({"rank"})
"""Projection names for columns the renderer draws itself: no field of a row, never fetched.

``rank`` is a search hit's one-based position in the result, printed ``#N``.
``all`` never expands to one, since no row carries it.
"""
PROJECTION_SENTINELS: frozenset[str] = frozenset({"default", "all"})

# Arrangement groups. The envelope's ``op`` picks an arrangement; the
# mutation verbs share one — drawn from the dispatch gate so the rendering
# and permission vocabularies cannot drift apart.
ACTION_FUNCTIONS: frozenset[str] = MUTATING_OPS

# The rights verbs answer grants and memberships, which are no rows; their
# answer prints a table of its own and reads no projection.
GRANT_FUNCTIONS: frozenset[str] = GRANT_OPS

FALLBACK_PROJECTION: tuple[str, ...] = ("path",)
"""Default projection for an op this client does not recognize."""

# Per-op default projection, overridden by the ``projection=`` kwarg on ``to_str``. Grep and
# search default to what they found, so the file is never fetched; search's ``rank`` is render-only.
_DEFAULT_PROJECTION: dict[str, tuple[str, ...]] = {
    "grep": ("path", "lines"),
    "glob": ("path",),
    "search": ("path", "rank", "regions"),
    "ls": ("path",),
    "tree": ("path",),
    "read": ("content",),
    "stat": ("path", "kind", "size_bytes", "executable", "updated_at"),
    "versions": ("path", "version", "created_at", "actor", "lines_added", "lines_removed", "size_bytes"),
    "exec": ("path",),
    "traverse": ("path", "kind", "depth"),
}
for _fn in ACTION_FUNCTIONS | GRANT_FUNCTIONS:
    _DEFAULT_PROJECTION[_fn] = ("path",)

KNOWN_FUNCTIONS: frozenset[str] = frozenset(_DEFAULT_PROJECTION)
"""Every function name with a registered default projection."""


# ---------------------------------------------------------------------------
# Validation and resolution
# ---------------------------------------------------------------------------


def is_known_function(function: str) -> bool:
    """Return whether *function* is in the registered vocabulary."""
    return function in KNOWN_FUNCTIONS


def default_projection(function: str | None) -> tuple[str, ...]:
    """Return the default projection for *function*.

    Unknown op names — and ``None``, a cross-op merge — fall back to
    :data:`FALLBACK_PROJECTION`: the wire is forward-compatible, so an op
    this client does not know renders as a path list rather than failing.
    """
    if function is None:
        return FALLBACK_PROJECTION
    return _DEFAULT_PROJECTION.get(function, FALLBACK_PROJECTION)


def validate_projection(projection: tuple[str, ...] | list[str] | None) -> tuple[str, ...] | None:
    """Return *projection* as a tuple after validating every name.

    ``None`` passes through. Only a tuple or list is accepted — a bare string
    (``projection=("path")`` is a tuple-literal typo needing a trailing comma)
    would otherwise iterate character-by-character into an ``unknown field
    'p'`` error, and dict/set/generator inputs hide caller bugs. An empty
    projection is rejected: pass ``None`` for the function default. Every
    name must be a field of a row (:data:`ROW_FIELDS`), a render-only name
    (``rank``) or a sentinel (``default`` / ``all``); unknowns raise
    ``ValueError``.
    """
    if projection is None:
        return None
    if isinstance(projection, str):
        msg = (
            f"projection must be a tuple or list of field names, not a bare string "
            f"{projection!r}. Did you mean ({projection!r},)?"
        )
        raise TypeError(msg)
    if not isinstance(projection, (tuple, list)):
        msg = f"projection must be a tuple or list of field names, got {type(projection).__name__}"
        raise TypeError(msg)
    if not projection:
        msg = "projection must not be empty; pass None for the function default"
        raise ValueError(msg)
    result: list[str] = []
    for name in projection:
        if not isinstance(name, str):
            msg = f"projection items must be field-name strings, got {name!r}"
            raise TypeError(msg)
        if name not in ROW_FIELDS | RENDER_ONLY_FIELDS | PROJECTION_SENTINELS:
            msg = f"unknown field {name!r}"
            raise ValueError(msg)
        result.append(name)
    return tuple(result)


def resolve_projection(
    projection: tuple[str, ...] | None,
    function: str | None,
    observations: Sequence[Row],
) -> tuple[str, ...]:
    """Expand ``default`` / ``all`` sentinels into concrete field names of a row.

    - ``default`` → ``default_projection(function)``
    - ``all`` → every field populated on at least one row, read from the
      ``populated`` masks — a fetched-but-null column counts, a
      never-fetched one does not. A row with no mask, an edge change,
      counts the fields it holds a value for.
    Order is preserved; duplicates are dropped (first-win).
    """
    if projection is None:
        return default_projection(function)
    seen: set[str] = set()
    out: list[str] = []

    def _add(name: str) -> None:
        if name not in seen:
            seen.add(name)
            out.append(name)

    for name in projection:
        if name == "default":
            for field in default_projection(function):
                _add(field)
        elif name == "all":
            populated = frozenset().union(*(_held(row) for row in observations))
            for field in _FIELD_ORDER:
                if field in populated:
                    _add(field)
        else:
            _add(name)
    return tuple(out)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _held(row: Row) -> frozenset[str]:
    """The fields *row* holds: an entry row's mask, and for a row with no mask each field with a value."""
    if isinstance(row, EntryRow):
        return row.populated
    return frozenset(name for name in type(row).model_fields if getattr(row, name) is not None)
