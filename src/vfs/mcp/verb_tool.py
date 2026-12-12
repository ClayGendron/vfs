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
from vfs.deadline import row_ceiling
from vfs.mcp.budgets import DEFAULT_BUDGETS, WireBudgets
from vfs.mcp.reply import Revision, to_call_tool_result
from vfs.mcp.schemas import RawWireEntry, call_args, fetch_columns, verb_tools
from vfs.models import MEASURED_BODY, BodyMetrics, Entry
from vfs.ops import LISTING_OPS, Op
from vfs.result_errors import ErrorKind, classified
from vfs.results import Outcome, refused
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.results.envelope import validation_message

if TYPE_CHECKING:
    import mcp_types

    from vfs.authority import Authority
    from vfs.base import AsyncVirtualFileSystem

WIRE_LIST_ROWS: Final[int] = RENDER_CHARACTER_BUDGET
"""Default and maximum page ``limit`` (32,768) for cursor-capable ``ls``, ``tree``, and ``glob`` over MCP."""

WIRE_TRAVERSE_LIMIT: Final[int] = 1_000
"""Maximum node ``limit`` accepted for ``traverse`` over MCP."""

WIRE_TRAVERSE_DEPTH: Final[int] = 16
"""Maximum hop ``depth`` accepted for ``traverse`` over MCP."""

WIRE_VERSIONS_LIMIT: Final[int] = 1_000
"""Maximum per-file ``limit`` accepted for ``versions`` over MCP."""

WIRE_SEARCH_LIMIT: Final[int] = 1_000
"""Maximum hit ``limit`` accepted for ``search`` over MCP."""

_EMPTY_METRICS: Final = BodyMetrics(
    content_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    size_bytes=0,
    lines=0,
)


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

    Lowers wire-facing maxima on listing, history, search, and graph verbs so advertised schemas
    match the ceilings enforced by :meth:`VerbCall.parse`.
    """
    tools = verb_tools(capabilities, revision=revision, allowlist=allowlist)
    caps: dict[str, dict[str, int]] = {
        "ls": {"limit": WIRE_LIST_ROWS},
        "tree": {"limit": WIRE_LIST_ROWS},
        "glob": {"limit": WIRE_LIST_ROWS, "max_count": WIRE_LIST_ROWS},
        "traverse": {"limit": WIRE_TRAVERSE_LIMIT, "depth": WIRE_TRAVERSE_DEPTH},
        "versions": {"limit": WIRE_VERSIONS_LIMIT},
        "search": {"limit": WIRE_SEARCH_LIMIT},
    }
    for tool in tools:
        prop_caps = caps.get(tool.name)
        if not prop_caps:
            continue
        props = tool.input_schema.get("properties")
        if not isinstance(props, dict):
            continue
        for field_name, ceiling in prop_caps.items():
            field_schema = props.get(field_name)
            if isinstance(field_schema, dict):
                current_max = field_schema.get("maximum")
                field_schema["maximum"] = min(current_max, ceiling) if type(current_max) is int else ceiling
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
        deferred_entries: Validated ``write.entries`` items awaiting authorization and offloaded hashing.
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
        ``mkedge`` records ``agent`` provenance for a service actor and ``user`` for anyone else;
        listing, graph, history, and search limits are clamped to their wire ceilings; and batch
        ``write.entries`` defer ``Entry`` measurement until :meth:`run`.
        """
        parsed = call_args(op, arguments, defer_entries=(op == "write"))
        if isinstance(parsed, Outcome):
            return parsed
        projection = _projection(parsed, arguments)
        parsed["authority"] = authority
        if op == "mkedge":
            parsed["provenance"] = "agent" if authority.actor.kind == "service" else "user"
        deferred_entries: tuple[RawWireEntry, ...] | None = None
        if op == "write" and isinstance(parsed.get("entries"), tuple):
            deferred_entries = cast("tuple[RawWireEntry, ...]", parsed.pop("entries"))
        pageable = op in LISTING_OPS and (
            op == "tree"
            or (op == "ls" and parsed.get("paths") is None)
            or (op == "glob" and parsed.get("max_count") is None)
        )
        if pageable:
            limit = parsed.get("limit")
            if limit is None or limit > WIRE_LIST_ROWS:
                parsed["limit"] = WIRE_LIST_ROWS
        elif op == "glob" and parsed.get("max_count") is not None:
            parsed["max_count"] = min(parsed["max_count"], WIRE_LIST_ROWS)
        elif op == "traverse":
            limit = parsed.get("limit")
            if "limit" in parsed and (limit is None or limit > WIRE_TRAVERSE_LIMIT):
                parsed["limit"] = WIRE_TRAVERSE_LIMIT
            depth = parsed.get("depth")
            if "depth" in parsed and (depth is None or depth > WIRE_TRAVERSE_DEPTH):
                parsed["depth"] = WIRE_TRAVERSE_DEPTH
        elif op == "versions":
            limit = parsed.get("limit")
            if "limit" in parsed and (limit is None or limit > WIRE_VERSIONS_LIMIT):
                parsed["limit"] = WIRE_VERSIONS_LIMIT
        elif op == "search":
            limit = parsed.get("limit")
            if "limit" in parsed and (limit is None or limit > WIRE_SEARCH_LIMIT):
                parsed["limit"] = WIRE_SEARCH_LIMIT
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
            total_bytes = sum(item.byte_size for item in self.deferred_entries)
            if total_bytes >= offload_module.MEASURE_OFFLOAD_BYTES and self.deferred_entries:
                try:
                    probe_entries = [
                        Entry.model_validate(
                            {
                                "path": item.path,
                                "content": "",
                                **({"executable": item.executable} if item.executable is not None else {}),
                            },
                            context={MEASURED_BODY: _EMPTY_METRICS},
                        )
                        for item in self.deferred_entries
                    ]
                except ValidationError as exc:
                    return refused("write", classified(ErrorKind.invalid, detail=validation_message(exc)))
                refusal = await fs._probe_write_admits(probe_entries, **keywords)
                if refusal is not None:
                    return refusal
            try:
                keywords["entries"] = await offload_module.offloaded_per_call(
                    offload_module.offload_pool(),
                    self.deferred_entries,
                    _materialize_entry,
                    size=lambda item: item.byte_size,
                )
            except ValidationError as exc:
                return refused("write", classified(ErrorKind.invalid, detail=validation_message(exc)))
        method: Any = getattr(fs, self.op)
        with row_ceiling(WIRE_LIST_ROWS):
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


def _materialize_entry(raw: RawWireEntry) -> Entry:
    """Build one validated :class:`Entry` from a wire-checked :class:`RawWireEntry`."""
    kwargs: dict[str, Any] = {"path": raw.path}
    if raw.content is not None:
        kwargs["content"] = raw.content
    else:
        kwargs["data"] = raw.data
    if raw.executable is not None:
        kwargs["executable"] = raw.executable
    return Entry(**kwargs)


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
