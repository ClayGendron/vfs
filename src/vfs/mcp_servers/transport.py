"""MCP SDK loading, argument validation, Streamable HTTP/stdio client transport, and reply decoding.

All optional SDK imports happen lazily through :func:`~vfs.rendering.seam.load_library`
so file systems that connect no MCP servers never import ``mcp`` or ``httpx2``.

Standing memory profile: over Streamable HTTP, streamed SSE events are bounded
by ``max_sse_event_size`` (``MCP_FRAME_BYTES`` or ``ceil(4/3 * max_bound) + 1 MiB``
when the host raises ``catalogue_bytes`` or ``resource_bytes``); plain JSON HTTP
replies and stdio child lines are read whole on the event loop by the SDK before
vfs applies its descriptor and resource byte bounds. Future direction: a bounded
transport reader that stops at the ceiling before buffering the full reply.

What the observing transport keeps of a body, until the request's command ends: of
a 4xx JSON body, at most ``MCP_REFUSAL_BODY_BYTES``, enough to find a JSON-RPC error
in it, and nothing of a longer one, which then classifies as carrying none; of a
call's 200 JSON reply, a reference to each chunk the SDK reads, since whether that
reply parses decides a failed call's classification; that reply is joined and
parsed a second time only when the call failed; and of a call's streamed reply, the
event being read and the last one completed, each within the event bound. Nothing
else of a body is kept.

The client asks for replies with no content-encoding. A gzip or deflate reply a server
sends all the same is decoded beneath the observation, so the observation and the SDK
read the same bytes. A reply under any other encoding is not observed, whether or not
the HTTP library decodes it for the SDK. The SDK reads a JSON body at any status but
202, and an event stream below 400. One of these that cannot be decoded was still answered:
it breaks no connection, and a 404 among them is not taken for an expired session. A
compressed body cut short raises nothing in the library, and is judged as the plain body it
decodes to.

This module is not public.
"""

from __future__ import annotations

import base64
import contextlib
import contextvars
import inspect
import ipaddress
import json
import os
import shutil
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlsplit

from pydantic import TypeAdapter, ValidationError

from vfs.credentials import Credential
from vfs.mcp_servers.reply import (
    BytesReplyBlock,
    LinkReplyBlock,
    RawToolReply,
    ReplyBlock,
    TextReplyBlock,
    UnknownReplyBlock,
)
from vfs.mcp_servers.snapshot import (
    MCP_CATALOGUE_BYTES,
    MCP_FRAME_BYTES,
    MCP_IN_FLIGHT,
    MCP_LIST_FLOOR_MS,
    MCP_RESOURCE_BYTES,
    MCP_SERVER_NAME_RE,
    ResourceReadResult,
    clean_peer_cell,
    clean_peer_text,
)
from vfs.rendering.seam import load_library
from vfs.results import ErrorKind

if TYPE_CHECKING:
    import ssl
    from collections.abc import AsyncGenerator, AsyncIterator, Callable

# JSON-RPC error codes checked structurally (never by reading SDK error messages).
CODE_CONNECTION_CLOSED: Final = -32000
CODE_METHOD_NOT_FOUND: Final = -32601
CODE_INVALID_PARAMS: Final = -32602
CODE_UNSUPPORTED_PROTOCOL: Final = -32022

# Fixed failure details for MCP tool call outcomes after send_request is entered.
IN_DOUBT_DETAIL: Final = "the call was sent and no reply was read; the tool may have run"
UNREADABLE_REPLY_DETAIL: Final = "the server's reply could not be read"
REFUSED_REQUEST_DETAIL: Final = "the server refused the request"
# The fixed words for a server that answered 401 to the credential it was connected with.
CREDENTIAL_REFUSED_PHRASE: Final = "refused the credential it was connected with"
REDIRECT_DETAIL: Final = "the server redirected the request, and the redirect was not followed"
# Bytes of a 4xx JSON body kept to find a JSON-RPC error in it (64 KiB); a longer body is dropped.
MCP_REFUSAL_BODY_BYTES: Final = 65_536
# The content-encodings every build of the HTTP library decodes. A build may decode others, as those on
# Python 3.14 and later decode zstd, and hands on undecoded a body under one it does not know.
_DECODED_ENCODINGS: Final = frozenset({"gzip", "deflate"})

# Active per-task HTTP transport observation set around one MCP request.
ACTIVE_HTTP_OBS: Final[contextvars.ContextVar[HttpObservation | None]] = contextvars.ContextVar(
    "vfs_mcp_http_obs", default=None
)


# ---------------------------------------------------------------------------
# Targets, validated arguments, and HTTP observations
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HttpTarget:
    """Validated Streamable HTTP endpoint for a connected MCP server.

    ``carrier`` is the connection's carrier, which writes its credential, for a
    server connected with one, and ``None`` for a server connected with none.
    """

    url: str
    carrier: Any = field(default=None, repr=False, compare=False)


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
    credential: Credential | None = field(default=None, repr=False)
    store: Any = field(default=None, repr=False)
    caller_connections: int | None = None


