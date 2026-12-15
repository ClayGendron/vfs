# Each identity shape a gateway sends becomes one documented caller

A draft, written on 2026-12-15. It is not reviewed, and nothing is built. It was checked against `dev` at `c279eb26`, read on the branch `vfs-behind-an-agent-gateway-specs`, whose `src/`, `tests/` and `documentation/` do not differ from `c279eb26`. It is part 4 of [the plan](plan.md) and reads that page first. It serves lesson 7.4 of [the Solo.io research memo](../2026-12-15-solo-io-prior-art/2026-12-15-solo-io-governs-the-call-between-agent-and-tool-and-vfs-judges-the-rows-behind-it.md), "Document which identity shape to send", and lesson 2 of [the kagent study](../2026-12-15-solo-io-prior-art/studies/02-kagent-and-kmcp.md). It rests on [the token-to-authority spec](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), built on `dev`, and on [the study of what names the acting app](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/research/studies/01-what-names-the-agent-or-app-that-acts-for-a-person.md). The part changes no rule of identity. It is tests, two docstring corrections and documentation.

## The outcome wanted

A host puts a gateway in front of vfs's MCP server and must choose what token the gateway sends on. Today the host has to read `authority_from_token` and `_authenticate_bearer` to learn what vfs will make of each choice. Once this part is built, one page answers it.

- The host reads a table of five identity shapes. For each shape the table says who vfs judges grants for, who it records as acting, and whether vfs supports the shape.
- The host reads one how-to page that puts a gateway in front of vfs end to end: the token issuer, discovery, rotating keys, the identity shape, and the trace id.
- A test sends each shape through the HTTP edge as a real signed token and pins the `Authority` it becomes. A second test shows that no shape reaches a grant its subject does not hold.

The host sees this as a page it can follow without reading code. A reviewer sees it as one test row per documented shape: if the code moves, a row fails and the page is wrong in the same place.

## Builds on

- **The token door, built on `dev`.** `authority_from_token` reads the signed `sub` as the one subject, the outer `act` as the actor, and nothing nested inside `act` (`src/vfs/authority.py:376-440`, `_actor` at `:643-654`). This follows decisions 3 and 4 of [the token-to-authority spec](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md). This part reverses neither.
- **The HTTP edge's actor fallback, built on `dev`.** `_authenticate_bearer` picks a fallback actor from `client_id`, optionally through `actor_for_client`, or `MCP_DEFAULT_ACTOR` (`src/vfs/mcp/serve.py:657-699`).
- **The rights judge, built on `dev`.** Grants are resolved for the authority's subjects and their groups, never for the actor (`src/vfs/storage/backends/database/rights.py:342-396`).
- **The signed-token test support, built on `dev`.** `tests/support/tokens.py` gives one RSA key, a `PyJWTVerifier` for it, `lawful_claims` and `sign` (`tests/support/tokens.py:19-80`).
- **Part 2, discovery: specified in this folder and not built.** [Its spec](part-2-an-mcp-client-that-has-no-token-finds-the-issuer-from-the-document-vfs-serves.md) owns the `HttpTransport` fields and `vfs serve` flags that name the resource and the authorization servers, and the `WWW-Authenticate` text. This part relies only on the plan's sentence for part 2: vfs serves an RFC 9728 protected-resource metadata document, and every 401 points at it.
- **Part 3, rotating keys: specified in this folder and not built.** [Its spec](part-3-a-token-signed-by-a-rotating-key-is-verified-from-the-issuers-published-key-set.md) owns the JWKS verifier, its module and its `vfs serve` flags. This part relies only on the plan's sentence for part 3: an opt-in shipped verifier reads an issuer's JWKS over HTTPS and keeps every check `PyJWTVerifier` makes.
- **Part 5, trace id: specified in this folder and not built.** [Its spec](part-5-a-calls-row-carries-the-trace-id-its-request-arrived-with.md) owns the `vfs_calls` columns. This part relies only on the plan's sentence for part 5: a call served over MCP stores the W3C trace id it arrived with in its `vfs_calls` row.
- **The build order.** This part's tests wait on nothing and are written first, on this part's branch, at any time. Its how-to page is written last, once parts 2, 3 and 5 have landed on `dev`, because the page names their flags and fields as built. The part is one pull request, opened after the last of parts 2, 3 and 5 merges. Where a part's built names differ from its spec, the page follows the code.

