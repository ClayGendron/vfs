# Over MCP the only authenticated name for the acting app is the token's client identifier; the act claim is better but rarely present, clientInfo is a self-reported label, and over stdio only the host can name the actor

## Sources

Each clone was clean, was fetched, and was checked out at `origin/HEAD` before it was read (EXECUTED).

| Clone | Commit | Commit date | Licence |
|---|---|---|---|
| `modelcontextprotocol` | `e1effa02221f6406a7ae04940df16801c9e16351` | 2026-12-03T09:43:05-08:00 | `LICENSE`: in transition from MIT to Apache-2.0; new specification contributions Apache-2.0, unconsented older contributions MIT, documentation CC-BY-4.0 |
| `python-sdk` | `77001c96f9507be0f4d009b83210a384a5e08bda` | 2026-11-05T11:45:39+01:00 | `LICENSE`: MIT |
| `fastmcp` | `8202f045cc455278eafc4cb5b7327ae0f939f0de` | 2026-12-05T11:29:24Z | `LICENSE`: Apache-2.0 |
| `codex` | `4a7cc49a2350e06aed1fcda8125a043bc18ed36b` | 2026-12-06T05:46:28Z | `LICENSE`: Apache-2.0 |
| `opencode` (default branch `dev`) | `4069bf12d957e3eeb0ae8fe2709ea451faedf2c2` | 2026-12-06T12:03:32Z | `LICENSE`: MIT |
| `agent-client-protocol` | `69b215b69a45d4fad91a767aefe0cd3cbda7b8bb` | 2026-12-04T10:06:52Z | `LICENSE`: Apache-2.0 |
| `claude-agent-sdk-python` | `6a1d71ee3c28fb5d01bd4a8fe5e6fdcf41ba4981` | 2026-12-04T16:22:55-08:00 | `LICENSE`: MIT; searched, held nothing on `clientInfo` |

No `typescript-sdk` and no `goose` clone exists beside the others, so the TypeScript SDK's `AuthInfo` and Goose were not read from code.

Web sources, all read 2026-12-06. Every web page was read through a fetch tool that returns a model-written digest of the page; quoted phrases from web pages are as that digest gave them and may differ in small wording from the page.

- RFC 9068, JWT profile for access tokens: https://www.rfc-editor.org/rfc/rfc9068
- RFC 8693, token exchange: https://www.rfc-editor.org/rfc/rfc8693
- RFC 7591, dynamic client registration: https://www.rfc-editor.org/rfc/rfc7591
- OAuth 2.1, draft-ietf-oauth-v2-1-17: https://datatracker.ietf.org/doc/draft-ietf-oauth-v2-1/
- Client ID Metadata Document, draft-ietf-oauth-client-id-metadata-document-03: https://datatracker.ietf.org/doc/draft-ietf-oauth-client-id-metadata-document/
- Identity assertion JWT authorization grant, draft-ietf-oauth-identity-assertion-authz-grant-06: https://datatracker.ietf.org/doc/draft-ietf-oauth-identity-assertion-authz-grant/
- WIMSE agent identity management, draft-ietf-wimse-aims-00: https://datatracker.ietf.org/doc/html/draft-ietf-wimse-aims-00
- On-behalf-of for AI agents, draft-oauth-ai-agents-on-behalf-of-user-02 (expired): https://www.ietf.org/archive/id/draft-oauth-ai-agents-on-behalf-of-user-02.html
- GitHub, enterprise audit log events: https://docs.github.com/en/enterprise-cloud@latest/admin/monitoring-activity-in-your-enterprise/reviewing-audit-logs-for-your-enterprise/audit-log-events-for-your-enterprise
- GitHub, audit events by access token: https://docs.github.com/en/enterprise-cloud@latest/admin/monitoring-activity-in-your-enterprise/reviewing-audit-logs-for-your-enterprise/identifying-audit-log-events-performed-by-an-access-token
- GitHub, app on behalf of a user: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-with-a-github-app-on-behalf-of-a-user
- GitHub, agentic audit log events: https://docs.github.com/en/copilot/reference/agentic-audit-log-events
- Google Cloud, `AuditLog` type: https://docs.cloud.google.com/logging/docs/reference/audit/auditlog/rest/Shared.Types/AuditLog
- AWS CloudTrail, `userIdentity`: https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-event-reference-user-identity.html
- Microsoft Entra, access token claims: https://learn.microsoft.com/en-us/entra/identity-platform/access-token-claims-reference
- Microsoft Entra Agent ID, token claims: https://learn.microsoft.com/entra/agent-id/agent-token-claims
- Microsoft Graph, `auditActivityInitiator`: https://learn.microsoft.com/en-us/graph/api/resources/auditactivityinitiator?view=graph-rest-1.0
- Kubernetes, authentication, user impersonation and audit event: https://kubernetes.io/docs/reference/access-authn-authz/authentication/, https://kubernetes.io/docs/reference/access-authn-authz/user-impersonation/, https://kubernetes.io/docs/reference/config-api/apiserver-audit.v1/
- Slack, Audit Logs API: https://docs.slack.dev/admins/audit-logs-api.md
- Okta, System Log search connector fields: https://help.okta.com/wf/en-us/content/Topics/Workflows/connector-reference/okta/actions/searchsystemlogs.htm
- Okta, AI agents help page: https://help.okta.com/OIE/en-us/content/topics/ai-agents/ai-agents.htm
- Anthropic, authentication for connectors: https://claude.com/docs/connectors/building/authentication.md
- OpenAI, Apps SDK authentication: https://developers.openai.com/apps-sdk/build/auth
- Community registry of `clientInfo.name` values, `mcp-client-capabilities` 0.0.14: https://cdn.jsdelivr.net/npm/mcp-client-capabilities@0.0.14/README.md and https://cdn.jsdelivr.net/npm/mcp-client-capabilities@0.0.14/dist/mcp_client_capabilities/mcp-clients.json

