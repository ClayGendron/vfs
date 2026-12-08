# Study 03: servers that act for many callers

Asked: how MCP servers over shared data name the caller of each request, and what a multi-caller server needs beyond a verified token. Read on 2026-12-08, in shallow clones at the commits in `refresh.log`: `github-mcp-server`, `genai-toolbox`, `supabase-mcp`, `postgres-mcp`, `servers` (the `filesystem` server), `workers-oauth-provider`, `mcp-server-cloudflare`, `agentgateway`, `mcp-gateway`, and the 2026-07-28 authorization and security pages in `modelcontextprotocol`. RFC 8693, RFC 9068 and RFC 9728 were read as text from GitHub mirrors (`michaelrsweet/moauth/specs/`, `django-oauth/django-oauth-toolkit/rfcs/`). Three JWT libraries were read at their default branches on `raw.githubusercontent.com`. One probe ran against the vfs tree (`experiments/03-actor-and-leeway/`). Incident reports and identity-provider claim tables were reached only as web-search summaries: those claims are labelled SEARCH, a kind of READ in which the page itself was not opened. Paths start with the clone's name.

## The answer

No server read here has rights of its own per caller. Each one either forwards the caller's own upstream token and lets the upstream judge (GitHub, Supabase, Cloudflare), or runs every caller as one static database role or directory list (Toolbox, postgres-mcp, filesystem). The ones built for many callers share four habits: a fresh, stateless server per request; a 401 that points at RFC 9728 metadata; several signing keys accepted at once; and the person and the client kept as two separate fields. Beyond a verified token a multi-caller server needs: an actor rule that works on the tokens real providers issue, a key set that rotates without a restart, nothing cached across callers, a record of who called what, and a request size cap. Rate limits, token exchange and per-tool policy sit in a gateway in every project that has them.

## 1. How the caller is decided, and what happens with no credentials

| Server | Caller of a request | One process, many callers | No credentials |
|---|---|---|---|
| GitHub, stdio | A static token from the environment, a GitHub App, or an OAuth login. READ `github-mcp-server/cmd/github-mcp-server/main.go:70` | No | Refuses to start. READ same line |
| GitHub, HTTP | The `Authorization` header of each request, classified by prefix (`ghp_`, `gho_`, `ghu_`, `ghs_`), not verified locally, and sent on to the GitHub API, which judges. READ `pkg/utils/token.go:24-74`, `pkg/http/middleware/token.go:13-47` | Yes. A new MCP server is built for every request, stateless. READ `pkg/http/handler.go:203-267` | 401 with `WWW-Authenticate: Bearer resource_metadata=…`; a malformed header gets 400. READ `middleware/token.go:26-36,51-56` |
| Toolbox | With an `mcpEnabled` auth service: a bearer the server verifies, a JWT against the issuer's JWKS or an opaque token by introspection. READ `genai-toolbox/internal/auth/generic/generic.go:282-299`. The database still sees one user from the source file. READ `docs/en/integrations/postgres/source.md:48-49` | Yes | 401 with the same challenge when MCP auth is on; served when no auth service is configured. READ `internal/server/server.go:822-875` |
| Supabase | stdio: a static token. READ `supabase-mcp/packages/mcp-server-supabase/src/cli.ts:107-137`. The HTTP handler library has no authentication; the deployer adds it. READ `SECURITY.md:98-104` | Only if the deployer builds a handler per request. READ `README.md:117-121` | Served by the library; the hosted server uses OAuth and is not in the repository. READ `README.md:22` |
| postgres-mcp | The role in one connection URI. The network transports have no authentication. READ `postgres-mcp/README.md:252-253,299-300` | Yes, all as one role | Served; a warning is logged at start when the bind is not loopback. READ `src/postgres_mcp/network_exposure.py:23-35` |
| filesystem | Nobody: directories from the command line are the whole rule. Over HTTP each request gets a fresh server. READ `servers/src/filesystem/README.md:19,423-446` | Yes, undistinguished | Served, on loopback by default |
| Cloudflare | The library verifies the token and hands the handler `ctx.auth` (`userId`, `clientId`, `scope`, `audience`) and `ctx.props`, data stored at sign-in. READ `workers-oauth-provider/docs/resource-servers.md:19`. Tools then call Cloudflare with `props.accessToken`, a separate upstream token. READ `mcp-server-cloudflare/apps/workers-builds/src/tools/workers-builds.tools.ts:32` | Yes | A challenge pointing at RFC 9728 metadata. READ `workers-oauth-provider/README.md:65` |
| agentgateway | The gateway verifies a JWT, applies rules over `jwt.*` and `mcp.tool.name`, then passes the token on or exchanges it for a per-upstream one. READ `agentgateway/examples/mcp-authorization/README.md:22-56`, `examples/traffic-token-exchange/README.md:1-12` | Yes | Rejected when `jwtAuth` is set. READ same README, line 35 |
| Microsoft gateway | Entra bearer verified at the gateway. The inbound `Authorization` header is dropped, inbound identity headers are stripped, and `X-Mcp-UserId` and `X-Mcp-Roles` are written from the verified principal beside a shared `X-Gateway-Secret`. READ `mcp-gateway/dotnet/Microsoft.McpGateway.Service/src/HttpProxy.cs:52-91` | Yes, "independently authorized" per request. READ `README.md:30` | Anonymous in development mode only. READ `README.md:180-181` |