@dataclass(frozen=True, slots=True)
class SdkModules:
    """Lazily imported MCP SDK symbols used by the connected-server transport and owner."""

    httpx2: Any
    anyio: Any
    Client: Any
    InputRequiredRoundsExceededError: type[Exception]
    MCPError: type[Exception]
    StdioServerParameters: Any
    streamable_http_client: Any
    CallToolRequest: Any
    CallToolRequestParams: Any
    CallToolResult: type[Any]
    InputRequiredResult: type[Any]
    TextContent: type[Any]
    ImageContent: type[Any]
    AudioContent: type[Any]
    EmbeddedResource: type[Any]
    ResourceLink: type[Any]
    TextResourceContents: type[Any]
    BlobResourceContents: type[Any]
    call_tool_adapter: TypeAdapter[Any]


@dataclass(frozen=True, slots=True)
class CallErrorClassification:
    """Structural classification of a failed ``tools/call`` after ``send_request`` was entered."""

    error_kind: ErrorKind
    exit_code: int
    detail: str
    settled: bool
    breaks_connection: bool


@dataclass(slots=True)
class HttpObservation:
    """Per-request HTTP transport facts recorded without inspecting SDK exception text.

    The ``sse_*`` facts are read only to classify a failed call. A completed SSE
    ``message`` event is parsed only once a later one completes or a fact is read,
    so the event that answers a successful call is never parsed beside the SDK.
    ``body_chunks`` holds a JSON body only where the transport keeps one, and
    ``body_dropped`` says a 4xx body passed ``MCP_REFUSAL_BODY_BYTES`` and was let go.
    ``reply_undecoded`` says the reply was not observed for its content-encoding: it is none
    of ``_DECODED_ENCODINGS``, or the body did not decode.
    """

    is_http: bool = False
    track_call_reply: bool = False
    status_code: int | None = None
    content_type: str = ""
    had_session_id: bool = False
    frame_exceeded: bool = False
    stream_failed: bool = False
    transport_failed: bool = False
    resumption_failed: bool = False
    carrier_stopped: bool = False
    reply_undecoded: bool = False
    _sse_invalid_json: bool = False
    _sse_unreadable_json: bool = False
    _sse_has_result: bool = False
    _sse_has_jsonrpc_error: bool = False
    _sse_pending: list[bytes] | None = None
    body_chunks: list[bytes] = field(default_factory=list)
    body_dropped: bool = False
    _parsed_body_ready: bool = False
    _parsed_body_ok: bool = False
    _parsed_body: Any = None

    def reset(self) -> None:
        """Clear prior-request fields before issuing a new HTTP JSON-RPC request POST."""
        self.is_http = True
        self.status_code = None
        self.content_type = ""
        self.had_session_id = False
        self.frame_exceeded = False
        self.stream_failed = False
        self.transport_failed = False
        self.resumption_failed = False
        self.carrier_stopped = False
        self.reply_undecoded = False
        self._sse_invalid_json = False
        self._sse_unreadable_json = False
        self._sse_has_result = False
        self._sse_has_jsonrpc_error = False
        self.clear_body()

    def clear_body(self) -> None:
        """Release captured response chunks, any held SSE event, and any cached parsed JSON payload."""
        self.body_chunks.clear()
        self.body_dropped = False
        self._sse_pending = None
        self._parsed_body_ready = False
        self._parsed_body_ok = False
        self._parsed_body = None

    def hold_sse_message(self, data_lines: list[bytes]) -> None:
        """Hold one completed SSE ``message`` event's data lines unparsed, observing the one held before it."""
        self._observe_pending_sse()
        self._sse_pending = data_lines

    @property
    def sse_invalid_json(self) -> bool:
        """Whether an observed SSE ``message`` event's data was not parseable JSON."""
        self._observe_pending_sse()
        return self._sse_invalid_json

    @property
    def sse_unreadable_json(self) -> bool:
        """Whether an observed SSE ``message`` event was JSON but no JSON-RPC message this client reads."""
        self._observe_pending_sse()
        return self._sse_unreadable_json

    @property
    def sse_has_result(self) -> bool:
        """Whether an observed SSE ``message`` event carried a JSON-RPC result with an id."""
        self._observe_pending_sse()
        return self._sse_has_result

    @property
    def sse_has_jsonrpc_error(self) -> bool:
        """Whether an observed SSE ``message`` event carried a JSON-RPC error object."""
        self._observe_pending_sse()
        return self._sse_has_jsonrpc_error

    def _observe_pending_sse(self) -> None:
        pending = self._sse_pending
        if pending is not None:
            self._sse_pending = None
            _observe_sse_message(self, b"\n".join(pending))

    def _parse_body(self) -> tuple[bool, Any]:
        if self._parsed_body_ready:
            return self._parsed_body_ok, self._parsed_body
        self._parsed_body_ready = True
        if not self.body_chunks or self.stream_failed or self.body_dropped:
            self._parsed_body_ok = False
            self._parsed_body = None
            return False, None
        try:
            parsed = json.loads(b"".join(self.body_chunks))
        except (ValueError, UnicodeDecodeError, RecursionError):
            self._parsed_body_ok = False
            self._parsed_body = None
            return False, None
        self._parsed_body_ok = True
        self._parsed_body = parsed
        return True, parsed

    def body_is_valid_json(self) -> bool:
        """Whether the captured HTTP response body is complete, parseable JSON."""
        return self._parse_body()[0]

    def body_has_jsonrpc_error(self) -> bool:
        """Whether the captured JSON response body parses as a JSON-RPC 2.0 error object."""
        ok, parsed = self._parse_body()
        return ok and _is_jsonrpc_error_obj(parsed)

    def is_session_expired(self) -> bool:
        """Whether a stateful HTTP 404 was read to carry no JSON-RPC error body (expired MCP session)."""
        if self.status_code != 404 or not self.had_session_id or self.reply_undecoded:
            return False
        return not self.body_has_jsonrpc_error()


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
    credentials: Any = None,
    caller_connections: Any = None,
) -> ValidatedAddArgs:
    """Validate the pure argument shapes and bounds for ``add_mcp`` without I/O or SDK imports.

    ``credentials`` is ``None``, a :class:`~vfs.Credential` for a static server, or an
    object (no class) whose ``get`` is a coroutine function, and whose ``rejected``, where it
    has one, is one too, for a per-caller server. A server sent a credential is ``https``,
    or ``http`` on loopback, and is no command. ``caller_connections`` is given with a store
    alone and is at least 1; ``None`` leaves the pool's default to the registry.
    """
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
    credential, store = _check_credentials(credentials)
    connections = _check_caller_connections(caller_connections, has_store=store is not None)
    sent_a_credential = credential is not None or store is not None

    if isinstance(server, str):
        _validate_http_url(server)
        if sent_a_credential:
            _validate_credential_endpoint(server)
        return ValidatedAddArgs(
            name=name,
            raw_url=server,
            raw_command=None,
            list_floor_ms=floor,
            catalogue_bytes=cat_bytes,
            resource_bytes=res_bytes,
            in_flight=places,
            credential=credential,
            store=store,
            caller_connections=connections,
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
        if sent_a_credential:
            msg = "add_mcp credentials are sent over HTTP; a command takes none"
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


_CACHED_SDK: SdkModules | None = None


def require_mcp_sdk() -> SdkModules:
    """Load the optional ``mcp`` and ``httpx2`` packages via ``load_library`` or raise ``ImportError``."""
    global _CACHED_SDK
    mcp_mod = load_library("mcp")
    httpx_mod = load_library("httpx2")
    if mcp_mod is None or httpx_mod is None:
        msg = "connecting an MCP server requires the mcp extra: pip install 'vfs-py[mcp]'"
        raise ImportError(msg)
    if _CACHED_SDK is not None and _CACHED_SDK.httpx2 is httpx_mod:
        return _CACHED_SDK
    client_mod = load_library("mcp.client.client")
    http_mod = load_library("mcp.client.streamable_http")
    stdio_mod = load_library("mcp.client.stdio")
    types_mod = load_library("mcp.types")
    exc_mod = load_library("mcp.shared.exceptions")
    anyio_mod = load_library("anyio")
    if (
        client_mod is None
        or http_mod is None
        or stdio_mod is None
        or types_mod is None
        or exc_mod is None
        or anyio_mod is None
    ):  # pragma: no cover - broken partial install
        msg = "connecting an MCP server requires the mcp extra: pip install 'vfs-py[mcp]'"
        raise ImportError(msg)
    call_adapter: TypeAdapter[Any] = TypeAdapter(types_mod.CallToolResult | types_mod.InputRequiredResult)
    _CACHED_SDK = SdkModules(
        httpx2=httpx_mod,
        anyio=anyio_mod,
        Client=client_mod.Client,
        InputRequiredRoundsExceededError=mcp_mod.InputRequiredRoundsExceededError,
        MCPError=exc_mod.MCPError,
        StdioServerParameters=stdio_mod.StdioServerParameters,
        streamable_http_client=http_mod.streamable_http_client,
        CallToolRequest=types_mod.CallToolRequest,
        CallToolRequestParams=types_mod.CallToolRequestParams,
        CallToolResult=types_mod.CallToolResult,
        InputRequiredResult=types_mod.InputRequiredResult,
        TextContent=types_mod.TextContent,
        ImageContent=types_mod.ImageContent,
        AudioContent=types_mod.AudioContent,
        EmbeddedResource=types_mod.EmbeddedResource,
        ResourceLink=types_mod.ResourceLink,
        TextResourceContents=types_mod.TextResourceContents,
        BlobResourceContents=types_mod.BlobResourceContents,
        call_tool_adapter=call_adapter,
    )
    return _CACHED_SDK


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
    """Build the underlying transport for Streamable HTTP connections, following the environment's proxy for ``https``.

    ``HTTPS_PROXY`` (or ``ALL_PROXY``) and ``NO_PROXY`` are read once, as the HTTP library reads
    them. Where they route no ``https`` request this is the direct ``httpx2.AsyncHTTPTransport``;
    otherwise each ``https`` request goes through the proxy that applies to its host, inside a
    tunnel the proxy cannot read, and every ``http`` request goes direct, since a proxy would
    be shown its headers.
    """
    sdk = require_mcp_sdk()
    direct = sdk.httpx2.AsyncHTTPTransport(verify=_tls_context(sdk.httpx2))
    routes = _https_proxy_routes()
    if not any(proxy_url is not None for _pattern, proxy_url in routes):
        return direct
    return _make_proxy_router(sdk.httpx2, direct, routes)


def build_proxy_transport(proxy_url: str) -> Any:
    """Build the ``httpx2.AsyncHTTPTransport`` that tunnels ``https`` requests through the proxy at *proxy_url*."""
    sdk = require_mcp_sdk()
    return sdk.httpx2.AsyncHTTPTransport(verify=_tls_context(sdk.httpx2), proxy=sdk.httpx2.Proxy(url=proxy_url))


@contextlib.asynccontextmanager
async def open_mcp_client(
    target: ServerTarget,
    *,
    frame_bytes: int,
    on_stream_refused: Callable[[], None] | None = None,
) -> AsyncGenerator[Any, None]:
    """Open and yield one MCP SDK ``Client`` with no cache, no callbacks, and bounded SSE frames.

    *on_stream_refused* is called, in the task that sent it, when a GET of the standing stream is answered 401.
    """
    sdk = require_mcp_sdk()
    if isinstance(target, HttpTarget):
        inner = build_http_transport()
        observed = make_observed_transport(sdk.httpx2, inner, frame_bytes, on_stream_refused=on_stream_refused)
        timeout = sdk.httpx2.Timeout(30.0, read=300.0)
        headers = {"accept-encoding": "identity"}
        http_client = sdk.httpx2.AsyncClient(transport=observed, timeout=timeout, auth=target.carrier, headers=headers)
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
    *,
    on_stream_refused: Callable[[], None] | None = None,
) -> Any:
    """Wrap *inner* ``httpx2.AsyncBaseTransport`` to record HTTP status, content type, JSON body, and SSE breaches.

    A GET of the standing stream answered 401 is told to *on_stream_refused*, the one place that status is kept,
    since the SDK swallows a failed GET and tries again.
    """

    class _DecodedStream(httpx_mod.AsyncByteStream):
        """The body of *response* with its content-encoding undone."""

        def __init__(self, response: Any, obs: HttpObservation) -> None:
            self._response = response
            self._obs = obs

        async def __aiter__(self) -> AsyncIterator[bytes]:
            try:
                async for chunk in self._response.aiter_bytes():
                    yield chunk
            except httpx_mod.DecodingError:
                self._obs.reply_undecoded = True
                # The SDK answers a request whose body raises this, and ends the connection for a DecodingError.
                raise httpx_mod.StreamError("the reply could not be decoded") from None

        async def aclose(self) -> None:
            await self._response.aclose()

    class _ObservedBodyStream(httpx_mod.AsyncByteStream):
        def __init__(self, stream: Any, obs: HttpObservation, limit: int | None) -> None:
            self._stream = stream
            self._obs = obs
            self._limit = limit

        async def __aiter__(self) -> AsyncIterator[bytes]:
            kept = 0
            try:
                async for chunk in self._stream:
                    if chunk and not self._obs.body_dropped:
                        kept += len(chunk)
                        if self._limit is not None and kept > self._limit:
                            self._obs.body_dropped = True
                            self._obs.body_chunks.clear()
                        else:
                            self._obs.body_chunks.append(chunk)
                    yield chunk
            except BaseException:
                self._obs.stream_failed = True
                raise

        async def aclose(self) -> None:
            await self._stream.aclose()

    class _ObservedSseStream(httpx_mod.AsyncByteStream):
        def __init__(self, stream: Any, obs: HttpObservation) -> None:
            self._stream = stream
            self._obs = obs

        async def __aiter__(self) -> AsyncIterator[bytes]:
            event_bytes = 0
            line_bytes = 0
            line_is_comment = False
            prev_cr = False
            tracker = _SseEventTracker() if self._obs.track_call_reply else None
            try:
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
                            if tracker is not None:
                                tracker.clear()
                        elif tracker is not None:
                            tracker.append_partial(normalized)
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
                    if tracker is not None:
                        if self._obs.frame_exceeded:
                            tracker.clear()
                        else:
                            tracker.finish_line(first, self._obs)

                    for mid in parts[1:-1]:
                        if not mid:
                            event_bytes = 0
                        elif mid[0] != 0x3A:
                            event_bytes += len(mid)
                            if event_bytes > max_sse_event_size:
                                self._obs.frame_exceeded = True
                        if tracker is not None:
                            if self._obs.frame_exceeded:
                                tracker.clear()
                            else:
                                tracker.feed_line(mid, self._obs)

                    tail = parts[-1]
                    if tail:
                        line_is_comment = tail[0] == 0x3A
                        line_bytes = len(tail)
                        if not line_is_comment and event_bytes + line_bytes > max_sse_event_size:
                            self._obs.frame_exceeded = True
                        if tracker is not None:
                            if self._obs.frame_exceeded:
                                tracker.clear()
                            else:
                                tracker.append_partial(tail)
                    yield chunk
            except BaseException:
                self._obs.stream_failed = True
                raise

        async def aclose(self) -> None:
            await self._stream.aclose()

    def _observed(request: Any, response: Any, obs: HttpObservation, observe: Callable[[Any], Any] | None) -> Any:
        """*response* with its body decoded, and read through *observe* where one is given."""
        encodings = _content_encodings(response.headers)
        if not encodings <= _DECODED_ENCODINGS:
            # The library may decode it all the same, and may fail to, so its body is still read through _DecodedStream.
            obs.reply_undecoded, observe = True, None
        if not encodings and observe is None:
            return response
        stream, headers = response.stream, response.headers
        if encodings:
            stream, headers = _DecodedStream(response, obs), headers.copy()
            for name in ("content-encoding", "content-length"):
                headers.pop(name, None)
        return httpx_mod.Response(
            status_code=response.status_code,
            headers=headers,
            stream=stream if observe is None else observe(stream),
            extensions=response.extensions,
            request=request,
        )

    class _ObservedTransport(httpx_mod.AsyncBaseTransport):
        async def handle_async_request(self, request: Any) -> Any:
            obs = ACTIVE_HTTP_OBS.get()
            is_rpc_request = request.method == "POST" and _is_rpc_request_post(request)
            if is_rpc_request and obs is not None:
                obs.reset()
            try:
                response = await inner.handle_async_request(request)
            except BaseException:
                if obs is not None:
                    if is_rpc_request:
                        obs.transport_failed = True
                    elif request.method == "GET" and request.headers.get("last-event-id") is not None:
                        obs.resumption_failed = True
                raise
            if request.method == "GET" and response.status_code == 401 and on_stream_refused is not None:
                on_stream_refused()
            if obs is None:
                return response
            ct = response.headers.get("content-type", "").lower()
            media_type = ct.partition(";")[0].strip()
            if is_rpc_request:
                had_session = request.headers.get("mcp-session-id") is not None
                obs.status_code = response.status_code
                obs.content_type = media_type
                obs.had_session_id = had_session
                if response.status_code == 200 and media_type == "text/event-stream":
                    return _observed(request, response, obs, partial(_ObservedSseStream, obs=obs))
                if response.status_code == 200 and media_type == "application/json":
                    kept = partial(_ObservedBodyStream, obs=obs, limit=None) if obs.track_call_reply else None
                    return _observed(request, response, obs, kept)
                if 400 <= response.status_code < 500 and media_type == "application/json":
                    refusal = partial(_ObservedBodyStream, obs=obs, limit=MCP_REFUSAL_BODY_BYTES)
                    return _observed(request, response, obs, refusal)
                # The SDK goes by these prefixes: JSON at any status but 202, an event stream below 400.
                if ct.startswith("application/json") or (
                    response.status_code < 400 and ct.startswith("text/event-stream")
                ):
                    return _observed(request, response, obs, None)
            elif request.method == "GET":
                is_resumption = request.headers.get("last-event-id") is not None
                if response.status_code == 200 and media_type == "text/event-stream":
                    if is_resumption:
                        obs.stream_failed = False
                        obs.resumption_failed = False
                        obs.reply_undecoded = False
                    return _observed(request, response, obs, partial(_ObservedSseStream, obs=obs))
                if is_resumption:
                    obs.resumption_failed = True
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
    if obs.is_session_expired() or obs.frame_exceeded or obs.transport_failed:
        return True
    # The SDK also gives the connection-closed code to a stream that ended with no message it could read.
    return not obs.reply_undecoded and breaks_connection_exc(exc)


