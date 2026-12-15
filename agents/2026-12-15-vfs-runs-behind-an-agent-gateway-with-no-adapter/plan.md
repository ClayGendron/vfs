# vfs runs behind an agent gateway with no adapter: the work in five parts

A plan, written on 2026-12-15 and checked against `dev` at `c279eb26`. It is not a spec, and nothing is built. It is not ruled. Part 1 is this page. Each of parts 2 to 5 is a spec in this folder, written to [the spec template](../templates/spec.md), and each reads this page first. The work comes from section 7 of [the Solo.io research memo](../2026-12-15-solo-io-prior-art/2026-12-15-solo-io-governs-the-call-between-agent-and-tool-and-vfs-judges-the-rows-behind-it.md), lessons 7.2 to 7.5. That memo and its studies sit on the branch `claude/zen-turing-k45e79`, which this branch is cut from, because the parts cite them and neither is on `dev` yet.

## The outcome wanted

A deployment puts an agent gateway in front of vfs's MCP server. The gateway might be agentgateway, kagent's egress layer, or any gateway that follows the MCP authorization spec. Four things are then true with no code written by the host.

- A standard MCP client that reaches vfs with no token is told where to get one. It finds vfs's authorization server from a document vfs serves.
- vfs verifies a token signed by an issuer whose keys rotate, by reading the issuer's published key set. No restart is needed when a key changes.
- Each of the identity shapes a gateway can send becomes one documented vfs caller. The host knows which shape to configure and what each shape means for grants.
- Each call-log row carries the trace id of the request that caused it. An operator joins the gateway's trace, the agent's turn and vfs's row on that one key.

## The one idea: vfs is the data half of a two-part system

A gateway checks the call: who is calling, which method, which tool. It never sees the arguments or the rows. vfs judges the rows: which files this caller may list, read and change. It never sees the network beyond its own edge. The research memo showed both halves from code, in sections 2 and 6.

The two halves need to agree on three things, and only three. First, who the caller is: the token and the identity inside it. Second, where a token comes from: the discovery document and the issuer's keys. Third, which call is which: the trace id. Each part of this plan builds one of those agreements. Nothing in this plan moves a gateway's job into vfs. Rate limits, LLM traffic, A2A and tool federation stay with the gateway.

Said again: the gateway decides whether the call may happen, and vfs decides what the call may touch. These four parts make the hand-off between them standard.

## What the tree holds today

Each fact was read at `c279eb26`.

- **The HTTP edge authenticates every request before any MCP handler.** `_HTTPAuthMiddleware` reads one `Authorization` header and answers 401 with `WWW-Authenticate: Bearer` and no parameters when it is missing, duplicated, malformed or rejected (`src/vfs/mcp/serve.py:621-655`). The app has two routes, `/mcp` and `/mcp/verbs` (`src/vfs/mcp/serve.py:949-950`, the `Route` lines of `_build_http_app`). No `/.well-known/` route exists.
- **The shipped verifier is offline by design.** `PyJWTVerifier` checks RS256 against one key or a static set of up to `MAX_PUBLIC_KEYS = 8`, ignores `jku` and `x5u`, and "makes no network request" (`src/vfs/mcp/auth.py:1-12`, `:63`). The key-set spec decided not to fetch JWKS in that class, and left remote fetching to "a host's `TokenVerifier` or a future spec once serving declares an async HTTP client and refresh budget" ([the key-set spec](../2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/spec.md), decision 7 and Scope). Its multi-key support is built: the docstring and `MAX_PUBLIC_KEYS` are on `dev`.
- **The verifier is a protocol.** `HttpTransport.token_verifier` takes any `TokenVerifier` (`src/vfs/mcp/serve.py:175-190`).
- **A token becomes an `Authority` in one function.** `authority_from_token` reads `sub` as the subject and, when present, an RFC 8693 `act` claim as the actor (`src/vfs/authority.py:420-433`). With no `act`, a user token's actor is a service named from its `client_id`, optionally through `actor_for_client`, or `MCP_DEFAULT_ACTOR` (`src/vfs/mcp/serve.py:671-694`).
- **A served call already binds request-scoped labels for the call log.** `on_call_tool` runs inside `client_scope(_client_label(ctx))`, a context variable that the call log reads into `vfs_calls.client` (`src/vfs/mcp/serve.py:792`, `src/vfs/call_ids.py:173-184`).
- **`vfs_calls` has no trace column.** It has `call_id`, `parent_call_id`, `session_id`, `turn_id`, `job_id`, `request_key` and `client`, among others (`src/vfs/models/kernel_rows.py:103-138`). The kernel store's format is 3, and it refuses a store of any other format (`src/vfs/models/kernel_rows.py:13-14`, `:41`). A search of `src/vfs` for `trace_id`, `traceparent` and `correlation` returned nothing (EXECUTED 2026-12-15).
- **The `mcp` extra already brings an HTTP client and the OpenTelemetry API.** In `uv.lock`, `mcp` 2.3 depends on `httpx2`, `starlette`, `uvicorn` and `opentelemetry-api` (the `[[package]] name = "mcp"` entry). vfs's core dependencies include neither.