Person against client. Only the Cloudflare library gives the handler both as separate verified fields; after a token exchange its `clientId` names the exchanging client. READ `workers-oauth-provider/docs/advanced-configuration.md:102`. GitHub's token prefix tells an OAuth app token from a personal one, and nothing more. READ `pkg/utils/token.go:24-30`. No server read here carries an actor into its authorization.

Identity reaching SQL. Toolbox's "authenticated parameter" binds a verified claim such as `sub` to a statement parameter the model cannot supply. READ `docs/en/documentation/configuration/tools/_index.md:399-430`. It is per tool: each statement's author must write the `WHERE` clause. Its other route, `useClientOAuth`, forwards the caller's own token to the source. READ `docs/en/integrations/bigquery/source.md:79-90`.

## 2. How the tool list is scoped

- **By configuration, in every server.** GitHub takes toolsets, a tool list, an exclusion list and read-only from flags, from URL paths (`/readonly`, `/x/{toolset}`) and from `X-MCP-*` headers; the operator's flags are an upper bound that a header can only narrow. READ `pkg/http/handler.go:164-176,286-289`. Supabase takes `read_only`, `project_ref` and `features` in the URL. READ `supabase-mcp/README.md:87-95`. filesystem's `--read-only` registers only the tools annotated read-only. READ `servers/src/filesystem/README.md:43`.
- **Per caller, in two.** GitHub hides tools whose scopes a classic token lacks; for OAuth tokens it shows everything and answers a call with a scope challenge. READ `docs/scope-filtering.md:9,34-44`. agentgateway filters `tools/list` through its rules. READ `examples/mcp-authorization/README.md:59`.
- **What hiding costs.** GitHub builds an inventory and a server on every request, registers only the one tool a `tools/call` names to keep that cheap, and fetches a classic token's scopes from the GitHub API; if the fetch fails it shows every tool. READ `pkg/http/handler.go:203-240`, `pkg/context/mcp_info.go:14-18`, `docs/scope-filtering.md:80-86`. Hiding is a convenience there; the API still refuses. INFERRED.
- **A flag the client sends is not a control.** Supabase's policy says so of `read_only`: the client can omit it. READ `SECURITY.md:81-85`.

## 3. Who called what

| Project | Record |
|---|---|
| GitHub | None of its own. Calls appear in GitHub's audit log as ordinary API calls; MCP-specific logging is "not yet available". READ `docs/policies-and-governance.md:48,151-158` |
| Toolbox | OpenTelemetry metrics and spans with method, tool, toolset and error. No attribute names the caller. READ `docs/en/documentation/monitoring/telemetry/index.md:115-160,218-232` |
| Cloudflare | One event per tool call (`userId`, tool, error code) and one per request (`userId`, `clientId`, and the self-reported `clientInfo` name and version, each its own field). READ `mcp-server-cloudflare/packages/mcp-observability/src/metrics.ts:5-62` |
| vfs today | Every version row names the actor, the provenance, the edge identity and the grant revision, with its subjects in a side table. READ `src/vfs/models/rows.py:548-590`. That covers writes. No record of reads was found. INFERRED from a search of `src/vfs` |