def classify_connect_error(
    name: str, target: ServerTarget, phase: str, exc: BaseException, *, credential_refused: bool = False
) -> ConnectionError:
    """Map an initial connection or first-walk failure to one of the six fixed phrases with no cause.

    *credential_refused* says the server answered 401 to a request that carried the credential the
    server was connected with.
    """
    if credential_refused:
        return _fixed_connection_error(f"{name}: {CREDENTIAL_REFUSED_PHRASE}")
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


def classify_call_error(
    sdk: SdkModules, exc: BaseException, obs: HttpObservation, *, credentialed: bool = False
) -> CallErrorClassification:
    """Classify an exception raised after ``send_request`` was entered, using *obs* over HTTP and never SDK text.

    On a *credentialed* connection a 401 is the server's refusal of the credential it was
    connected with, and a redirect the SDK did not follow, or one the carrier stopped, is
    answered as such; each is settled, since the server answered.
    """
    if credentialed:
        refused = classify_credentialed_refusal(obs)
        if refused is not None:
            return refused
    if obs.frame_exceeded:
        return CallErrorClassification(
            error_kind=ErrorKind.budget_exhausted,
            exit_code=137,
            detail="the server sent an event past the frame bound",
            settled=True,
            breaks_connection=True,
        )

    if obs.is_http:
        if obs.transport_failed or obs.status_code is None:
            return CallErrorClassification(
                error_kind=ErrorKind.in_doubt,
                exit_code=1,
                detail=IN_DOUBT_DETAIL,
                settled=False,
                breaks_connection=True,
            )
        status = obs.status_code
        if status >= 500 or status == 202:
            return CallErrorClassification(
                error_kind=ErrorKind.in_doubt,
                exit_code=1,
                detail=IN_DOUBT_DETAIL,
                settled=False,
                breaks_connection=False,
            )
        if 400 <= status < 500:
            if obs.body_has_jsonrpc_error() and isinstance(exc, sdk.MCPError):
                return _classify_jsonrpc_error(exc, force_break=False)
            return CallErrorClassification(
                error_kind=ErrorKind.backend_unavailable,
                exit_code=1,
                detail=REFUSED_REQUEST_DETAIL,
                settled=True,
                breaks_connection=obs.is_session_expired(),
            )
        if status != 200 or obs.content_type not in ("application/json", "text/event-stream"):
            return CallErrorClassification(
                error_kind=ErrorKind.in_doubt,
                exit_code=1,
                detail=IN_DOUBT_DETAIL,
                settled=False,
                breaks_connection=False,
            )
        if obs.reply_undecoded:
            return CallErrorClassification(
                error_kind=ErrorKind.in_doubt,
                exit_code=1,
                detail=IN_DOUBT_DETAIL,
                settled=False,
                breaks_connection=False,
            )
        if obs.stream_failed:
            return CallErrorClassification(
                error_kind=ErrorKind.in_doubt,
                exit_code=1,
                detail=IN_DOUBT_DETAIL,
                settled=False,
                breaks_connection=True,
            )
        if obs.content_type == "application/json":
            if not obs.body_is_valid_json():
                return CallErrorClassification(
                    error_kind=ErrorKind.in_doubt,
                    exit_code=1,
                    detail=IN_DOUBT_DETAIL,
                    settled=False,
                    breaks_connection=False,
                )
            if obs.body_has_jsonrpc_error() and isinstance(exc, sdk.MCPError):
                return _classify_jsonrpc_error(exc, force_break=False)
            return CallErrorClassification(
                error_kind=ErrorKind.backend_unavailable,
                exit_code=1,
                detail=UNREADABLE_REPLY_DETAIL,
                settled=True,
                breaks_connection=False,
            )
        # HTTP 200 text/event-stream: classify strictly from observed SSE events, never SDK text.
        if obs.resumption_failed or obs.sse_invalid_json:
            return CallErrorClassification(
                error_kind=ErrorKind.in_doubt,
                exit_code=1,
                detail=IN_DOUBT_DETAIL,
                settled=False,
                breaks_connection=False,
            )
        if obs.sse_has_jsonrpc_error and isinstance(exc, sdk.MCPError):
            return _classify_jsonrpc_error(exc, force_break=False)
        if obs.sse_unreadable_json or obs.sse_has_result:
            return CallErrorClassification(
                error_kind=ErrorKind.backend_unavailable,
                exit_code=1,
                detail=UNREADABLE_REPLY_DETAIL,
                settled=True,
                breaks_connection=False,
            )
        return CallErrorClassification(
            error_kind=ErrorKind.in_doubt,
            exit_code=1,
            detail=IN_DOUBT_DETAIL,
            settled=False,
            breaks_connection=True,
        )

    if any(isinstance(leaf, ValidationError) for leaf in unwrap_exceptions(exc)):
        return CallErrorClassification(
            error_kind=ErrorKind.backend_unavailable,
            exit_code=1,
            detail=UNREADABLE_REPLY_DETAIL,
            settled=True,
            breaks_connection=False,
        )
    if isinstance(exc, sdk.MCPError):
        return _classify_jsonrpc_error(exc, force_break=False)
    return CallErrorClassification(
        error_kind=ErrorKind.in_doubt,
        exit_code=1,
        detail=IN_DOUBT_DETAIL,
        settled=False,
        breaks_connection=True,
    )