## Terms

- **Identity shape.** The set of identity claims a token carries: which of `sub`, `act`, `client_id` and `kind` are present, and whom each names.
- **Subject.** A principal whose grants a call is judged by. An `Authority` holds up to 64 (`src/vfs/authority.py:84`).
- **Actor.** The principal doing the work. It is recorded in the call log and in version rows, and it holds no rights of its own.
- **Passthrough.** A gateway forwards the token the client sent, unchanged.
- **Token exchange.** RFC 8693: a gateway trades the incoming token at the issuer for a new one, whose `sub` is the person and whose `act` claim names the party acting.
- **Actor-only token.** A token whose `sub` names the acting software and nothing names the person. kagent's Substrate Actor JWT is one: its `sub` names a per-Session actor.
- **Client credentials.** RFC 6749 section 4.4: a service gets a token for itself, with no person.
- **Supported.** vfs documents what the shape means for grants, a test pins its mapping, and the page recommends it for some deployment.

## What the code does today

Each fact was read at `c279eb26`. Nothing was run.

- **Only the subjects are judged.** `resolve_authority` returns everything for the system actor and otherwise reads `authority.subject_names` and their group closures (`src/vfs/storage/backends/database/rights.py:370-372`). The actor's `sub` is read only as `granted_by` on a grant or revoke (`:1267`, `:1589`). A principal's scopes are read for rights nowhere except the attestation check (`src/vfs/authority.py:465`).
- **Ownership follows the one subject.** A single subject owns what it creates (`src/vfs/authority.py:353-365`), and an owner may always read its own file (`documentation/reference/access-levels.md:49-51`). The owner key hashes the actor's name and the subjects' names together (`src/vfs/authority.py:592-613`).
- **The call log records both.** Each row stores the actor, the actor's kind, the provenance, the source identity and the subjects (`src/vfs/call_log.py:844-854`).
- **The door reads one `act` level.** `_actor` reads `act.sub`, `act.kind` and `act.iss` of the outer object only (`src/vfs/authority.py:643-654`). A nested `act` is never touched. A non-object `act`, an unlawful or reserved `act.sub`, an `act.kind` other than `user` or `service`, or an `act.iss` that differs from the top-level `iss` makes the whole token `vfs.invalid` (`:645-653`), which the edge answers with HTTP 400 (`src/vfs/mcp/serve.py:695-698`).
- **`act.kind` defaults to `user`.** `_token_kind` returns `user` when the object has no `kind` (`src/vfs/authority.py:625-630`). So an `act` of `{"sub": "agent-7"}` gives an actor `Principal("agent-7", kind="user")`.
- **The fallback actor applies to user subjects without `act`.** `_authenticate_bearer` reads `client_id` only when `act` is absent and the top-level `kind` is `user` or absent (`src/vfs/mcp/serve.py:671-676`). A `client_id` that is not a lawful, unreserved name is HTTP 400 (`:677-680`). A mapper that raises, or returns an unlawful name, is HTTP 500 (`:681-690`). With no `client_id` the actor is `MCP_DEFAULT_ACTOR`, `Principal("service:mcp", kind="service")` (`:100`, `:670`).
- **A direct service is its own actor.** A token with `"kind": "service"` and no `act` keeps its subject as actor, scopes intact, and the mapper is not called (`src/vfs/authority.py:428-431`).
- **Only `client_id` is read.** No code reads `azp` or `cid`, the claims some issuers write in its place (a search of `src/vfs` for `azp` returned nothing; READ).
- **Two texts are wrong about the actor.** The module docstring of `vfs.mcp.serve` says every authenticated user call runs under "a `service` actor derived from `act`" (`src/vfs/mcp/serve.py:21-23`), and `serve()` says the same (`:294-296`). The how-to page says the same, and names the fallback `Principal("mcp", kind="service")` (`documentation/how-to/expose-over-mcp.md:92-95`). The code's fallback is named `service:mcp`, and an `act` without `kind` gives a `user` actor.
- **The mappings are tested with unsigned claims.** The edge tests hand claims to a `CallbackVerifier` (`tests/mcp/test_serve.py:739-763`, `:1576-1610`). The door's cases sign nothing (`tests/test_authority.py:455-470`). No test sends an identity shape through `http_app` as a signed token.

## The problem