Blocked or skipped: `api.slack.com/admins/audit-logs` returned HTTP 403, and the `docs.slack.dev` copy was read instead. The Okta developer System Log reference page held no field definitions, so Okta fields come from the Okta Workflows connector page. RFC 9728 was not fetched; it defines where a resource names its authorization server and was not needed for client identity. Google Workspace domain-wide delegation was not read.

## Findings

### 1. What a bearer token carries about the client and the actor

F1. RFC 9068 makes both `sub` and `client_id` REQUIRED in every JWT access token (section 2.2). `client_id` is defined by reference to RFC 8693 section 4.3, which says it "carries the client identifier of the OAuth 2.0 client that requested the token". READ, RFC 9068 and RFC 8693.

F2. For a grant with no resource owner, such as client credentials, RFC 9068 section 2.2 says `sub` "SHOULD correspond to an identifier the authorization server uses to indicate the client application". So in a client-only token `sub` names the client, and `sub` and `client_id` may be equal. READ, RFC 9068.

F3. RFC 9068 gives no claim that marks a token as user-bearing or client-only. Its section 5 warns that if `sub` is a client identifier, the authorization server should stop clients from registering an arbitrary `client_id`, so that a client cannot take a user's `sub`. `azp` does not appear in RFC 9068. READ, RFC 9068. Microsoft Entra fills the gap with a vendor claim, `idtyp`, whose values are `user` and `app`. READ, Entra access token claims.

F4. RFC 8693 section 4.1 defines `act` (actor) as the means to express "that delegation has occurred". Nested `act` objects record earlier actors. Only the top-level claims and the current (outermost) actor may be used for access control; nested actors are "informational only". The actor is named by its own `sub`, with `iss` where needed for uniqueness. Section 4.4 defines `may_act`, a statement that a named party is allowed to become the actor. Section 1.1 separates delegation, where the actor keeps its own identity, from impersonation, where it takes on the subject's rights. READ, RFC 8693.

F5. An `act` claim appears only when the authorization server issues it, in practice through token exchange. The MCP authorization flow is the authorization code grant with PKCE (proof key for code exchange, a per-login secret that binds the code to the client that asked for it), which has no step that produces `act`. READ, the clone `modelcontextprotocol`, `docs/specification/2026-07-28/basic/authorization/index.mdx:143-188`; the conclusion that mainstream MCP tokens carry no `act` is INFERRED.

F6. All `client_id` values are issued or accepted by the authorization server, but the strength behind them varies. RFC 7591 section 5 says that unless a value sits in a signed software statement, the server "MUST treat all client metadata as self-asserted"; that covers `client_name`, `client_uri` and `logo_uri`. OAuth 2.1 (draft 17) section 2.2 says the client identifier "is not a secret" and "MUST NOT be used alone for client authentication". Section 7.3.1 says loopback and claimed-redirect measures "do not authenticate the client". So the `client_id` in a public client's token is the one the authorization server bound to the user's consent and the registered redirect URI, not a proof of which software holds it. READ, RFC 7591, OAuth 2.1 draft 17.

F7. RFC 7591 section 6 says client identifiers "are generally issued uniquely per registration request, even for the same instance of software". The field meant to name the software across installs is `software_id`, which "SHOULD remain the same for all instances of the client software". READ, RFC 7591.

