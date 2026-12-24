"""MCP serving front: per-request authority isolation, dual HTTP endpoints, attestation, and open-mount checks.

:class:`StdioTransport` and :class:`HttpTransport` hold self-validating settings
for each transport. :func:`http_app` inspects every mount for anonymously
writable postures and builds the Streamable HTTP ASGI application, and
:func:`serve` is the convenience entry point that runs either transport until
closed or cancelled.

Over HTTP, one ASGI application serves two fixed endpoints under one bearer
token verifier and the same rights:

- ``/mcp`` serves the ``cli`` tool alone for agents.
- ``/mcp/verbs`` serves eligible verbs (``AGENT_OPS & fs.capabilities()``) and
  never ``cli``.

Both endpoints serve tools only and mark discovery responses with private
zero-TTL cache hints. The HTTP middleware rejects missing, malformed,
duplicate, or invalid ``Authorization`` headers with HTTP 401
(``WWW-Authenticate: Bearer`` and ``vfs.unauthenticated``) unless
``allow_anonymous=True`` (which admits only an absent header as
:meth:`~vfs.authority.Authority.anonymous`). Every authenticated user call runs
with a ``service`` actor derived from ``act``, ``client_id`` (optionally mapped
via ``actor_for_client``), or :data:`MCP_DEFAULT_ACTOR` (``service:mcp``).

A direct, non-delegated edge service carrying :data:`~vfs.authority.ATTEST_MEMBERS_SCOPE`
(``vfs:attest-members``) may narrow a single request to the intersection of a
room's members by passing ``params._meta["dev.vfs/members"]`` (a non-empty list
of up to 64 member principal identifiers). Omitting the key runs as the caller's
own authority; passing explicit ``null``, an empty or malformed list, or sending
the key from an ineligible or anonymous caller (including under
``allow_anonymous=True`` or ``stdio``) is refused before the tool runs with JSON-RPC
``-32602`` carrying ``vfs.invalid``, ``vfs.permission_denied``, or
``vfs.unauthenticated`` and never falls back to the caller's own rights. Under
attested room authority, every member must hold access (``everyone`` posture
semantics, so an unseen member narrows to public files), and audit rows in
``vfs_versions`` and ``vfs_jobs`` record ``provenance="attested"``, the service
``actor`` and ``source_identity``, and only the attested member subjects. Roll
out by upgrading all serving replicas before enabling attestation in a caller,
so no older replica silently ignores ``dev.vfs/members``.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import logging
import socket
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import MISSING, dataclass, fields, replace
from typing import TYPE_CHECKING, Any, Final, Literal, TypeVar, cast

try:
    import anyio
    import mcp_types
    import uvicorn
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
    from mcp.server.auth.provider import AccessToken
    from mcp.server.caching import CacheableMethod, CacheHint
    from mcp.server.lowlevel.server import Server, ServerRequestContext
    from mcp.server.stdio import stdio_server
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    from mcp.server.transport_security import DEFAULT_MAX_REQUEST_BODY_SIZE, TransportSecuritySettings
    from mcp.shared.exceptions import MCPError
    from starlette.applications import Starlette
    from starlette.routing import Route
except ImportError as exc:
    msg = "vfs.mcp.serve needs the 'mcp' extra: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.authority import (
    Authority,
    Principal,
    authority_from_attestation,
    authority_from_token,
    lawful_name,
    principal_id,
)
from vfs.base import AsyncVirtualFileSystem
from vfs.call_ids import client_scope
from vfs.credentials import inbound_token
from vfs.mcp.auth import TokenVerifier
from vfs.mcp.budgets import DEFAULT_BUDGETS, WireBudgets
from vfs.mcp.line_tool import CLI_TOOL_NAME, call_cli, cli_tool_definition
from vfs.mcp.reply import revision_of, to_call_tool_result
from vfs.mcp.verb_tool import VerbCall, verb_tool_definitions
from vfs.ops import AGENT_OPS, EXEC_OPS, WRITE_GATED_OPS, Op
from vfs.result_errors import ErrorKind, ResultError, classified
from vfs.results import Outcome
from vfs.serve_options import normalize_bind_host

if TYPE_CHECKING:
    from starlette.types import Receive, Scope, Send


_log: Final = logging.getLogger(__name__)

T = TypeVar("T")

MCP_DEFAULT_ACTOR: Final[Principal] = Principal("service:mcp", kind="service")
"""Fallback ``service`` actor stamped on user calls carrying neither ``act`` nor ``client_id``."""

ATTEST_MEMBERS_META_KEY: Final[str] = "dev.vfs/members"
"""MCP ``params._meta`` key carrying room member identifiers on an attested HTTP request."""

MAX_SESSIONS_PER_OWNER: Final[int] = 64
"""Maximum concurrent legacy Streamable HTTP sessions admitted per subject identity (or anonymous pool)."""

_SHIELDED_OPS: Final[frozenset[Op]] = WRITE_GATED_OPS | EXEC_OPS
_SCOPE_AUTH_KEY: Final[str] = "vfs.mcp.request_auth"
# Maximum callable tool paths named in a refusal message and emitted per allow_open warning record.
_TOOL_NAME_LIMIT: Final[int] = 20

_CACHE_HINTS: Final[dict[CacheableMethod, CacheHint]] = {
    "tools/list": CacheHint(ttl_ms=0, scope="private"),
    "server/discover": CacheHint(ttl_ms=0, scope="private"),
}

_ToolsSelection = Literal["cli", "verbs"] | frozenset[str] | None


class _Unstated:
    """The default of every keyword of :func:`serve`: the caller did not pass the keyword."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "<unstated>"


