# 01: The protocol as it stands

Asked: what the Model Context Protocol specification requires of a server on each transport, per revision, on 2026-12-08. Read: the clone `/home/user/modelcontextprotocol` at commit `8ac6f19` (2026-12-08). In revision 2026-07-28: the base protocol, versioning, both transports, the message patterns, discovery, tools, caching, pagination and three authorization pages in full; the normative lines of resources, multi round-trip requests and elicitation; parts of `schema.ts`. Also the changelog of every revision, the 2025-11-25 lifecycle and transport pages, the security best practices page, and the working-group source of RFC 9728. Paths are relative to `docs/specification/` unless they start with `schema/`, `seps/` or `docs/`. Each claim carries its label: READ at the cited path and line, EXECUTED here, or INFERRED.

## The answer

The protocol changed shape in revision 2026-07-28, which is the current one. Before it, a client opened with an `initialize` handshake and an HTTP server could hand out a session id. Now there is no handshake, no session, no GET stream and no `ping`: every request names its own revision and capabilities, and the server answers each one alone. A server that must work with clients of both kinds answers both openings. A tools-only server is allowed, and most of the new machinery can be left out. Three duties cannot be left out over HTTP: validate `Origin`, validate the mirrored request headers, and, where tokens are used, publish a protected resource metadata document that names an authorization server.

## 1. The revisions

EXECUTED: `ls docs/specification schema` shows six directories in each: `2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`, `2026-07-28`, `draft`. The set the vfs tree assumes is confirmed.

| Revision | State | Opening |
|---|---|---|
| 2024-11-05 to 2025-11-25 | final | "legacy": `initialize` handshake (READ `2026-07-28/basic/versioning.mdx:36-37`) |
| 2026-07-28 | current (READ `docs/docs/2026-07-28/learn/versioning.mdx:27`) | "modern": per-request metadata (READ `versioning.mdx:34-35`) |
| draft | in progress | same as 2026-07-28 |

The draft differs from 2026-07-28 in two things only: a newer Client ID Metadata Document draft, and an optional `_meta` restored on five client-side types (READ `draft/changelog.mdx:9-13`). Its schema still names `2026-07-28` as latest (READ `schema/draft/schema.ts:30`).

## 2. Lifecycle and version negotiation

| Fact | Legacy (to 2025-11-25) | Modern (2026-07-28) |
|---|---|---|
| First message | `initialize` MUST be first; the server MUST answer with `protocolVersion`, `capabilities`, `serverInfo` (READ `2025-11-25/basic/lifecycle.mdx:40-47, 98-143`) | None. Every request carries `protocolVersion` and `clientCapabilities` in `_meta`; a request without them gets `-32602`, HTTP 400 (READ `2026-07-28/basic/index.mdx:374-383`) |
| Choosing the revision | The server echoes the requested version, or answers another it supports (READ `lifecycle.mdx:170-172`) | An unsupported version gets error `-32022` listing `supported` (READ `versioning.mdx:48-66`); HTTP 400 (READ `2026-07-28/basic/transports/streamable-http.mdx:263-267`) |
| `MCP-Protocol-Version` header | From 2025-06-18: sent after `initialize`; absent means assume `2025-03-26`; unsupported means 400 (READ `2025-11-25/basic/transports.mdx:265-280`) | MUST be on every POST and MUST equal the body value, else 400 with `-32020` (READ `streamable-http.mdx:252-261`) |
| Discovery | In the `initialize` result | `server/discover` MUST be implemented: `supportedVersions`, `capabilities`, optional `instructions` (READ `2026-07-28/server/discover.mdx:8-9, 94-101`) |

Modern results MUST carry `resultType` (READ `basic/index.mdx:73`) and SHOULD carry `serverInfo` in `_meta` (READ `basic/index.mdx:397-403`). A server MUST NOT rely on an earlier request for version, capabilities or identity (READ `basic/index.mdx:191-193`). If a request needs a client capability that was not declared, the answer is `-32021` (READ `basic/index.mdx:388-393`).

A server MAY speak both eras: an `initialize` request selects legacy rules, modern `_meta` selects stateless rules, on one endpoint (READ `versioning.mdx:131-133, 179-188`). A legacy client meeting a modern-only server fails with no way forward, so that server SHOULD name its versions in the error (READ `versioning.mdx:157-160, 175`).

## 3. stdio