### 2. How MCP identifies a client

F8. Revision 2026-07-28 is stateless. It removes the `initialize` handshake, and every request carries its protocol version and capabilities in `_meta`. Clients "SHOULD identify themselves on each request (`io.modelcontextprotocol/clientInfo`)". READ, the clone `modelcontextprotocol`, `docs/specification/2026-07-28/changelog.mdx:14`.

F9. In 2026-07-28 `io.modelcontextprotocol/clientInfo` is optional (`Required: No`), and clients SHOULD send it "unless specifically configured not to do so". SEP-2575 had made it required; the published revision relaxed that. READ, `docs/specification/2026-07-28/basic/index.mdx:377` and `:385`; `seps/2575-stateless-mcp.md:309-310`.

F10. The specification states plainly that `clientInfo` is not authenticated: "self-reported by the sender and are not verified by the protocol", "intended for display, logging, and debugging", and implementations "SHOULD NOT rely on them for security decisions". READ, `docs/specification/2026-07-28/basic/index.mdx:405-410`. The 2025-11-25 and 2025-06-18 lifecycle pages carry `clientInfo` (`name`, `title`, `version`, and in 2025-11-25 also `description` and `icons`) in `initialize` with no statement on trust. READ, `docs/specification/2025-11-25/basic/lifecycle.mdx:80-86`, `docs/specification/2025-06-18/basic/lifecycle.mdx:67-71`.

F11. `clientInfo` has the `Implementation` type: `name` (programmatic, used as display in past revisions), optional `title` (display), `version`, optional `description`, `websiteUrl` and icons. Nothing in it is an identifier issued by any authority. READ, `schema/2026-07-28/schema.ts:955-998`.

F12. Three registration mechanisms exist, in client priority order: pre-registered client, Client ID Metadata Document (CIMD), then dynamic client registration (DCR). READ, `docs/specification/2026-07-28/basic/authorization/client-registration.mdx:13-18`. DCR is deprecated as of 2026-07-28 in favour of CIMD. READ, `client-registration.mdx:140-151`; `changelog.mdx:93-98`. The history: 2025-06-18 said DCR SHOULD be supported, 2025-11-25 made CIMD SHOULD and DCR MAY. READ, `docs/specification/2025-06-18/basic/authorization.mdx:58`, `docs/specification/2025-11-25/basic/authorization.mdx:57`.

F13. Under CIMD the `client_id` is an HTTPS URL whose document the authorization server fetches and checks; the document's `client_id` must equal the URL. CIMD identifiers are "portable across authorization servers". READ, `client-registration.mdx:38-41`, `:205-208`. CIMD draft 03 section 10.6 says the server SHOULD show the `client_id` hostname to the user, and section 10.10 says a malicious client can use display properties "to impersonate a more well-known client". With no `token_endpoint_auth_method`, the client is public (`none`); with `private_key_jwt` it authenticates with a signed assertion. READ, CIMD draft 03. MCP adds that CIMD "cannot prevent `localhost` URL impersonation by themselves". READ, `docs/specification/2026-07-28/basic/authorization/security-considerations.mdx:95`.

F14. The MCP server is an OAuth resource server. It MUST validate tokens and their audience, and MUST NOT accept or pass on other tokens. READ, `docs/specification/2026-07-28/basic/authorization/index.mdx:49-50`, `:303-317`. The specification says nothing on which token claims a server reads to learn the client; the server sees `client_id` only because the token (RFC 9068) or its introspection response carries it. The presence in introspection rests on RFC 7662 and is INFERRED from memory.

F15. The specification names two client postures: "Clients acting on behalf of a user" and "Clients acting on their own behalf (`client_credentials` clients)". READ, `docs/specification/2026-07-28/basic/authorization/index.mdx:403-404`. The client-credentials extension says the client proves "its identity directly to the authorization server" and, in its JWT assertion, `sub` is the client ID. READ, `docs/extensions/auth/oauth-client-credentials.mdx:18-20`, `:55`.

F16. Enterprise-managed authorization (SEP-990, Final) has the client exchange the user's enterprise identity assertion for an ID-JAG (identity assertion JWT authorization grant) through RFC 8693 token exchange, then trade the ID-JAG for an access token. The server uses the ID-JAG's subject "as the primary stable identifier for the user". READ, `docs/extensions/auth/enterprise-managed-authorization.mdx:115-121`, `:141`. The IETF draft (revision 06) lists `client_id` in the ID-JAG as the client "that will" act for the resource owner, and an OPTIONAL `act` claim that "identifies the actor that is acting on behalf of the subject"; it defines no processing rules for actor tokens. READ, draft-ietf-oauth-identity-assertion-authz-grant-06.