A gateway can send vfs five different identity shapes, and each means something different for grants. Nothing tells the host which. Three of the differences decide who can read what.

- **Under an actor-only token the person disappears.** kagent's Actor JWT names a per-Session actor in `sub` and is addressed to the downstream server (`../../../kagent/docs/architecture/agent-identity-lookup.md` lines 18-26, as cited in the kagent study, section 4). vfs makes that actor the subject. Each Session is then a new principal with no grants. Files it writes are owned by a name the next Session does not hold.
- **Under client credentials without a `kind` claim one party is recorded as two.** The subject is a `user` named for the client, and the actor is a `service` named for the same client. RFC 8693 delegation needs two parties ([the agent-naming study](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/research/studies/01-what-names-the-agent-or-app-that-acts-for-a-person.md), "A token that names no person").
- **The docs promise a `service` actor that token exchange does not give.** Real token-exchange issuers do not write vfs's private `kind` claim, so every exchanged token today yields a `user`-kind actor, against the page.

At the reference deployment 1,000 people make about 150,000 verb calls a day through agents. Under a passthrough or exchange shape each call is judged by one person's grants. Under the actor-only shape the same calls are judged by 2,000 to 5,000 throwaway names a day (1,000 people at 2 to 5 sessions each), none of which any grant can name. The difference is not cost. It is whether the grants mean anything.

## Decisions

1. Decided 2026-12-15: four shapes are supported: passthrough, token exchange, client credentials, and a person's token carrying `client_id`. The actor-only shape is documented as unsupported. Each supported shape lets a grant name a stable principal: the person, or the service itself. The actor-only shape gives no stable principal, so a grant cannot name it. This follows the kagent study's lesson 2 and memo lesson 7.4, which both find token exchange the one shape that judges the person and records the agent.

2. Decided 2026-12-15: each shape maps to exactly the `Authority` in this table, which is what the code does today. The page prints this table, and the test of decision 8 has one row for each line.

| Shape | Claims that decide it | Subjects | Actor | Grants judged for | Status |
|---|---|---|---|---|---|
| (a) Passthrough | `sub` is the person; no `act`; no `client_id` | `{person}`, kind `user` | `service:mcp`, kind `service` | the person | supported |
| (b) Token exchange | `sub` is the person; `act.sub` names the agent | `{person}` | `act.sub`, kind from `act.kind`, `user` when absent; no scopes | the person | supported |
| (b) Nested exchange | as (b), with `act` inside `act` | `{person}` | the outer `act.sub` only | the person | supported |
| (c) Actor-only | `sub` names a per-session actor | `{session actor}`, kind `user` | from `client_id` when present, else `service:mcp` | the session actor, which no grant names | documented, unsupported |
| (d) Client credentials | `sub` is the service; `kind` is `service` | `{service}`, with its scopes | the service itself | the service | supported |
| (d) Without `kind` | `sub` is the service; `client_id` present; no `kind` | `{service}`, kind `user` | `client_id`, kind `service` | the service | runs; the page says to set `kind` |
| (e) Person with client | `sub` is the person; `client_id`; no `act` | `{person}` | `actor_for_client(client_id)` when set, else `client_id`; kind `service` | the person | supported |

3. Decided 2026-12-15: the precedence of the actor stays as it is, and the page states it in this order. An `act` claim wins, and then `client_id` is not read and the mapper is not called (`src/vfs/mcp/serve.py:672`). A `kind` of `service` makes the subject its own actor (`src/vfs/authority.py:428-431`). Otherwise `client_id`, through the mapper when set. Otherwise `service:mcp`. A passthrough token issued under RFC 9068 always carries `client_id`, so in practice passthrough arrives as shape (e) (the agent-naming study, F1). The page says so.

4. Decided 2026-12-15: a nested `act` chain is not read past its first level. RFC 8693 section 4.1 calls nested actors informational and says only the outer actor is used for access control. Decision 3 of the token-to-authority spec already rules this. Inner actors are recorded nowhere, and a malformed inner object is not an error, because it is never read. Recording the chain in the call log would add a column of unbounded depth for no rights decision; it is listed under Choices to confirm.