# Typed as any setting, so each keyword of serve() keeps the type of what a caller passes for it.
_UNSTATED: Final[Any] = _Unstated()


# ---------------------------------------------------------------------------
# Public transport settings, ASGI app builder, and serving entry point
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RequestAuth:
    """Request-local authentication state attached to one HTTP request or stdio connection."""

    authority: Authority
    verified_claims: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True)
class StdioTransport:
    """Validated settings for serving an :class:`~vfs.base.AsyncVirtualFileSystem` over MCP ``stdio``."""

    authority: Authority
    tools: Literal["cli", "verbs"] | Collection[str] | None = None
    allow_open: bool = False
    budgets: WireBudgets = DEFAULT_BUDGETS

    def __post_init__(self) -> None:
        if not isinstance(self.authority, Authority):
            msg = "stdio transport requires an explicit Authority"
            raise TypeError(msg)
        if self.authority.is_system:
            msg = "stdio authority must not be the system authority"
            raise ValueError(msg)
        if self.authority.actor not in self.authority.subjects and self.authority.actor.kind != "service":
            msg = "stdio authority with a distinct actor must use a service actor"
            raise ValueError(msg)
        _validate_common_options(allow_open=self.allow_open, budgets=self.budgets)
        object.__setattr__(self, "tools", _validate_tools(self.tools, transport="stdio"))

    @property
    def selection(self) -> _ToolsSelection:
        """Normalized tool selection (``'cli'``, ``'verbs'``, ``frozenset[str]``, or ``None``)."""
        return cast("_ToolsSelection", self.tools)


@dataclass(frozen=True, slots=True)
class HttpTransport:
    """Validated settings for serving an :class:`~vfs.base.AsyncVirtualFileSystem` over Streamable HTTP."""

    token_verifier: TokenVerifier
    host: str = "127.0.0.1"
    port: int = 8000
    tools: Literal["cli", "verbs"] | Collection[str] | None = None
    allow_open: bool = False
    allow_anonymous: bool = False
    actor_for_client: Callable[[str], str] | None = None
    budgets: WireBudgets = DEFAULT_BUDGETS

    def __post_init__(self) -> None:
        if not isinstance(self.token_verifier, TokenVerifier):
            msg = "http transport requires a TokenVerifier"
            raise TypeError(msg)
        if not isinstance(self.host, str):
            msg = f"host must be a non-empty string, got {type(self.host).__name__}"
            raise TypeError(msg)
        normalized_host = normalize_bind_host(self.host)
        if not normalized_host:
            msg = "host must be a non-empty string"
            raise ValueError(msg)
        object.__setattr__(self, "host", normalized_host)
        if type(self.port) is not int:
            msg = f"port must be an integer between 0 and 65535, got {self.port!r}"
            raise TypeError(msg)
        if not (0 <= self.port <= 65535):
            msg = f"port must be an integer between 0 and 65535, got {self.port!r}"
            raise ValueError(msg)
        if type(self.allow_anonymous) is not bool:
            msg = f"allow_anonymous must be a bool, got {type(self.allow_anonymous).__name__}"
            raise TypeError(msg)
        if self.actor_for_client is not None and not callable(self.actor_for_client):
            msg = "actor_for_client must be callable or None"
            raise TypeError(msg)
        _validate_common_options(allow_open=self.allow_open, budgets=self.budgets)
        object.__setattr__(self, "tools", _validate_tools(self.tools, transport="http"))

    @property
    def selection(self) -> _ToolsSelection:
        """Normalized tool selection (``'cli'``, ``'verbs'``, ``frozenset[str]``, or ``None``)."""
        return cast("_ToolsSelection", self.tools)


async def http_app(fs: AsyncVirtualFileSystem, transport: HttpTransport) -> _HTTPAuthMiddleware:
    """Validate *fs* and *transport*, check open postures, and return the Streamable HTTP ASGI app.

    Carries the same open-mount refusal as :func:`serve`, so hosting the returned
    application under a custom ASGI server cannot skip posture checks. Run the
    returned application's lifespan (or ``async with app.lifespan():``) so both
    MCP session managers start and in-flight mutations drain on shutdown.
    """
    _validate_fs(fs)
    if not isinstance(transport, HttpTransport):
        msg = f"transport must be an HttpTransport, got {type(transport).__name__}"
        raise TypeError(msg)
    await _check_open_postures(fs, allow_open=transport.allow_open)
    return _build_http_app(fs, transport, tracker=_MutationTracker())


