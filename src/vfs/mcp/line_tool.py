"""MCP wire front for the ``cli`` tool: closed schema, strict validation, deadline tightening, and terminal images.

The module is named for what the tool runs, one shell line; the ``vfs`` command is :mod:`vfs.cli`.

Every ``cli`` call at ``/mcp`` runs one Bash line in fresh shell state at ``cwd``
(default ``"/"``) under the caller's request-local authority, with zero session
handle and zero saved clipped-output file. Arguments are validated strictly
without coercion against :data:`CLI_INPUT_SCHEMA` (rejecting unknown keys,
``None``, ``bool``/``float`` timeouts, non-positive timeouts, and lone Unicode
surrogates) before any router dispatch; invalid inputs return a bounded
``vfs.invalid`` refusal (exit status 2) projected through
:func:`~vfs.mcp.reply.to_call_tool_result`.

``timeout_ms`` may only tighten the single shared deadline governing turn
admission, WebAssembly execution, and verb waits, clipped as unbounded Python
integers against both the host's configured ``deadline_ms`` ceiling and
:data:`WIRE_DEADLINE_MS` (10,000 ms). A final plain ``cat`` of one binary file
captures its authorized open with zero extra reads and passes it to the wire
adapter so supported images attach inline within the media budget.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any, Final, Literal, cast

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.line_tool needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.deadline import WALL_TIME_BUDGET, row_ceiling
from vfs.mcp.budgets import DEFAULT_BUDGETS, WireBudgets
from vfs.mcp.reply import Revision, to_call_tool_result
from vfs.mcp.schemas import output_schema
from vfs.mcp.verb_tool import WIRE_LIST_ROWS, wire_ceilings
from vfs.paths import resolve_path
from vfs.result_errors import ErrorKind, classified
from vfs.results import Run
from vfs.shell.host import refused_line
from vfs.shell.terminal import capture_terminal_file

if TYPE_CHECKING:
    from vfs.authority import Authority
    from vfs.base import AsyncVirtualFileSystem

CLI_TOOL_NAME: Final[Literal["cli"]] = "cli"
"""The MCP tool name exposed at ``/mcp``."""

WIRE_DEADLINE_MS: Final[int] = int(WALL_TIME_BUDGET * 1000)
"""Maximum wall-time budget in milliseconds enforced for a ``cli`` call over MCP (10,000 ms)."""

CLI_DESCRIPTION: Final[str] = (
    "Run one Bash line against the VFS filesystem with this request's rights. "
    "Pass the shell text in line. Each call starts at cwd (default /) with fresh "
    "shell state; changes to files persist subject to their permissions. Pipes, "
    "redirects, loops, functions, arithmetic and arrays run inside the shell, with "
    "no access to the host operating system or network. Use cat, ls and grep to "
    "inspect files, search to rank matches, traverse to follow links, and help or "
    "`<name> --help` for supported builtins and flags. Output includes stdout and "
    "stderr; a completed command can return a nonzero exit_code (including 1 for a "
    "grep with no match) without failing the tool call, while a shell refusal, "
    "exhausted budget or timeout is a tool error. A re-sent line runs again. "
    f"timeout_ms may shorten the deadline (up to {WIRE_DEADLINE_MS} ms). A final plain cat of "
    "one image can return it inline within the media budget. Output past the reply "
    "is cut and not saved: narrow it with head, tail or sed -n, or redirect it to a file."
)
"""Fixed single-paragraph tool description for ``cli`` at ``/mcp``."""

CLI_INPUT_SCHEMA: Final[dict[str, Any]] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["line"],
    "properties": {
        "line": {"type": "string"},
        "cwd": {"type": "string", "default": "/"},
        "timeout_ms": {"type": "integer", "minimum": 1},
    },
}
"""Closed JSON Schema 2020-12 input descriptor for ``cli``."""

_ALLOWED_KEYS: Final[frozenset[str]] = frozenset(CLI_INPUT_SCHEMA["properties"])
# Bound unknown-key names echoed in error details so a hostile payload cannot bloat refusals.
_MAX_UNKNOWN_KEY_CHARS: Final[int] = 64
_KEY_ELLIPSIS: Final[str] = "..."
# Cap the number of unknown argument names listed in one refusal detail.
_MAX_SHOWN_UNKNOWN_KEYS: Final[int] = 5


def validate_cli_arguments(arguments: object) -> tuple[str, str, int | None] | Run:
    """Strictly validate MCP ``cli`` *arguments* without coercion or directory probes.

    Returns ``(line, canonical_cwd, timeout_ms)`` on success, or a ``Run`` refusal
    carrying ``vfs.invalid`` (exit status 2) naming only the offending argument
    without echoing secret input values.
    """
    if not isinstance(arguments, dict):
        return refused_line(classified(ErrorKind.invalid, detail="cli arguments must be a JSON object"))
    args = cast("dict[object, object]", arguments)
    extra = sorted(_safe_key(key) for key in args if not isinstance(key, str) or key not in _ALLOWED_KEYS)
    if extra:
        shown = ", ".join(extra[:_MAX_SHOWN_UNKNOWN_KEYS])
        return refused_line(classified(ErrorKind.invalid, detail=f"unknown cli argument(s): {shown}"))
    if "line" not in args:
        return refused_line(classified(ErrorKind.invalid, detail="cli requires argument 'line'"))
    raw_line = args["line"]
    if not isinstance(raw_line, str) or _has_surrogate(raw_line):
        return refused_line(classified(ErrorKind.invalid, detail="cli argument 'line' must be a valid UTF-8 string"))

    cwd = "/"
    if "cwd" in args:
        raw_cwd = args["cwd"]
        if not isinstance(raw_cwd, str) or _has_surrogate(raw_cwd):
            return refused_line(classified(ErrorKind.invalid, detail="cli argument 'cwd' must be a valid UTF-8 string"))
        resolved = resolve_path(raw_cwd, mutation=False)
        if resolved.path is None:
            return refused_line(classified(ErrorKind.invalid, detail="cli argument 'cwd' is not a valid path"))
        cwd = str(resolved.path)

    timeout_ms: int | None = None
    if "timeout_ms" in args:
        raw_timeout = args["timeout_ms"]
        if type(raw_timeout) is not int or raw_timeout < 1:
            return refused_line(
                classified(ErrorKind.invalid, detail="cli argument 'timeout_ms' must be a positive integer")
            )
        timeout_ms = raw_timeout

    return raw_line, cwd, timeout_ms


def tighten_deadline_ms(
    requested_ms: int | None,
    host_deadline_ms: int,
    wire_ceiling_ms: int = WIRE_DEADLINE_MS,
) -> int:
    """Clip *requested_ms* as an unbounded Python integer against host and wire ceilings."""
    ceiling = min(host_deadline_ms, wire_ceiling_ms)
    return ceiling if requested_ms is None else min(requested_ms, ceiling)


def cli_tool_definition(*, revision: Revision) -> mcp_types.Tool:
    """Build the ``mcp_types.Tool`` descriptor for ``cli`` at protocol *revision*."""
    return mcp_types.Tool(
        name=CLI_TOOL_NAME,
        description=CLI_DESCRIPTION,
        input_schema=copy.deepcopy(CLI_INPUT_SCHEMA),
        output_schema=output_schema(CLI_TOOL_NAME, revision=revision),
    )


async def call_cli(
    fs: AsyncVirtualFileSystem,
    arguments: object,
    *,
    authority: Authority,
    revision: Revision,
    budgets: WireBudgets = DEFAULT_BUDGETS,
) -> mcp_types.CallToolResult:
    """Validate *arguments*, run one ``cli`` line under *authority*, and project to MCP."""
    parsed = validate_cli_arguments(arguments)
    if isinstance(parsed, Run):
        return to_call_tool_result(parsed, revision=revision, budgets=budgets)
    line, cwd, requested_ms = parsed
    bounded_ms = tighten_deadline_ms(requested_ms, fs.shell_deadline_ms())
    cap_bytes = min(budgets.media_block_bytes, budgets.media_bytes) if budgets.media_enabled else 0
    with capture_terminal_file(max_bytes=cap_bytes) as capture, row_ceiling(WIRE_LIST_ROWS), wire_ceilings():
        run = await fs.cli(line, cwd=cwd, limits={"deadline_ms": bounded_ms}, authority=authority)
    if capture.row is not None and capture.wire_stdout is not None:
        wire_run = run.model_copy(update={"stdout": capture.wire_stdout})
        return to_call_tool_result(wire_run, revision=revision, budgets=budgets, terminal_row=capture.row)
    return to_call_tool_result(run, revision=revision, budgets=budgets)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _has_surrogate(text: str) -> bool:
    """Return ``True`` when *text* contains an unpaired UTF-16 surrogate."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def _safe_key(key: object) -> str:
    """Return a bounded UTF-8-safe display name for an unknown argument key."""
    cleaned = str(key).encode("utf-8", "replace").decode("utf-8")
    prefix = _MAX_UNKNOWN_KEY_CHARS - len(_KEY_ELLIPSIS)
    return cleaned if len(cleaned) <= _MAX_UNKNOWN_KEY_CHARS else f"{cleaned[:prefix]}{_KEY_ELLIPSIS}"
