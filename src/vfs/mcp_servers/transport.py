"""MCP SDK loading, argument validation, Streamable HTTP/stdio client transport, and reply decoding.

All optional SDK imports happen lazily through :func:`~vfs.rendering.seam.load_library`
so file systems that connect no MCP servers never import ``mcp`` or ``httpx2``.

Standing memory profile: over Streamable HTTP, streamed SSE events are bounded
by ``max_sse_event_size`` (``MCP_FRAME_BYTES`` or ``ceil(4/3 * max_bound) + 1 MiB``
when the host raises ``catalogue_bytes`` or ``resource_bytes``); plain JSON HTTP
replies and stdio child lines are read whole on the event loop by the SDK before
vfs applies its descriptor and resource byte bounds. Future direction: a bounded
transport reader that stops at the ceiling before buffering the full reply.

This module is not public.
"""

from __future__ import annotations

import base64
import contextlib
import contextvars
import os
import shutil
from dataclasses import dataclass
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlsplit

from vfs.mcp_servers.snapshot import (
    MCP_CATALOGUE_BYTES,
    MCP_FRAME_BYTES,
    MCP_IN_FLIGHT,
    MCP_LIST_FLOOR_MS,
    MCP_RESOURCE_BYTES,
    MCP_SERVER_NAME_RE,
    ResourceReadResult,
    clean_peer_cell,
)
from vfs.rendering.seam import load_library
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

# JSON-RPC error codes checked structurally (never by reading SDK error messages).
CODE_CONNECTION_CLOSED: Final = -32000
CODE_METHOD_NOT_FOUND: Final = -32601
CODE_UNSUPPORTED_PROTOCOL: Final = -32022

# Active per-task HTTP transport observation set around one MCP request.
ACTIVE_HTTP_OBS: Final[contextvars.ContextVar[HttpObservation | None]] = contextvars.ContextVar(
    "vfs_mcp_http_obs", default=None
)


# ---------------------------------------------------------------------------
# Targets, validated arguments, and HTTP observations
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HttpTarget:
    """Validated Streamable HTTP endpoint for a connected MCP server."""

    url: str


@dataclass(frozen=True, slots=True)
class StdioTarget:
    """Validated and resolved child-process command for a connected MCP server."""

    command: str
    args: tuple[str, ...]


ServerTarget = HttpTarget | StdioTarget


@dataclass(frozen=True, slots=True)
class ValidatedAddArgs:
    """Pre-checked arguments of ``add_mcp`` before optional SDK loading or executable lookup."""

    name: str
    raw_url: str | None
    raw_command: tuple[str, ...] | None
    list_floor_ms: int
    catalogue_bytes: int
    resource_bytes: int
    in_flight: int


@dataclass(frozen=True, slots=True)
class SdkModules:
    """Lazily imported MCP SDK symbols used by the connected-server transport and owner."""

    httpx2: Any
    Client: Any
    InputRequiredRoundsExceededError: type[Exception]
    MCPError: type[Exception]
    StdioServerParameters: Any
    streamable_http_client: Any
    TextResourceContents: type[Any]
    BlobResourceContents: type[Any]


@dataclass(slots=True)
class HttpObservation:
    """Per-request HTTP transport facts recorded without inspecting SDK exception text."""

    status_code: int | None = None
    content_type: str = ""
    had_session_id: bool = False
    session_expired: bool = False
    frame_exceeded: bool = False

    def reset(self) -> None:
        """Clear prior-request fields before issuing a new HTTP POST."""
        self.status_code = None
        self.content_type = ""
        self.had_session_id = False
        self.session_expired = False
        self.frame_exceeded = False


# ---------------------------------------------------------------------------
# Validation, SDK loading, and client opening
# ---------------------------------------------------------------------------