## 4. Incidents and what fixed them

| Lesson | What happened | The fix in the source |
|---|---|---|
| Token passthrough | A server accepts a token not issued to it and forwards it. The MCP pages forbid it: a server "MUST NOT accept or transit any other tokens", and an upstream call uses a separate token. READ `modelcontextprotocol/docs/specification/2026-07-28/basic/authorization/index.mdx:301-317`, `security-considerations.mdx:116-126` | Audience validation, RFC 8707 resource indicators. A lost audit trail is listed among the risks. READ `docs/docs/2026-07-28/tutorials/security/security_best_practices.mdx:284-353` |
| Confused deputy | An OAuth proxy with one static client id skips consent for a second client. READ `security-considerations.mdx:107-114` | Per-client consent. It applies to authorization servers and proxies, which vfs is not |
| Stored content drives a privileged tool | An agent holding a key that bypasses row security read a support ticket carrying instructions, read a private table, and wrote it into the ticket. SEARCH, generalanalysis.com and simonwillison.net, July 2025 | Results wrapped in a randomly tagged "untrusted data" boundary. READ `supabase-mcp/packages/mcp-server-supabase/src/tools/util.ts:113-128`. The policy states that the model "is not a trust boundary" and that injection has no complete fix. READ `SECURITY.md:28-32,86-93` |
| The same, inside one person's rights | An issue in a public repository made an agent copy a private repository into a public pull request. SEARCH, invariantlabs.ai, May 2025 | Lockdown mode withholds public content from authors without push access, and a sanitiser strips invisible characters. The README says lockdown is "not an authorization boundary". READ `github-mcp-server/README.md:1777-1781`, `pkg/sanitize/sanitize.go:22-33`. |
| Read-only by transaction mode | A `COMMIT` inside the statement ended the read-only transaction of the reference Postgres server. SEARCH, securitylabs.datadoghq.com, August 2025. The server is archived; the repository does not say why. READ `servers/README.md:39,48` | postgres-mcp parses every statement and allows only listed node and function types, with a 30-second cap. READ `postgres-mcp/README.md:668-687`, `src/postgres_mcp/sql/safe_sql.py:125,145,1013`, `server.py:72`. |
| Leakage across callers | One customer's data reached other MCP users of a hosted server; the cause is not confirmed in the sources found. SEARCH, theregister.com and upguard.com, June 2025 | GitHub keys its access cache by a hash of the caller's token so "a decision computed under one caller's credentials is never served to another". READ `pkg/lockdown/lockdown.go:19-22,84-100`. The protocol has no sessions; a state handle must be bound to the verified user. READ `security_best_practices.mdx:522-559` |

## 5. Token claims that could name the actor

| Claim | Defined by | Meaning | Who issues it |
|---|---|---|---|
| `act` | RFC 8693 §4.1 | A JSON object, not a string; its members (`sub`, sometimes `iss`) name the party acting under delegation. Only the outer object counts for access control; nested ones are history. READ rfc8693.txt:677-754 | An authorization server after a token exchange |
| `client_id` | RFC 8693 §4.3; REQUIRED by RFC 9068 §2.2 | "the client that requested the token". READ rfc8693.txt:782-800, rfc9068.txt:182-206 | Auth0 only under its RFC 9068 profile; Keycloak only on service-account tokens. SEARCH, auth0.com and docs.camunda.io |
| `azp` | OpenID Connect Core, written for ID tokens. INFERRED: recalled, not read here | The authorized party | Entra v2 tokens, where it replaces v1's `appid`; Auth0's default profile; Keycloak user tokens. SEARCH, learn.microsoft.com, auth0.com |
| `cid`, `appid` | Vendor convention | The requesting client | Okta; Entra v1. SEARCH, developer.okta.com, learn.microsoft.com |
| `may_act` | RFC 8693 §4.4 | Who is allowed to become the actor; read by the authorization server during an exchange, not by a resource. READ rfc8693.txt:805-850 | |

Evidence on vfs's order (`act`, else `client_id`, else `service:mcp`):