async def serve(
    fs: AsyncVirtualFileSystem,
    *,
    transport: StdioTransport | HttpTransport | Literal["stdio", "http"],
    authority: Authority | None = _UNSTATED,
    token_verifier: TokenVerifier | None = _UNSTATED,
    host: str = _UNSTATED,
    port: int = _UNSTATED,
    tools: Literal["cli", "verbs"] | Collection[str] | None = _UNSTATED,
    allow_open: bool = _UNSTATED,
    allow_anonymous: bool = _UNSTATED,
    actor_for_client: Callable[[str], str] | None = _UNSTATED,
    budgets: WireBudgets = _UNSTATED,
) -> None:
    """Serve *fs* over MCP on ``stdio`` or Streamable HTTP until closed or cancelled.

    Accepts either a validated :class:`StdioTransport` / :class:`HttpTransport`
    value as *transport* or the legacy ``"stdio"`` / ``"http"`` string plus
    keyword settings. Validates all settings, then inspects every mounted
    storage for anonymously writable postures and every registered or
    connected-server tool for one a caller with no name could call, before
    binding a socket or reading stdin. An open or unverified mount refuses the
    start, and so does such a tool by itself, where no mount is open. The
    refusal names the mounts and up to the first 20 of the tools (and the
    count of the rest). ``allow_open=True`` serves all the same, and logs each
    mount and every such tool in warnings, twenty tools a record. Never closes
    the host-owned *fs*.

    Each keyword is a setting of one or both transports, the fields of the
    two values: ``stdio`` takes *authority*, *tools*, *allow_open* and
    *budgets*; HTTP takes *token_verifier*, *host*, *port*, *tools*,
    *allow_open*, *allow_anonymous*, *actor_for_client* and *budgets*.
    A keyword the caller does not pass states nothing, and the setting is
    then the transport value's own default: no *authority* and no
    *token_verifier*, each required by its transport, *host*
    ``"127.0.0.1"``, *port* ``8000``, *tools* ``None`` for every tool of
    the endpoint, *allow_open* and *allow_anonymous* ``False``,
    *actor_for_client* ``None`` and *budgets*
    :data:`~vfs.mcp.budgets.DEFAULT_BUDGETS`. The signature shows that
    unpassed state as ``_UNSTATED``.

    A keyword the caller passes is stated, whatever its value, and no
    stated keyword is ignored, whichever way the transport is given. A
    keyword the transport has no setting for raises ``ValueError`` naming
    the keyword: ``serve(fs, transport="stdio", authority=..., port=8000)``
    is refused although 8000 is the HTTP default, as the same keyword
    beside a :class:`StdioTransport` value is.

    Beside a transport value, a keyword the value leaves at its default
    completes the value, and the completed value is validated as one built
    whole: ``serve(fs, transport=HttpTransport(...), tools={"read"})``
    serves ``read`` alone. A keyword whose setting the value already
    carries, which includes its required *authority* or *token_verifier*,
    raises ``ValueError`` naming the keyword, even when the two agree:
    ``serve(fs, transport=HttpTransport(..., port=9000), port=8000)`` is
    refused and never served on 9000 in silence.

    Over HTTP, one server exposes two fixed endpoints under *token_verifier*:
    ``/mcp`` serves ``cli`` alone and ``/mcp/verbs`` serves eligible verbs
    (``AGENT_OPS & fs.capabilities()``), marking tool discovery responses with
    private zero-TTL cache hints. The transport's bearer check, which runs
    before any JSON-RPC is read, returns HTTP 401 with
    ``WWW-Authenticate: Bearer`` on missing, malformed, duplicate, or rejected
    credentials unless ``allow_anonymous=True`` (which admits only an absent
    ``Authorization`` header as :meth:`~vfs.authority.Authority.anonymous`).
    Authenticated user calls run under a ``service`` actor derived from ``act``,
    ``client_id`` (optionally mapped through *actor_for_client*), or
    :data:`MCP_DEFAULT_ACTOR`.

    Direct, non-delegated edge services holding
    :data:`~vfs.authority.ATTEST_MEMBERS_SCOPE` (``vfs:attest-members``) may
    pass ``params._meta["dev.vfs/members"]`` to run a single tool call under
    the attested intersection of those room members (``everyone`` posture
    semantics). Omitting the key uses the caller's own authority;
    explicit ``null``, malformed lists, or requests from ineligible, anonymous,
    or ``stdio`` callers fail the tool call's own check with JSON-RPC ``-32602``
    (``vfs.invalid``, ``vfs.permission_denied``, or ``vfs.unauthenticated``).
    Writes and jobs record ``provenance="attested"`` with the service actor
    and member subjects in ``vfs_versions`` and ``vfs_jobs``. Upgrade all
    serving replicas before enabling attestation in a calling service.
    """
    _validate_fs(fs)
    config = _resolve_transport(
        transport=transport,
        authority=authority,
        token_verifier=token_verifier,
        host=host,
        port=port,
        tools=tools,
        allow_open=allow_open,
        allow_anonymous=allow_anonymous,
        actor_for_client=actor_for_client,
        budgets=budgets,
    )
    await _check_open_postures(fs, allow_open=config.allow_open)
    if isinstance(config, StdioTransport):
        await _serve_stdio(fs, config)
        return
    await _serve_http(fs, config)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _validate_fs(fs: AsyncVirtualFileSystem) -> None:
    if not isinstance(fs, AsyncVirtualFileSystem):
        msg = "fs must be an AsyncVirtualFileSystem"
        raise TypeError(msg)
    if not fs.mounts():
        msg = "fs is closed (no mounts)"
        raise ValueError(msg)
    default_auth = fs.default_authority()
    if default_auth is not None and default_auth.is_system:
        msg = "fs default_authority must not be the system authority when serving over MCP"
        raise ValueError(msg)