def validate_add_mcp_args(
    name: Any,
    server: Any,
    *,
    list_floor_ms: Any = None,
    catalogue_bytes: Any = None,
    resource_bytes: Any = None,
    in_flight: Any = None,
) -> ValidatedAddArgs:
    """Validate the pure argument shapes and bounds for ``add_mcp`` without I/O or SDK imports."""
    if not isinstance(name, str):
        msg = f"add_mcp server name must be a str, got {type(name).__name__}"
        raise TypeError(msg)
    if MCP_SERVER_NAME_RE.fullmatch(name) is None:
        msg = f"invalid MCP server name {name!r}: must match [A-Za-z0-9_][A-Za-z0-9._-]{{0,63}}"
        raise ValueError(msg)

    floor = _check_bound("list_floor_ms", list_floor_ms, default=MCP_LIST_FLOOR_MS, minimum=0)
    cat_bytes = _check_bound("catalogue_bytes", catalogue_bytes, default=MCP_CATALOGUE_BYTES, minimum=1)
    res_bytes = _check_bound("resource_bytes", resource_bytes, default=MCP_RESOURCE_BYTES, minimum=1)
    places = _check_bound("in_flight", in_flight, default=MCP_IN_FLIGHT, minimum=1)

    if isinstance(server, str):
        _validate_http_url(server)
        return ValidatedAddArgs(
            name=name,
            raw_url=server,
            raw_command=None,
            list_floor_ms=floor,
            catalogue_bytes=cat_bytes,
            resource_bytes=res_bytes,
            in_flight=places,
        )
    if isinstance(server, (list, tuple)):
        if not server:
            msg = "add_mcp server command must not be empty"
            raise ValueError(msg)
        words: list[str] = []
        for item in server:
            if not isinstance(item, str):
                msg = f"add_mcp server command entries must be str, got {type(item).__name__}"
                raise TypeError(msg)
            if "\x00" in item:
                msg = "add_mcp server command entries must not contain NUL bytes"
                raise ValueError(msg)
            words.append(item)
        if not words[0]:
            msg = "add_mcp server command executable must not be empty"
            raise ValueError(msg)
        return ValidatedAddArgs(
            name=name,
            raw_url=None,
            raw_command=tuple(words),
            list_floor_ms=floor,
            catalogue_bytes=cat_bytes,
            resource_bytes=res_bytes,
            in_flight=places,
        )
    msg = f"add_mcp server must be an HTTP(S) URL str or a list/tuple of command words, got {type(server).__name__}"
    raise TypeError(msg)


def require_mcp_sdk() -> SdkModules:
    """Load the optional ``mcp`` and ``httpx2`` packages via ``load_library`` or raise ``ImportError``."""
    mcp_mod = load_library("mcp")
    httpx_mod = load_library("httpx2")
    if mcp_mod is None or httpx_mod is None:
        msg = "connecting an MCP server requires the mcp extra: pip install 'vfs-py[mcp]'"
        raise ImportError(msg)
    client_mod = load_library("mcp.client.client")
    http_mod = load_library("mcp.client.streamable_http")
    stdio_mod = load_library("mcp.client.stdio")
    types_mod = load_library("mcp.types")
    exc_mod = load_library("mcp.shared.exceptions")
    if (
        client_mod is None or http_mod is None or stdio_mod is None or types_mod is None or exc_mod is None
    ):  # pragma: no cover - broken partial install
        msg = "connecting an MCP server requires the mcp extra: pip install 'vfs-py[mcp]'"
        raise ImportError(msg)
    return SdkModules(
        httpx2=httpx_mod,
        Client=client_mod.Client,
        InputRequiredRoundsExceededError=mcp_mod.InputRequiredRoundsExceededError,
        MCPError=exc_mod.MCPError,
        StdioServerParameters=stdio_mod.StdioServerParameters,
        streamable_http_client=http_mod.streamable_http_client,
        TextResourceContents=types_mod.TextResourceContents,
        BlobResourceContents=types_mod.BlobResourceContents,
    )