def classify_credentialed_refusal(obs: HttpObservation) -> CallErrorClassification | None:
    """The answer to a 401 or an unfollowed redirect on a credentialed connection, or ``None`` for any other end."""
    status = obs.status_code
    if status == 401:
        return CallErrorClassification(
            error_kind=ErrorKind.backend_unavailable,
            exit_code=1,
            detail=CREDENTIAL_REFUSED_PHRASE,
            settled=True,
            breaks_connection=True,
        )
    if status is not None and 300 <= status < 400:
        return CallErrorClassification(
            error_kind=ErrorKind.backend_unavailable,
            exit_code=1,
            detail=REDIRECT_DETAIL,
            settled=True,
            breaks_connection=obs.carrier_stopped,
        )
    return None


def extract_raw_tool_reply(sdk: SdkModules, reply: Any) -> RawToolReply:
    """Convert an SDK ``CallToolResult`` into an SDK-free :class:`RawToolReply` preserving block order."""
    blocks: list[ReplyBlock] = []
    for index, item in enumerate(reply.content):
        if isinstance(item, sdk.TextContent):
            blocks.append(TextReplyBlock(text=item.text))
        elif isinstance(item, (sdk.ImageContent, sdk.AudioContent)):
            blocks.append(BytesReplyBlock(index=index, media_type=item.mime_type, data_b64=item.data))
        elif isinstance(item, sdk.EmbeddedResource):
            resource = item.resource
            if isinstance(resource, sdk.TextResourceContents):
                blocks.append(TextReplyBlock(text=resource.text))
            elif isinstance(resource, sdk.BlobResourceContents):
                blocks.append(BytesReplyBlock(index=index, media_type=resource.mime_type, data_b64=resource.blob))
            else:
                blocks.append(UnknownReplyBlock())
        elif isinstance(item, sdk.ResourceLink):
            blocks.append(LinkReplyBlock(uri=str(item.uri), name=item.name))
        else:
            blocks.append(UnknownReplyBlock())
    return RawToolReply(
        blocks=tuple(blocks),
        structured_content=getattr(reply, "structured_content", None),
        is_error=bool(getattr(reply, "is_error", False)),
    )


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