def _validate_common_options(*, allow_open: object, budgets: object) -> None:
    if type(allow_open) is not bool:
        msg = f"allow_open must be a bool, got {type(allow_open).__name__}"
        raise TypeError(msg)
    if not isinstance(budgets, WireBudgets):
        msg = f"budgets must be a WireBudgets instance, got {type(budgets).__name__}"
        raise TypeError(msg)


def _validate_tools(tools: Literal["cli", "verbs"] | Collection[str] | None, *, transport: str) -> _ToolsSelection:
    if tools is None:
        return None
    if isinstance(tools, str):
        if tools not in ("cli", "verbs"):
            msg = f"tools must be 'cli', 'verbs', None, or a collection of tool names, got {tools!r}"
            raise ValueError(msg)
        return tools
    if isinstance(tools, (bytes, bytearray)) or not isinstance(tools, Collection):
        msg = "tools must be 'cli', 'verbs', None, or a collection of tool names"
        raise TypeError(msg)
    names: set[str] = set()
    for item in tools:
        if not isinstance(item, str):
            msg = f"tools collection must contain only strings, got {type(item).__name__}"
            raise TypeError(msg)
        names.add(item)
    frozen = frozenset(names)
    if transport == "stdio" and CLI_TOOL_NAME in frozen and len(frozen) > 1:
        msg = "tools on stdio cannot combine 'cli' with other tools"
        raise ValueError(msg)
    return frozen


def _resolve_transport(
    *, transport: StdioTransport | HttpTransport | Literal["stdio", "http"], **keywords: object
) -> StdioTransport | HttpTransport:
    """The validated transport value that *transport* and the keywords of :func:`serve` state together."""
    if isinstance(transport, (StdioTransport, HttpTransport)):
        return _completed(transport, **keywords)
    if transport == "stdio":
        return _named(StdioTransport, **keywords)
    if transport == "http":
        return _named(HttpTransport, **keywords)
    msg = f"transport must be 'stdio', 'http', StdioTransport, or HttpTransport, got {transport!r}"
    raise ValueError(msg) if isinstance(transport, str) else TypeError(msg)


def _field_defaults() -> dict[str, object]:
    """What each field of a transport value holds when unset: its default, or ``None`` for a required field."""
    kinds = (StdioTransport, HttpTransport)
    return {item.name: None if item.default is MISSING else item.default for kind in kinds for item in fields(kind)}


def _carries(setting: object, default: object) -> bool:
    """Whether a value's *setting* is other than its *default*; another type never passes for the default."""
    return type(setting) is not type(default) or setting != default


def _stated_settings(
    kind: type[StdioTransport | HttpTransport],
    keywords: Mapping[str, object],
    *,
    beside: StdioTransport | HttpTransport | None = None,
) -> dict[str, Any]:
    """The keywords the caller passed, once each is known to be a setting the transport *kind* can take.

    A keyword is stated when it was passed, whatever its value, and one
    left at :data:`_UNSTATED` is not. Both forms of :func:`serve` read
    their keywords here, so one rule refuses in both. Raises ``ValueError``
    naming a stated keyword that transport has no setting for, or whose
    setting the value *beside* already carries.
    """
    defaults = _field_defaults()
    stated = {name: setting for name, setting in keywords.items() if setting is not _UNSTATED}
    own = {item.name for item in fields(kind)}
    label = "stdio" if kind is StdioTransport else "http"
    for name in stated:
        if name not in own:
            msg = f"{name} cannot be set for {label} transport"
            raise ValueError(msg)
        if beside is not None and _carries(getattr(beside, name), defaults[name]):
            msg = f"{name} is already set by the {kind.__name__} value: set it there or as a keyword, not both"
            raise ValueError(msg)
    return stated


def _named(kind: type[StdioTransport | HttpTransport], **keywords: object) -> StdioTransport | HttpTransport:
    """Build the value of the transport *kind* from the stated keywords, for a transport named by a word.

    A required setting left unstated is passed as ``None``, so the value's
    own check words that refusal.
    """
    stated = _stated_settings(kind, keywords)
    required: dict[str, Any] = dict.fromkeys(item.name for item in fields(kind) if item.default is MISSING)
    return kind(**{**required, **stated})


def _completed(value: StdioTransport | HttpTransport, **keywords: object) -> StdioTransport | HttpTransport:
    """Return *value* with each stated keyword it leaves at its default, validated again as one value."""
    stated = _stated_settings(type(value), keywords, beside=value)
    return replace(value, **stated) if stated else value