## The five parts

Each sentence is what is true when the part is done.

| # | Part | What is true when it is done |
|---|---|---|
| 1 | [The plan](plan.md) | This page is accepted, and every shared choice is assigned to the part that rules it. |
| 2 | [Discovery](part-2-an-mcp-client-that-has-no-token-finds-the-issuer-from-the-document-vfs-serves.md) | vfs over HTTP serves an RFC 9728 protected-resource metadata document naming its resource and authorization servers, and every 401 points at it. |
| 3 | [Rotating keys](part-3-a-token-signed-by-a-rotating-key-is-verified-from-the-issuers-published-key-set.md) | A shipped verifier, opt-in, reads an issuer's JWKS over HTTPS, keeps it in a bounded cache, refreshes it on an unknown `kid` at most at a declared rate, and keeps every check `PyJWTVerifier` makes. |
| 4 | [Identity shapes](part-4-each-identity-shape-a-gateway-sends-becomes-one-documented-caller.md) | Each identity shape a gateway sends maps to one documented `Authority`, a test pins each mapping, and a how-to page shows a gateway in front of vfs end to end. |
| 5 | [Trace id](part-5-a-calls-row-carries-the-trace-id-its-request-arrived-with.md) | A call served over MCP stores the W3C trace id and parent span id it arrived with in its `vfs_calls` row, and a malformed or absent header stores nothing and fails nothing. |

## The order, and what waits on what

Parts 2, 3 and 5 are independent of each other and may be built in any order. Part 4 is built last. Its how-to page shows discovery, rotating keys and the trace id together, so it documents what parts 2, 3 and 5 built. Part 4's tests of the identity shapes do not wait on anything, and may be written first.

Each part is one pull request to `dev`, green at its end.

## What each part owns

Two parts must not decide the same thing. Each shared surface has one owner.

| Surface | Owner | Others |
|---|---|---|
| New `HttpTransport` fields and `vfs serve` flags for the resource URL and authorization servers | part 2 | part 4 documents them |
| The `WWW-Authenticate` challenge text | part 2 | none |
| A new `TokenVerifier` class, its module, its bounds and its HTTP client | part 3 | part 4 documents it |
| `vfs serve` flags that choose the verifier (static keys or JWKS URL) | part 3 | part 4 documents them |
| `authority_from_token`, `_authenticate_bearer` and the identity mapping | part 4 | none; parts 2, 3 and 5 do not change them |
| The how-to page for a gateway in front of vfs | part 4 | parts 2, 3 and 5 each update their own reference text and docstrings only |
| `vfs_calls` columns, the kernel format bump, and the request-scoped context variable for the trace | part 5 | none |

## Rules every part follows