# The one TLS context, beside the CA roots it was made under; the next one takes its place.
_CACHED_TLS: tuple[tuple[str | int | None, ...], ssl.SSLContext] | None = None
# The variables the HTTP library takes its CA roots from, the first that is set.
_TLS_VARIABLES: Final = ("SSL_CERT_FILE", "SSL_CERT_DIR")


def _tls_context(httpx_mod: Any) -> ssl.SSLContext:
    """The HTTP library's own default TLS context, which verifies the peer, made once and shared by every connection.

    It holds a copy of the CA roots and nothing of a caller. No connection has TLS settings of its
    own, so what it depends on is the CA roots alone, looked at with one ``stat`` a connection. It is
    made again when the environment names other roots, when the file ``SSL_CERT_FILE`` names is
    replaced or rewritten, and when an entry of the directory ``SSL_CERT_DIR`` names is added, removed
    or renamed. Two changes are not followed: a file of that directory rewritten in place, and the
    system's default roots, which are used where neither is set.
    """
    global _CACHED_TLS
    paths = tuple(os.environ.get(name) for name in _TLS_VARIABLES)
    named: tuple[str | int | None, ...] = paths
    roots = next((path for path in paths if path), None)
    if roots is not None:
        # Roots that cannot be looked at are the HTTP library's to refuse.
        with contextlib.suppress(OSError):
            seen = FsPath(roots).stat()
            named = (*named, seen.st_mtime_ns, seen.st_ino, seen.st_size)
    if _CACHED_TLS is None or _CACHED_TLS[0] != named:
        _CACHED_TLS = (named, httpx_mod.create_ssl_context())
    return _CACHED_TLS[1]


