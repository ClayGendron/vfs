"""MCP serving front: per-request authority isolation, dual HTTP endpoints, attestation, and open-mount checks.

:func:`serve` exposes an :class:`~vfs.base.AsyncVirtualFileSystem` over MCP on
either ``stdio`` or Streamable HTTP (``http``), validating configuration and
refusing anonymously writable mounts before binding a socket or reading stdin.

Over HTTP, one ASGI application serves two fixed endpoints under one bearer
token verifier and the same rights:

- ``/mcp`` serves the ``cli`` tool alone for agents.
- ``/mcp/verbs`` serves eligible verbs (``AGENT_OPS & fs.capabilities()``) and
  never ``cli``.

Both endpoints serve ``resources/list``, ``resources/templates/list``, and
``resources/read`` under :data:`~vfs.mcp.resources.RESOURCE_READ_BYTE_BUDGET`
(12 MiB raw) with private zero-TTL cache hints. Layer 1 HTTP middleware rejects
missing, malformed, duplicate, or invalid ``Authorization`` headers with HTTP
401 (``WWW-Authenticate: Bearer`` and ``vfs.unauthenticated``) unless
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
``allow_anonymous=True`` or ``stdio``) is refused at Layer 2 with JSON-RPC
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
import json
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Literal, TypeVar, cast

try:
    import anyio
    import mcp_types
    import uvicorn
    from mcp.server.caching import CacheableMethod, CacheHint
    from mcp.server.lowlevel.server import Server, ServerRequestContext
    from mcp.server.stdio import stdio_server
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    from mcp.server.transport_security import TransportSecuritySettings
    from mcp.shared.exceptions import MCPError
    from starlette.applications import Starlette
    from starlette.routing import Route
except ImportError as exc:
    msg = "vfs.mcp.serve needs the 'mcp' extra: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.authority import Authority, Principal, _principal_id, authority_from_attestation, authority_from_token
from vfs.base import AsyncVirtualFileSystem
from vfs.mcp.adapter import DEFAULT_BUDGETS, WireBudgets, to_call_tool_result
from vfs.mcp.auth import TokenVerifier
from vfs.mcp.cli import CLI_TOOL_NAME, call_cli, cli_tool_definition
from vfs.mcp.resources import list_resource_templates, list_resources, read_resource
from vfs.mcp.schemas import call_args, fetch_columns, verb_tools
from vfs.ops import AGENT_OPS, EXEC_OPS, WRITE_GATED_OPS, Op
from vfs.result_errors import ErrorKind, ResultError, classified
from vfs.results import Outcome
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.storage.protocol import SupportsGrants, SupportsOpenPostures

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

    from vfs.paths import Path

_log: Final = logging.getLogger(__name__)

T = TypeVar("T")

MCP_DEFAULT_ACTOR: Final[Principal] = Principal("service:mcp", kind="service")
"""Fallback ``service`` actor stamped on user calls carrying neither ``act`` nor ``client_id``."""

ATTEST_MEMBERS_META_KEY: Final[str] = "dev.vfs/members"
"""MCP ``params._meta`` key carrying room member identifiers on an attested HTTP request."""

WIRE_LIST_ROWS: Final[int] = RENDER_CHARACTER_BUDGET
"""Default and maximum page ``limit`` (32,768) for cursor-capable ``ls``, ``tree``, and ``glob`` over MCP."""

_SHIELDED_OPS: Final[frozenset[Op]] = WRITE_GATED_OPS | EXEC_OPS
_PAGEABLE_OPS: Final[frozenset[Op]] = frozenset({"ls", "tree", "glob"})
_LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"127.0.0.1", "localhost", "::1"})
_SCOPE_AUTH_KEY: Final[str] = "vfs.mcp.request_auth"

_CACHE_HINTS: Final[dict[CacheableMethod, CacheHint]] = {
    "tools/list": CacheHint(ttl_ms=0, scope="private"),
    "resources/list": CacheHint(ttl_ms=0, scope="private"),
    "resources/templates/list": CacheHint(ttl_ms=0, scope="private"),
    "resources/read": CacheHint(ttl_ms=0, scope="private"),
    "server/discover": CacheHint(ttl_ms=0, scope="private"),
}

_ToolsSelection = Literal["cli", "verbs"] | frozenset[str] | None


@dataclass(frozen=True, slots=True)
class RequestAuth:
    """Request-local authentication state attached to one HTTP request or stdio connection."""

    authority: Authority
    verified_claims: Mapping[str, object] | None = None


_REQUEST_AUTH: ContextVar[RequestAuth | None] = ContextVar("vfs.mcp.request_auth", default=None)


# ---------------------------------------------------------------------------
# Configuration validation and startup open-posture inventory
# ---------------------------------------------------------------------------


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
        raise ValueError(msg)
    names: set[str] = set()
    for item in tools:
        if not isinstance(item, str):
            msg = f"tools collection must contain only strings, got {type(item).__name__}"
            raise ValueError(msg)
        names.add(item)
    frozen = frozenset(names)
    if transport == "stdio" and CLI_TOOL_NAME in frozen and len(frozen) > 1:
        msg = "tools on stdio cannot combine 'cli' with other tools"
        raise ValueError(msg)
    return frozen


def _validate_config(
    fs: AsyncVirtualFileSystem,
    *,
    transport: Literal["stdio", "http"],
    authority: Authority | None,
    token_verifier: TokenVerifier | None,
    host: str,
    port: int,
    tools: Literal["cli", "verbs"] | Collection[str] | None,
    allow_open: bool,
    allow_anonymous: bool,
    actor_for_client: Callable[[str], str] | None,
    budgets: WireBudgets,
) -> _ToolsSelection:
    if not isinstance(fs, AsyncVirtualFileSystem):
        msg = "fs must be an AsyncVirtualFileSystem"
        raise ValueError(msg)
    if not fs.mounts():
        msg = "fs is closed (no mounts)"
        raise ValueError(msg)
    default_auth = fs._configured_default_authority()
    if default_auth is not None and default_auth.is_system:
        msg = "fs default_authority must not be the system authority when serving over MCP"
        raise ValueError(msg)
    if transport not in ("stdio", "http"):
        msg = f"transport must be 'stdio' or 'http', got {transport!r}"
        raise ValueError(msg)
    if type(allow_open) is not bool:
        msg = f"allow_open must be a bool, got {type(allow_open).__name__}"
        raise ValueError(msg)
    if type(allow_anonymous) is not bool:
        msg = f"allow_anonymous must be a bool, got {type(allow_anonymous).__name__}"
        raise ValueError(msg)
    if not isinstance(budgets, WireBudgets):
        msg = f"budgets must be a WireBudgets instance, got {type(budgets).__name__}"
        raise ValueError(msg)

    selection = _validate_tools(tools, transport=transport)

    if transport == "stdio":
        if not isinstance(authority, Authority):
            msg = "stdio transport requires an explicit Authority"
            raise ValueError(msg)
        if authority.is_system:
            msg = "stdio authority must not be the system authority"
            raise ValueError(msg)
        if token_verifier is not None:
            msg = "token_verifier cannot be set for stdio transport"
            raise ValueError(msg)
        if allow_anonymous:
            msg = "allow_anonymous cannot be True for stdio transport"
            raise ValueError(msg)
        if actor_for_client is not None:
            msg = "actor_for_client cannot be set for stdio transport"
            raise ValueError(msg)
        if authority.actor not in authority.subjects and authority.actor.kind != "service":
            msg = "stdio authority with a distinct actor must use a service actor"
            raise ValueError(msg)
    else:
        if not isinstance(token_verifier, TokenVerifier):
            msg = "http transport requires a TokenVerifier"
            raise ValueError(msg)
        if authority is not None:
            msg = "authority cannot be set for http transport"
            raise ValueError(msg)
        if not isinstance(host, str) or not host.strip():
            msg = "host must be a non-empty string"
            raise ValueError(msg)
        if type(port) is not int or not (0 <= port <= 65535):
            msg = f"port must be an integer between 0 and 65535, got {port!r}"
            raise ValueError(msg)
        if actor_for_client is not None and not callable(actor_for_client):
            msg = "actor_for_client must be callable or None"
            raise ValueError(msg)

    return selection


async def _check_open_postures(fs: AsyncVirtualFileSystem, *, allow_open: bool) -> None:
    initial_mounts = fs.mounts()
    initial_topology = [(mount.path, id(mount.storage)) for mount in initial_mounts]

    seen_paths: set[Path] = set()
    ordered_mounts = []
    for mount in initial_mounts:
        if mount.path not in seen_paths:
            seen_paths.add(mount.path)
            ordered_mounts.append(mount)

    findings: list[tuple[str, str]] = []
    for mount in ordered_mounts:
        storage = mount.storage
        mount_label = str(mount.path)
        has_grants = "grants" in storage.capabilities() or isinstance(storage, SupportsGrants)
        if not has_grants:
            findings.append((mount_label, f"{mount_label}: no grant enforcement"))
            continue
        if not isinstance(storage, SupportsOpenPostures):
            findings.append((mount_label, f"{mount_label}: grants storage is unverified (no SupportsOpenPostures)"))
            continue
        try:
            posture_rows = await storage.open_postures()
        except Exception as exc:
            msg = f"failed to inspect open postures on mount {mount_label}: {exc}"
            raise RuntimeError(msg) from exc
        rebased = sorted((str(rel_prefix.with_mount(mount.path)), level) for rel_prefix, level in posture_rows)
        if rebased:
            entries = ", ".join(f"{prefix}={level}" for prefix, level in rebased)
            findings.append((mount_label, entries))

    current_topology = [(mount.path, id(mount.storage)) for mount in fs.mounts()]
    if current_topology != initial_topology:
        msg = "mount topology changed while inspecting open postures"
        raise RuntimeError(msg)

    if not findings:
        return

    findings.sort(key=lambda item: item[0])
    if not allow_open:
        details = "; ".join(f"{binding} ({detail})" for binding, detail in findings)
        msg = f"refusing to serve anonymously writable mount(s): {details}; pass allow_open=True to override"
        raise ValueError(msg)

    for binding, detail in findings:
        _log.warning("serving anonymously writable mount %s (%s) because allow_open=True", binding, detail)


def _resolve_stdio_authority(authority: Authority) -> Authority:
    if authority.is_anonymous or authority.actor.kind == "service":
        return authority
    return Authority.on_behalf_of(
        authority.subjects,
        actor=MCP_DEFAULT_ACTOR,
        source_identity=authority.source_identity,
    )


# ---------------------------------------------------------------------------
# Per-request authority seam and HTTP ASGI bearer middleware
# ---------------------------------------------------------------------------


def _request_auth_for(ctx: ServerRequestContext[Any], *, stdio_auth: RequestAuth | None) -> RequestAuth:
    if stdio_auth is not None:
        return stdio_auth
    request = ctx.request
    if request is not None and _SCOPE_AUTH_KEY in request.scope:
        return cast("RequestAuth", request.scope[_SCOPE_AUTH_KEY])
    current = _REQUEST_AUTH.get()
    if current is not None:
        return current
    raise MCPError(-32603, "missing request authority")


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
            -32602,
            "attested members require HTTP bearer authentication",
            data={"kind": ErrorKind.invalid.value},
        )
    if req_auth.authority.is_anonymous:
        err = classified(ErrorKind.unauthenticated)
        raise MCPError(-32602, err.message, data={"kind": str(err.kind)})
    derived = authority_from_attestation(req_auth.authority, meta[ATTEST_MEMBERS_META_KEY])
    if isinstance(derived, ResultError):
        raise MCPError(-32602, derived.message, data={"kind": str(derived.kind)})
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
    """Authenticate every HTTP request before any MCP SDK handler or storage call runs."""

    def __init__(
        self,
        app: Starlette,
        *,
        token_verifier: TokenVerifier,
        allow_anonymous: bool,
        actor_for_client: Callable[[str], str] | None,
    ) -> None:
        self.inner = app
        self._app: ASGIApp = app
        self._verifier = token_verifier
        self._allow_anonymous = allow_anonymous
        self._actor_for_client = actor_for_client

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        auth_headers = [val for name, val in scope.get("headers", ()) if name.lower() == b"authorization"]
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

        scope[_SCOPE_AUTH_KEY] = req_auth
        ctx_token = _REQUEST_AUTH.set(req_auth)
        try:
            await self._app(scope, receive, send)
        finally:
            _REQUEST_AUTH.reset(ctx_token)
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
            raw_cid = _principal_id(verified["client_id"])
            if raw_cid is None:
                await _send_json_error(send, 400, _invalid_identity_payload())
                return None
            if self._actor_for_client is not None:
                try:
                    mapped = self._actor_for_client(raw_cid)
                except Exception:
                    await _send_json_error(send, 500, _internal_auth_payload())
                    return None
                mapped_id = _principal_id(mapped)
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


# ---------------------------------------------------------------------------
# Tool surface selection, shielding, and low-level MCP Server builders
# ---------------------------------------------------------------------------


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
            return await asyncio.shield(task)

    @staticmethod
    async def _await(coro: Awaitable[T]) -> T:
        return await coro

    async def drain(self) -> None:
        with anyio.CancelScope(shield=True):
            while self._tasks:
                pending = list(self._tasks)
                await asyncio.gather(*pending, return_exceptions=True)


def _clamp_list_limit_schema(tools: list[mcp_types.Tool]) -> list[mcp_types.Tool]:
    for tool in tools:
        if tool.name not in _PAGEABLE_OPS:
            continue
        props = tool.input_schema.get("properties")
        limit_schema = props.get("limit") if isinstance(props, dict) else None
        if isinstance(limit_schema, dict):
            current_max = limit_schema.get("maximum")
            limit_schema["maximum"] = min(current_max, WIRE_LIST_ROWS) if type(current_max) is int else WIRE_LIST_ROWS
    return tools


def _build_cli_server(
    fs: AsyncVirtualFileSystem,
    *,
    selection: _ToolsSelection,
    transport: Literal["stdio", "http"],
    stdio_auth: RequestAuth | None,
    budgets: WireBudgets,
    tracker: _MutationTracker,
) -> Server[Any]:
    async def on_list_tools(
        ctx: ServerRequestContext[Any],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListToolsResult:
        _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        listed = [cli_tool_definition(revision=ctx.protocol_version)] if _admits_cli(selection) else []
        return mcp_types.ListToolsResult(tools=listed, ttl_ms=0, cache_scope="private")

    async def on_call_tool(
        ctx: ServerRequestContext[Any],
        params: mcp_types.CallToolRequestParams,
    ) -> mcp_types.CallToolResult:
        req_authority = _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        if params.name != CLI_TOOL_NAME or not _admits_cli(selection):
            raise MCPError(-32602, f"Unknown tool: {params.name}")
        return await tracker.run_shielded(
            call_cli(
                fs,
                params.arguments,
                authority=req_authority,
                revision=ctx.protocol_version,
                budgets=budgets,
            )
        )

    async def on_list_resources(
        ctx: ServerRequestContext[Any],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListResourcesResult:
        _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        return list_resources()

    async def on_list_resource_templates(
        ctx: ServerRequestContext[Any],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListResourceTemplatesResult:
        _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        return list_resource_templates()

    async def on_read_resource(
        ctx: ServerRequestContext[Any],
        params: mcp_types.ReadResourceRequestParams,
    ) -> mcp_types.ReadResourceResult:
        req_authority = _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        return await read_resource(fs, params.uri, authority=req_authority)

    return Server(
        name=fs.name or "vfs",
        cache_hints=_CACHE_HINTS,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
        on_list_resources=on_list_resources,
        on_list_resource_templates=on_list_resource_templates,
        on_read_resource=on_read_resource,
    )


def _build_verbs_server(
    fs: AsyncVirtualFileSystem,
    *,
    selection: _ToolsSelection,
    transport: Literal["stdio", "http"],
    stdio_auth: RequestAuth | None,
    budgets: WireBudgets,
    tracker: _MutationTracker,
) -> Server[Any]:
    async def on_list_tools(
        ctx: ServerRequestContext[Any],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListToolsResult:
        _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        admitted = _admitted_verbs(fs, selection)
        listed = (
            _clamp_list_limit_schema(verb_tools(fs.capabilities(), revision=ctx.protocol_version, allowlist=admitted))
            if admitted
            else []
        )
        return mcp_types.ListToolsResult(tools=listed, ttl_ms=0, cache_scope="private")

    async def on_call_tool(
        ctx: ServerRequestContext[Any],
        params: mcp_types.CallToolRequestParams,
    ) -> mcp_types.CallToolResult:
        req_authority = _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        admitted = _admitted_verbs(fs, selection)
        if params.name not in admitted:
            raise MCPError(-32602, f"Unknown tool: {params.name}")
        op = params.name
        parsed = call_args(op, params.arguments)
        if isinstance(parsed, Outcome):
            return to_call_tool_result(parsed, revision=ctx.protocol_version, budgets=budgets)

        raw_columns = cast("frozenset[str] | None", parsed.get("columns"))
        projection: tuple[str, ...] | None = None
        if raw_columns is not None:
            arg_cols = params.arguments.get("columns") if isinstance(params.arguments, Mapping) else None
            projection = (
                tuple(arg_cols)
                if isinstance(arg_cols, list) and all(isinstance(col, str) for col in arg_cols)
                else tuple(sorted(raw_columns))
            )
            parsed["columns"] = fetch_columns(raw_columns)
        parsed["authority"] = req_authority
        if op == "mkedge":
            parsed["provenance"] = "agent" if req_authority.actor.kind == "service" else "user"

        pageable = False
        if op in _PAGEABLE_OPS:
            pageable = (
                op == "tree"
                or (op == "ls" and parsed.get("paths") is None)
                or (op == "glob" and parsed.get("max_count") is None)
            )
            if pageable:
                limit = parsed.get("limit")
                if limit is None or limit > WIRE_LIST_ROWS:
                    parsed["limit"] = WIRE_LIST_ROWS

        coro = getattr(fs, op)(**parsed)
        answer = await (tracker.run_shielded(coro) if op in _SHIELDED_OPS else coro)
        return to_call_tool_result(
            answer,
            revision=ctx.protocol_version,
            projection=projection,
            pageable=pageable,
            budgets=budgets,
        )

    async def on_list_resources(
        ctx: ServerRequestContext[Any],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListResourcesResult:
        _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        return list_resources()

    async def on_list_resource_templates(
        ctx: ServerRequestContext[Any],
        _params: mcp_types.PaginatedRequestParams | None,
    ) -> mcp_types.ListResourceTemplatesResult:
        _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        return list_resource_templates()

    async def on_read_resource(
        ctx: ServerRequestContext[Any],
        params: mcp_types.ReadResourceRequestParams,
    ) -> mcp_types.ReadResourceResult:
        req_authority = _effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)
        return await read_resource(fs, params.uri, authority=req_authority)

    return Server(
        name=fs.name or "vfs",
        cache_hints=_CACHE_HINTS,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
        on_list_resources=on_list_resources,
        on_list_resource_templates=on_list_resource_templates,
        on_read_resource=on_read_resource,
    )


class _SessionManagerASGI:
    """Thin ASGI adapter routing exact HTTP paths into a ``StreamableHTTPSessionManager``."""

    def __init__(self, manager: StreamableHTTPSessionManager) -> None:
        self._manager = manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._manager.handle_request(scope, receive, send)


def _security_settings_for(host: str) -> TransportSecuritySettings | None:
    if host.lower() in _LOOPBACK_HOSTS:
        return TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "[::1]", "[::1]:*"],
            allowed_origins=[
                "http://127.0.0.1",
                "http://127.0.0.1:*",
                "http://localhost",
                "http://localhost:*",
                "http://[::1]",
                "http://[::1]:*",
            ],
        )
    return None


def _build_http_app(
    fs: AsyncVirtualFileSystem,
    *,
    selection: _ToolsSelection,
    token_verifier: TokenVerifier,
    host: str,
    allow_anonymous: bool,
    actor_for_client: Callable[[str], str] | None,
    budgets: WireBudgets,
    tracker: _MutationTracker,
) -> _HTTPAuthMiddleware:
    cli_server = _build_cli_server(
        fs, selection=selection, transport="http", stdio_auth=None, budgets=budgets, tracker=tracker
    )
    verbs_server = _build_verbs_server(
        fs, selection=selection, transport="http", stdio_auth=None, budgets=budgets, tracker=tracker
    )
    security = _security_settings_for(host)
    cli_manager = StreamableHTTPSessionManager(app=cli_server, security_settings=security)
    verbs_manager = StreamableHTTPSessionManager(app=verbs_server, security_settings=security)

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
        token_verifier=token_verifier,
        allow_anonymous=allow_anonymous,
        actor_for_client=actor_for_client,
    )


async def _serve_stdio(
    fs: AsyncVirtualFileSystem,
    *,
    selection: _ToolsSelection,
    authority: Authority,
    budgets: WireBudgets,
) -> None:
    resolved = _resolve_stdio_authority(authority)
    stdio_auth = RequestAuth(authority=resolved, verified_claims=None)
    tracker = _MutationTracker()
    use_cli = (
        selection is None or selection == "cli" or (isinstance(selection, frozenset) and selection == {CLI_TOOL_NAME})
    )
    server = (
        _build_cli_server(
            fs, selection=selection, transport="stdio", stdio_auth=stdio_auth, budgets=budgets, tracker=tracker
        )
        if use_cli
        else _build_verbs_server(
            fs, selection=selection, transport="stdio", stdio_auth=stdio_auth, budgets=budgets, tracker=tracker
        )
    )
    try:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())
    finally:
        await tracker.drain()


async def _serve_http(
    fs: AsyncVirtualFileSystem,
    *,
    selection: _ToolsSelection,
    token_verifier: TokenVerifier,
    host: str,
    port: int,
    allow_anonymous: bool,
    actor_for_client: Callable[[str], str] | None,
    budgets: WireBudgets,
) -> None:
    tracker = _MutationTracker()
    asgi_app = _build_http_app(
        fs,
        selection=selection,
        token_verifier=token_verifier,
        host=host,
        allow_anonymous=allow_anonymous,
        actor_for_client=actor_for_client,
        budgets=budgets,
        tracker=tracker,
    )
    config = uvicorn.Config(asgi_app, host=host, port=port, log_level="warning", access_log=False)
    uv_server = uvicorn.Server(config)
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
        await tracker.drain()


# ---------------------------------------------------------------------------
# Public serving entry point
# ---------------------------------------------------------------------------


async def serve(
    fs: AsyncVirtualFileSystem,
    *,
    transport: Literal["stdio", "http"],
    authority: Authority | None = None,
    token_verifier: TokenVerifier | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    tools: Literal["cli", "verbs"] | Collection[str] | None = None,
    allow_open: bool = False,
    allow_anonymous: bool = False,
    actor_for_client: Callable[[str], str] | None = None,
    budgets: WireBudgets = DEFAULT_BUDGETS,
) -> None:
    """Serve *fs* over MCP on ``stdio`` or Streamable HTTP until closed or cancelled.

    Validates all settings and inspects every mounted storage for anonymously
    writable postures before binding a socket or reading stdin. Never closes
    the host-owned *fs*.

    Over HTTP, one server exposes two fixed endpoints under *token_verifier*:
    ``/mcp`` serves ``cli`` alone and ``/mcp/verbs`` serves eligible verbs
    (``AGENT_OPS & fs.capabilities()``). Both endpoints serve canonical
    ``vfs:///`` resources up to 12 MiB raw with private zero-TTL cache hints.
    Layer 1 HTTP middleware returns HTTP 401 with ``WWW-Authenticate: Bearer``
    on missing, malformed, duplicate, or rejected credentials unless
    ``allow_anonymous=True`` (which admits only an absent ``Authorization``
    header as :meth:`~vfs.authority.Authority.anonymous`). Authenticated user
    calls run under a ``service`` actor derived from ``act``, ``client_id``
    (optionally mapped through *actor_for_client*), or :data:`MCP_DEFAULT_ACTOR`.

    Direct, non-delegated edge services holding
    :data:`~vfs.authority.ATTEST_MEMBERS_SCOPE` (``vfs:attest-members``) may
    pass ``params._meta["dev.vfs/members"]`` to run a single tool or resource
    call under the attested intersection of those room members (``everyone``
    posture semantics). Omitting the key uses the caller's own authority;
    explicit ``null``, malformed lists, or requests from ineligible, anonymous,
    or ``stdio`` callers fail at Layer 2 with JSON-RPC ``-32602``
    (``vfs.invalid``, ``vfs.permission_denied``, or ``vfs.unauthenticated``).
    Writes and jobs record ``provenance="attested"`` with the service actor
    and member subjects in ``vfs_versions`` and ``vfs_jobs``. Upgrade all
    serving replicas before enabling attestation in a calling service.
    """
    selection = _validate_config(
        fs,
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
    await _check_open_postures(fs, allow_open=allow_open)

    if transport == "stdio":
        assert authority is not None
        await _serve_stdio(fs, selection=selection, authority=authority, budgets=budgets)
        return

    assert token_verifier is not None
    await _serve_http(
        fs,
        selection=selection,
        token_verifier=token_verifier,
        host=host,
        port=port,
        allow_anonymous=allow_anonymous,
        actor_for_client=actor_for_client,
        budgets=budgets,
    )