5. Decided 2026-12-15: the actor-only shape gets no mapping hook in this part. It is documented as unsupported, with what it becomes and why. This is the additive side. A hook can be added later without changing any shape that works today, while a public hook, once shipped, is a promise. A useful hook would also need network I/O at the edge: the only stable name behind a Substrate Actor JWT comes from kagent's `ResolveAgentIdentity` call, which returns the Agent and never the person (`../../../kagent/docs/architecture/agent-identity-lookup.md` lines 3-10, 28-43). That needs an async client, a cache and a refresh budget, which is part 3's kind of work and not this part's. The page tells a kagent host to use token exchange, or the person's token passed through, instead. The token door is unchanged: an actor-only token still verifies and runs, and it reaches only what the mount's posture gives everyone plus files the same session created. It fails closed.

6. Decided 2026-12-15: no rule of identity changes, and this part makes no code change beyond two docstrings. `act.kind` keeps its default of `user`, as decision 4 of the token-to-authority spec rules. No kind is inferred for client credentials. `azp` and `cid` are not read. Each of these is listed under Choices to confirm with the reason the status quo is kept. The docstrings of `vfs.mcp.serve` (`src/vfs/mcp/serve.py:21-23`) and of `serve()` (`:294-296`) are corrected to say: the actor is the outer `act` principal, with the kind that `act` declares and `user` when it declares none; otherwise a `service` actor from `client_id`, optionally mapped through `actor_for_client`, or `MCP_DEFAULT_ACTOR`.

7. Decided 2026-12-15: the how-to page is `documentation/how-to/put-an-agent-gateway-in-front-of-vfs.md`, titled "Put an Agent Gateway in Front of VFS". It is listed in `documentation/navigation.json` directly after `/how-to/expose-over-mcp`. The title is an imperative verb phrase in title case, as every page under `documentation/how-to/` is (for example "Expose VFS Over MCP", "Take VFS to Production"). The project is "VFS" in prose ([how we name things](../../documentation/maintainers/how-we-name.md)). The page is prose with one table, as [how we document](../../documentation/maintainers/how-we-document.md) requires. It holds, in order:
   - an opening paragraph: the gateway decides whether a call may happen, and VFS decides what the call may touch;
   - "Before You Begin": VFS served over HTTP as [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md) shows, an issuer the gateway and VFS both trust, and one issuer per principal space;
   - "Step 1: Choose the Identity Shape": the table of decision 2, the precedence of decision 3, what each shape means for grants, which to choose (token exchange when an agent acts for a person; client credentials with `"kind": "service"` for a pipeline; never the actor-only shape), and how two gateways produce each shape: agentgateway's backend authentication kinds `Passthrough`, `oauthTokenExchange` with its `actor_token`, `oauthClientCredentials` and `jwtSign` (`../../../agentgateway/crates/agentgateway/src/http/auth/mod.rs:74`, `:101`, `:104`, `:107`; `oauth/mod.rs:65`; `jwt_sign.rs:84-89`), and kagent's token passthrough, Actor JWT and token exchange (the kagent study, lesson 2);
   - "Step 2: Verify Tokens Against the Issuer's Rotating Keys": part 3's verifier and flags, as built;
   - "Step 3: Let a Client Find the Issuer": part 2's fields, flags and document, as built;
   - "Step 4: Follow One Call From the Gateway to Its Row": part 5's columns, as built, and the call log's actor and subjects;
   - "What Stays With the Gateway": rate limits, tool allowlists, LLM traffic and federation.

8. Decided 2026-12-15: the mappings are pinned at the HTTP edge with real signed tokens, not with a callback verifier. The test wraps the shipped verifier, `CallbackVerifier(verifier().verify_token)`, so every token passes a real RS256 check and the calls are counted (`tests/mcp/conftest.py:44-53`, `tests/support/tokens.py:50-53`). A test of a callback cannot catch a verifier that drops a claim the door needs; a signed token can.

9. Decided 2026-12-15: three warnings go on the page, each from a fact above. First, `act.iss` must equal the top-level `iss` or the token is refused with HTTP 400 (`src/vfs/authority.py:648-649`); an issuer that names a foreign actor issuer cannot be used. Second, grants are keyed by name alone, so a client whose `sub` equals a person's `sub` holds that person's grants; the issuer must stop clients from registering arbitrary identifiers (the agent-naming study, F3). Third, a gateway that signs its own tokens, as agentgateway's `jwtSign` does with claims computed from the request, becomes the issuer VFS trusts, and its signing key can then name anyone.