The framing is the same in every revision. One JSON-RPC message per line, no embedded newline. The server MUST NOT write anything to `stdout` that is not a protocol message. It MAY write any logging to `stderr`, and the client SHOULD NOT read `stderr` as failure (READ `2026-07-28/basic/transports/stdio.mdx:13-19`; `2025-11-25/basic/transports.mdx:24-35`). Shutdown: the client closes `stdin`, waits, then kills. 2026-07-28 adds that the server SHOULD exit promptly on end-of-file (READ `stdio.mdx:89-104`).

Modern additions: the server MUST NOT write requests to `stdout` (READ `stdio.mdx:55`). A client that speaks both eras sends `server/discover` first and falls back to `initialize` on any unrecognized error or silence (READ `stdio.mdx:123-139`). A process is not a session (READ `basic/index.mdx:204-209`).

## 4. Streamable HTTP

| Fact | 2025-03-26 to 2025-11-25 | 2026-07-28 |
|---|---|---|
| Endpoint | One path, POST and GET (READ `2025-11-25/basic/transports.mdx:70-72`) | One path, POST. GET and DELETE SHOULD get 405 (READ `streamable-http.mdx:47-49, 689-690`) |
| Answer to a request | JSON or an event stream, the server's choice (READ `transports.mdx:101-104`) | The same (READ `streamable-http.mdx:88-91`) |
| Notification | 202, no body (READ `transports.mdx:95-97`) | The same (READ `streamable-http.mdx:82-84`) |
| Session | The server MAY assign `MCP-Session-Id` at `initialize` (READ `transports.mdx:198-200`) | Removed. Ignore the header; never mint or echo one (READ `streamable-http.mdx:691-692`) |
| Server-sent requests | MAY, on streams (READ `transports.mdx:119, 144`) | MUST NOT (READ `streamable-http.mdx:117`) |
| Resuming a stream | MAY, by event id and `Last-Event-ID` (READ `transports.mdx:169-187`) | Not supported (READ `streamable-http.mdx:157`) |
| Client disconnect | SHOULD NOT be read as cancellation (READ `transports.mdx:128-129`) | MUST be read as cancellation (READ `streamable-http.mdx:235-239`) |
| Mirrored headers | None | `Mcp-Method` on every request, `Mcp-Name` on `tools/call`; a mismatch with the body MUST get 400 and `-32020`; an unknown method gets 404 and `-32601` (READ `streamable-http.mdx:271-273, 286-293, 588-609`) |

Plain JSON is always a valid answer. A stream is needed only to send progress before the result (INFERRED, from the rows above). A legacy server that assigns no session id is stateless and conformant, because assigning one is a MAY (INFERRED, from `transports.mdx:198`).

DNS rebinding is an attack where a web page reaches a local server through a hostname that resolves to it. Every revision says the server MUST validate `Origin`. From 2025-11-25 an invalid `Origin` MUST get 403. A local server SHOULD bind to 127.0.0.1, and SHOULD authenticate (READ `streamable-http.mdx:58-65`; `2025-11-25/changelog.mdx:26`; `2024-11-05/basic/transports.mdx:55-56`). A stream SHOULD carry `X-Accel-Buffering: no` (READ `streamable-http.mdx:136-137`). The two-endpoint HTTP+SSE transport of 2024-11-05 is deprecated (READ `2026-07-28/deprecated.mdx:31`). Batching existed in 2025-03-26 alone (READ `2025-06-18/changelog.mdx:12`).

## 5. Tools

| Feature | First revision |
|---|---|
| text, image and embedded resource blocks; `isError`; `listChanged`; pagination | 2024-11-05 (READ `2024-11-05/server/tools.mdx:44-58, 195-236`) |
| audio block; `annotations` | 2025-03-26 (READ `2025-03-26/changelog.mdx:18-25`) |
| `title`, `outputSchema`, `structuredContent`, `resource_link` block | 2025-06-18 (READ `2025-06-18/changelog.mdx:14, 27, 39`) |
| name guidance, icons, argument errors as `isError` | 2025-11-25 (READ `2025-11-25/changelog.mdx:13, 15, 28`) |
| `resultType`, `ttlMs`, `cacheScope`, any JSON in `structuredContent`, `x-mcp-header` | 2026-07-28 (READ `2026-07-28/changelog.mdx:26, 35, 36, 49-50`) |

