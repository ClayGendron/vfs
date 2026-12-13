"""MCP wire front for the verb tools: their descriptors and the rules of one verb call over the wire.

:func:`verb_tool_definitions` lists the descriptors ``/mcp/verbs`` serves, with
the page ``limit`` of ``ls``, ``tree`` and ``glob`` capped at
:data:`WIRE_LIST_ROWS`. :meth:`VerbCall.parse` reads one call's arguments into
the verb's keywords under the caller's authority, and :meth:`VerbCall.reply`
projects the verb's answer onto the wire. The transport runs the verb between
the two, so it alone decides whether the call is shielded on disconnect::

    call = VerbCall.parse("ls", {"path": "/"}, authority=authority)
    if isinstance(call, Outcome):
        return to_call_tool_result(call, revision=revision)
    answer = await call.run(fs)
    return call.reply(answer, revision=revision)
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, cast

from pydantic import ValidationError

from vfs import offload as offload_module
from vfs.authority import authored_provenance
from vfs.deadline import row_ceiling, verb_ceilings
from vfs.mcp.budgets import DEFAULT_BUDGETS, PAYLOAD_BYTE_BUDGET, WireBudgets
from vfs.mcp.reply import Revision, to_call_tool_result
from vfs.mcp.schemas import (
    WIRE_MAX_BATCH_ITEMS,
    WIRE_MAX_RAW_BYTES,
    RawWireEntry,
    call_args,
    fetch_columns,
    materialize_wire_entry,
    verb_tools,
)
from vfs.ops import LISTING_OPS, Op
from vfs.result_errors import ErrorKind, classified
from vfs.results import Outcome, refused
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.results.envelope import validation_message

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    import mcp_types

    from vfs.authority import Authority
    from vfs.base import AsyncVirtualFileSystem

WIRE_LIST_ROWS: Final[int] = RENDER_CHARACTER_BUDGET
"""Default and maximum page ``limit`` (32,768) for cursor-capable ``ls``, ``tree``, and ``glob`` over MCP.