async def _check_open_postures(fs: AsyncVirtualFileSystem, *, allow_open: bool) -> None:
    findings = [
        (
            opened.mount,
            f"{opened.mount}: {opened.unverified}"
            if opened.unverified is not None
            else ", ".join(f"{prefix}={level}" for prefix, level in opened.postures),
        )
        for opened in await fs.open_mounts()
    ]
    callable_tools = await fs._callable_tools(Authority.anonymous())
    if not findings and not callable_tools:
        return

    if not allow_open:
        details = "; ".join(f"{binding} ({detail})" for binding, detail in findings)
        refused = [f"refusing to serve anonymously writable mount(s): {details}"] if findings else ["refusing to serve"]
        if callable_tools:
            shown = ", ".join(str(path) for path in callable_tools[:_TOOL_NAME_LIMIT])
            extra = len(callable_tools) - _TOOL_NAME_LIMIT
            refused.append(
                f"a caller with no name could call: {shown}, and {extra} more"
                if extra > 0
                else f"a caller with no name could call: {shown}"
            )
        raise ValueError("; ".join([*refused, "pass allow_open=True to override"]))

    for binding, detail in findings:
        _log.warning("serving anonymously writable mount %s (%s) because allow_open=True", binding, detail)
    for start in range(0, len(callable_tools), _TOOL_NAME_LIMIT):
        chunk = ", ".join(str(path) for path in callable_tools[start : start + _TOOL_NAME_LIMIT])
        _log.warning("serving tools a caller with no name could call (%s) because allow_open=True", chunk)


def _resolve_stdio_authority(authority: Authority) -> Authority:
    if authority.is_anonymous or authority.actor.kind == "service":
        return authority
    return Authority.on_behalf_of(
        authority.subjects,
        actor=MCP_DEFAULT_ACTOR,
        source_identity=authority.source_identity,
    )


def _request_auth_for(ctx: ServerRequestContext[Any], *, stdio_auth: RequestAuth | None) -> RequestAuth:
    if stdio_auth is not None:
        return stdio_auth
    request = ctx.request
    if request is not None and _SCOPE_AUTH_KEY in request.scope:
        return cast("RequestAuth", request.scope[_SCOPE_AUTH_KEY])
    # Only the request's own scope vouches for an HTTP caller; a request the middleware did not mark is refused.
    raise MCPError(mcp_types.INTERNAL_ERROR, "missing request authority")


def _effective_authority(
    ctx: ServerRequestContext[Any],
    req_auth: RequestAuth,
    *,
    transport: Literal["stdio", "http"],
) -> Authority:
    """Resolve the effective request authority for one MCP handler invocation.

    When ``params._meta["dev.vfs/members"]`` is absent, returns the ordinary
    request authority unchanged. When present (including explicit ``None``),
    admits attested room membership only over HTTP with an eligible direct
    service bearer holding ``vfs:attest-members``; any refusal raises a
    JSON-RPC ``MCPError`` (``-32602``) carrying ``data={"kind": ...}``.
    """
    meta = ctx.meta
    if meta is None or ATTEST_MEMBERS_META_KEY not in meta:
        return req_auth.authority
    if transport == "stdio":
        raise MCPError(
            mcp_types.INVALID_PARAMS,
            "attested members require HTTP bearer authentication",
            data={"kind": ErrorKind.invalid.value},
        )
    if req_auth.authority.is_anonymous:
        err = classified(ErrorKind.unauthenticated)
        raise MCPError(mcp_types.INVALID_PARAMS, err.message, data={"kind": str(err.kind)})
    derived = authority_from_attestation(req_auth.authority, meta[ATTEST_MEMBERS_META_KEY])
    if isinstance(derived, ResultError):
        raise MCPError(mcp_types.INVALID_PARAMS, derived.message, data={"kind": str(derived.kind)})
    return derived


async def _send_json_error(
    send: Send,
    status: int,
    payload: dict[str, Any],
    *,
    www_authenticate: str | None = None,
) -> None:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if www_authenticate is not None:
        headers.append((b"www-authenticate", www_authenticate.encode("ascii")))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _unauthenticated_payload() -> dict[str, Any]:
    return {"error": classified(ErrorKind.unauthenticated).model_dump(mode="json")}


def _invalid_identity_payload() -> dict[str, Any]:
    return {"error": classified(ErrorKind.invalid, detail="invalid token identity").model_dump(mode="json")}


def _internal_auth_payload() -> dict[str, Any]:
    return {"error": {"kind": "vfs.internal", "message": "authentication error"}}


def _payload_too_large_payload() -> dict[str, Any]:
    return {"error": classified(ErrorKind.invalid, detail="request body too large").model_dump(mode="json")}


def _declared_content_length_exceeds(scope: Scope, max_bytes: int) -> bool:
    for name, val in scope.get("headers", ()):
        if name.lower() != b"content-length":
            continue
        try:
            if int(val.decode("ascii").strip()) > max_bytes:
                return True
        except (UnicodeDecodeError, ValueError):
            continue
    return False