F17. No SEP in the clone defines an agent identity, an on-behalf-of extension, or `act` handling. The only pointer is SEP-1046, which defers the contents of client JWT assertions to WIMSE (Workload Identity in Multi-System Environments, an IETF working group) drafts. EXECUTED (search of `seps/`, `docs/specification/`, `docs/extensions/` for `may_act`, `act claim`, `agent identity`, `wimse`, `on-behalf-of`); READ, `seps/1046-support-oauth-client-credentials-flow-in-authoriza.md:40`.

F18. Over stdio, implementations "SHOULD NOT follow this specification, and instead retrieve credentials from the environment". The same sentence stands in 2025-06-18, 2025-11-25 and 2026-07-28. READ, `docs/specification/2026-07-28/basic/authorization/index.mdx:21-22`; `docs/specification/2025-11-25/basic/authorization.mdx:20`; `docs/specification/2025-06-18/basic/authorization.mdx:20`. The stdio transport page defines no identity of the launching client. READ, `docs/specification/2026-07-28/basic/transports/stdio.mdx`.

F19. The Agent Client Protocol's MCP-over-ACP proposal states: "Self-reported MCP `clientInfo` is not an authentication identity." READ, the clone `agent-client-protocol`, `docs/rfds/mcp-over-acp.mdx:391`.

### 3. What the SDKs and servers expose

F20. The Python SDK's `AccessToken` has a required `client_id: str`, an optional `subject` (the RFC 7662/9068 `sub`, "unique only per issuer"), `scopes`, `expires_at`, `resource`, and `claims`, whose comment names `iss` and `act` as examples. READ, the clone `python-sdk`, `src/mcp/server/auth/provider.py:53-60`. So a token verifier must always produce a client identifier, while a subject may be missing.

F21. The Python SDK defines a token's principal as the triple `(client_id, issuer, subject)` and uses it to bind session ownership and request state. READ, `src/mcp/server/auth/provider.py:63-71`; `src/mcp/server/auth/middleware/bearer_auth.py:40`; `src/mcp/server/streamable_http_manager.py:272`; `src/mcp/server/request_state.py:91`. The SDK itself thus treats the client as part of who is calling.

F22. A handler reads the token through `get_access_token()`, backed by a context variable. READ, `src/mcp/server/auth/middleware/auth_context.py:13-20`. It reads `clientInfo` through `session.client_params`, which is `None` when no client info was supplied. READ, `src/mcp/server/session.py:65-67`. On 2026-07-28 requests the SDK builds that value from each request's `_meta`, and a mis-shaped value "degrades to not-supplied". READ, `src/mcp/server/connection.py:272-292`.

F23. FastMCP's `AccessToken` extends the SDK's with all JWT claims and an `original_client_id`. READ, the clone `fastmcp`, `fastmcp_slim/fastmcp/server/auth/auth.py:68-73`. Its JWT verifier takes the client identifier from `client_id`, else `azp`, else `sub`, else `"unknown"`. READ, `fastmcp_slim/fastmcp/server/auth/providers/jwt.py:572-577`.

F24. FastMCP's `Context.client_id` does not come from the token. It reads a `client_id` key from the request's `_meta`, which the client writes. READ, `fastmcp_slim/fastmcp/server/context.py:708-713`; the docs say "Get the `client_id` value from the request's metadata, if the client sent one", `docs/servers/context.mdx:365`. A tool that logs `ctx.client_id` logs a self-asserted value under a name that suggests an OAuth identifier. INFERRED.

F25. FastMCP's ID-JAG handler requires `sub` ("it identifies the end user") and requires the assertion's signed `client_id` to equal the authenticated client. READ, `fastmcp_slim/fastmcp/server/auth/identity_assertion.py:406-409`, `:425-430`.

### 4. How real systems name the actor when an app or agent acts for a person

F26. GitHub: requests made by an app for a user "will be attributed to that user"; in audit logs the user is the actor and `programmatic_access_type` reads "GitHub App user-to-server token". `oauth_application_id` appears as an additional field on many events, not all. READ, GitHub app-on-behalf-of-user page and enterprise audit events page. For Copilot agent events, `actor_is_agent` is a boolean that "will always be `true`", `user` is "The person who initiated the agentic event", and `agent_session_id` links the agent session; the actor itself is filtered as `actor:Copilot`. READ, GitHub agentic audit log events. So GitHub has two models: human as actor with the app as an annotation, and, for its own agent, the agent as actor with the human in `user`.