- **No new core dependency.** Anything that needs a network client or the OpenTelemetry API lives under the `mcp` extra, which already brings them. A part that would add a package to `[project.dependencies]` says so as a departure and states why.
- **Every failure at the edge stays one refusal.** The serving edge answers every authentication failure with the same `vfs.unauthenticated` payload and no detail (`src/vfs/mcp/auth.py:23-32`). A new verifier, a new header or a new route keeps that rule. A network failure while fetching keys is an authentication failure for that request, not a 500, unless the part decides otherwise and says why.
- **Nothing a client sends is trusted for rights.** A trace id, a discovery request and a client label are recorded or answered, never read by a rights check. The `client` column's rule (not verified, never read for rights) is the precedent.
- **Bounded, and costed against the reference deployment.** Each part names what it adds per verb call, per request at the edge and per process, and the budget that bounds it. A cache has a declared maximum size; a refresh has a declared minimum interval; a header has a declared maximum length.
- **Pre-release, so no migration.** A schema change bumps the kernel format and the store refuses the old format, as it does today (AGENTS.md, "Project stage").

## Where each open choice is ruled

| Part | The choice it rules |
|---|---|
| 2 | The `resource` identifier when vfs serves two routes (`/mcp` and `/mcp/verbs`): one document for both, or one each. Whether the document is served when the host names no authorization server. Whether `scopes_supported` is published. How the path-suffixed well-known URL of RFC 9728 section 3.1 is handled. |
| 3 | The HTTP client (`httpx2` from the `mcp` extra or the standard library run off the event loop). Cache size, refresh interval, fetch timeout, response size cap. HTTPS only or not. Whether OIDC discovery (`/.well-known/openid-configuration`) is followed or only a JWKS URL is taken. Behaviour when the first fetch fails at start. Which algorithms are admitted (RS256 only, as `PyJWTVerifier`, or also ES256). |
| 4 | The supported shapes: passthrough, token exchange with `act`, and an actor-only token whose `sub` names a session. Whether a nested `act` chain is read past its first level. Whether an actor-only token needs a mapping hook like `actor_for_client`, or is documented as unsupported. Where the how-to page sits and what it is called. |
| 5 | Which columns (`trace_id` and `parent_span_id`, or `trace_id` alone). Whether stdio reads a trace context from the MCP request's `_meta`. Whether the shell's line row and the verb rows beneath it share the trace id. Whether vfs emits spans of its own (decided: not in this plan; see below). |

## Not in this plan

Each is a separate spec if taken up, named here so that no part grows into it.

- **Exporting OpenTelemetry spans from vfs.** Part 5 records the incoming trace id and emits nothing. Emitting spans is a larger choice: an exporter, a sampling rule, and a cost on every call.
- **An "explain" for a hidden row** (memo lesson 7.6).
- **Governed agent memory and a governed tool and skill catalog** (memo lesson 7.7).
- **A declarative file of mounts and grants** (memo lesson 7.8).
- **Rate limits per caller.** They stay with the gateway. The per-caller bound on shell lines is [already drafted](../2026-12-09-the-lines-of-one-router-are-bounded-per-caller-and-a-call-past-the-bound-is-refused-at-once/spec.md) and is not touched.
- **An executed experiment with agentgateway in front of vfs.** The memo names it as unsettled. It needs agentgateway built, which is not a cheap offline build. Part 4's tests use signed tokens shaped like a gateway's, not a running gateway.

## Cost at the reference deployment

The reference deployment makes about 150,000 verb calls a day, about 20 a second at peak, each over an authenticated request.

- **Part 2** adds one route. A discovery request is made once per client session, not per call; it reads no database and sends no statement. Per verb call: one longer header string on a 401 only.
- **Part 3** adds, per verb call, one dictionary lookup by `kid` and the RSA verification that happens today. Per process: one fetch at start and one per refresh, bounded by the declared minimum interval. A storm of tokens with unknown `kid` values must not become a storm of fetches; the part declares the bound.
- **Part 5** adds, per verb call, one header parse of at most 55 bytes (the W3C `traceparent` version 00 length) and two short columns on a row that is already written behind. No new statement and no new index unless the part decides one and costs it.

## Not checked

- The four parts are not written when this page is. Their decisions may move a line of this page; a moved line is changed here and noted.
- The MCP Python SDK's own helpers for protected-resource metadata were not read for this page. Part 2 reads them.
- No code was run for this page beyond the searches named.

## One line

Four small agreements (where a token comes from, how a rotating key is checked, who the caller is, and which call is which) make vfs the data half of a gateway deployment, with the gateway keeping the call and vfs keeping the rows.
