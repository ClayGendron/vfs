# 02: The Python SDK 2.3.0: what it gives a server, and what it leaves to the host

Asked: what release 2.3.0 of the official MCP Python SDK (`mcp` on PyPI, pinning `mcp-types==2.3.0`) gives a server built on its low-level `Server`, and what the host must write itself. Read on 2026-12-08: the 2.3.0 wheels, installed in a scratch environment outside the checkout (Python 3.13.18, 28 distributions); the `python-sdk` clone, whose default branch (`77001c9`, 2026-11-05) is ahead of the release (tag `v2.3.0` is `2118f14`, 2026-10-02; its `src/mcp` is identical to the wheel; 23 source files differ on `main`), so code is cited from the wheel and docs from the tag; `fastmcp` (`789e5b8`, Apache-2.0, now `PrefectHQ/fastmcp`), auth and serving only. Release notes and open issues were reached only as fetched summaries: those claims are labelled SUMMARY, a READ of the summary and not of the page. Nine scripts ran; a bare `x.out` is an output in `experiments/02-python-sdk/outputs/`. Paths starting `mcp/` or `mcp_types/` are in the wheel, `docs/` and `tests/` are at the tag, `fastmcp/` is `fastmcp_slim/fastmcp/` in that clone.

## The answer

The SDK gives everything that is protocol: both transports, all five revisions, the JSON-RPC loop, a stateless HTTP mode, a bearer-token middleware and the RFC 9728 metadata route. A low-level server over stdio is 30 lines, and two tool lists at two paths in one process work when the host assembles the app from the SDK's parts. The SDK leaves everything that is policy. It has no anonymous allowance, and its one 401 cannot tell a missing token from a bad one. It validates no argument and no structured result, strips nothing per revision, and puts an exception's text on the wire for older clients. In the ruled shape (no session, JSON responses) it never cancels a handler over HTTP. Its DNS-rebinding defence is off unless the host passes it. Shutdown, signals and the ASGI server are the host's.

## 1. Layout, and the surface for a library that owns its tools

- `mcp` holds client, server and shared code; `mcp_types` holds the protocol models and ships separately. `mcp.server` exports `Server`, `ServerRequestContext`, `MCPServer` and three option types. READ `mcp/server/__init__.py:1-7`.
- The low-level `Server` takes handlers as constructor keywords: `on_list_tools`, `on_call_tool` and ten more, each `async (ctx, params) -> result`. READ `mcp/server/lowlevel/server.py:308-400`. Capabilities are derived from the handlers registered (567-637). `ping` and `server/discover` are built in (458-474).
- `MCPServer` is a decorator layer over one low-level `Server`. It adds schemas generated from signatures, argument validation, exceptions turned into `isError` results, and `run(transport=...)`, which starts uvicorn. READ `mcp/server/mcpserver/server.py:212-233,437-456,1074-1150`.
- The low-level server is a documented surface: the docs send a server whose schema is "generated from a database" there. READ `docs/advanced/low-level-server.md:5-11`. `mcp.server.auth.*` is "a helper tier the lowlevel API may import directly". READ `examples/stories/oauth/README.md:66-68`. `stdio_server()` and `StreamableHTTPSessionManager` keep their v1 signatures. READ `docs/migration.md:1290`. The middleware chain (`Server.middleware`) is provisional and may change in a minor release. READ `VERSIONING.md`.
- The price: `mcp dev` and `mcp run` accept only `MCPServer`, and "there is no `server.run(transport=...)` down here". READ `docs/advanced/low-level-server.md:34,205`.

## 2. stdio

- `stdio_server()` yields a read stream and a write stream; `server.run(read, write, server.create_initialization_options())` serves them. READ `mcp/server/stdio.py:161-217`, `lowlevel/server.py:703-730`. EXECUTED `a_stdio.out`: the SDK's `Client` negotiated 2026-07-28 in `mode="auto"` and 2025-11-25 in `mode="legacy"`.
- It claims file descriptors 0 and 1: while serving, fd 1 points at stderr, so a stray `print` cannot corrupt the stream. A second `stdio_server()` in the process raises. READ `stdio.py:122,165-168`.
- One JSON object per line, flushed per message (184-207). A line that is not valid JSON gets no reply. EXECUTED; SUMMARY issue #3894.
- End of input is the one clean stop: the reader ends, in-flight handlers are cancelled, `run` returns, exit 0. EXECUTED.
- A signal is not. With stdin open, SIGTERM kills the process (exit -15) and `run` never returns, so nothing after it runs. SIGINT leaves it serving until stdin closes. EXECUTED `a_stdio.out`; SUMMARY issue #3808.