F27. Google Cloud: `authenticationInfo.principalEmail` is "The email address of the authenticated user (or service account on behalf of third party principal)". `oauthInfo.oauthClientId` is "The OAuth client ID of the 1P or 3P application acting on behalf of the user". `serviceAccountDelegationInfo` is the "Identity delegation history of an authenticated service account". `requestMetadata.callerSuppliedUserAgent` "is not authenticated and should be treated accordingly". READ, Google Cloud `AuditLog` type.

F28. AWS CloudTrail: `userIdentity.type` enumerates `Root`, `IAMUser`, `Role`, `FederatedUser`, `Directory`, `AWSAccount`, `AWSService`, `IdentityCenterUser`, `BuilderIdUser`, `Unknown`. The acting principal is the identity itself (for example an assumed role's ARN with `sessionContext.sessionIssuer`). `invokedBy` names the AWS service that made the request. `onBehalfOf` gives "the human user or workload on whose behalf the call was made", with `userId` and `identityStoreArn`, or `subject`, `subjectType` (`user` or `workload` in the examples) and `issuer`. `onBehalfOf` appears only for IAM Identity Center, trusted identity propagation, or the "Agent and workload identity" feature, which is in preview. READ, CloudTrail `userIdentity` page. AWS thus names the app as the principal and the human as an annotation, the opposite of GitHub.

F29. Microsoft Entra: `azp` (v2) or `appid` (v1) is "The application ID of the client using the token. The application can act as itself or on behalf of a user" and "may be used in authorization decisions". `azpacr` records how the client authenticated: `0` public, `1` secret, `2` certificate. `oid` is "the verified identity of the user or service principal". `scp` is "Only included for user tokens". READ, Entra access token claims. Entra Agent ID calls `azp`/`appid` the "Authorized party / actor" that "Enables proper client attribution in audit logs", keeps `idtyp` at `user` or `app`, and marks agents with facet claims: `xms_act_fct` describes the actor and `xms_sub_fct` the subject, value `11` = AgentIdentity, `13` = AgentIDUser. `xms_par_app_azp` names the agent's parent "blueprint", to be logged but not used for authorization. In an on-behalf-of token `oid` is the human and `azp` the agent identity. READ, Entra Agent ID token claims. The Graph audit record's `initiatedBy` has a `user` and an `app` property; the page describes each "if the resource initiating the activity is" a user or an app and does not say whether both appear together. READ, Graph `auditActivityInitiator`.

F30. Kubernetes: the audit event's `user` is "Authenticated user information" and `impersonatedUser` is "Impersonated user information"; `userAgent` "is provided by the client, and must not be trusted". Impersonation headers are `Impersonate-User`, `Impersonate-Uid`, `Impersonate-Group`, `Impersonate-Extra-*`. Kubernetes "does not have objects which represent normal user accounts", while service accounts "are users managed by the Kubernetes API". Constrained impersonation, beta since v1.36, splits permission to impersonate an identity from permission to perform given verbs while impersonating. READ, Kubernetes authentication, user impersonation and audit pages. The `system:serviceaccount:<namespace>:<name>` username form is INFERRED from memory.

F31. Slack: the actor "will always be a user on a workspace". "Audit events triggered through apps will include app which contains information about the app used to make the request", with `id`, `name`, `scopes`, `scopes_bot`, `creator` and `team`. `ua` (user agent) and `ip_address` sit in the context. READ, Slack Audit Logs API page.

F32. Okta: a System Log event has an `actor` (ID, type, alternate ID, display name) and a `client`, whose ID "For OAuth requests, this is the ID of the OAuth client making the request", plus user agent and IP. READ, Okta Workflows System Log connector page. `PublicClientApp` as an actor type for client-credentials grants appears in a third-party Elastic detection rule; READ only in search results, not on an Okta page. Okta says agent actions are recorded in System Log; READ, Okta AI agents help page. That Okta Universal Directory holds AI agents as "first-class, non-human" identities with a human owner was seen only in search snippets, not on a fetched Okta page, so it is unverified.

F33. The WIMSE agent identity draft (draft-ietf-wimse-aims-00, 15 September 2026) requires each agent to have "exactly one WIMSE identifier", carries the agent identity in the access token's `client_id` claim and the user "in the 'sub' claim", and requires audit records to include the "authenticated agent identifier" and the "delegated subject (user or system), when present". It does not mention `act`. READ, draft-ietf-wimse-aims-00. An earlier, now expired, individual draft (draft-oauth-ai-agents-on-behalf-of-user-02) kept three parties apart: `sub` the user, `azp` or `client_id` the client application, and `act.sub` the agent, which authenticates with its own actor token. READ, that draft.

### 5. What MCP clients send today

F34. Codex sends `clientInfo` name `codex-mcp-client` with title `Codex`. READ, the clone `codex`, `codex-rs/codex-mcp/src/rmcp_client.rs:1493`. For OAuth it uses CIMD when the authorization server advertises it and public-client auth; its `client_id` is `https://chatgpt.com/oauth/codex/client.json` when a shared callback is used, otherwise `https://chatgpt.com/oauth/codex/{callback_id}/client.json`, a URL that varies per login. Otherwise it falls back to DCR with `client_name` "Codex". READ, `codex-rs/rmcp-client/src/oauth_client_registration.rs:53-57`, `:88-90`, `:114`, `:118-122`.

F35. opencode sends `clientInfo` name `opencode` by default (version `"unknown"` unless set). READ, the clone `opencode`, `packages/core/src/mcp/client.ts:435`. It uses a configured static `client_id` if one is set, else CIMD with `https://opencode.ai/oauth/opencode/client.json`, else DCR with `client_name` "opencode". READ, `packages/core/src/mcp/oauth.ts:37`, `:196`, `:619-626`.

F36. Claude: claude.ai on the web, Desktop, mobile and Cowork share one OAuth client and redirect URI `https://claude.ai/api/mcp/auth_callback`; Claude Code does not use that client and identifies itself with its own CIMD, `https://claude.ai/oauth/claude-code-client-metadata`, with a loopback redirect. Claude uses CIMD only when the server advertises it and public-client auth, otherwise DCR, and "DCR causes Claude to register a new client on every fresh connection". A machine-to-machine `client_credentials` grant "isn't supported". READ, Anthropic connector authentication page.

F37. ChatGPT uses CIMD with "the stable `https://chatgpt.com/oauth/client.json`" when the authorization server meets issuer-identification rules, otherwise `https://chatgpt.com/oauth/{callback_id}/client.json`. Under DCR it registers "once per MCP server connection". It presents "an OpenAI-managed client certificate" (mutual TLS) to MCP servers. It does not support client credentials, service accounts or JWT bearer assertions. READ, OpenAI Apps SDK authentication page.

F38. A community registry of observed `clientInfo.name` values lists `claude-ai` (Claude.ai), `claude-code` (Claude Code), `ChatGPT`, `cursor-vscode` (Cursor), `goose`, `opencode`, `gemini-cli-mcp-client`, `github-copilot-developer`, and lists one product under two names three times: `Codex` and `codex-mcp-client`; `Visual Studio Code` and `Visual-Studio-Code`; `Windsurf` and `windsurf-client`. The registry says the names were partly gathered from one vendor's logs. READ, `mcp-client-capabilities` 0.0.14. The values for Claude, ChatGPT, Cursor and VS Code were not confirmed from their own code or documentation.

### 6. Kind

F39. Systems that type principals give an app acting for a person an application kind, never a user kind: AWS `AssumedRole` or `AWSService` with the human in `onBehalfOf`; Entra `idtyp` `app` for app-only tokens and the app named by `azp` in user tokens; Google an OAuth client ID beside the user, or a service account; Kubernetes a service account; Okta an OAuth client. READ, F27 to F32.

F40. "Agent" now exists as a principal marker, mostly as a facet on an application kind rather than a new top-level kind. Entra keeps `idtyp` at `user` or `app` and adds facet values `11` AgentIdentity and `13` AgentIDUser. GitHub adds the boolean `actor_is_agent`. AWS uses `subjectType` `workload` for agents and workloads, in preview. WIMSE treats an agent as a workload with a workload identifier. READ, F26, F28, F29, F33. Okta's description of agents as an identity type in its directory was seen only in search snippets.

## Across the systems of question 4

| System | Field naming the human | Field naming the app or agent | App name authenticated? | Both in every audit record? | Kind given to the app |
|---|---|---|---|---|---|
| GitHub (app for user) | `actor` (the user) | `programmatic_access_type`; `oauth_application_id` on many events | Yes, a registered app ID; `programmatic_access_type` is a type label, not a name | No: the app ID is an additional field on some events | GitHub App or OAuth app, shown as a badge on the user |
| GitHub (Copilot agent) | `user` | `actor` (Copilot), `actor_is_agent: true`, `agent_session_id` | Yes, GitHub's own agent | Yes for agentic events | Agent, as a boolean flag |
| Google Cloud | `authenticationInfo.principalEmail` (or `principalSubject`) | `oauthInfo.oauthClientId`; for impersonation the service account is `principalEmail` and the human is in `serviceAccountDelegationInfo` | Yes, an OAuth client ID; the user agent is stated to be unauthenticated | No: `oauthInfo` only when an app acts for a user | OAuth client (first or third party) or service account |
| AWS CloudTrail | `onBehalfOf` (`userId`, or `subject` with `subjectType: user`) | `userIdentity` itself (`arn`, `sessionContext.sessionIssuer`), `invokedBy` for AWS services | Yes, an ARN or service name | No: `onBehalfOf` only with Identity Center, trusted identity propagation or the preview agent feature | `AssumedRole`, `AWSService`; `subjectType: workload` for agents in preview |
| Microsoft Entra | `oid` / `sub` with `idtyp: user` | `azp` / `appid`; agent facet `xms_act_fct: 11`; parent `xms_par_app_azp` | Yes, an application ID; `azpacr` says how it authenticated | In tokens yes; in Graph directory audit `initiatedBy` the page does not say both appear together | Application or service principal; agent identity as a facet |
| Kubernetes | `impersonatedUser` (the identity acted as) | `user` (the authenticated caller) | Yes for `user`; `userAgent` "must not be trusted" | Yes when impersonation is used | Service account (or any user with the impersonate verb); this is impersonation, not delegation |
| Slack | `actor` (always a user) | `context.app` (`id`, `name`, `scopes`) | The `id` is a Slack app ID; `name` is a display string | No: `app` only when the event came through an app | App, as context; never an actor |
| Okta | `actor` | `client.id` (the OAuth client) | Yes, an OAuth client ID; `displayName` is a display string | Not verified | OAuth client app; `PublicClientApp` actor type seen only in a third-party rule |

## What follows for vfs

All of this section is INFERRED from the findings above.

Two patterns run through the systems. In one, the human is the actor and the app is an annotation (GitHub user-to-server tokens, Slack, Google `oauthInfo`, Okta `client`). In the other, the app is the principal and the human is named "on behalf of" (AWS, Entra agent tokens, the WIMSE draft). vfs has already chosen the second shape: the person is the subject and the client is the actor. Every system that names the app in a record names it by an identifier its own authority issued, and keeps display names and user-agent strings apart as untrusted text.

### The `act` claim

- Over HTTP: the token's top-level `act.sub` (with `act.iss` where present) names the actor; nested `act` entries are history only (F4).
- Over stdio: absent; there is no token (F18).
- Authenticated: yes, signed by the authorization server. Stable: as stable as the issuer makes it. Specific: the most specific of all candidates; it can name one agent rather than one product (F33's expired draft, F16).
- For: it is the one standard claim whose meaning is exactly "this party acts for `sub`" (F4), and ID-JAG reserves it (F16).
- Against: mainstream MCP flows never produce it (F5); no MCP SEP defines it (F17); the ID-JAG draft defines no processing rules for it (F16); the WIMSE agent draft uses `client_id`, not `act` (F33). Designing around it alone would leave the actor empty for every Claude, ChatGPT, Codex and opencode caller.

### `client_id` or `azp`

- Over HTTP: always available from a JWT access token (F1) and always set in the Python SDK's `AccessToken` (F20).
- Over stdio: absent.
- Authenticated: issued and signed by the authorization server, so it cannot be forged by the client at the resource server. But for public clients it proves only that the authorization server bound this identifier to the user's consent and a redirect URI, not which software holds the token (F6, F13).
- Stable and specific: depends on how the client registered. CIMD gives a stable, readable URL per product (Claude Code, opencode, ChatGPT in its stable case) (F35 to F37). DCR gives a fresh opaque value per registration, per connection for Claude and ChatGPT (F7, F36, F37). Codex and ChatGPT may also use a CIMD URL with a per-callback segment (F34, F37). Pre-registration gives a value meaningful only to that authorization server.
- For: Entra calls `azp` the "actor" and says it may be used in authorization (F29); the WIMSE agent draft puts the agent in `client_id` (F33); the Python SDK already treats `client_id` as part of the principal (F21); it is the only authenticated client name every MCP token carries.
- Against: under DCR it is opaque and churns, so a log row reads `client:8f3a…` and a policy "deny when actor is X" cannot name a product. Its meaning is local to one authorization server (F13 says only CIMD ids are portable).

### `clientInfo.name`

- Over HTTP and over stdio: present when the client sends it; optional in 2026-07-28 (F9).
- Authenticated: no. The specification says it is self-reported and SHOULD NOT drive security decisions (F10); the ACP proposal says the same (F19).
- Stable: no. One product appears under two names in three cases (F38), and Codex's own code sends `codex-mcp-client` while the registry also lists `Codex` (F34, F38).
- Specific: names a product, not an install or an agent.
- For: it is readable, and over stdio it is the only client-supplied label there is.
- Against: it is the MCP counterpart of the user-agent string that Kubernetes, Google and Okta record but mark as untrusted (F27, F30, F32). Used as the actor's identity, any process could claim to be `claude-code` and a host policy keyed on it would be bypassed by a one-line change. It fits as an annotation on the log row, never as the actor's name.

### One fixed service principal, such as `service:mcp`

- Over HTTP and over stdio: always available.
- Authenticated: it is vfs's own true statement that the call came over MCP. Stable: perfectly. Specific: not at all; every client looks the same.
- For: it is honest about what vfs knows when nothing better is available, as over stdio with no host configuration; it gives policy one stable handle ("anything over MCP").
- Against: it throws away the authenticated `client_id` the token already carries over HTTP, and it cannot tell Claude Code from a script. No system in question 4 records only the channel.

### A name supplied by the host's code

- Over HTTP: the host can map an authenticated input (`client_id`, `act`, the CIMD URL, a mutual TLS certificate as ChatGPT offers, F37) to a principal it registers, for example `service:claude-code`.
- Over stdio: the host's configuration is the only authenticated source, since the specification sends stdio to "credentials from the environment" (F18). A host that launches vfs for one known client can name that client.
- Authenticated, stable and specific: as much as the input it maps from. A mapping from `client_id` is authenticated; a mapping from `clientInfo` is not.
- For: it turns an opaque DCR identifier or a CIMD URL into a principal a person can read and a policy can name, which is what the Entra `xms_par_app_azp` and the CloudTrail `sessionIssuer` provide on those platforms.
- Against: it moves the decision into every host, and a host that maps from `clientInfo` reintroduces the unauthenticated name under an authenticated-looking principal.

### A consistent ordering the evidence supports

Over HTTP: the actor is the top-level `act` subject when the token has one; otherwise the token's `client_id` (or `azp`); a host hook may map either to a registered principal; `clientInfo` name and version are logged beside it as an unauthenticated label. Over stdio: the actor comes from host configuration, falling back to one fixed service principal; `clientInfo` is again only a label. In both, the actor's kind is an application or service kind, with "agent" as an optional marker in the way Entra and GitHub do it (F40), not a new kind of person.

### A token that names no person

A client-credentials token has `sub` equal to the client identifier (F2), and MCP calls such clients "acting on their own behalf" (F15). There is then one party, not two. RFC 8693's delegation needs a principal distinct from the actor (F4), so recording the client as both subject and actor would describe a delegation that did not happen. The evidence points to: the subject is the client, as a service-kind principal, and there is no separate actor, which is `Authority.of(client)`. That conflicts with a blanket rule that every MCP call is "on behalf of", and the ruling would need a stated exception for client-only tokens. Detecting such a token is not standard (F3): signals are `sub` equal to `client_id`, the absence of a delegated scope claim, a grant-type hint in introspection, or a vendor claim such as Entra `idtyp: app`. Because RFC 9068 lets a client's `sub` share a value space with users (F3), vfs principals must carry their kind, so that a client's `sub` can never be read as a user's. Claude and ChatGPT do not use client credentials (F36, F37), so this case arises from pipelines and scripts using the MCP client-credentials extension.

## Not checked

- The MCP TypeScript SDK's `AuthInfo` type; no clone exists.
- Goose, Cursor, VS Code and Claude Desktop source; their `clientInfo` names come only from the community registry, and their OAuth registration (DCR, CIMD or fixed id) was not read, except Claude's hosted apps from Anthropic's page.
- Whether Claude, ChatGPT or any authorization server puts `act` in tokens sent to MCP servers in practice.
- RFC 7662 introspection fields, read from memory only; RFC 9728 not fetched.
- Google Workspace domain-wide delegation and its audit fields.
- Okta's System Log `actor.type` enumeration and how Okta records an AI agent acting for a person; only secondary sources were found.
- Whether the Microsoft Graph directory audit record can carry both `user` and `app` in one `initiatedBy`.
- GitHub field definitions for `oauth_application_id` and `programmatic_access_type` values beyond the one quoted, since the long audit events page was read only in part.
- The full text of the ID-JAG draft's actor delegation section (9.10) and its AI agent use case (A.4), which the fetch did not reach.

## One line

Over MCP the token's `client_id` is the only authenticated name every call carries for the acting app, `act` is better but almost never present, `clientInfo` is a self-reported label to log and never to trust, and over stdio only the host can name the actor.