def _https_proxy_routes() -> list[tuple[Any, str | None]]:
    """The environment's proxy routes that can apply to an ``https`` request, most specific first.

    Each is a URL pattern of the HTTP library and the proxy's address, or ``None`` for a host
    ``NO_PROXY`` exempts; read by the library's own reader, so the variables mean what they mean to it.
    """
    utils = load_library("httpx2._utils")
    assert utils is not None
    routes = [
        (utils.URLPattern(key), proxy_url)
        for key, proxy_url in utils.get_environment_proxies().items()
        if key.startswith(("https://", "all://"))
    ]
    return sorted(routes, key=lambda route: route[0])


def _make_proxy_router(httpx_mod: Any, direct: Any, routes: list[tuple[Any, str | None]]) -> Any:
    """A transport that sends an ``https`` request through the proxy its host's route names, and every other direct.

    One leg is built for each proxy address on its first request and closed with the router.
    """

    class _ProxyRouter(httpx_mod.AsyncBaseTransport):
        def __init__(self) -> None:
            self._legs: dict[str, Any] = {}

        async def handle_async_request(self, request: Any) -> Any:
            proxy_url = _proxy_for(routes, request.url) if request.url.scheme == "https" else None
            if proxy_url is None:
                return await direct.handle_async_request(request)
            leg = self._legs.get(proxy_url)
            if leg is None:
                leg = self._legs[proxy_url] = build_proxy_transport(proxy_url)
            return await leg.handle_async_request(request)

        async def aclose(self) -> None:
            for transport in (direct, *self._legs.values()):
                await transport.aclose()

    return _ProxyRouter()