10. Decided 2026-12-15: the page's numbers and names for parts 2, 3 and 5 are taken from the code once each part lands, never from this spec. This spec quotes none of their names, because none is built and their specs own them (the plan, "What each part owns").

## Cost

The part adds no statement, loop or structure to `src/`. Per verb call it adds zero work: the two changed lines are docstrings. Per file write, per index visit, per batch, per corpus and per lock it adds nothing.

The tests add about 30 in-process HTTP requests to the suite, each one RS256 signature check against the process's one test key. They send no network traffic and open no server engine.

For the record of what the unsupported shape costs a deployment that sends it anyway: 2,000 to 5,000 new subject names a day, each compiling its rights once instead of hitting the cache, whose bound is `RIGHTS_CACHE = 1_024` entries (`src/vfs/storage/backends/database/rights.py:152`). That is at most 5,000 extra compiles against 150,000 calls, about 3%, each reading the grant rows of a name that has none. The call log's caller-fields cache is bounded at 1,024 entries too (`src/vfs/call_log.py:843`). The cost of that shape is its meaning, not its compute.

## Left as it is

- **`authority_from_token` and `_authenticate_bearer`.** Their behaviour is what the table documents. Part 4 owns them in the plan and changes neither.
- **`actor_for_client`.** It keeps its signature and its place: a mapping from an authenticated `client_id` to a registered service name.
- **The stdio actor.** Over stdio there is no token; the host's `StdioTransport` names the authority (`src/vfs/mcp/serve.py:474-481`). The page is about HTTP only.
- **A host's own `TokenVerifier`.** The protocol already lets trusted host code return a claims mapping of its own (`src/vfs/authority.py:383-386`). This part neither documents nor tests rewriting claims there.

## Tests

Every test is written first. The part changes no behaviour, so each test passes on the tree as it is. Each is therefore seen failing once against a named mutation of `src/`, applied from a backup copy and restored the same way (AGENTS.md, "Git workflow"), before it is committed.

- `tests/test_authority.py::test_a_nested_actor_chain_is_never_read_past_its_first_level`, parametrized over nine inner values of `act.act`: the string `"x"`, an empty list, `null`, `{"sub": "system"}`, `{"sub": "group:x"}`, `{"sub": "w", "iss": "https://elsewhere.test"}`, `{"sub": "w", "kind": "robot"}`, `{"kind": "service"}` with no `sub`, and a chain 60 levels deep. Each returns an `Authority` equal to the one `authority_from_token` returns for `act={"sub": "worker", "kind": "service"}` alone. Nine of nine equal. Mutation: make `_actor` call itself on `act["act"]` and refuse when the inner result is `None`.

- `tests/mcp/test_serve.py::test_each_identity_shape_a_gateway_sends_becomes_its_documented_caller`, parametrized with one id per row of decision 2's table, plus `client-id-without-mapper`. A new fixture `shape_edge` builds `http_app` over `read_fs` with `CallbackVerifier(verifier().verify_token)`, an `actor_for_client` spy that returns `f"service:mapped:{client_id}"` and counts its calls, and the `_call_storage` spy of `auth_edge` (`tests/mcp/test_serve.py:712-763`). Each row signs `lawful_claims(...)` with the change below, posts one `stat` of `/open.md` to `/mcp/verbs`, and asserts: status 200; exactly one verifier call; exactly one dispatched authority; its `subject_names`, its `actor` (name, kind and scopes), `provenance == "edge"` and `source_identity`; and the mapper's call count.

