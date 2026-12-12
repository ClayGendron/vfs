# Prior art: service-attested multi-subject authorization, provenance separation, and MCP `_meta` error seams

Compiled on 2026-12-10 for Milestone 1.7b (`Provenance="attested"` and `authority_from_attestation`). Sources are IETF OAuth 2.0 Token Exchange (RFC 8693), SPIFFE/SPIRE specifications, Kubernetes Impersonation and RBAC audit semantics, collaborative chat/room bot permission models (Slack, Matrix, Discord, Google Chat), Zanzibar/SpiceDB intersection and caveat patterns, and the official MCP Python SDK v2.3 (`py.sdk.modelcontextprotocol.io`) plus `mcp-types==2.3.0`.

## 1. Multi-subject room intersection and service-attested delegation in production systems

### OAuth 2.0 Token Exchange (RFC 8693) vs dynamic room attestation

RFC 8693 (§4.1) models single-user delegation by embedding an `act` (actor) claim inside a token minted by the authorization server for one verified `sub`. That pattern fits a one-to-one human-to-agent call because the authorization server already verified the user's subject token and issued a scoped access token naming both `sub` and `act`. It breaks down for a shared room or group chat for three reasons:

1. **No multi-subject token shape.** JWT access tokens carry one `sub` string; embedding an array of room participants inside a signed token turns a transient room roster into a reusable bearer credential valid until `exp`. When a participant joins or leaves the room between two calls, a token-embedded list either stays stale (disclosing private files to a newly joined participant) or forces an IdP round-trip per message.
2. **No cryptographic proof from absent or passive members.** In a shared channel, a bot acts on behalf of everyone who can read the channel's output, including participants who never interacted with the bot or presented a token in that turn. The room bridge is the only component that knows the room's current roster.
3. **Separating actor proof from roster data.** Keeping the bearer token strictly single-subject (the service's own direct identity with an explicit attestation scope) and carrying the current room roster as per-request metadata matches source rule 2 ("No token carries a set") and ensures the roster changes immediately between consecutive calls on the same connection.

### SPIFFE / SPIRE workload identity

SPIFFE and SPIRE prove *workload identity* via short-lived, cryptographically verifiable SVIDs (X.509 or JWT) issued after node and workload attestation. SPIFFE solves "which service process is calling" with zero static API keys, and intentionally stops before dynamic end-user or room-membership authorization. When a SPIFFE-authenticated bridge service calls a downstream resource server on behalf of a dynamic group of users, workload identity establishes only the trusted `actor` (`provenance="edge"` for the service itself); the set of users whose rights govern the request remains an assertion made by that verified workload, not by the identity provider.

### Kubernetes Impersonation (`Impersonate-User` / `Impersonate-Group`)

Kubernetes `kube-apiserver` implements explicit request-scoped identity assertion via `Impersonate-User` and `Impersonate-Group` headers gated by the RBAC `impersonate` verb:

- **Explicit admission order.** The API server authenticates the caller's own credential first, authorizes the `impersonate` privilege on that authenticated caller second, and evaluates the requested action entirely under the impersonated identity third—never combining the caller's own resource permissions with the impersonated user's permissions.
- **High-trust privilege discipline.** Kubernetes RBAC guidance classifies `impersonate` alongside `escalate` and `bind` as a tier-zero-adjacent privilege because holding it lets one service token act within the reach of any principal it is permitted to name. It must never be implied by broad data-access scopes or wildcards, and holders' tokens must be strictly inventoried and kept direct (no transitive re-impersonation).
- **Distinct audit attribution.** Kubernetes audit events record both `user` (the authenticated caller) and `impersonatedUser` (the asserted target), so security teams can distinguish direct user actions from proxy-impersonated actions in forensic queries.

vfs's design tightens two points beyond Kubernetes classic impersonation: the attesting service names **bare user subjects only** (never groups, never `system`, never `anon`, never `*`), and rights are evaluated as the **meet (intersection)** across all named subjects from vfs's own grant and membership tables rather than trusting caller-supplied group headers.

### Chat and room bot scoping (Slack, Matrix, Discord, Google Chat)

Collaborative chat platforms expose bots to channels whose membership changes dynamically as users join, leave, or are invited. Production guidance for AI agents in Slack, Matrix, Discord, and Google Chat highlights two recurring failure modes when bots access external knowledge stores:

- **Bot-account over-privilege (confused deputy).** Running file reads under the bot's own service account discloses any private document the bot has access to—even into a channel containing guests or contractors who lack access to that document.
- **Triggering-user-only delegation.** Running file reads under only the user who `@mentioned` the bot leaks that user's private files into a shared channel visible to every other member of the room.
- **Room-wide intersection (the meet).** Evaluating every read, listing, search, and write against the **intersection** of every current room participant's rights guarantees that no file is surfaced unless every person in the room is entitled to see it, and that adding a newly joined or unseen participant immediately narrows visibility to the common subset (plus mount-wide `everyone` postures).

### Zanzibar / SpiceDB intersection and runtime caveats

Google Zanzibar and AuthZed SpiceDB model composite permissions with explicit set intersection (`&`) and dynamic request-time caveat context supplied by a trusted calling application. SpiceDB's threat-model discussions emphasize two invariants that align directly with vfs:

1. **Dynamic context is data from a trusted caller, not authority over the graph.** The calling service supplies the dynamic request parameters (here, the current room member IDs), while the authorization engine computes every subject's group closure and permission intersection strictly from its own stored tuples/rows.
2. **Fail-closed intersection.** Adding an unknown subject with zero private tuples shrinks the intersection rather than being ignored or silently dropped; dropping unknown subjects would widen access on a roster typo or newly onboarded user.

## 2. Why `provenance="edge"` vs `provenance="attested"` matters for audit and incident forensics

In Kerberos (S4U2Self / S4U2Proxy) and Windows PACs—cited in `context/research/2026-09-05-permissions-lens-capabilities-and-delegation.md:134`—systems distinguish whether the KDC verified the subject's own credential or whether a trusted service asserted the subject's identity on a protocol transition. Recording that distinction in persisted audit sinks (`vfs_versions.provenance`, `vfs_jobs.caller`, and future `vfs_calls`) closes three real operational gaps:

- **Blast-radius isolation during bridge compromise or bugs.** If a room bridge service suffers a credential leak or a roster-caching bug that omits a room member, forensic queries filtering `provenance = 'attested' AND actor = '<bridge>'` identify every mutated file version and pending job attributable to that service's assertions, cleanly separated from direct IdP-signed user writes (`provenance = 'edge'`, even when delegated via `act`) and trusted host-process writes (`provenance = 'constructed'`).
- **Non-repudiation accuracy.** Labeling an attested write as `edge` would falsely claim the identity provider cryptographically signed a token proving those users authorized the call; labeling it `constructed` would falsely claim local trusted host code built the authority in-process.
- **Resume integrity across process restarts.** When a policy interrupts a room call and saves it to `vfs_jobs.caller`, preserving `provenance="attested"` through the private stored-authority rebuild door ensures the resumed write stamps `attested` in `vfs_versions` while re-judging the stored members' current rights—so a member removed from a grant before resume blocks the write, and the forensic record never downgrades or launders the proof class.

## 3. MCP `params._meta` conventions and HTTP vs JSON-RPC error mapping in MCP SDK v2.3

### `_meta` namespace and `RequestParamsMeta` in `mcp-types==2.3.0`

The MCP specification reserves `io.modelcontextprotocol/*` keys in `params._meta` and directs implementations to namespace application/extension metadata with a reverse-DNS prefix (for example `dev.vfs/members`). Inspection of `mcp_types==2.3.0` (`probes/output.md` §3) confirms:

- `RequestParamsMeta` is a `TypedDict` with `extra_items=Any` (`progress_token: NotRequired[ProgressToken]`), so arbitrary namespaced keys such as `"dev.vfs/members"` (including explicit JSON `null`) parse and round-trip verbatim into `params.meta` / `ctx.meta` on every MCP request model (`tools/call`, `tools/list`, `resources/list`, `resources/templates/list`, `resources/read`, `server/discover`, `initialize`).
- `params._meta` travels strictly outside `params.arguments` and outside tool JSON Schemas (`input_schema`), so LLM models never see or author identity metadata in tool arguments.

### Two-layer Streamable HTTP architecture in MCP SDK v2.3

Official MCP Python SDK v2.3 documentation (`py.sdk.modelcontextprotocol.io/advanced/low-level-server/`, `advanced/middleware/`, `servers/handling-errors/`) establishes a sharp boundary between HTTP middleware and MCP request handling:

1. **Layer 1 — Starlette ASGI HTTP middleware (`serve.py`, Milestone 1.4 Decision 5).** Wraps the Starlette app *before* `StreamableHTTPSessionManager` parses the HTTP body. It inspects `Authorization` headers, invokes `token_verifier.verify_token(token)` once, calls `authority_from_token(claims, default_actor=...)`, emits HTTP `401` (`WWW-Authenticate: Bearer`, `vfs.unauthenticated`), HTTP `400` (`vfs.invalid`), or HTTP `500`, and stores `RequestAuth(authority, verified_claims)` in a request-local `ContextVar`.
2. **Layer 2 — MCP `Server` request handlers (`_effective_authority`, Milestone 1.4 Decision 12).** Runs *after* `StreamableHTTPSessionManager` parses the JSON-RPC envelope and constructs `ctx: ServerRequestContext` with `ctx.meta: RequestParamsMeta | None`. Inside a `Server` handler (`on_list_tools`, `on_call_tool`, `on_list_resources`, `on_list_resource_templates`, `on_read_resource`), raising `MCPError(ErrorData(code=..., message=..., data=...))` terminates the JSON-RPC request with a protocol-level JSON-RPC error object (never a `CallToolResult(is_error=True)` handed to the model, and never a raw HTTP `403`/`400` status code). Over Streamable HTTP, `MCPError` rides in the JSON-RPC error response body; over stdio, it rides on the JSON-RPC stdio stream.

### Why `_meta["dev.vfs/members"]` refusals belong in Layer 2 (`MCPError`) rather than Layer 1 (HTTP middleware)

- **Avoids buffering and re-parsing multi-megabyte HTTP bodies in ASGI middleware.** Parsing `params._meta` inside ASGI middleware would require reading, buffering, and replaying `receive()` for every `POST` (including multi-MiB `write` payloads) and duplicating JSON-RPC 2.0 parsing (including legacy `2025-03-26` batch arrays, malformed JSON, `GET` SSE streams, and `DELETE` requests).
- **Preserves Milestone 1.4's exact extension seam.** Milestone 1.4 Decision 12 specifically exposes `_effective_authority(ctx: ServerRequestContext, req_auth: RequestAuth, *, transport: Literal["stdio", "http"]) -> Authority` so Milestone 1.7b requires zero changes to `authority_from_token` and zero changes to the HTTP bearer middleware.
- **Handles `allow_anonymous=True` on HTTP cleanly.** When `allow_anonymous=False` (default), an absent `Authorization` header is already rejected at Layer 1 with HTTP `401` (`WWW-Authenticate: Bearer`, `vfs.unauthenticated`). When `allow_anonymous=True`, an absent `Authorization` header passes Layer 1 as `RequestAuth(authority=Authority.anonymous(), verified_claims=None)`; if that request carries `params._meta["dev.vfs/members"]`, Layer 2 detects `req_auth.authority.is_anonymous` and refuses it with `MCPError(-32602, "Unauthenticated", data={"kind": "vfs.unauthenticated"})` rather than falling back to anonymous or misclassifying it as `permission_denied`.
- **Uniform JSON-RPC error contract across HTTP and stdio.** Using standard JSON-RPC `INVALID_PARAMS` (`-32602`) with `data={"kind": err.kind.value}` avoids colliding with MCP's own `-320xx` server-error codes (`-32000`, `-32001`, `-32020`, `-32021`, `-32022`, `-32042`) and lets clients dispatch directly on `data.kind` (`"vfs.unauthenticated"`, `"vfs.permission_denied"`, `"vfs.budget_exhausted.authority"`, `"vfs.invalid"`), matching MCP 2026-07-28's `-32602` precedent for invalid or disallowed `_meta` fields.