def _proxy_for(routes: list[tuple[Any, str | None]], url: Any) -> str | None:
    """The proxy address of the first route whose pattern matches *url*, or ``None`` for none or an exempt host."""
    return next((proxy_url for pattern, proxy_url in routes if pattern.matches(url)), None)


def _content_encodings(headers: Any) -> frozenset[str]:
    """The content-encodings a reply names, in lower case and without ``identity``."""
    named = headers.get_list("content-encoding", split_commas=True)
    return frozenset(value.strip().lower() for value in named) - {"identity", ""}


def _is_jsonrpc_error_obj(parsed: Any) -> bool:
    """Whether *parsed* is a JSON-RPC 2.0 error object with integer ``code`` and string ``message``."""
    if not isinstance(parsed, dict) or parsed.get("jsonrpc") != "2.0":
        return False
    error = parsed.get("error")
    return (
        isinstance(error, dict)
        and isinstance(error.get("code"), int)
        and not isinstance(error.get("code"), bool)
        and isinstance(error.get("message"), str)
    )


def _observe_sse_message(obs: HttpObservation, payload: bytes) -> None:
    """Classify one complete SSE ``message`` data payload onto *obs* without retaining bytes."""
    try:
        parsed = json.loads(payload)
    except (ValueError, UnicodeDecodeError, RecursionError):
        obs._sse_invalid_json = True
        return
    if _is_jsonrpc_error_obj(parsed):
        obs._sse_has_jsonrpc_error = True
    elif isinstance(parsed, dict) and parsed.get("jsonrpc") == "2.0":
        if "method" in parsed:
            return
        if "result" in parsed and "id" in parsed:
            obs._sse_has_result = True
            return
        obs._sse_unreadable_json = True
    else:
        obs._sse_unreadable_json = True