def _session_owner(authority: Authority) -> AuthenticatedUser:
    """The SDK user a legacy session is bound to: the request's subjects and its actor.

    The SDK serves a session only to the user that opened it, so a caller with other subjects, another
    actor, or none at all is answered as if the session did not exist. Anonymous callers share one owner, none.
    """
    subjects = json.dumps(sorted([p.kind, p.sub] for p in authority.subjects))
    actor = json.dumps([authority.actor.kind, authority.actor.sub])
    return AuthenticatedUser(AccessToken(token="", client_id=actor, scopes=[], subject=subjects))


def _parse_bearer(raw_header: bytes) -> str | None:
    try:
        text = raw_header.decode("ascii")
    except UnicodeDecodeError:
        return None
    parts = text.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1]
    if not token or not all(0x21 <= ord(ch) <= 0x7E for ch in token):
        return None
    return token


class _HTTPAuthMiddleware:
    """Authenticate every HTTP request and enforce a body-size cap before any MCP SDK handler runs."""

    def __init__(
        self,
        app: Starlette,
        *,
        token_verifier: TokenVerifier,
        allow_anonymous: bool,
        actor_for_client: Callable[[str], str] | None,
        tracker: _MutationTracker,
        max_request_bytes: int = DEFAULT_MAX_REQUEST_BODY_SIZE,
    ) -> None:
        self._app = app
        self._verifier = token_verifier
        self._allow_anonymous = allow_anonymous
        self._actor_for_client = actor_for_client
        self._tracker = tracker
        self._max_request_bytes = max_request_bytes

    def lifespan(self) -> Any:
        """Async context manager running the inner Starlette app's lifespan."""
        return self._app.router.lifespan_context(self._app)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        auth_headers = [val for name, val in scope.get("headers", ()) if name.lower() == b"authorization"]
        verified_token: str | None = None
        if len(auth_headers) == 0:
            if not self._allow_anonymous:
                await _send_json_error(send, 401, _unauthenticated_payload(), www_authenticate="Bearer")
                return
            req_auth = RequestAuth(authority=Authority.anonymous(), verified_claims=None)
        elif len(auth_headers) > 1:
            await _send_json_error(send, 401, _unauthenticated_payload(), www_authenticate="Bearer")
            return
        else:
            token = _parse_bearer(auth_headers[0])
            if token is None:
                await _send_json_error(send, 401, _unauthenticated_payload(), www_authenticate="Bearer")
                return
            req_auth_or_sent = await self._authenticate_bearer(token, send)
            if req_auth_or_sent is None:
                return
            req_auth = req_auth_or_sent
            verified_token = token

        if _declared_content_length_exceeds(scope, self._max_request_bytes):
            await _send_json_error(send, 413, _payload_too_large_payload())
            return

        scope[_SCOPE_AUTH_KEY] = req_auth
        if not req_auth.authority.is_anonymous:
            scope["user"] = _session_owner(req_auth.authority)
        try:
            # Held for the comparison alone, so a connected server is never sent the caller's own token.
            with inbound_token(verified_token):
                await self._app(scope, receive, send)
        finally:
            scope.pop(_SCOPE_AUTH_KEY, None)

    async def _authenticate_bearer(self, token: str, send: Send) -> RequestAuth | None:
        try:
            verified = await self._verifier.verify_token(token)
        except Exception:
            await _send_json_error(send, 500, _internal_auth_payload())
            return None
        if isinstance(verified, ResultError):
            await _send_json_error(send, 401, _unauthenticated_payload(), www_authenticate="Bearer")
            return None
        if not isinstance(verified, Mapping):
            await _send_json_error(send, 500, _internal_auth_payload())
            return None

        fallback_actor: Principal = MCP_DEFAULT_ACTOR
        if (
            "act" not in verified
            and verified.get("kind", "user") == "user"
            and "client_id" in verified
            and verified["client_id"] is not None
        ):
            raw_cid = principal_id(verified["client_id"])
            if raw_cid is None:
                await _send_json_error(send, 400, _invalid_identity_payload())
                return None
            if self._actor_for_client is not None:
                try:
                    mapped = self._actor_for_client(raw_cid)
                except Exception:
                    await _send_json_error(send, 500, _internal_auth_payload())
                    return None
                mapped_id = principal_id(mapped)
                if mapped_id is None:
                    await _send_json_error(send, 500, _internal_auth_payload())
                    return None
                fallback_actor = Principal(mapped_id, kind="service")
            else:
                fallback_actor = Principal(raw_cid, kind="service")

        derived = authority_from_token(verified, default_actor=fallback_actor)
        if isinstance(derived, ResultError):
            await _send_json_error(send, 400, _invalid_identity_payload())
            return None
        return RequestAuth(authority=derived, verified_claims=verified)


def _admits_cli(selection: _ToolsSelection) -> bool:
    if selection is None or selection == "cli":
        return True
    if selection == "verbs":
        return False
    return CLI_TOOL_NAME in selection


