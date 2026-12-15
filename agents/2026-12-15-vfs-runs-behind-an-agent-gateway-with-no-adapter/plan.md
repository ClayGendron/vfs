# vfs runs behind an agent gateway with no adapter: the work in six parts

A plan, written on 2026-12-15 and checked against `dev` at `c279eb26`, then revised the same day after [its review](reviews/2026-12-15-plan-review.md), whose nine Medium and nine Low findings are applied (each is listed under "Revised after review"). It is not a spec, and nothing is built. It is not ruled. Part 1 is this page. Each of parts 2 to 6 is a spec in this folder, written to [the spec template](../templates/spec.md), and each reads this page first. The work comes from section 7 of [the Solo.io research memo](../2026-12-15-solo-io-prior-art/2026-12-15-solo-io-governs-the-call-between-agent-and-tool-and-vfs-judges-the-rows-behind-it.md), lessons 7.2 to 7.5. That memo and its studies sit on the branch `claude/zen-turing-k45e79`, which this branch is cut from, because the parts cite them and neither is on `dev` yet.

## The outcome wanted

A deployment puts an agent gateway in front of vfs's MCP server. The gateway might be agentgateway, kagent's egress layer, or any gateway that follows the MCP authorization spec. Four things are then true with no code written by the host, for a gateway whose tokens carry the claims part 4 documents.

- A standard MCP client that reaches vfs with no token is told where to get one. It finds vfs's authorization server from a document vfs serves.
- vfs verifies a token signed by an issuer whose keys rotate, by reading the issuer's published key set. No restart is needed when a key changes.
- Each of the identity shapes a gateway can send becomes one documented vfs caller. The host knows which shape to configure and what each shape means for grants.
- Each call-log row of a call served over MCP, whose request carried a valid W3C trace context, holds that trace id. An operator joins the gateway's trace, the agent's turn and vfs's row on that one key.

## The one idea: vfs is the data half of a two-part system

A gateway checks the call: who is calling, which method, which tool. It never sees the arguments or the rows. vfs judges the rows: which files this caller may list, read and change. It never sees the network beyond its own edge. The research memo showed both halves from code, in sections 2 and 6.

The two halves need to agree on three things, and only three. First, who the caller is: the token and the identity inside it. Second, where a token comes from: the discovery document and the issuer's keys. Third, which call is which: the trace id. Parts 2 to 5 each build one of those agreements, and part 6 shows them working together. Nothing in this plan moves a gateway's job into vfs. Rate limits, LLM traffic, A2A and tool federation stay with the gateway.

Said again: the gateway decides whether the call may happen, and vfs decides what the call may touch. These parts make the hand-off between them standard.

## What the tree holds today

Each fact was read at `c279eb26`, and the review re-checked each one (EXECUTED).

- **The HTTP edge authenticates every request before any MCP handler.** `_HTTPAuthMiddleware` wraps the whole Starlette app (`src/vfs/mcp/serve.py:947-960`). It reads one `Authorization` header and answers 401 with `WWW-Authenticate: Bearer` and no parameters when the header is missing, duplicated, malformed or rejected (`src/vfs/mcp/serve.py:621-667`; the four 401s are at `:629`, `:633`, `:638` and `:664`). The app has two routes, `/mcp` and `/mcp/verbs` (`src/vfs/mcp/serve.py:949-950`). No `/.well-known/` route exists, and a route added beside them would be refused by the middleware to a client with no token.
- **The shipped verifier is offline by design.** `PyJWTVerifier` checks RS256 against one key or a static set of up to `MAX_PUBLIC_KEYS = 8`, ignores `jku` and `x5u`, and "makes no network request" (`src/vfs/mcp/auth.py:1-12`, `:63`). The key-set spec decided not to fetch JWKS in that class, and left remote fetching to "a host's `TokenVerifier` or a future spec once serving declares an async HTTP client and refresh budget" ([the key-set spec](../2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/spec.md), decision 7 and Scope). Its multi-key support is built.
- **The verifier is a protocol, and it admits one audience.** `HttpTransport.token_verifier` takes any `TokenVerifier` (`src/vfs/mcp/serve.py:175-190`). `vfs serve` takes one `--audience` (`src/vfs/serve_options.py:128`).
- **A token becomes an `Authority` in one function.** `authority_from_token` reads `sub` as the subject and, when present, the outer object of an RFC 8693 `act` claim as the actor (`src/vfs/authority.py:420-433`, `:643-654`). With no `act`, a user token's actor is a service named from its `client_id`, optionally through `actor_for_client`, or `MCP_DEFAULT_ACTOR` (`src/vfs/mcp/serve.py:670-698`).
- **The edge splits proof failure from fault.** A verifier's refusal is a 401; a verifier that raises, or returns something that is not claims, is a 500 (`src/vfs/mcp/serve.py:658-667`).
- **A served call already binds request-scoped labels for the call log.** `on_call_tool` runs inside `client_scope(_client_label(ctx))`, a context variable that the call log reads into `vfs_calls.client` (`src/vfs/mcp/serve.py:792`, `src/vfs/call_ids.py:173-184`).
- **`vfs_calls` has no trace column.** It has `call_id`, `parent_call_id`, `session_id`, `turn_id`, `job_id`, `request_key` and `client`, among others (`src/vfs/models/kernel_rows.py:103-138`). The kernel store's format is 3, and it refuses a store of any other format (`src/vfs/models/kernel_rows.py:13-14`, `:41`). A search of `src/vfs` for `trace_id`, `traceparent` and `correlation` returned nothing (EXECUTED 2026-12-15).
- **The `mcp` extra reaches an HTTP client and the OpenTelemetry API only transitively.** The extra names `pyjwt[crypto]`, `mcp-types` and `mcp` (`pyproject.toml`, the `mcp =` line). In `uv.lock`, `mcp` 2.3 depends on `httpx2`, `starlette`, `uvicorn` and `opentelemetry-api`. vfs's core dependencies include none of them.