## 3. Streamable HTTP, and two addresses

An *era* is the SDK's word for a family of revisions: the handshake era (four revisions that open with `initialize`) and the modern era (2026-07-28, where every request carries its own envelope).

- `StreamableHTTPSessionManager(app, json_response, stateless, security_settings, ...)` owns the transport; `run()` is a single-use context manager that enters the server's lifespan once; `StreamableHTTPASGIApp(manager)` is the ASGI endpoint. READ `mcp/server/streamable_http_manager.py:86-174,420-427`.
- `stateless=True` builds a transport per request: no `Mcp-Session-Id`, no `initialize` needed (206-259). `json_response=True` answers one `application/json` body. EXECUTED `b_http_auth.out`, both eras.
- The manager routes on the `MCP-Protocol-Version` header alone, before it reads `stateless` (183-204). The modern era is sessionless by construction; `stateless` is a handshake-era knob. READ `docs/run/deploy.md:71-83`.
- `Server.streamable_http_app(...)` builds a whole Starlette app with one route. READ `lowlevel/server.py:732-852`.

Two tool lists in one process, EXECUTED `c_two_paths.out`:

| Shape | Result |
|---|---|
| 1. Two `Server`s, two managers, two Starlette `Route`s, one `AuthenticationMiddleware`, one lifespan entering both `manager.run()` | Works on both eras. `/mcp` lists `cli`, `/mcp/verbs` lists the verbs, each 401 names its own metadata route |
| 2. Two `streamable_http_app()` under `Mount`, no host lifespan | 500: `Task group is not initialized` |
| 2b. The documented recipe (`docs/run/asgi.md:78-87`): mounts plus a host lifespan | Serves, but the paths become `/mcp/` and `/mcp/verbs/` (`/mcp/verbs` answers 404), and the 401 names a metadata URL that answers 404 |
| 3. One `Server`, one manager, two routes, `on_list_tools` branching on `ctx.request.url.path` | Works |