- **List.** A server with tools MUST declare `tools` and answer `tools/list`. The list MUST NOT vary per connection. It MAY vary by the authorization on the request (READ `2026-07-28/server/tools.mdx:47, 62-69`). Order SHOULD be deterministic (READ `tools.mdx:71-74`). Pagination is an opaque cursor; the server picks the page size; no `nextCursor` means the end (READ `2026-07-28/server/utilities/pagination.mdx:28-29, 99`). `listChanged` is optional (READ `schema/2026-07-28/schema.ts:866-871`).
- **Names.** SHOULD be 1 to 128 characters from `A-Z a-z 0-9 _ - .`, case-sensitive, unique in the server (READ `tools.mdx:316-321`).
- **Annotations.** `title`, `readOnlyHint` (default false), `destructiveHint` (true), `idempotentHint` (false), `openWorldHint` (true). All are hints. A client MUST treat them as untrusted unless it trusts the server (READ `schema.ts:1907-1957`; `tools.mdx:309-312`).
- **Schemas.** `inputSchema` is required, a JSON Schema with `type: "object"` at the root, 2020-12 by default (READ `schema.ts:2012`; `tools.mdx:295-301`). `outputSchema` is optional. If present, the server MUST return conforming `structuredContent` (READ `tools.mdx:519`). A tool that returns `structuredContent` SHOULD also return it as serialized JSON in a text block (READ `tools.mdx:505`).
- **Errors.** An unknown tool or a malformed request is a JSON-RPC error, `-32602`. A failure of the tool, including invalid arguments, is a result with `isError: true` (READ `tools.mdx:745-787`; `schema.ts:366, 1832-1839`). A client SHOULD show the second kind to the model and MAY show the first (READ `tools.mdx:789-790`).
- **Duties.** The server MUST validate inputs, control access, rate limit and sanitize outputs (READ `tools.mdx:794-798`).

## 6. Resources and resource templates

Only the base protocol, versioning and the message patterns are required. Every other component is a MAY, so a tools-only server is allowed (READ `2026-07-28/basic/index.mdx:17-19`). If `resources` is declared, the server MUST answer `resources/list` (READ `2026-07-28/server/resources.mdx:74-81`). A missing resource MUST get `-32602` (it was `-32002` before 2026-07-28) and never an empty `contents` (READ `resources.mdx:423-429`). URIs MUST be validated and paths sanitized (READ `resources.mdx:449-453`). `subscribe` and `listChanged` are optional (READ `resources.mdx:54-62`). A server that embeds resources in tool results SHOULD declare `resources` (READ `tools.mdx:481`).

## 7. Authorization over HTTP

Authorization is OPTIONAL. An HTTP server SHOULD follow it when it authorizes. A stdio server SHOULD NOT, and takes credentials from its environment (READ `2026-07-28/basic/authorization/index.mdx:18-22`). A custom strategy is allowed (READ `basic/index.mdx:228-229`).

History: 2024-11-05 has no authorization page. In 2025-03-26 the MCP server itself carried the authorization endpoints (READ `2025-03-26/basic/authorization.mdx:109-113`). From 2025-06-18 the server is an OAuth resource server (READ `2025-06-18/changelog.mdx:16-21`). 2025-11-25 added scope challenges and made the 401 header optional beside a well-known document (READ `2025-11-25/changelog.mdx:14, 31`).

What a resource server that issues no tokens must serve:

- **The document.** JSON, status 200 (READ RFC 9728 source, lines 558-560). `resource` is required and must be identical to the URL the client used (READ same, lines 203-208, 603-615). `authorization_servers` MUST hold at least one entry (READ `authorization/authorization-server-discovery.mdx:13-15`). `scopes_supported` is recommended (READ RFC source, lines 235-237).
- **Its location.** At least one of: `resource_metadata` in `WWW-Authenticate` on a 401, or `/.well-known/oauth-protected-resource/<endpoint path>`, or that path at the root (READ `authorization-server-discovery.mdx:39-45`).
- **401** for a missing, invalid or expired token (READ `authorization/index.mdx:309-310, 341`), SHOULD with a `scope` (READ `index.mdx:99-101`).
- **403** with `error="insufficient_scope"`, the needed `scope` and `resource_metadata`, SHOULD, with all scopes in one challenge (READ `index.mdx:354-373`).
- **Audience.** The server MUST validate that the token was issued for it, MUST NOT accept others, and MUST NOT pass a token upstream (READ `index.mdx:303-317`; `authorization/security-considerations.mdx:120-126`).
- The token is in the `Authorization` header on every request, never in the query string (READ `index.mdx:262-271`).

## 8. Cancellation, progress, timeouts, ping