def resolve_server_target(validated: ValidatedAddArgs) -> ServerTarget:
    """Resolve a validated URL or command into an immutable :data:`ServerTarget` (calling ``shutil.which`` once)."""
    if validated.raw_url is not None:
        return HttpTarget(url=validated.raw_url)
    assert validated.raw_command is not None
    exe = validated.raw_command[0]
    found = shutil.which(exe)
    if found is None:
        msg = f"add_mcp server command not found: {exe!r}"
        raise ValueError(msg)
    return StdioTarget(command=os.path.normpath(FsPath(found).absolute()), args=validated.raw_command[1:])


def frame_bytes_for(catalogue_bytes: int, resource_bytes: int) -> int:
    """Compute the HTTP SSE event size ceiling for a server's configured bounds."""
    largest = max(catalogue_bytes, resource_bytes)
    if largest <= max(MCP_CATALOGUE_BYTES, MCP_RESOURCE_BYTES):
        return MCP_FRAME_BYTES
    return max(MCP_FRAME_BYTES, (largest * 4 + 2) // 3 + 1_048_576)


def build_http_transport() -> Any:
    """Build the underlying ``httpx2.AsyncHTTPTransport`` for Streamable HTTP connections."""
    sdk = require_mcp_sdk()
    return sdk.httpx2.AsyncHTTPTransport()


@contextlib.asynccontextmanager
async def open_mcp_client(
    target: ServerTarget,
    *,
    frame_bytes: int,
) -> AsyncGenerator[Any, None]:
    """Open and yield one MCP SDK ``Client`` with no cache, no callbacks, and bounded SSE frames."""
    sdk = require_mcp_sdk()
    if isinstance(target, HttpTarget):
        inner = build_http_transport()
        observed = make_observed_transport(sdk.httpx2, inner, frame_bytes)
        timeout = sdk.httpx2.Timeout(30.0, read=300.0)
        http_client = sdk.httpx2.AsyncClient(transport=observed, timeout=timeout)
        async with http_client:
            transport = sdk.streamable_http_client(
                target.url,
                http_client=http_client,
                max_sse_event_size=frame_bytes,
            )
            async with sdk.Client(transport, cache=None, input_required_max_rounds=0) as client:
                yield client
        return

    params = sdk.StdioServerParameters(command=target.command, args=list(target.args))
    async with sdk.Client(params, cache=None, input_required_max_rounds=0) as client:
        yield client


def make_observed_transport(
    httpx_mod: Any,
    inner: Any,
    max_sse_event_size: int,
) -> Any:
    """Wrap *inner* ``httpx2.AsyncBaseTransport`` to record session 404s and SSE frame breaches."""

    class _ObservedSseStream(httpx_mod.AsyncByteStream):
        def __init__(self, stream: Any, obs: HttpObservation) -> None:
            self._stream = stream
            self._obs = obs

        async def __aiter__(self) -> AsyncIterator[bytes]:
            event_bytes = 0
            line_bytes = 0
            line_is_comment = False
            prev_cr = False
            async for chunk in self._stream:
                if self._obs.frame_exceeded or not chunk:
                    yield chunk
                    continue
                view = chunk[1:] if prev_cr and chunk[0] == 0x0A else chunk
                prev_cr = view.endswith(b"\r")
                normalized = view.replace(b"\r\n", b"\n").replace(b"\r", b"\n") if b"\r" in view else view
                if b"\n" not in normalized:
                    if line_bytes == 0 and normalized:
                        line_is_comment = normalized[0] == 0x3A
                    line_bytes += len(normalized)
                    if not line_is_comment and event_bytes + line_bytes > max_sse_event_size:
                        self._obs.frame_exceeded = True
                    yield chunk
                    continue

                parts = normalized.split(b"\n")
                first = parts[0]
                if line_bytes == 0 and first:
                    line_is_comment = first[0] == 0x3A
                total_first = line_bytes + len(first)
                if total_first == 0:
                    event_bytes = 0
                elif not line_is_comment:
                    event_bytes += total_first
                    if event_bytes > max_sse_event_size:
                        self._obs.frame_exceeded = True
                line_bytes = 0
                line_is_comment = False

                for mid in parts[1:-1]:
                    if not mid:
                        event_bytes = 0
                    elif mid[0] != 0x3A:
                        event_bytes += len(mid)
                        if event_bytes > max_sse_event_size:
                            self._obs.frame_exceeded = True

                tail = parts[-1]
                if tail:
                    line_is_comment = tail[0] == 0x3A
                    line_bytes = len(tail)
                    if not line_is_comment and event_bytes + line_bytes > max_sse_event_size:
                        self._obs.frame_exceeded = True
                yield chunk

        async def aclose(self) -> None:
            await self._stream.aclose()

    class _ObservedTransport(httpx_mod.AsyncBaseTransport):
        async def handle_async_request(self, request: Any) -> Any:
            obs = ACTIVE_HTTP_OBS.get()
            if request.method == "POST" and obs is not None:
                obs.reset()
            response = await inner.handle_async_request(request)
            if request.method in ("POST", "GET") and obs is not None:
                ct = response.headers.get("content-type", "").lower()
                if request.method == "POST":
                    had_session = request.headers.get("mcp-session-id") is not None
                    obs.status_code = response.status_code
                    obs.content_type = ct
                    obs.had_session_id = had_session
                    if response.status_code == 404 and had_session:
                        obs.session_expired = True
                if response.status_code == 200 and ct.startswith("text/event-stream"):
                    return httpx_mod.Response(
                        status_code=response.status_code,
                        headers=response.headers,
                        stream=_ObservedSseStream(response.stream, obs),
                        extensions=response.extensions,
                        request=request,
                    )
            return response

        async def aclose(self) -> None:
            await inner.aclose()

    return _ObservedTransport()


def unwrap_exceptions(exc: BaseException) -> list[BaseException]:
    """Flatten nested ``BaseExceptionGroup`` instances into leaf exceptions."""
    if isinstance(exc, BaseExceptionGroup):
        leaves: list[BaseException] = []
        for sub in exc.exceptions:
            leaves.extend(unwrap_exceptions(sub))
        return leaves
    return [exc]


def breaks_connection_exc(exc: BaseException) -> bool:
    """Whether *exc* itself carries a structural connection-closed JSON-RPC code."""
    for leaf in unwrap_exceptions(exc):
        error_data = getattr(leaf, "error", None)
        if getattr(error_data, "code", None) == CODE_CONNECTION_CLOSED:
            return True
    return False


def breaks_connection(exc: BaseException, obs: HttpObservation) -> bool:
    """Whether *exc* and *obs* indicate a broken connection by the structural rules."""
    if obs.session_expired or obs.frame_exceeded:
        return True
    return breaks_connection_exc(exc)


def classify_connect_error(name: str, target: ServerTarget, phase: str, exc: BaseException) -> ConnectionError:
    """Map an initial connection or first-walk failure to one of the five fixed phrases with no cause."""
    leaves = unwrap_exceptions(exc)
    if any(isinstance(leaf, TimeoutError) for leaf in leaves):
        return _fixed_connection_error(f"{name}: did not answer in time")
    if phase == "walk":
        return _fixed_connection_error(f"{name}: sent a list that was rejected")
    for leaf in leaves:
        error_data = getattr(leaf, "error", None)
        if getattr(error_data, "code", None) == CODE_UNSUPPORTED_PROTOCOL:
            return _fixed_connection_error(f"{name}: speaks no protocol this client does")
        if isinstance(leaf, RuntimeError) and "protocol version" in str(leaf).lower():
            return _fixed_connection_error(f"{name}: speaks no protocol this client does")
    if isinstance(target, StdioTarget) and any(isinstance(leaf, OSError) for leaf in leaves):
        return _fixed_connection_error(f"{name}: could not be started")
    return _fixed_connection_error(f"{name}: could not be reached")


def decode_resource_reply(sdk: SdkModules, reply: Any, resource_bytes: int) -> ResourceReadResult:
    """Validate and decode a ``ReadResourceResult`` of exactly one item within *resource_bytes*."""
    contents = getattr(reply, "contents", None)
    if not isinstance(contents, list) or len(contents) != 1:
        return ResourceReadResult(error_kind=ErrorKind.unsupported, detail="resource reply must hold exactly one item")
    item = contents[0]
    if isinstance(item, sdk.TextResourceContents):
        encoded = item.text.encode("utf-8")
        if len(encoded) > resource_bytes:
            return ResourceReadResult(
                error_kind=ErrorKind.budget_exhausted,
                detail=f"resource body exceeds {resource_bytes} bytes",
            )
        cleaned_mime = clean_peer_cell(item.mime_type) if isinstance(item.mime_type, str) and item.mime_type else ""
        return ResourceReadResult(
            text=item.text,
            mime_type=cleaned_mime or "text/plain",
            size_bytes=len(encoded),
        )
    if isinstance(item, sdk.BlobResourceContents):
        blob = item.blob
        # Fast upper-bound rejection before allocating decoded bytes.
        if (len(blob) * 3) // 4 - 2 > resource_bytes:
            return ResourceReadResult(
                error_kind=ErrorKind.budget_exhausted,
                detail=f"resource body exceeds {resource_bytes} bytes",
            )
        try:
            raw = base64.b64decode(blob, validate=True)
        except ValueError:
            return ResourceReadResult(error_kind=ErrorKind.backend_unavailable, detail="the server refused the read")
        if len(raw) > resource_bytes:
            return ResourceReadResult(
                error_kind=ErrorKind.budget_exhausted,
                detail=f"resource body exceeds {resource_bytes} bytes",
            )
        cleaned_mime = clean_peer_cell(item.mime_type) if isinstance(item.mime_type, str) and item.mime_type else ""
        return ResourceReadResult(
            data=raw,
            mime_type=cleaned_mime or "application/octet-stream",
            size_bytes=len(raw),
        )
    return ResourceReadResult(error_kind=ErrorKind.unsupported, detail="unsupported resource content type")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _check_bound(label: str, value: Any, *, default: int, minimum: int) -> int:
    """Validate an optional integer bound keyword (rejecting booleans and out-of-range values)."""
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"add_mcp {label} must be an int or None, got {type(value).__name__}"
        raise TypeError(msg)
    if value < minimum:
        msg = f"add_mcp {label} must be >= {minimum}, got {value}"
        raise ValueError(msg)
    return value


def _validate_http_url(url: str) -> None:
    """Validate that *url* is an http/https URL with a host and no userinfo, fragment, or controls."""
    if not url or "#" in url or any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url):
        msg = "add_mcp server URL must be an http or https URL with a host and no fragment or controls"
        raise ValueError(msg)
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        msg = "add_mcp server URL must use the http or https scheme"
        raise ValueError(msg)
    if "@" in parsed.netloc or parsed.username is not None or parsed.password is not None:
        msg = "add_mcp server URL must not include userinfo or credentials"
        raise ValueError(msg)
    if not parsed.hostname:
        msg = "add_mcp server URL must include a host"
        raise ValueError(msg)
    try:
        _ = parsed.port
    except ValueError:
        msg = "add_mcp server URL has an invalid port"
        raise ValueError(msg) from None


def _fixed_connection_error(message: str) -> ConnectionError:
    """Construct a ``ConnectionError`` with suppressed context and no ``__cause__``."""
    err = ConnectionError(message)
    err.__cause__ = None
    err.__suppress_context__ = True
    return err