- **For.** It is the order the RFCs imply: `act` exists only where delegation was recorded, and `client_id` always names the requester. vfs already reads the outer `act` object only, refuses `act` as a string, and gives the actor no rights. READ `src/vfs/authority.py:297-300,483-493`; EXECUTED `probe.out` line 4. Today `client_id` and `azp` are not read: with no `act` the subject is its own actor. EXECUTED line 3.
- **Against stopping at `client_id`.** Entra, Okta, Auth0 by default and Keycloak for user tokens do not issue `client_id`. With the ruled order their tokens all fall to `service:mcp`, and the audit cannot tell one client from another. `azp` covers three of the four. INFERRED from the table.
- **`client_id` is chosen by the client.** Under MCP's Client ID Metadata Documents it is an HTTPS URL the client hosts. READ `modelcontextprotocol/docs/specification/2026-07-28/basic/authorization/client-registration.mdx:39-41`. RFC 9068 §5 warns that a client able to pick its identifier can collide with a privileged subject. READ rfc9068.txt:444-453. An actor read from it must stay a name with no rights, and never a grantable principal.
- **Client-credentials tokens.** RFC 9068 says `sub` then names the client itself. READ rfc9068.txt:194-203. `client_id` equal to `sub` means a service acting for itself, not delegation.
- **`clientInfo` is not an actor.** The 2026-07-28 revision carries a client name and version in `_meta` on every request. READ `basic/index.mdx:377-385`. It is self-reported.
- **Agent identities.** Entra's agent tokens keep the actor in `azp` and mark agents with vendor claims; a host verifier is the place for those. SEARCH, learn.microsoft.com/entra/agent-id.

## 6. Key rotation and clock skew

| Verifier | Keys | Leeway |
|---|---|---|
| Toolbox | The issuer's JWKS, found through its OpenID configuration, fetched and cached in the background, chosen by `kid`. READ `generic.go:80-95` | None on the JWT path (the Go library's default is zero); 60 seconds on the introspection path. READ `generic.go:320,443-445` and `golang-jwt/jwt` `validator.go:37-38` |
| agentgateway | A JWK set from a file, inline or a URL; many keys by `kid`; a provider per issuer. READ `agentgateway/crates/agentgateway/src/http/jwt.rs:374-425,663-713` | Not set, so the Rust library's default of 60 seconds applies. READ `jwt.rs:462-463` and `Keats/jsonwebtoken` `src/validation.rs:126` |
| Cloudflare, enterprise assertions | JWKS cached 5 minutes; a forced refresh on an unknown `kid` at most every 30 seconds per issuer. READ `workers-oauth-provider/src/ema/constants.ts:28,41` | 60 seconds by default. READ `constants.ts:31` |
| PyJWT, the library vfs uses | `PyJWKClient`: key set cached 300 seconds, refreshed on an unknown `kid` with a 30-second cooldown, over blocking `urllib`. READ `jpadilla/pyjwt` `jwt/jwks_client.py:8,35-46,263-285` | `leeway` defaults to 0. READ `jwt/api_jwt.py:191` |
| vfs today | One RSA key, parsed once; `kid` selects nothing. READ `src/vfs/mcp/auth.py:5-9`. A token signed by a second key of the same issuer is refused. EXECUTED `probe.out` line 2 | 0 on `exp`, `nbf` and `iat`. A token whose `iat` is two seconds ahead of the server's clock is refused. EXECUTED `probe.out` line 1 |

RFC 9068 §4 expects several published keys, any of which may sign, and allows "some small leeway, usually no more than a few minutes". It also requires the header `typ` to be `at+jwt`, which vfs does not check; vfs relies on a reserved audience instead. READ rfc9068.txt:364-420, `auth.py:14-16`.

## 7. Limits

- **Request size, in the server.** GitHub caps the body at 5 MiB before anything buffers it. READ `pkg/http/middleware/body_limit.go:8-37`. Toolbox caps it at 10 MiB behind a flag. READ `genai-toolbox/internal/server/constants.go:18`.
- **Time.** postgres-mcp stops a restricted query at 30 seconds. READ `server.py:72`.
- **Rate, at the gateway or upstream.** No rate limiter was found in the GitHub or Toolbox servers; GitHub relies on its API's limits per token. READ `docs/policies-and-governance.md:46`; INFERRED from a search of both trees. agentgateway keeps a bucket per client per tool, counts only `tools/call`, holds buckets per replica and offers a remote limiter for a fleet. READ `examples/mcp-keyed-rate-limit/README.md:3-14`.