| Id | Change to `lawful_claims` | Subjects | Actor | Mapper calls |
|---|---|---|---|---|
| `passthrough` | `sub="alice"` | `("alice",)` | `Principal("service:mcp", kind="service")` | 0 |
| `exchange` | `sub="alice"`, `act={"sub": "agent-7", "kind": "service"}`, `client_id="gateway"` | `("alice",)` | `Principal("agent-7", kind="service")` | 0 |
| `exchange-without-kind` | `sub="alice"`, `act={"sub": "agent-7"}` | `("alice",)` | `Principal("agent-7", kind="user")` | 0 |
| `exchange-nested` | `sub="alice"`, `act={"sub": "agent-7", "kind": "service", "act": {"sub": "bob", "act": {"sub": "carol"}}}` | `("alice",)` | `Principal("agent-7", kind="service")` | 0 |
| `actor-only` | `sub="actor-5f1c"`, `aud=[AUDIENCE, "kagent-agent-info"]` | `("actor-5f1c",)` | `Principal("service:mcp", kind="service")` | 0 |
| `client-credentials` | `sub="etl"`, `kind="service"`, `client_id="etl"`, `scope="vfs:ingest"` | `("etl",)` | `Principal("etl", kind="service", scopes=frozenset({"vfs:ingest"}))` | 0 |
| `client-credentials-without-kind` | `sub="etl"`, `client_id="etl"` | `("etl",)` | `Principal("service:mapped:etl", kind="service")` | 1 |
| `client-id` | `sub="alice"`, `client_id="ide-ext"` | `("alice",)` | `Principal("service:mapped:ide-ext", kind="service")` | 1 |
| `client-id-without-mapper` | as `client-id`, served with no mapper | `("alice",)` | `Principal("ide-ext", kind="service")` | 0 |

   Mutations: drop `"act" not in verified` from `src/vfs/mcp/serve.py:672` (the `exchange` row's mapper count goes to 1); default `_token_kind` to `service` in `_actor` (the `exchange-without-kind` row fails); read `act["act"]` in `_actor` (the `exchange-nested` row fails).

- `tests/mcp/test_serve.py::test_an_unusable_identity_shape_is_one_refusal_before_any_dispatch`, parametrized over three signed tokens: `act` naming a foreign issuer, `act={"sub": "system"}`, and `act="agent-7"`. Each answers HTTP 400 with `vfs.invalid`, one verifier call and zero dispatched authorities.

- `tests/mcp/test_serve.py::test_an_actor_only_token_is_a_new_caller_for_each_session`: two signed actor-only tokens, `sub="actor-session-1"` and `sub="actor-session-2"`, each with the same `client_id`. The two dispatched authorities have two different `subject_names` and two different `owner_key` values. Two of two distinct, so a grant to one does not reach the other.

- `tests/mcp/test_serve.py::test_no_identity_shape_reaches_a_grant_its_subject_does_not_hold`, the leak test. A new fixture `closed_fs` builds an `InMemoryStorage` router with posture `none` at `/`, one file in each of `/alice`, `/agent`, `/bob` and `/etl`, and one `read` grant on each folder to `alice`, `agent-7`, `bob` and `etl` in turn. Each row reads all four files through `/mcp/verbs` and asserts that the set of files it reads equals the set shown; every other read is `vfs.not_found`, as `read` at `none` is (`documentation/reference/access-levels.md:24-26`).

| Row | Token | Files read |
|---|---|---|
| exchange | `sub="alice"`, `act={"sub": "agent-7", "kind": "service"}` | `/alice` only |
| exchange, nested | `sub="alice"`, `act={"sub": "agent-7", "kind": "service", "act": {"sub": "bob"}}` | `/alice` only |
| client id named for a grantee | `sub="alice"`, `client_id="agent-7"` | `/alice` only |
| client id mapped to a grantee | `sub="alice"`, `client_id="x"`, mapper returns `"bob"` | `/alice` only |
| actor-only | `sub="actor-session-1"`, `client_id="agent-7"` | none |
| client credentials | `sub="etl"`, `kind="service"` | `/etl` only |
| control: the agent itself | `sub="agent-7"`, `kind="service"` | `/agent` only |
| control: bob | `sub="bob"` | `/bob` only |

   Counted across the rows: 32 reads, 7 that return content, 25 refusals, each `vfs.not_found`, and no response body carrying the text of a file its row may not read. The two controls show each grant is live, so a refusal is the shape's and not a missing grant's. Mutation: add the actor's name to the subjects in `resolve_authority` (`src/vfs/storage/backends/database/rights.py:372`); the first four rows then read `/agent` or `/bob`.

- No Postgres leg is named. Nothing here touches storage: the mapping is done before any storage is called, and the rights judge it reaches is the one the Postgres leg already runs.

- The page and the docstrings are checked by `scripts/docs.sh check`, which builds the site and fails on a dead link or an exported name on no page (AGENTS.md, "Tooling").

## Scope

In:

- `tests/mcp/test_serve.py`: the fixtures `shape_edge` and `closed_fs`, and the four tests above, under a new banner "Identity shapes a gateway sends".
- `tests/test_authority.py`: the nested-chain test.
- `src/vfs/mcp/serve.py`: the two docstrings of decision 6, and nothing else.
- `documentation/how-to/put-an-agent-gateway-in-front-of-vfs.md`: the new page.
- `documentation/navigation.json`: the page's entry.
- `documentation/how-to/expose-over-mcp.md`: the corrections of "What the docs must say".

Out:

- The discovery document and the challenge text: part 2.
- The JWKS verifier and its flags: part 3.
- The trace columns: part 5.
- A mapping hook for actor-only tokens, or a kagent identity adapter: a separate spec if taken up (decision 5).
- Reading `azp` or `cid`, inferring a service kind, or changing `act.kind`'s default: Choices to confirm; each would be its own small spec.
- An executed run with agentgateway or kagent in front of vfs: named in the plan's "Not in this plan".

## What the docs must say

- **The new page**, as decision 7 lays it out.
- **`documentation/how-to/expose-over-mcp.md`, "Per-Request Authentication and Actor Derivation" (lines 86-97).** The fallback is named `Principal("service:mcp", kind="service")`. The actor from `act` takes the kind `act` declares, `user` when it declares none. An `act.iss` that differs from `iss` is refused with HTTP 400. Only `client_id` is read, not `azp`. The section ends with a link to the new page for the identity shapes.
- **The docstrings of `vfs.mcp.serve` and `serve()`**, as decision 6 words them.

## Not checked

- The specs of parts 2, 3 and 5 did not exist in this folder when this spec was written. Their links name the paths the plan gives them.
- Substrate's Actor JWT claim set was not read: whether it carries `client_id`, `kind` or `act`. The kagent study says the same ("What this study does not settle"). Row (c) assumes `sub` and `aud` only; a `client_id` would change only the actor, never the subjects.
- Which issuers write `client_id`, `azp` or `cid` in a user's access token was not re-read for this spec. The agent-naming study is the source.
- No test was run, the Rust extension was not built, and no gateway was run.
- `scripts/docs.sh check` was not run, so whether the export renders the corrected docstrings was not seen.

## Choices to confirm

1. **A hook for actor-only tokens.** Options: document as unsupported; or add a host hook that maps a verified actor-only token to a stable service subject, through kagent's identity lookup. Taken: unsupported, because it is additive to add later, and a useful hook needs async network I/O with a cache and budget at the edge (decision 5).
2. **The kind of an `act` with no `kind`.** Options: `user`, as today and as decision 4 of the token-to-authority spec rules; or `service`, which the agent-naming study's finding F39 favours, since every system it read types an acting app as an application. Taken: `user`, with the docs corrected to match. The change is one line in `_actor`. It moves only labels, because an actor holds no rights: the authored provenance (`src/vfs/authority.py:494-496`), the call log's `actor_kind`, and the session owner (`src/vfs/mcp/serve.py:572-580`). Taking `service` would reverse that earlier decision for `act`, and it waits for a ruling.
3. **Inferring a service for client credentials.** Options: no inference, so an issuer must write `"kind": "service"`; or treat a token whose `sub` equals its `client_id` as a direct service. Taken: no inference, because decision 4 of the token-to-authority spec requires an issuer-controlled `kind`, and RFC 9068 has no standard marker (the agent-naming study, F3). Grants are the same either way; the inference would change only the record.
4. **`azp` and `cid` beside `client_id`.** Options: read only `client_id`, the claim RFC 9068 requires; or fall back to `azp`, then `cid`. Taken: `client_id` only. The page tells a host whose issuer writes `azp` to add a `client_id` claim at the issuer or at the gateway. Adding a fallback later is additive.
5. **Recording a nested `act` chain.** Options: record nothing past the outer actor; or store the chain in the call log. Taken: nothing, per RFC 8693 section 4.1 and the earlier decision 3. A chain column has no depth bound and decides no right.
6. **One pull request or two.** Options: tests and page in one pull request after parts 2, 3 and 5; or the tests in an early pull request of their own, the page later. Taken: one, as the plan says each part is one pull request. Splitting is cheap if the tests are wanted on `dev` sooner.
7. **The page's path and title.** Taken: `put-an-agent-gateway-in-front-of-vfs.md`, "Put an Agent Gateway in Front of VFS". The other name considered was "Serve VFS Behind an Agent Gateway"; either fits the how-to naming.

## One line

Five identity shapes a gateway can send are pinned at the HTTP edge with signed tokens and written up on one page, four supported and the actor-only shape documented as unsupported, with no rule of identity changed.
