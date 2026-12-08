"""An answer projected to the one reply of an MCP ``tools/call``, within the character budget.

:func:`to_call_tool_result` reads the answer it is handed and nothing else:
it fetches no body, runs nothing, opens nothing, and changes neither the
answer nor its rows. The reply holds one text block, the answer's own text
cut to the budget, and its ``isError`` is ``not answer.success``, so a line
that ran and exited 1 is no tool error.

A ``Run`` that did not exit 0 ends its text with ``[exit status: N]`` on a
line of its own, inside the budget, since the text is the one block every
client shows its model. On a revision that carries a structured answer, a
``Run``'s is its own payload holding exactly the output its text showed.
When the text was cut, the payload's last error is one
``vfs.budget_exhausted.truncated`` warning whose ``data`` holds
``vfs.elided``, the characters and rows the marker counts; a line's own
facts may hold warnings of that kind too, and the key is what marks the
wire's. The two older revisions get the same text and no structured
answer. Every other answer replies with its text and its verdict alone.

A line keeps at most 100 distinct refusals and one rollup of the rest,
beside its fatal fact when it failed, so a line's errors are at most 102
and are rolled on the wire once they pass 100, the same way in the text
and in the structured answer::

    reply = to_call_tool_result(await fs.cli("false"), revision="2025-11-25")
    reply.content[0].text, reply.is_error  # ("[exit status: 1]", False)
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Final

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.adapter needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results.cut import RENDER_CHARACTER_BUDGET, checked_budget
from vfs.results.execution import Run, fit_run
from vfs.results.projection import validate_projection

if TYPE_CHECKING:
    from vfs.results import Outcome
    from vfs.results.execution import FittedRun

PAYLOAD_ERROR_BUDGET: Final = 100
"""The ``max_errors`` of both channels: past it, the text and the structured answer roll the errors alike."""

STRUCTURED_REVISIONS: Final = frozenset({"2025-06-18", "2025-11-25", "2026-07-28"})
"""The protocol revisions whose reply carries a structured answer."""
TEXT_ONLY_REVISIONS: Final = frozenset({"2024-11-05", "2025-03-26"})
"""The protocol revisions whose reply carries text alone. Revisions are a set, never compared as dates."""
_KNOWN_REVISIONS: Final = STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
"""Every revision the adapter places; any other is refused."""

_STATUS_LINE: Final = "[exit status: {}]"
"""The last line of the text of a ``Run`` that did not exit 0."""
_ELIDED: Final = "vfs.elided"
"""The key of the wire's warning on a cut line, which no other error carries."""

# ---------------------------------------------------------------------------
# The reply
# ---------------------------------------------------------------------------


def to_call_tool_result(
    answer: Outcome,
    *,
    revision: str,
    projection: tuple[str, ...] | list[str] | None = None,
    budget: int = RENDER_CHARACTER_BUDGET,
) -> mcp_types.CallToolResult:
    """The reply to send for *answer* to a client that negotiated *revision*.

    The text is never longer than the answer's unbudgeted text with its
    status line, and it is at most *budget* whenever the marker, the facts
    and the status line fit inside it. The newline before a status line is
    always reserved, so a text that ends in one and would fit exactly is
    still cut at that one budget. A *revision* that is neither
    structured nor text-only raises ``ValueError`` naming it. *budget* may
    lower the declared budget and not raise it: above it, or below 1, it
    raises ``ValueError``, and a value that is not an ``int``, ``None``
    included, raises ``TypeError``. A bad *projection* raises, as on any
    answer.
    """
    structured = _carries_structure(revision)
    limit = _reply_budget(budget)
    if not isinstance(answer, Run):
        text = answer.to_str(projection=projection, budget=limit, max_errors=PAYLOAD_ERROR_BUDGET)
        return _reply(text, None, failed=not answer.success)
    validate_projection(projection)
    status = "" if answer.exit_code == 0 else _STATUS_LINE.format(answer.exit_code)
    room = max(1, limit - len(status) - 1) if status else limit
    fitted = fit_run(answer, budget=room, max_errors=PAYLOAD_ERROR_BUDGET)
    payload = _shown_payload(answer, fitted) if structured else None
    return _reply(_with_status(fitted.text, status), payload, failed=not answer.success)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _carries_structure(revision: str) -> bool:
    """Whether a reply on *revision* carries a structured answer; an unplaced revision raises ``ValueError``."""
    if revision in STRUCTURED_REVISIONS:
        return True
    if revision in TEXT_ONLY_REVISIONS:
        return False
    msg = f"unknown MCP protocol revision {revision!r}: the adapter places only {sorted(_KNOWN_REVISIONS)}"
    raise ValueError(msg)


def _reply_budget(budget: object) -> int:
    """*budget* when it is a positive ``int`` no larger than the declared budget; a reply is always budgeted."""
    limit = checked_budget(budget)
    if limit is None:
        msg = "budget must be a positive int: a reply is always budgeted, so None is refused"
        raise TypeError(msg)
    if limit > RENDER_CHARACTER_BUDGET:
        msg = f"budget must be at most {RENDER_CHARACTER_BUDGET}, not {limit}"
        raise ValueError(msg)
    return limit


def _with_status(text: str, status: str) -> str:
    """*text*, then *status* on a line of its own when there is one."""
    if not status:
        return text
    newline = "" if not text or text.endswith("\n") else "\n"
    return f"{text}{newline}{status}"


def _shown_payload(run: Run, fitted: FittedRun) -> dict[str, Any]:
    """*run*'s payload with the streams its text showed, and the warning that counts the rest when it was cut."""
    shown = run.model_copy(update={"stdout": fitted.stdout, "stderr": fitted.stderr})
    payload = shown.to_payload(max_errors=PAYLOAD_ERROR_BUDGET)
    if fitted.characters_removed:
        elided = {_ELIDED: {"characters": fitted.characters_removed, "rows": fitted.rows_remaining}}
        warning = classified(ErrorKind.truncated, severity=Severity.warning, detail=fitted.hint, data=elided)
        payload["errors"].append(json.loads(warning.model_dump_json(exclude_none=True)))
    return payload


def _reply(text: str, payload: dict[str, Any] | None, *, failed: bool) -> mcp_types.CallToolResult:
    """One text block, the structured answer when there is one, and the verdict."""
    content: list[mcp_types.ContentBlock] = [mcp_types.TextContent(text=text)]
    return mcp_types.CallToolResult(content=content, structured_content=payload, is_error=failed)