## What this means for vfs

Recommendations for `serve` over HTTP at 1,000 people and their agents on one endpoint:

1. **Read `azp` after `client_id`.** The order becomes `act.sub`, `client_id`, `azp`, `service:mcp`. `cid` and `appid` are vendor names; a host's verifier maps them. Without `azp` most enterprise tokens name no client (§5).
2. **Rule four edge cases of the actor.** `client_id` equal to `sub` is the subject acting for itself. A `client_id` that is not a lawful principal id, such as a metadata URL over 255 characters, should fall through to `service:mcp` and not refuse a verified caller; today an `act.sub` of 300 characters refuses the whole token (EXECUTED line 5). An actor from `client_id` or `azp` is of kind `service`; an `act` with no `kind` member is a `user` today (EXECUTED line 4), and no provider found issues `kind`. No grant can name such an actor (§5).
3. **Accept a key set, not one key.** Every verifier read takes several keys chosen by `kid`. One key means every rotation at the issuer is an outage until a restart. The shipped verifier should take a JWK set as data, with a reload path; `PyJWKClient` blocks, so a fetch runs off the event loop or stays the host's. Token headers `jku` and `x5u` stay unread (§6).
4. **Make leeway a parameter and rule its default.** agentgateway and Cloudflare default to 60 seconds, and Toolbox uses 60 on one path. With zero, a token minted by an issuer two seconds ahead is refused, and its client is sent back to sign in (§6).
5. **Answer 401 with `resource_metadata` and serve the RFC 9728 document.** GitHub, Toolbox and Cloudflare all do, and none is an authorization server for it. The host supplies the issuer for `authorization_servers`. A bad token is 401 even with `allow_anonymous=True` (§1).
6. **Keep identity per request; key any cache by the caller.** The multi-caller servers do both. The ruling of no session matches the 2026-07-28 text (§1, §4).
7. **Do not scope the tool list per caller.** Two fixed lists at two addresses is the pattern GitHub uses with URL paths. Rights refuse at call time; per-caller hiding costs a build per request and buys nothing where rights are per path (§2).
8. **Log one record per call: subject, actor, self-reported client, tool, outcome.** Version rows attribute writes; reads have no trail, and reads are three calls in four. A log line per call is 150,000 a day. An audit row per read would turn every read into a write (§3).
9. **Cap the request body before parsing.** 5 to 10 MiB in the two servers that have one (§7).

What row-level rights already give. Every database server read here runs all callers as one role, and the nearest thing to per-caller data is a `WHERE` clause each tool author must remember (§1). vfs judges each row against the caller's grants before dispatch (READ `00-brief.md:13`), so one shared process answers per caller, and an agent holds no more than its subject (READ `authority.py:297-299`). The Supabase incident needed a key stronger than the person being served; that key does not exist here. INFERRED. What rights do not give: the GitHub incident happened inside one person's rights. An agent for a person who can read a private file and write a shared folder can still be told, by a file someone else wrote, to copy one into the other. Rights bound the damage to what the subject may read and write. They do not prevent it. INFERRED.

What vfs should not build, because a gateway or the identity provider owns it: an authorization server, client registration or consent; token exchange (vfs reads its result, `act`); per-tool policy; rate limits and quotas; content filtering or "untrusted data" wrappers, which their own authors call best-effort (§4); and trust in forwarded identity headers. A gateway that names the caller hands vfs a token to verify.

## Not read or not checked

- The RFC Editor site and every vendor documentation site were unreachable. The RFCs were read from GitHub mirrors. OpenID Connect Core was not read; the statement about `azp` is recalled.
- The incident reports and the Entra, Okta, Auth0 and Keycloak claim tables are search summaries. Amazon Cognito and Google returned nothing.
- Supabase's hosted server and security guide are not in the repository. agentgateway's telemetry and token-exchange code and the Microsoft gateway's logging were not read. No dynamic-toolsets flag was found in GitHub's tree at this commit.
- Whether real providers set `typ: at+jwt` was not checked. No token from a live provider was decoded.

## One line

A verified token names the person; a multi-caller server also needs `azp` in the actor rule, a rotating key set with a leeway setting, per-request identity with no shared cache, a log of who called what, and a body cap, and it leaves rate limits, token exchange and content filtering to the gateway and the identity provider.