- **Cancellation.** On stdio it is a `notifications/cancelled`. On modern HTTP it is the disconnect (READ `2026-07-28/basic/patterns/cancellation.mdx:35-43`). The server SHOULD stop and send nothing more, and MAY ignore it when the request is unknown, finished or cannot be cancelled (READ `cancellation.mdx:73-80`).
- **Progress.** Sent only when the request carries a `progressToken`. The server MAY send none (READ `2026-07-28/basic/patterns/progress.mdx:42, 73-74`).
- **Timeouts.** They belong to the sender, which SHOULD cancel when one fires and SHOULD keep a maximum whatever progress arrives (READ `cancellation.mdx:45-64`).
- **Ping.** A legacy receiver MUST answer promptly with an empty result (READ `2025-11-25/basic/utilities/ping.mdx:29`). 2026-07-28 removed it (READ `2026-07-28/changelog.mdx:20`).

## 9. Caching hints

Confirmed. `ttlMs` (milliseconds, at least 0) and `cacheScope` (`"public"` or `"private"`) are required on complete results of `server/discover`, `tools/list`, `prompts/list`, `resources/list`, `resources/templates/list` and `resources/read` (READ `2026-07-28/server/utilities/caching.mdx:13-21, 60`; `schema.ts:1082-1111`). They are not on `tools/call`. A private result MUST NOT be shared across authorization contexts (READ `caching.mdx:101`). Every page of one list carries the same scope (READ `caching.mdx:169`). A server MUST NOT rely on `cacheScope` for access control (READ `caching.mdx:181`). EXECUTED: a search of `schema/2025-11-25/schema.ts` for either field finds nothing: they are new in 2026-07-28.

## 10. New machinery, and what a tools-only server may ignore

- **Multi round-trip requests.** A server no longer sends requests. It answers `tools/call` with `resultType: "input_required"` and the client retries with the input (READ `2026-07-28/basic/patterns/mrtr.mdx:184-192`). A server that never asks for input ignores this.
- **Elicitation.** Asking the user through the client: by form since 2025-06-18, by URL since 2025-11-25, now carried in the round trip above (READ `2025-11-25/changelog.mdx:17`; `2026-07-28/changelog.mdx:53-60`). Ignorable.
- **Sampling with tools, roots, logging.** Deprecated in 2026-07-28. Log to `stderr` (READ `deprecated.mdx:26-28`). Ignorable.
- **Tasks.** A handle for a call that outlasts a connection. Experimental in 2025-11-25, now an extension in Beta (READ `2026-07-28/changelog.mdx:22`; `docs/extensions/overview.mdx:82`). Ignorable.
- **Extensions.** An optional `extensions` map in capabilities (READ `versioning.mdx:82-87`). Omit it.
- **`subscriptions/listen`.** The one stream for list-changed notices (READ `2026-07-28/changelog.mdx:18`). A server that declares no `listChanged` has nothing to send on it (INFERRED).
- **Server cards.** Metadata fetched before connecting. An extension in Beta, not core, with `<endpoint>/server-card` reserved (READ `docs/extensions/overview.mdx:113`; `seps/2127-mcp-server-cards.md:90`). Ignorable.

## 11. Security best practices that bind a resource server

- **Token passthrough.** MUST NOT accept a token not issued for this server (READ `docs/docs/2026-07-28/tutorials/security/security_best_practices.mdx:352-353`).
- **Confused deputy.** Concerns a server that proxies a third-party API under one static client id (READ same, `:29-35`). vfs proxies nothing, so it does not apply (INFERRED).
- **Session hijacking.** Renamed state handle hijacking: verify every request, never treat a handle as authentication, bind handles to the user from the token (READ same, `:545-559`). The legacy text: MUST NOT use sessions for authentication (READ `docs/docs/2025-11-25/tutorials/security/security_best_practices.mdx:575-576`).
- **Local servers.** SHOULD use stdio, or on HTTP require a token or a restricted socket (READ 2026-07-28 page, `:649-657`).
- **Scopes.** No omnibus scope; precise challenges (READ same, `:909-920, 979-987`).

## 12. Conversation, session, connection

The ruling is confirmed. A legacy session was "logically related interactions" between one client and one server from `initialize`, with an optional id (READ `2025-11-25/basic/transports.mdx:194-200`). The proposal that removed it records that few clients scoped a session to a conversation; one opened a session per tool call (READ `seps/2567-sessionless-mcp.md:47`). 2026-07-28 says an open connection "is not a conversation or session", and that state across requests MUST be named by an explicit identifier the client passes (READ `basic/index.mdx:200-209`). EXECUTED: a search of the 2026-07-28 schema for "conversation" or "thread" finds one prose line and no field.