class _SseEventTracker:
    """Lightweight incremental SSE event parser used only while tracking an HTTP ``tools/call``."""

    __slots__ = ("_data_lines", "_event_type", "_line_buf")

    def __init__(self) -> None:
        self._line_buf = bytearray()
        self._event_type = ""
        self._data_lines: list[bytes] = []

    def clear(self) -> None:
        self._line_buf.clear()
        self._event_type = ""
        self._data_lines.clear()

    def append_partial(self, data: bytes) -> None:
        self._line_buf.extend(data)

    def finish_line(self, tail: bytes, obs: HttpObservation) -> None:
        if self._line_buf:
            self._line_buf.extend(tail)
            line = bytes(self._line_buf)
            self._line_buf.clear()
        else:
            line = tail
        self.feed_line(line, obs)

    def feed_line(self, line: bytes, obs: HttpObservation) -> None:
        if not line:
            if self._data_lines and self._event_type in ("", "message"):
                obs.hold_sse_message(self._data_lines)
                self._data_lines = []
            else:
                self._data_lines.clear()
            self._event_type = ""
            return
        if line[0] == 0x3A:
            return
        field, _sep, value = line.partition(b":")
        if value.startswith(b" "):
            value = value[1:]
        if field == b"event":
            self._event_type = value.decode("utf-8", errors="replace")
        elif field == b"data":
            self._data_lines.append(value)


def _is_rpc_request_post(request: Any) -> bool:
    """Whether an HTTP POST carries a JSON-RPC request (both ``id`` and ``method`` present)."""
    try:
        raw = request.content
    except Exception:
        return False
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return False
    try:
        parsed = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return False
    return isinstance(parsed, dict) and "id" in parsed and "method" in parsed


def _classify_jsonrpc_error(exc: Any, *, force_break: bool) -> CallErrorClassification:
    """Classify a JSON-RPC error response by code and cleaned peer message (cut to 200 chars)."""
    error_data = getattr(exc, "error", None)
    code = getattr(error_data, "code", None)
    raw_message = getattr(error_data, "message", None)
    cleaned = clean_peer_text(raw_message, allow_breaks=False)[:200] if isinstance(raw_message, str) else ""
    if code == CODE_CONNECTION_CLOSED:
        return CallErrorClassification(
            error_kind=ErrorKind.in_doubt,
            exit_code=1,
            detail=IN_DOUBT_DETAIL,
            settled=False,
            breaks_connection=True,
        )
    if code == CODE_INVALID_PARAMS:
        return CallErrorClassification(
            error_kind=ErrorKind.invalid,
            exit_code=2,
            detail=cleaned or "invalid parameters",
            settled=True,
            breaks_connection=force_break,
        )
    if code == CODE_METHOD_NOT_FOUND:
        return CallErrorClassification(
            error_kind=ErrorKind.not_found,
            exit_code=127,
            detail=cleaned or "tool not found",
            settled=True,
            breaks_connection=force_break,
        )
    return CallErrorClassification(
        error_kind=ErrorKind.backend_unavailable,
        exit_code=1,
        detail=cleaned or "the server returned an error",
        settled=True,
        breaks_connection=force_break,
    )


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


def _check_credentials(credentials: Any) -> tuple[Credential | None, Any]:
    """Split ``credentials`` into a static credential or a store, refusing any other shape with ``TypeError``."""
    if credentials is None:
        return None, None
    if isinstance(credentials, Credential):
        return credentials, None
    if not isinstance(credentials, type) and inspect.iscoroutinefunction(getattr(credentials, "get", None)):
        rejected = getattr(credentials, "rejected", None)
        if rejected is None or inspect.iscoroutinefunction(rejected):
            return None, credentials
    msg = "credentials takes a Credential or an object with an async get; wrap a token with Credential.bearer"
    raise TypeError(msg)


def _check_caller_connections(value: Any, *, has_store: bool) -> int | None:
    """Validate ``caller_connections``, which is given with a store alone and is at least 1."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"add_mcp caller_connections must be an int or None, got {type(value).__name__}"
        raise TypeError(msg)
    if not has_store:
        msg = "add_mcp caller_connections is given with a credential store alone"
        raise ValueError(msg)
    if value < 1:
        msg = f"add_mcp caller_connections must be >= 1, got {value}"
        raise ValueError(msg)
    return value


def _validate_credential_endpoint(url: str) -> None:
    """Refuse an endpoint a credential would be sent to that is neither ``https`` nor ``http`` on loopback."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() == "https" or _is_loopback_host(parsed.hostname or ""):
        return
    msg = "add_mcp sends a credential only to an https URL, or to http on localhost, 127.0.0.0/8 or ::1"
    raise ValueError(msg)


def _is_loopback_host(host: str) -> bool:
    """Whether *host* is ``localhost``, an address in ``127.0.0.0/8``, or ``::1``."""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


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