Matches :data:`~vfs.results.cut.RENDER_CHARACTER_BUDGET` so one page never materializes more rows than the wire
renderer can emit.
"""

WIRE_TRAVERSE_LIMIT: Final[int] = 1_000
"""Maximum node ``limit`` (1,000) accepted for ``traverse`` over MCP to bound worst-case graph materialization."""

WIRE_TRAVERSE_DEPTH: Final[int] = 16
"""Maximum hop ``depth`` (16) accepted for ``traverse`` over MCP so a single walk cannot fan out unboundedly."""

WIRE_VERSIONS_LIMIT: Final[int] = 1_000
"""Maximum per-file ``limit`` (1,000) accepted for ``versions`` over MCP to bound history and subject rows."""

WIRE_SEARCH_LIMIT: Final[int] = 1_000
"""Maximum hit ``limit`` (1,000) accepted for ``search`` over MCP so vector recall stays bounded per request."""

WIRE_READ_BYTES: Final[int] = PAYLOAD_BYTE_BUDGET
"""Maximum cumulative body bytes (4 MiB) loaded by one batch ``read(paths=[...])`` call over MCP."""


@dataclass(frozen=True, slots=True)
class _WireBound:
    """One wire-enforced upper bound on a verb parameter, shared by tool schemas and call validation."""

    maximum: int
    allow_null: bool = True
    clamp_when_pageable: bool = False


# Single source of truth for MCP wire parameter bounds: read by both verb_tool_definitions and VerbCall.parse.
_WIRE_BOUNDS: Final[dict[Op, dict[str, _WireBound]]] = {
    "ls": {"limit": _WireBound(WIRE_LIST_ROWS, clamp_when_pageable=True)},
    "tree": {"limit": _WireBound(WIRE_LIST_ROWS, clamp_when_pageable=True)},
    "glob": {
        "limit": _WireBound(WIRE_LIST_ROWS, clamp_when_pageable=True),
        "max_count": _WireBound(WIRE_LIST_ROWS),
    },
    "traverse": {
        "limit": _WireBound(WIRE_TRAVERSE_LIMIT, allow_null=False),
        "depth": _WireBound(WIRE_TRAVERSE_DEPTH, allow_null=False),
    },
    "versions": {"limit": _WireBound(WIRE_VERSIONS_LIMIT)},
    "search": {"limit": _WireBound(WIRE_SEARCH_LIMIT)},
}


# ---------------------------------------------------------------------------
# Tool descriptors
# ---------------------------------------------------------------------------


def verb_tool_definitions(
    capabilities: Collection[str],
    *,
    revision: Revision,
    allowlist: Collection[str],
) -> list[mcp_types.Tool]:
    """Build the descriptors of the verbs in *allowlist* the file system offers, at protocol *revision*.

    Lowers wire-facing maxima (and removes ``null`` where unbounded calls are disallowed on the wire)
    from :data:`_WIRE_BOUNDS` so advertised schemas match :meth:`VerbCall.parse`.
    """
    tools = verb_tools(capabilities, revision=revision, allowlist=allowlist)
    for tool in tools:
        bounds = _WIRE_BOUNDS.get(cast("Op", tool.name))
        if not bounds:
            continue
        props = tool.input_schema["properties"]
        for field_name, bound in bounds.items():
            # A bound on a field its verb's schema lacks is a mistake in the table, and fails here by name.
            field_schema = props[field_name]
            current_max = field_schema.get("maximum")
            field_schema["maximum"] = min(current_max, bound.maximum) if type(current_max) is int else bound.maximum
            if not bound.allow_null:
                raw_type = field_schema.get("type")
                if isinstance(raw_type, list):
                    non_null = [t for t in raw_type if t != "null"]
                    field_schema["type"] = non_null[0] if len(non_null) == 1 else non_null
    return tools


# ---------------------------------------------------------------------------
# One verb call
# ---------------------------------------------------------------------------


def wire_ceilings() -> AbstractContextManager[None]:
    """Return a context manager applying MCP wire ceilings for bounded verbs, batch lists, reads, and edits."""
    return verb_ceilings(
        glob_max_count=WIRE_LIST_ROWS,
        search_limit=WIRE_SEARCH_LIMIT,
        traverse_limit=WIRE_TRAVERSE_LIMIT,
        traverse_depth=WIRE_TRAVERSE_DEPTH,
        versions_limit=WIRE_VERSIONS_LIMIT,
        read_bytes=WIRE_READ_BYTES,
        batch_items=WIRE_MAX_BATCH_ITEMS,
        edit_bytes=WIRE_MAX_RAW_BYTES,
    )


@dataclass(frozen=True, slots=True)
class VerbCall:
    """One verb call read off the wire: the verb, its keywords, and how its answer is projected.

    Attributes:
        op: The verb the call names.
        keywords: The keywords the verb is called with, the caller's authority among them.
        projection: The columns the reply shows, in the order the caller named them, or ``None``
            when the caller named none.
        pageable: Whether the reply carries a resumable page: a single-path ``ls``, a ``tree``,
            or a ``glob`` with no ``max_count``.
        deferred_entries: Validated ``write.entries`` items awaiting offloaded ``Entry`` measurement.
    """

    op: Op
    keywords: dict[str, Any]
    projection: tuple[str, ...] | None
    pageable: bool
    deferred_entries: tuple[RawWireEntry, ...] | None = None

    @classmethod
    def parse(cls, op: Op, arguments: Mapping[str, Any] | None, *, authority: Authority) -> VerbCall | Outcome:
        """Read *arguments* for *op* under *authority*, or return the refusal the reply carries instead.

        Columns are fetched by their storage names and shown in the order the caller gave them;
        ``mkedge`` records provenance via :func:`~vfs.authority.authored_provenance`; pageable listing
        limits default to and cap at :data:`WIRE_LIST_ROWS`, and a limit on a listing call that does
        not page is left to the verb, which refuses it at any size; non-pageable wire bounds reject
        values past their advertised maximum (and ``null`` where disallowed) with ``vfs.invalid``,
        naming the field as ``<verb>.<field>``; and batch ``write.entries`` defer ``Entry``
        measurement to :meth:`run`.
        """
        parsed = call_args(op, arguments, defer_entries=(op == "write"))
        if isinstance(parsed, Outcome):
            return parsed
        projection = _projection(parsed, arguments)
        parsed["authority"] = authority
        if op == "mkedge":
            parsed["provenance"] = authored_provenance(authority)
        deferred_entries: tuple[RawWireEntry, ...] | None = None
        if op == "write" and isinstance(parsed.get("entries"), tuple):
            deferred_entries = cast("tuple[RawWireEntry, ...]", parsed.pop("entries"))
        pageable = op in LISTING_OPS and (
            op == "tree"
            or (op == "ls" and parsed.get("paths") is None)
            or (op == "glob" and parsed.get("max_count") is None)
        )
        for field_name, bound in _WIRE_BOUNDS.get(op, {}).items():
            if bound.clamp_when_pageable:
                # A call that does not page takes no limit of any size, and its verb refuses it as that.
                given = parsed.get(field_name)
                if pageable and (given is None or given > bound.maximum):
                    parsed[field_name] = bound.maximum
                continue
            if field_name not in parsed:
                continue
            value = parsed[field_name]
            if value is None:
                if not bound.allow_null:
                    wanted = f"must be an integer <= {bound.maximum} (null is not allowed over MCP)"
                    return refused(op, classified(ErrorKind.invalid, detail=f"{op}.{field_name}: {wanted}"))
            elif value > bound.maximum:
                detail = f"{op}.{field_name}: must be <= {bound.maximum} over MCP"
                return refused(op, classified(ErrorKind.invalid, detail=detail))
        return cls(
            op=op,
            keywords=parsed,
            projection=projection,
            pageable=pageable,
            deferred_entries=deferred_entries,
        )

    async def run(self, fs: AsyncVirtualFileSystem) -> Outcome:
        """Run the verb on *fs* with this call's keywords under ambient wire bounds."""
        keywords = dict(self.keywords)
        if self.deferred_entries is not None:
            try:
                keywords["entries"] = await offload_module.offloaded_per_call(
                    offload_module.offload_pool(),
                    self.deferred_entries,
                    materialize_wire_entry,
                    size=lambda item: item.byte_size,
                )
            except ValidationError as exc:
                return refused("write", classified(ErrorKind.invalid, detail=validation_message(exc)))
        method: Any = getattr(fs, self.op)
        with row_ceiling(WIRE_LIST_ROWS), wire_ceilings():
            return await method(**keywords)

    def reply(
        self,
        answer: Outcome,
        *,
        revision: Revision,
        budgets: WireBudgets = DEFAULT_BUDGETS,
    ) -> mcp_types.CallToolResult:
        """Project the verb's *answer* onto the wire at protocol *revision*, within *budgets*."""
        return to_call_tool_result(
            answer,
            revision=revision,
            projection=self.projection,
            pageable=self.pageable,
            budgets=budgets,
        )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _projection(parsed: dict[str, Any], arguments: Mapping[str, Any] | None) -> tuple[str, ...] | None:
    """Return the reply's column order and set the storage columns to fetch, or ``None`` with no columns."""
    raw_columns = cast("frozenset[str] | None", parsed.get("columns"))
    if raw_columns is None:
        return None
    arg_cols = arguments.get("columns") if isinstance(arguments, Mapping) else None
    parsed["columns"] = fetch_columns(raw_columns)
    if isinstance(arg_cols, list) and all(isinstance(col, str) for col in arg_cols):
        return tuple(arg_cols)
    return tuple(sorted(raw_columns))