## What this means for vfs

| | `serve` does | stdio | HTTP | From |
|---|---|---|---|---|
| Must | Answer `initialize` and `ping` for legacy clients, and per-request `_meta` with `server/discover` and `resultType` for modern ones | yes | yes | 2, 8 |
| Must | Write only protocol messages to `stdout`, log to `stderr`, exit on end-of-file | yes | | 3 |
| Must | Serve one POST path per tool list; answer in plain JSON; 202 for notifications | | yes | 4 |
| Must | Refuse a bad `Origin` with 403; refuse header and body mismatches with 400 | | yes | 4 |
| Must | Mint no session id; key nothing to a connection | yes | yes | 4, 12 |
| Must | Put `ttlMs` and `cacheScope` on list results, `"private"` if the list depends on the caller | yes | yes | 5, 9 |
| Must | Answer an unknown tool with `-32602`, and bad arguments or a failed verb with `isError: true` | yes | yes | 5 |
| Must | On 401 point to a metadata document holding `resource` and `authorization_servers`; check the token's audience | | yes | 7 |
| Should | Bind to 127.0.0.1 by default; take the stdio caller from the environment | yes | yes | 4, 7 |
| Should | Keep tool order stable; keep names inside the allowed characters; set the annotation hints on each verb | yes | yes | 5 |
| Should | Stop work on cancellation, reading a disconnect as one only for modern requests | yes | yes | 4, 8 |
| Should | Answer 403 `insufficient_scope` where the host maps scopes to rights | | yes | 7 |
| May omit | Resources, prompts, completions, logging, sampling, roots, elicitation, round trips, tasks, extensions, `listChanged`, the GET stream, sessions, resumption, `x-mcp-header`, server cards, `outputSchema`, HTTP+SSE, batching | yes | yes | 6, 10 |

Ruled claims the specification contradicts or complicates:

1. **Two tool lists at two addresses.** A server "MUST provide a single HTTP endpoint path" (section 4). Two paths are two servers in the protocol's terms: two resource identifiers, two metadata documents, and a token audience per path unless the host's issuer names a shared parent (INFERRED). The ruling is silent on which list stdio serves. The specification's own lever is a list that varies by authorization (section 5).
2. **A verifier and a 401.** Not enough to conform. The 401 must lead to a metadata document, so the host must supply the public URL and at least one issuer (section 7). A static key with no issuer is the "custom strategy" case: allowed, but a client cannot discover how to get a token (INFERRED).
3. **No session.** Confirmed for 2026-07-28. Legacy clients still need `initialize`; over HTTP it can be answered with no session id (section 4).
4. **`isError` only when the call failed.** Consistent, with one sharpening: invalid arguments, such as a bad `cwd`, are `isError: true`, not a protocol error (section 5). The specification is silent on exit statuses.
5. **Subject and actor from the token.** Supported: `clientInfo` is self-reported and SHOULD NOT feed a security decision (READ `basic/index.mdx:405-411`), and user identity MUST come from credentials (READ `2026-07-28/client/elicitation.mdx:480`). The specification says nothing of an `act` claim (EXECUTED: search of the authorization pages).
6. **Issues no tokens.** Consistent from 2025-06-18. A client that speaks only 2025-03-26 authorization expects endpoints vfs will not have (INFERRED).

## Not read or not checked

- RFC 8707, RFC 6750, RFC 8414, RFC 9207 and OAuth 2.1: the IETF sites are refused. RFC 9728 was read from `raw.githubusercontent.com/oauth-wg/draft-ietf-oauth-resource-metadata/main/draft-ietf-oauth-resource-metadata.xml` on 2026-12-08, the working-group source and not the published text.
- The `ext-tasks` and `ext-server-card` repositories, the client registration page, and the prompts, completion, roots and sampling pages beyond their headings.
- The 2025-03-26 and 2025-06-18 pages beyond changelogs and searched lines.
- Which revision each client and SDK speaks today: studies 02 and 05.
- One inconsistency left open: on ending a subscription the server MUST send `notifications/cancelled` (`cancellation.mdx:11-14`) or SHOULD send a result (`subscriptions.mdx:122-123`).

## One line

Since 2026-07-28 the protocol is stateless with no session at all, so `serve` answers each request alone, speaks the old handshake only for old clients, and over HTTP owes three things beyond a verified token: an `Origin` check, a header check, and a metadata document that names who issues the tokens.