def _admitted_verbs(fs: AsyncVirtualFileSystem, selection: _ToolsSelection) -> frozenset[Op]:
    eligible = AGENT_OPS & fs.capabilities()
    if selection is None or selection == "verbs":
        return eligible
    if selection == "cli":
        return frozenset()
    return frozenset(op for op in eligible if op in selection)


class _MutationTracker:
    """Shield admitted mutations and ``cli`` calls on disconnect and drain them on shutdown."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()

    async def run_shielded(self, coro: Awaitable[T]) -> T:
        task: asyncio.Task[T] = asyncio.create_task(self._await(coro))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        with anyio.CancelScope(shield=True):
            answer = await asyncio.shield(task)
        return answer

    @staticmethod
    async def _await(coro: Awaitable[T]) -> T:
        return await coro

    async def drain(self) -> None:
        with anyio.CancelScope(shield=True):
            while self._tasks:
                pending = list(self._tasks)
                await asyncio.gather(*pending, return_exceptions=True)


def _client_label(ctx: ServerRequestContext[Any]) -> str | None:
    """Return the MCP client's reported ``name/version`` (or ``name``) when lawful, else ``None``."""
    session = getattr(ctx, "session", None)
    params = None if session is None else getattr(session, "client_params", None)
    info = None if params is None else getattr(params, "client_info", None)
    if info is None or not isinstance(info.name, str) or not info.name:
        return None
    version = info.version if isinstance(info.version, str) else ""
    candidate = f"{info.name}/{version}" if version else info.name
    return str.__str__(candidate) if lawful_name(candidate) else None


def _build_server(
    fs: AsyncVirtualFileSystem,
    *,
    surface: Literal["cli", "verbs"],
    selection: _ToolsSelection,
    transport: Literal["stdio", "http"],
    stdio_auth: RequestAuth | None,
    budgets: WireBudgets,
    tracker: _MutationTracker,
) -> Server[Any]:
    """Build one low-level MCP ``Server`` for either the ``cli`` or ``verbs`` tool surface."""

    def resolve_authority(ctx: ServerRequestContext[Any]) -> Authority:
        return _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)

    async def on_list_tools(
        ctx: ServerRequestContext[Any],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListToolsResult:
        resolve_authority(ctx)
        if surface == "cli":
            listed = [cli_tool_definition(revision=revision_of(ctx.protocol_version))] if _admits_cli(selection) else []
        else:
            admitted = _admitted_verbs(fs, selection)
            listed = (
                verb_tool_definitions(fs.capabilities(), revision=revision_of(ctx.protocol_version), allowlist=admitted)
                if admitted
                else []
            )
        return mcp_types.ListToolsResult(tools=listed, ttl_ms=0, cache_scope="private")

    async def on_call_tool(
        ctx: ServerRequestContext[Any],
        params: mcp_types.CallToolRequestParams,
    ) -> mcp_types.CallToolResult:
        req_authority = resolve_authority(ctx)
        with client_scope(_client_label(ctx)):
            if surface == "cli":
                if params.name != CLI_TOOL_NAME or not _admits_cli(selection):
                    raise MCPError(mcp_types.INVALID_PARAMS, f"Unknown tool: {params.name}")
                return await tracker.run_shielded(
                    call_cli(
                        fs,
                        params.arguments,
                        authority=req_authority,
                        revision=revision_of(ctx.protocol_version),
                        budgets=budgets,
                    )
                )
            admitted = _admitted_verbs(fs, selection)
            if params.name not in admitted:
                raise MCPError(mcp_types.INVALID_PARAMS, f"Unknown tool: {params.name}")
            revision = revision_of(ctx.protocol_version)
            call = VerbCall.parse(params.name, params.arguments, authority=req_authority)
            if isinstance(call, Outcome):
                return to_call_tool_result(call, revision=revision, budgets=budgets)
            answer = await (tracker.run_shielded(call.run(fs)) if call.op in _SHIELDED_OPS else call.run(fs))
            return call.reply(answer, revision=revision, budgets=budgets)

    return Server(
        name=fs.name or "vfs",
        cache_hints=_CACHE_HINTS,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )


class _BoundedSessionManager(StreamableHTTPSessionManager):
    """``StreamableHTTPSessionManager`` enforcing a per-owner cap on concurrent legacy HTTP sessions.

    Overrides the SDK's private ``_admit_session`` and reads its private
    ``_server_instances`` and ``_session_owners``; re-check all three
    whenever the ``mcp`` pin moves.
    """

    def __init__(self, *args: Any, max_sessions_per_owner: int = MAX_SESSIONS_PER_OWNER, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.max_sessions_per_owner = max_sessions_per_owner

    def _admit_session(self, requestor: Any) -> Any:
        if requestor is None:
            owned = len(self._server_instances) - len(self._session_owners)
        else:
            subject = requestor.get("subject")
            owned = sum(1 for owner in self._session_owners.values() if owner.get("subject") == subject)
        if owned >= self.max_sessions_per_owner:
            _log.warning(
                "Refusing legacy HTTP session: caller reached per-owner limit (%d)", self.max_sessions_per_owner
            )
            return None
        return super()._admit_session(requestor)


class _SessionManagerASGI:
    """Thin ASGI adapter routing exact HTTP paths into a ``StreamableHTTPSessionManager``."""

    def __init__(self, manager: StreamableHTTPSessionManager) -> None:
        self._manager = manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._manager.handle_request(scope, receive, send)


def _parse_bind_ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse *host* as an IP literal, including BSD IPv4 shorthands (``127.1``, ``2130706433``, ``0x7f.1``)."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except OSError:
        return None


def _loopback_literals(host: str) -> tuple[str, ...] | None:
    """Return extra Host literals for a loopback bind *host*, or ``None`` when non-loopback."""
    cleaned = normalize_bind_host(host)
    if not cleaned:
        return None
    lower = cleaned.lower()
    if lower in {"localhost", "localhost."}:
        return (lower,) if lower != "localhost" else ()
    addr = _parse_bind_ip(cleaned)
    if addr is None:
        return None
    mapped = addr.ipv4_mapped if isinstance(addr, ipaddress.IPv6Address) else None
    if not (addr.is_loopback or (mapped is not None and mapped.is_loopback)):
        return None
    if isinstance(addr, ipaddress.IPv6Address):
        literals = [f"[{addr.compressed}]", f"[{lower}]"]
        if mapped is not None:
            literals.append(str(mapped))
        return tuple(dict.fromkeys(literals))
    return tuple(dict.fromkeys((str(addr), lower)))


def _security_settings_for(host: str) -> TransportSecuritySettings | None:
    extras = _loopback_literals(host)
    if extras is None:
        return None
    base_hosts = ["127.0.0.1", "localhost", "[::1]"]
    for literal in extras:
        if literal not in base_hosts:
            base_hosts.append(literal)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[item for literal in base_hosts for item in (literal, f"{literal}:*")],
        allowed_origins=[item for literal in base_hosts for item in (f"http://{literal}", f"http://{literal}:*")],
    )


def _build_http_app(
    fs: AsyncVirtualFileSystem,
    config: HttpTransport,
    *,
    tracker: _MutationTracker,
) -> _HTTPAuthMiddleware:
    cli_server = _build_server(
        fs,
        surface="cli",
        selection=config.selection,
        transport="http",
        stdio_auth=None,
        budgets=config.budgets,
        tracker=tracker,
    )
    verbs_server = _build_server(
        fs,
        surface="verbs",
        selection=config.selection,
        transport="http",
        stdio_auth=None,
        budgets=config.budgets,
        tracker=tracker,
    )
    security = _security_settings_for(config.host)
    max_body = DEFAULT_MAX_REQUEST_BODY_SIZE
    cli_manager = _BoundedSessionManager(app=cli_server, security_settings=security, max_request_body_size=max_body)
    verbs_manager = _BoundedSessionManager(app=verbs_server, security_settings=security, max_request_body_size=max_body)

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette) -> Any:
        async with contextlib.AsyncExitStack() as stack:
            await stack.enter_async_context(cli_manager.run())
            await stack.enter_async_context(verbs_manager.run())
            try:
                yield
            finally:
                await tracker.drain()

    inner = Starlette(
        routes=[
            Route("/mcp", endpoint=_SessionManagerASGI(cli_manager)),
            Route("/mcp/verbs", endpoint=_SessionManagerASGI(verbs_manager)),
        ],
        lifespan=lifespan,
    )
    inner.router.redirect_slashes = False
    return _HTTPAuthMiddleware(
        inner,
        token_verifier=config.token_verifier,
        allow_anonymous=config.allow_anonymous,
        actor_for_client=config.actor_for_client,
        tracker=tracker,
        max_request_bytes=max_body,
    )


