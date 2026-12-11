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

from vfs.mcp.budgets import DEFAULT_BUDGETS, WireBudgets
from vfs.mcp.reply import Revision, to_call_tool_result
from vfs.mcp.schemas import call_args, fetch_columns, verb_tools
from vfs.ops import LISTING_OPS, Op
from vfs.results import Outcome
from vfs.results.cut import RENDER_CHARACTER_BUDGET

if TYPE_CHECKING:
    from collections.abc import Awaitable

    import mcp_types

    from vfs.authority import Authority
    from vfs.base import AsyncVirtualFileSystem

WIRE_LIST_ROWS: Final[int] = RENDER_CHARACTER_BUDGET
"""Default and maximum page ``limit`` (32,768) for cursor-capable ``ls``, ``tree``, and ``glob`` over MCP."""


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

    The ``limit`` maximum of ``ls``, ``tree`` and ``glob`` is lowered to :data:`WIRE_LIST_ROWS`, the
    most rows one page carries over the wire.
    """
    tools = verb_tools(capabilities, revision=revision, allowlist=allowlist)
    for tool in tools:
        if tool.name not in LISTING_OPS:
            continue
        props = tool.input_schema.get("properties")
        limit_schema = props.get("limit") if isinstance(props, dict) else None
        if isinstance(limit_schema, dict):
            current_max = limit_schema.get("maximum")
            limit_schema["maximum"] = min(current_max, WIRE_LIST_ROWS) if type(current_max) is int else WIRE_LIST_ROWS
    return tools


# ---------------------------------------------------------------------------
# One verb call
# ---------------------------------------------------------------------------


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
    """

    op: Op
    keywords: dict[str, Any]
    projection: tuple[str, ...] | None
    pageable: bool

    @classmethod
    def parse(cls, op: Op, arguments: Mapping[str, Any] | None, *, authority: Authority) -> VerbCall | Outcome:
        """Read *arguments* for *op* under *authority*, or return the refusal the reply carries instead.

        Columns are fetched by their storage names and shown in the order the caller gave them;
        ``mkedge`` records ``agent`` provenance for a service actor and ``user`` for anyone else; a
        pageable listing's ``limit`` defaults to, and never exceeds, :data:`WIRE_LIST_ROWS`.
        """
        parsed = call_args(op, arguments)
        if isinstance(parsed, Outcome):
            return parsed
        projection = _projection(parsed, arguments)
        parsed["authority"] = authority
        if op == "mkedge":
            parsed["provenance"] = "agent" if authority.actor.kind == "service" else "user"
        pageable = op in LISTING_OPS and (
            op == "tree"
            or (op == "ls" and parsed.get("paths") is None)
            or (op == "glob" and parsed.get("max_count") is None)
        )
        if pageable:
            limit = parsed.get("limit")
            if limit is None or limit > WIRE_LIST_ROWS:
                parsed["limit"] = WIRE_LIST_ROWS
        return cls(op=op, keywords=parsed, projection=projection, pageable=pageable)

    def run(self, fs: AsyncVirtualFileSystem) -> Awaitable[Outcome]:
        """Start the verb on *fs* with this call's keywords; the caller awaits it, shielded or not."""
        return getattr(fs, self.op)(**self.keywords)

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