## Decided on `dev`, carried by each part

Each part restates these as decisions with their reasons, and departs from one only by naming the departure.

- **Part 3** carries the key-set spec's decision 3 (a key set is bounded; `MAX_PUBLIC_KEYS = 8` binds whatever reuses `PyJWTVerifier`'s key handling), decision 4 (no `jwt.PyJWKSet`, because it silently loads 1024-bit, EC, symmetric and private keys) and decision 7 (no blocking fetch, because PyJWT's `PyJWKClient` cannot be cancelled by `asyncio.wait_for`; the same holds for the standard library run in a thread).
- **Parts 2, 3 and 4** carry the verified-token spec's choice 1: one issuer serves one principal space ([the verified-token spec](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md)).
- **Part 4** carries the verified-token spec's decision 3 (only the outer `act` object is read; nested actors are history and never consulted) and decision 4 (`act.kind` defaults to `user`, and the issuer must control the claim).

## The six parts

Each sentence is what is true when the part is done.

| # | Part | What is true when it is done |
|---|---|---|
| 1 | [The plan](plan.md) | This page is accepted, and every shared choice is assigned to the part that rules it. |
| 2 | [Discovery](part-2-an-mcp-client-that-has-no-token-finds-the-issuer-from-the-document-vfs-serves.md) | vfs over HTTP serves an RFC 9728 protected-resource metadata document, without a token, naming its resource and authorization servers, and every 401 points at it. |
| 3 | [Rotating keys](part-3-a-token-signed-by-a-rotating-key-is-verified-from-the-issuers-published-key-set.md) | A shipped verifier, opt-in, reads an issuer's JWKS over HTTPS, keeps it in a bounded cache, refreshes it on an unknown `kid` at most at a declared rate, and keeps every check `PyJWTVerifier` makes except the algorithm list, which part 3 rules. |
| 4 | [Identity shapes](part-4-each-identity-shape-a-gateway-sends-becomes-one-documented-caller.md) | Each identity shape a gateway sends maps to one documented `Authority`, each mapping is pinned by a test whose token is taken from a cited line of a gateway's or framework's code, and the reference text says which shape to configure. |
| 5 | [Trace id](part-5-a-calls-row-carries-the-trace-id-its-request-arrived-with.md) | A call served over MCP stores the W3C trace id and parent span id it arrived with in its `vfs_calls` row, and a malformed, absent or oversized header stores nothing and fails nothing. |
| 6 | [The page](part-6-a-how-to-page-shows-a-gateway-in-front-of-vfs-end-to-end.md) | A how-to page shows a gateway in front of vfs end to end: the issuer, discovery, rotating keys, the identity shape and the trace id. |

## The order, and what waits on what

Parts 2, 3, 4 and 5 may be built in any order, with one bound: part 2's `resource` value equals the audience the verifier admits, so a second resource (one per route) waits on a verifier that admits two audiences, which part 3 rules. Part 6 is built last, because its page documents what parts 2 to 5 built.

Each part is one pull request to `dev`, green at its end.

## What each part owns

Two parts must not decide the same thing. Each shared surface has one owner.

| Surface | Owner | Others |
|---|---|---|
| New `HttpTransport` fields and `vfs serve` flags for the resource URL and authorization servers, and whether the resource URL and `--audience` are one setting or two | part 2 | part 6 documents them |
| The `WWW-Authenticate` challenge at every 401 the edge sends (`serve.py:629`, `:633`, `:638`, `:664`), built by one helper | part 2 | part 4 calls the helper and does not change its text |
| The order of `_HTTPAuthMiddleware.__call__`: which requests are authenticated, and where a header is read | part 2 | part 5 reads its header after authentication without reordering it |
| A new `TokenVerifier` class, its module, its bounds, its HTTP client, and its answer when a fetch fails | part 3 | part 6 documents it |
| `vfs serve` flags that choose the verifier (static keys or JWKS URL) | part 3 | part 6 documents them |
| `authority_from_token` and the identity mapping inside `_authenticate_bearer` (`serve.py:670-698`) | part 4 | parts 2, 3 and 5 do not change them |
| The reference text on identity (docstrings, and the actor-derivation section of `documentation/how-to/expose-over-mcp.md`) | part 4 | part 6 links it |
| The end-to-end how-to page | part 6 | parts 2 to 5 update their own reference text and docstrings only |
| `vfs_calls` columns, the kernel format bump, and the request-scoped context variable for the trace | part 5 | none |

## Rules every part follows

- **No new core dependency.** Anything that needs a network client or the OpenTelemetry API lives under the `mcp` extra. A part that imports a package the `mcp` extra reaches only transitively names it in that extra, with its version bounds. A part that would add a package to `[project.dependencies]` says so as a departure and states why.
- **A refusal carries no detail.** The serving edge answers every authentication failure with the same `vfs.unauthenticated` payload and no detail (`src/vfs/mcp/auth.py:23-32`). A new verifier, header or route keeps that rule.
- **A network failure while fetching keys never passes a token.** Whether it answers 401 or a 5xx is ruled by part 3, with the client behaviour each causes. A 401 with `WWW-Authenticate` tells a spec-following MCP client to discard its token and reauthorize, so an issuer outage answered with 401 would send every client back through authorization at once; the edge's split of proof failure (401) from fault (500) is the precedent.
- **One route is served without a token, and it is matched exactly.** A route served without a token is matched by its exact path, before the `Authorization` header is read. It answers `GET` only, reads no database, and is the only such route. No exemption is matched on a suffix of a path, the counterexample the research memo names (lesson 7.10).
- **Nothing these parts add that a client sends is read by a rights check.** A trace id, a discovery request and a client label are recorded or answered, never read for rights. The `client` column's rule (not verified, never read for rights) is the precedent. Attested room members, which a trusted service sends in `_meta`, are a separate, existing path and are not touched.
- **Bounded, and costed against the reference deployment.** Each part names what it adds per verb call, per request at the edge, per process and per row standing, and the budget that bounds it. A cache has a declared maximum size; a refresh has a declared minimum interval; a header has a declared maximum length; a call that waits has a declared maximum wait.
- **Pre-release, so no migration.** A schema change bumps the kernel format and the store refuses the old format, as it does today (AGENTS.md, "Project stage").

## Where each open choice is ruled

| Part | The choice it rules |
|---|---|
| 2 | The `resource` value, which equals the audience every verifier is configured with; whether it and `--audience` are one setting or two. Whether one document serves both routes (`/mcp` and `/mcp/verbs`); a second resource needs a verifier that admits two audiences. Whether the document is served when the host names no authorization server. Whether `scopes_supported` is published. How the path-suffixed well-known URL of RFC 9728 section 3.1 is handled. |
| 3 | The HTTP client, weighed against key-set decision 7. Cache size, refresh interval, fetch timeout, response size cap, and whether a fetched key set has its own bound. HTTPS only or not. Whether OIDC discovery (`/.well-known/openid-configuration`) is followed or only a JWKS URL is taken. Behaviour when the first fetch fails at start, and when a refresh fails while the cached set is still usable. Whether a fetch failure answers 401 or a 5xx. Which algorithms are admitted. Whether a verifier admits two audiences. |
| 4 | Which shapes are supported: passthrough, token exchange with `act`, an actor-only token whose `sub` names a session, client credentials, and a `client_id` token with no `act`. Whether an actor-only token needs a mapping hook like `actor_for_client`, or is documented as unsupported. What `kind` an agent named in `act` gets from an issuer that emits no `kind` claim. Whether a deployment with two issuers is supported. The nested `act` chain stays unread past its first level (verified-token decision 3); part 4 documents it and reopens it only as a named departure. |
| 5 | Which columns (`trace_id` and `parent_span_id`, or `trace_id` alone). Whether the token's `jti` is stored beside or instead of the trace id. Whether stdio reads a trace context from the MCP request's `_meta`. Whether the shell's line row and the verb rows beneath it share the trace id. Whether a lookup by trace id is served by an index. |
| 6 | Whether the page is a new how-to or a section of `expose-over-mcp.md`, with `take-vfs-to-production.md` in view, and what it is called. |

## Not in this plan

Each is a separate spec if taken up, named here so that no part grows into it.

- **Exporting OpenTelemetry spans from vfs.** Part 5 records the incoming trace id and emits nothing. Emitting spans is a larger choice: an exporter, a sampling rule, and a cost on every call.
- **An "explain" for a hidden row** (memo lesson 7.6).
- **Governed agent memory and a governed tool and skill catalog** (memo lesson 7.7).
- **A declarative file of mounts and grants** (memo lesson 7.8).
- **Rate limits per caller.** They stay with the gateway. The per-caller bound on shell lines is [already drafted](../2026-12-09-the-lines-of-one-router-are-bounded-per-caller-and-a-library-programs-own-loop-draws-on-a-budget/spec.md) and is not touched.
- **An executed experiment with agentgateway in front of vfs.** The memo names it as unsettled. It needs agentgateway built, which is not a cheap offline build. Part 4's tests use tokens taken from cited lines of agentgateway's and kagent's code, not a running gateway, and the outcome is narrowed to gateways whose tokens carry the claims part 4 documents.

## Cost at the reference deployment

The reference deployment makes about 150,000 verb calls a day, about 20 a second at peak, each over an authenticated request.

- **Part 2** adds one route. A discovery request is made about once per client session, not per call; it reads no database and sends no statement. Per verb call: one exact path comparison before the header is read, and one longer header string on a 401 only.
- **Part 3** adds, per verb call, one dictionary lookup by `kid` and the RSA verification that happens today. Per process: one fetch at start and one per refresh, bounded by the declared minimum interval. A storm of tokens with unknown `kid` values must not become a storm of fetches; the part declares the bound. A call that triggers a refresh waits at most the declared fetch timeout, concurrent calls share one fetch, and the part declares both and whether a call waits at all or is answered from the old set: at 20 calls a second, a five-second wait would hold about 100 calls.
- **Part 4** adds nothing per verb call unless it adds a mapping hook; a hook is one host function call per authenticated request, as `actor_for_client` is (`serve.py:681-683`).
- **Part 5** adds, per verb call, one header parse of at most 55 bytes (the W3C `traceparent` version 00 length) and two short columns on a row that is already written behind. Per row standing: about 55 million rows a year (the call-log plan) times the new columns' bytes, roughly 2.6 GB a year at 48 bytes a row before any index. Whether a lookup by trace id is served by an index (costed per flush) or left to an operator's scan (documented as such) is part 5's choice.
- **Part 6** adds no code.

## Revised after review

Each finding of [the plan review](reviews/2026-12-15-plan-review.md) and how it was applied.

- M1: the `WWW-Authenticate` challenge has one owner, part 2, through one helper; part 4 owns only the identity mapping inside `_authenticate_bearer`.
- M2: a rule and an ownership row now say the discovery route is matched exactly, before the header is read, and that part 2 owns the middleware's order.
- M3: part 2's `resource` and the verifier's audience are stated as one value, and the order section names the one bound between parts 2 and 3.
- M4: the nested `act` chain is no longer listed as open.
- M5: "Decided on `dev`, carried by each part" lists the settled decisions, and part 3's outcome excepts the algorithm list.
- M6: the plan no longer decides that a key-fetch failure is a 401; part 3 rules it.
- M7: the cost section names the wait on a key fetch and the rows standing for part 5.
- M8: the outcome is narrowed to gateways whose tokens carry the claims part 4 documents, and part 4's fixtures come from cited lines.
- M9: part 4 is split; the end-to-end page is part 6, built last.
- L1 to L9: the broken link is fixed; the middleware citation reaches `:667`; the outcome's fourth bullet is narrowed; part 4 has a cost line; the client-input rule is narrowed to what these parts add; the spans entry left the choices table; the transitive-dependency rule is added; `jti` is a part 5 choice; the page's two candidate homes are part 6's choice.

## The parts as written

Parts 2 to 6 were each written to this page, reviewed by a reader that did not write them, and revised the same day; each review is in [reviews/](reviews/), and each part lists how its findings were applied. Every review ended "Not yet" before its revision. None of the parts was reviewed a second time after its revision. Two facts from the parts bear on this page.

- **kagent's actor tokens are refused.** Part 4 found that kagent signs its Actor JWT with ES256, and part 3 admits RS256 only, keeping ES256 under its choices to confirm. Until that choice is ruled the other way, the outcome holds for gateways that sign with RS256, and a kagent actor-only token is answered 401.
- **The resource URL stands in for the audience.** Part 2 makes `--resource-url` the token audience when it is given, so the one value this page names in its order section is one setting.

## Not checked

- No part was reviewed a second time after its revision.
- No code was run for this page beyond the searches named.

## One line

Four small agreements (where a token comes from, how a rotating key is checked, who the caller is, and which call is which) and one page that shows them together make vfs the data half of a gateway deployment, with the gateway keeping the call and vfs keeping the rows.