async def _serve_stdio(fs: AsyncVirtualFileSystem, config: StdioTransport) -> None:
    resolved = _resolve_stdio_authority(config.authority)
    stdio_auth = RequestAuth(authority=resolved, verified_claims=None)
    tracker = _MutationTracker()
    selection = config.selection
    use_cli = (
        selection is None or selection == "cli" or (isinstance(selection, frozenset) and selection == {CLI_TOOL_NAME})
    )
    server = _build_server(
        fs,
        surface="cli" if use_cli else "verbs",
        selection=selection,
        transport="stdio",
        stdio_auth=stdio_auth,
        budgets=config.budgets,
        tracker=tracker,
    )
    try:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())
    finally:
        await tracker.drain()


async def _serve_http(fs: AsyncVirtualFileSystem, config: HttpTransport) -> None:
    asgi_app = _build_http_app(fs, config, tracker=_MutationTracker())
    uv_config = uvicorn.Config(asgi_app, host=config.host, port=config.port, log_level="warning", access_log=False)
    uv_server = uvicorn.Server(uv_config)
    serve_task = asyncio.create_task(uv_server.serve())
    try:
        await asyncio.shield(serve_task)
    except asyncio.CancelledError:
        uv_server.should_exit = True
        with anyio.CancelScope(shield=True):
            await serve_task
        raise
    finally:
        with anyio.CancelScope(shield=True):
            for srv in uv_server.servers:
                srv.close()
                await srv.wait_closed()
        await asgi_app._tracker.drain()