- The ASGI server: uvicorn is a hard requirement of the distribution, but only `MCPServer.run_*` starts it. READ wheel `METADATA`, `mcpserver/server.py:1094,1129`. A low-level host starts its own. Another ASGI server that runs lifespan events should serve the same app. INFERRED; only uvicorn ran.
- The lifespan runs once, at startup, shared by every request. READ `docs/whats-new.md:136`.
- EXECUTED `b_http_auth.out`: a handshake-era `GET /mcp` on a stateless server answers 200 `text/event-stream` and holds it open (SUMMARY issue #3492); a modern one answers 405; `DELETE` answers 405; `POST /mcp/` answers 307.

## 4. Authorization

- `TokenVerifier` is one method: `async verify_token(token: str) -> AccessToken | None`. READ `mcp/server/auth/provider.py:124-137`.
- `AccessToken` (53-60): `token: str`, `client_id: str` and `scopes: list[str]` are required; `expires_at: int | None`, `resource: str | None`, `subject: str | None` and `claims: dict | None` default to `None`.
- `AuthSettings` needs `issuer_url`; `resource_server_url` and `required_scopes` drive the metadata route and the scope check; `validate_token_resource` left unset warns and behaves as off. READ `mcp/server/auth/settings.py:20-70`; EXECUTED.
- `BearerAuthBackend` reports "unauthenticated" for no header, another scheme, a verifier answering `None`, an expired token and a resource mismatch alike. `RequireAuthMiddleware` turns all of them into one answer. READ `mcp/server/auth/middleware/bearer_auth.py:55-80,115-165`.

EXECUTED `b_http_auth.out`, identical on both eras:

| Request | Status | Challenge |
|---|---|---|
| no header; `Basic abc`; `Bearer` alone; unknown token; expired token | 401 | `Bearer error="invalid_token", error_description="Authentication required", resource_metadata="…/.well-known/oauth-protected-resource/mcp"` |
| token without the required scope | 403 | `error="insufficient_scope"` |
| verifier raises | 500, `text/plain` | none |
| good token | 200 | |

- The SDK's own test records the collapse of the first row as a divergence from RFC 6750. READ `tests/interaction/auth/test_bearer.py:86-97`; SUMMARY issue #3769, open.
- The RFC 9728 route is `create_protected_resource_routes(resource_url, authorization_servers, scopes_supported)`, served at `/.well-known/oauth-protected-resource<path>`. READ `mcp/server/auth/routes.py:201-261`. EXECUTED: 200 without a token; the well-known path without the suffix answers 404.
- A handler reads the token through `get_access_token()`, a context variable set per HTTP request, or through `ctx.request.user.access_token`. READ `mcp/server/auth/middleware/auth_context.py:10-46`. EXECUTED `c_two_paths.out`: 200 of 200 interleaved calls (two callers, two paths, two eras) saw their own caller both ways. Over stdio there is no token. READ `docs/run/authorization.md:83-99`.
- Nothing allows an anonymous caller. Dropping `RequireAuthMiddleware` does not give one: no header, `Basic abc` and a rejected bearer token then all run the handler unauthenticated, so a failed proof is silently downgraded. EXECUTED `d_anonymous.out`. A host-written gate of about 40 lines that asks "was an `Authorization` header sent" and "did it verify" gave the ruled behaviour in the same script.
- `vfs.mcp.auth.PyJWTVerifier.verify_token` answers a claims mapping or a `ResultError`. READ `src/vfs/mcp/auth.py:93-126`. An adapter to the SDK's protocol maps the error to `None` and the claims to an `AccessToken`; `client_id` must be a string even when the token has no such claim. The verifier is called on every request and the SDK caches nothing, so it is stateless-safe. READ `bearer_auth.py:55-80`.

## 5. Transport security

DNS rebinding is a web page steering a browser at a local server under a hostname the attacker controls; the defence is checking `Host` and `Origin`. `TransportSecuritySettings(enable_dns_rebinding_protection, allowed_hosts, allowed_origins)` holds it. READ `mcp/server/transport_security.py:20-39`.

EXECUTED `i_transport_security_and_revisions.out`:

| App built by | `Host: evil.example` | `Origin: http://evil.example` |
|---|---|---|
| `streamable_http_app()`, default `host="127.0.0.1"` | 421 | 403 |
| `streamable_http_app(host="0.0.0.0")` | 200 | 200 |
| `StreamableHTTPSessionManager` directly, no `security_settings` | 200 | 200 |

- The defence is armed only when no settings are passed and `host` is a loopback name; a manager given no settings checks nothing. READ `lowlevel/server.py:753-758`, `transport_security.py:46-48`, `docs/run/deploy.md:27`.
- Always on: a POST must be `application/json` (400) and at most 4 MiB (413). EXECUTED.
- Host matching is case-sensitive: `LOCALHOST:9` answers 421. EXECUTED; SUMMARY issue #3437.

## 6. Revisions

- The list is module constants: four handshake revisions and `2026-07-28`. READ `mcp_types/version.py:24-60`. There is "no version allowlist, no way to reject or disable an era". READ `docs/run/legacy-clients.md:11-15`.
- `initialize` answers the offered revision when it is a known handshake one, else `2025-11-25`. READ `mcp/server/runner.py:420-426`. EXECUTED `i_….out`: offering 2024-11-05 gets 2024-11-05; offering 1999-01-01 gets 2025-11-25.
- A handler reads `ctx.protocol_version`. READ `mcp/server/context.py:30-49`. A stateless handshake-era request with no version header reports `2025-03-26`. EXECUTED.
- Narrowing is possible only through the provisional chain: a host function appended to `server.middleware` refused 2024-11-05, `initialize` included, with code -32022. EXECUTED `i_….out`.
- Models are per era, not per revision: one shape serves all four handshake revisions. READ `mcp_types/methods.py:1-9,634-655`. EXECUTED `e_results.out`: a 2024-11-05 client is sent `outputSchema`, `title`, `annotations` and `structuredContent`, none stripped. Unknown keys are dropped.

## 7. Tool results

A handler may return a pydantic model, a dict or `None`. READ `mcp/server/context.py:132`, `runner.py:110-124`. EXECUTED `e_results.out`:

| The handler | Handshake era | 2026-07-28 |
|---|---|---|
| returns `CallToolResult` | sent | sent, with `resultType` |
| returns a dict holding only `content` | sent | -32603 "Handler returned an invalid result" |
| returns `structuredContent` that breaks its `outputSchema` | sent unchanged | sent unchanged |
| is called with arguments that break `inputSchema` | runs | runs |
| sets `is_error=True` | passed through | passed through |
| raises `RuntimeError("secret detail: …")` | HTTP 200, code 0, the message is the exception's text | HTTP 200, -32603 "Internal server error" |
| raises `MCPError(INVALID_PARAMS)` | HTTP 200, -32602 | HTTP 400, -32602 |

- The server validates neither side; only the SDK's client checks structured content. READ `docs/advanced/low-level-server.md:68-83,118`; `jsonschema` is imported only in `mcp/client/session.py:65`.
- The exception-text leak is a marked to-do. READ `mcp/shared/jsonrpc_dispatcher.py:774-777`.
- A `Tool` whose `input_schema` lacks `"type": "object"` fails `tools/list`. READ `docs/whats-new.md:133`.

## 8. Cancellation and disconnect

EXECUTED `f_cancel_disconnect_shutdown.out`, `g_stdio_cancel.out`:

| Event | stdio | HTTP, stateless, JSON responses | HTTP, other modes |
|---|---|---|---|
| `notifications/cancelled` | handler cancelled, no reply written | 202; the handler finishes and answers | stateful handshake era: cancelled, -32800 |
| the peer goes away | handler cancelled, -32000 written | the handler finishes | SSE responses: cancelled |

- The docs say the two ruled settings "switch cancellation off". READ `docs/handlers/cancellation.md:43-53`. The modern entry drops posted notifications on purpose, so one caller cannot cancel another's call. READ `mcp/server/_streamable_http_modern.py:223-255`.
- Where a cancel lands, a section under `anyio.CancelScope(shield=True)` finished first. EXECUTED both scripts. The SDK shields nothing inside a handler.

## 9. Shutdown

- The SDK does not drain. Leaving `manager.run()` cancels its task group, and stdio's end of input cancels in-flight handlers. READ `streamable_http_manager.py:168`, `jsonrpc_dispatcher.py:532-534`.
- The drain is the ASGI server's. EXECUTED `f_….out`: stopping uvicorn mid-call with `timeout_graceful_shutdown=None` let the call finish with 200; with 0.3 seconds the handler was cancelled and the client got 500.
- The SDK closes what `Server(lifespan=...)` opened. Everything the host opened is the host's to close, after the server stops. INFERRED from `lowlevel/server.py:703-730`.
- Absent by the docs' own list: `workers=`, a health route, a production settings object. READ `docs/run/deploy.md:173-180`.

## 10. Dependencies

- `mcp` requires anyio, httpx2, jsonschema, `mcp-types==2.3.0`, opentelemetry-api, pydantic, `pyjwt[crypto]`, python-multipart, sse-starlette, starlette, typing-extensions, typing-inspection and uvicorn; Python 3.10 or later. READ wheel `METADATA`.
- Beyond what `vfs-py[mcp]` installs today, `mcp` adds 18 distributions and 6.2 MiB of sources: mcp, rpds-py, anyio, jsonschema, click, httpx2, idna, httpcore2, uvicorn, starlette, attrs, opentelemetry-api, referencing, python-multipart, h11, truststore, sse-starlette, jsonschema-specifications. EXECUTED `h_weight.out`.
- There is no stdio-only subset. Importing `mcp.server.lowlevel.server` and `mcp.server.stdio` loads 587 modules in 0.7 to 0.9 seconds, among them starlette, uvicorn, httpx2 and opentelemetry. EXECUTED `h_weight.out`. Starlette is imported at the top of the low-level module. READ `lowlevel/server.py:51-54`.

## 11. What FastMCP adds for authorization

FastMCP requires `mcp>=2.3.0,<3.0.0`. READ `fastmcp_slim/pyproject.toml:87`. Described, not copied:

- Its own `RequireAuthMiddleware`, which answers a missing credential with a bare challenge and a bad one with `invalid_token`, and adds `scope=`. READ `fastmcp/server/auth/middleware.py:27-139`.
- A `JWTVerifier` with a JWKS fetch and cache, lookup by `kid`, several issuers and many algorithms; a static verifier; an RFC 7662 introspection verifier. READ `fastmcp/server/auth/providers/jwt.py:211-346`, `providers/introspection.py:45-80`.
- `RemoteAuthProvider`, which pairs a verifier with the metadata routes, and `MultiAuth`, which tries several token sources. READ `fastmcp/server/auth/auth.py:561-600,773-808`.
- Its own app, built from the SDK's session manager, with methods limited to POST and DELETE when stateless. READ `fastmcp/server/http.py:44-106,564-788`.
- No anonymous allowance, by search.

The SDK's largest dependant replaced the same gate vfs must replace, and builds from the manager, not from `streamable_http_app()`. INFERRED: the manager-level surface is the durable one.

## 12. Sharp edges on record

All SUMMARY; "reproduced" means a script here showed it.

| Issue | What | Here |
|---|---|---|
| #3769 | 401 says `invalid_token` when no token was sent | reproduced |
| #3492 | a stateless server holds a `GET` stream open | reproduced |
| #3808 | a stdio server cannot be stopped while stdin is open | reproduced |
| #3894 | stdio writes no reply to a line that fails to parse | reproduced |
| #3855 | a handler's -32602 becomes HTTP 400 on 2026-07-28 | reproduced |
| #3437 | allowed hosts compared case-sensitively | reproduced |
| #3851 | stdio latches the era on the first request; `initialize` after a failed `server/discover` is refused; a real client hit it | not run |
| #3863 | the era is chosen from the header alone; an enveloped request with a missing header is served as handshake era | not run |
| #3803 | a result over 1 MiB fails in the SDK's client over SSE | not run |

## What this means for vfs

1. **Build on the low-level `Server`, one per tool list.** It is the documented surface for a generated tool table (finding 1). vfs writes `on_list_tools` and `on_call_tool` and nothing else.
2. **stdio is `stdio_server()` plus `server.run()`.** vfs writes the stop: end of input is the only clean one, so cleanup after a signal needs vfs's own handler (2). No token exists over stdio; the caller is whatever the host passes to `serve` (4).
3. **HTTP is shape 1 of finding 3, assembled by vfs.** Two `Server`s, two managers with `stateless=True, json_response=True`, two `Route`s limited to POST, one lifespan, and uvicorn started by vfs with a stated `timeout_graceful_shutdown` (3, 9). `streamable_http_app()` and the mount recipe do not give the two ruled addresses.
4. **The SDK blocks `allow_anonymous`; vfs writes the gate.** No header: anonymous when allowed, else a 401 with a bare `Bearer resource_metadata=…`. A header that fails: 401 `invalid_token`, always, never anonymous. `BearerAuthBackend` is never used without a gate (4, 11).
5. **The smaller verifier path skips the SDK's auth middleware.** The gate calls `PyJWTVerifier`, keeps the `ResultError`, puts the claims on the request, and the handler reads `ctx.request`. That avoids `AccessToken`'s required `client_id` and the 500 on a raising verifier. `create_protected_resource_routes` is still usable alone, once per address (4). INFERRED.
6. **No session is free, and it costs cancellation.** Over HTTP neither a dropped connection nor a cancel notice stops a call, so `timeout_ms` is the only stop. Over stdio a cancel lands mid-call, so an admitted write runs shielded and bounded (8).
7. **Per-request authority is safe.** Both readers returned the right caller under interleaving (4).
8. **vfs owns the result.** Return the `CallToolResult` model, never a dict. Catch every exception inside the handler. Validate arguments. Keep `to_call_tool_result(revision=ctx.protocol_version)`, because the SDK strips nothing; a headerless request reports 2025-03-26 and gets text only (6, 7).
9. **Pass `TransportSecuritySettings` explicitly.** A manager built directly checks nothing. A loopback bind gets the loopback allowlist; another bind needs the host to name its hosts or to say the check is off (5).
10. **Serve all five revisions.** Narrowing rests on a provisional API (6).
11. **`mcp>=2.3,<2.4` replaces `mcp-types` in the extra and adds 18 distributions.** The serving module imports the SDK at its top, so it is importable only with the extra; there is no lighter stdio install (10).

## Not read or not checked

- GitHub issues and release notes: read as summaries, not as pages. The `gh` API was refused.
- RFC 6750 and RFC 9728: not read. The RFC 6750 point rests on the SDK's test and issue #3769.
- `modelcontextprotocol.io` and the SDK's hosted docs: not reached; docs were read at the tag.
- Changes on `main` after v2.3.0: not studied.
- Not exercised: Windows, Python other than 3.13, trio, an ASGI server other than uvicorn, the legacy SSE transport, stateful mode beyond one cancel probe, `event_store`, the OAuth authorization-server handlers, `MCPServer` internals, several workers, a real JWT through `PyJWTVerifier`.
- The middleware probe refused a handshake revision; refusing 2026-07-28 was not tried.

## One line

The SDK is a sound protocol engine and an unfinished gatekeeper: vfs takes its `Server`, session manager, stdio transport and metadata route, and writes its own gate, challenge, argument checks, per-revision shaping, error wrapping, host checks and shutdown.
