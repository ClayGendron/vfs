# Each identity shape a gateway sends becomes one documented caller

A draft, written on 2026-12-15 and revised the same day after [its review](reviews/2026-12-15-part-4-spec-review.md), which read it at `92e3b33a` and ended "Not yet" on two Medium and five Low findings; each is applied, as "Revised after review" lists. It is not reviewed again, and nothing is built. It was checked against `dev` at `c279eb26`, read on the branch `vfs-behind-an-agent-gateway-specs`, whose `src/`, `tests/` and `documentation/` do not differ from `c279eb26`. It is part 4 of [the plan](plan.md) and reads that page first. It serves lesson 7.4 of [the Solo.io research memo](../2026-12-15-solo-io-prior-art/2026-12-15-solo-io-governs-the-call-between-agent-and-tool-and-vfs-judges-the-rows-behind-it.md), "Document which identity shape to send", and lesson 2 of [the kagent study](../2026-12-15-solo-io-prior-art/studies/02-kagent-and-kmcp.md). It rests on [the verified-token spec](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), built on `dev`, and on [the study of what names the acting app](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/research/studies/01-what-names-the-agent-or-app-that-acts-for-a-person.md). The part changes no rule of identity. It is tests and reference text: three docstrings and one section of a how-to page. The end-to-end how-to page is [part 6](part-6-a-how-to-page-shows-a-gateway-in-front-of-vfs-end-to-end.md).

## The outcome wanted

A host puts a gateway in front of vfs's MCP server and must choose what token the gateway sends on. Today the host has to read `authority_from_token` and `_authenticate_bearer` to learn what vfs makes of each choice. Once this part is built, the reference text answers it.

- The host reads a table of five identity shapes in the actor-derivation section of [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md). For each shape the table says whose grants vfs judges, whom it records as acting, and whether vfs supports the shape.
- A test sends each shape through the HTTP edge as a real signed token, built from claims a gateway's or a framework's own code shows, and pins the `Authority` it becomes.
- A leak test shows that no shape reaches a grant its subject does not hold.

The host sees this as a table it can follow without reading code. A reviewer sees one test row per table row: if the code moves, a row fails and the table is wrong in the same place.

## Builds on

- **The token door, built on `dev`.** `authority_from_token` reads the signed `sub` as the one subject and the outer `act` as the actor (`src/vfs/authority.py:376-440`, `_actor` at `:643-654`). This is decisions 3 and 4 of [the verified-token spec](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), and its choice 1, one issuer per principal space. This part carries all three and reverses none.
- **The HTTP edge's actor fallback, built on `dev`.** `_authenticate_bearer` picks a fallback actor from `client_id`, optionally through `actor_for_client`, or `MCP_DEFAULT_ACTOR` (`src/vfs/mcp/serve.py:657-699`).
- **The rights judge, built on `dev`.** Grants are resolved for the authority's subjects and their groups, never for the actor (`src/vfs/storage/backends/database/rights.py:342-396`).
- **The signed-token test support, built on `dev`.** `tests/support/tokens.py` gives one RSA key, a `PyJWTVerifier` for it, `lawful_claims` and `sign` (`tests/support/tokens.py:19-80`).
- **Parts 2, 3 and 5: specified in this folder and not built.** This part waits on none of them and changes none of their surfaces. It notes one fact part 3 rules: which signing algorithms a shipped verifier admits (row (c) below).
- **Part 6: specified in this folder and not built.** [It](part-6-a-how-to-page-shows-a-gateway-in-front-of-vfs-end-to-end.md) links to this part's table and repeats none of it.
- **The build order.** This part waits on nothing and may be built at any time, first or in parallel with parts 2, 3 and 5. Part 6 is built after it.

## Terms

- **Identity shape.** The set of identity claims a token carries: which of `sub`, `act`, `client_id` and `kind` are present, and whom each names.
- **Subject.** A principal whose grants a call is judged by. An `Authority` holds up to 64 (`src/vfs/authority.py:84`).
- **Actor.** The principal doing the work. It is recorded in the call log and in version rows, and it holds no rights of its own.
- **Passthrough.** A gateway forwards the token the client sent, unchanged.
- **Token exchange.** RFC 8693: a gateway trades the incoming token at an issuer for a new one, whose `sub` is the person and whose `act` claim may name the party acting.
- **Actor-only token.** A token whose `sub` names the acting software and nothing names the person. kagent's Substrate Actor JWT is one.
- **Client credentials.** RFC 6749 section 4.4: a service gets a token for itself, with no person.
- **Supported.** vfs documents what the shape means for grants, a test pins its mapping, and the reference text recommends it for some deployment.
- **Unverified.** A claim in a test fixture that the cited gateway or framework source does not show. It is taken from the RFC named beside it, or from vfs's own profile.

## What the code does today

Each fact was read at `c279eb26` unless marked otherwise. Nothing was run.

- **Only the subjects are judged.** `resolve_authority` returns everything for the system actor and otherwise reads `authority.subject_names` and their group closures (`src/vfs/storage/backends/database/rights.py:370-372`). The actor's `sub` is read only as `granted_by` on a grant or revoke (`:1267`, `:1589`). A principal's scopes are read for rights nowhere but the attestation check (`src/vfs/authority.py:465`).
- **Ownership follows the one subject.** A single subject owns what it creates (`src/vfs/authority.py:353-365`), and an owner may always read its own file (`documentation/reference/access-levels.md:49-51`). The owner key hashes the actor's name with the subjects' names (`src/vfs/authority.py:592-613`).
- **The call log records both.** Each row stores the actor, its kind, the provenance, the source identity and the subjects (`src/vfs/call_log.py:844-854`).
- **The door reads one `act` level.** `_actor` reads `act.sub`, `act.kind` and `act.iss` of the outer object only, and never touches a nested `act` (`src/vfs/authority.py:643-654`). A non-object `act`, an unlawful or reserved `act.sub`, an `act.kind` other than `user` or `service`, or an `act.iss` that differs from the top-level `iss` makes the token `vfs.invalid` (`:645-653`), which the edge answers with HTTP 400 (`src/vfs/mcp/serve.py:695-698`).
- **`act.kind` defaults to `user`.** `_token_kind` returns `user` when an object has no `kind` (`src/vfs/authority.py:625-630`). An `act` of `{"sub": "agent-7"}` gives the actor `Principal("agent-7", kind="user")`.
- **The fallback applies to user subjects without `act`.** `_authenticate_bearer` reads `client_id` only when `act` is absent and the top-level `kind` is `user` or absent (`src/vfs/mcp/serve.py:671-676`). An unlawful `client_id` is HTTP 400 (`:677-680`). A mapper that raises, or returns an unlawful name, is HTTP 500 (`:681-690`). With no `client_id` the actor is `MCP_DEFAULT_ACTOR`, `Principal("service:mcp", kind="service")` (`:100`, `:670`).
- **A direct service is its own actor.** A token with `"kind": "service"` and no `act` keeps its subject as actor, scopes intact, and the mapper is not called (`src/vfs/authority.py:428-431`).
- **Only `client_id` is read.** No code in `src/vfs` reads `azp` or `cid` (READ, by search).
- **The shipped verifier admits one issuer and RS256 only.** `PyJWTVerifier` takes one `issuer` and checks RS256 against configured keys (`src/vfs/mcp/auth.py:1-12`; the verified-token spec, decision 7). `HttpTransport` takes one `token_verifier` (`src/vfs/mcp/serve.py:178`).
- **Three texts are wrong or silent about the actor.** The module docstring of `vfs.mcp.serve` says every authenticated user call runs under "a `service` actor derived from `act`" (`src/vfs/mcp/serve.py:21-23`), and `serve()` says the same (`:294-296`). [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md) says the same and names the fallback `Principal("mcp", kind="service")` (`documentation/how-to/expose-over-mcp.md:92-95`). The docstring of `authority_from_token` says the actor has "empty scopes" but not what kind it takes when `act` has none (`src/vfs/authority.py:391-394`).
- **No test pins a signed identity shape at the HTTP edge.** Signed tokens reach `http_app` today only as `sub` alone, and no test asserts the `Authority` they become (`tests/mcp/test_serve.py:962`, `:1066`, `:1180`; `tests/mcp/test_wire.py:135`). Signed `act` tokens, nested included, are checked through the verifier and the door in a test-local composition, not through the HTTP edge (`tests/mcp/test_auth.py:126-136`). The edge's shapes are pinned with unsigned claims handed to a `CallbackVerifier` (`tests/mcp/test_serve.py:739-763`, `:845-878`, `:1576-1610`), and the door's cases sign nothing (`tests/test_authority.py:455-470`).

## What the sources show each shape carries

Each test fixture below is taken from these lines. Each clone was read at its checked-out commit, read-only: kagent at `537cd34`, agentgateway at `17c9baa`.

- **Passthrough.** agentgateway's `Passthrough` forwards "the validated incoming JWT" (`../../../agentgateway/crates/agentgateway/src/http/auth/mod.rs:73-74`). kagent's MCP server config carries a `token_passthrough` flag (`../../../kagent/go/api/gen/kagent/config/v1/adk.pb.go:1808`). Neither source shows the claims; they are the issuer's. RFC 9068 section 2.2 requires `sub` and `client_id` in a JWT access token (the agent-naming study, F1).
- **Token exchange.** agentgateway sends a `subject_token` and an optional `actor_token` (`../../../agentgateway/crates/agentgateway/src/http/auth/oauth/mod.rs:58-65`), and can refuse the exchange unless the subject's `may_act` claim names the actor (`oauth/mod.rs:558-560`, `:923-926`). kagent's STS client sends the same two tokens (`../../../kagent/go/adk/pkg/sts/models.go:36-42`). kagent's mock STS requires `may_act.sub` on the subject token and issues `{"sub", "scope": "read write", "iat", "exp", "iss"}` with no `act` (`../../../kagent/go/core/test/e2e/mocks/mock_sts_server.go:143-150`, `:184-190`). So neither source shows an issued `act`. RFC 8693 section 4.1's own examples carry `act` as `{"sub": ...}`, with no `kind` and no `iss`, and nest a second `act` inside it.
- **Actor-only.** kagent's Actor JWT carries `iss`, `aud` as a list, `exp`, `iat`, `nbf`, `sub` of the form `actor/<atespace>/<actorName>`, and a claim `actor.ate.dev` holding `atespace`, `actorName` and `actorUID` (`../../../kagent/go/core/internal/jwttest/issuer.go:70-75`; checked by `../../../kagent/go/core/internal/substrate/actor_jwt.go:34-36`, `:180-181`). A downstream server's own audience may sit beside `kagent-agent-info` (`../../../kagent/docs/architecture/agent-identity-lookup.md:18-26`). kagent's test issuer signs ES256 with a `kid` (`issuer.go:58-61`, `:80-81`), and Substrate's installer makes an ES256 signing key (`../../../kagent/go/core/pkg/install/substrate_init.go:287`). The verifier accepts ES256, RS256, RS384 and RS512 (`actor_jwt.go:170`). The installer's key is the one the Actor JWT pool `actor-id-jwt-pool` signs with (`substrate_init.go:98`). The actor names a Session, not an Agent: its name is `"session-" + strings.ToLower(sessionID)`, "the stable private Actor identity for a Session" (`../../../kagent/go/core/internal/substrate/client.go:322-323`), and kagent's own tests sign `Claims("team-a", "session-example", ...)` (`../../../kagent/go/core/internal/substrate/actor_jwt_test.go:43`). So `sub` is `actor/<atespace>/session-<id>`.
- **Client credentials.** agentgateway obtains such a token from an issuer (`mod.rs:105-107`) and shows no claims. RFC 9068 section 2.2 says `sub` should name the client (the agent-naming study, F2). No source shows `kind`; it is vfs's own claim, which the issuer must control (the verified-token spec, decision 4). agentgateway's `jwtSign` can add it as a static claim (`../../../agentgateway/crates/agentgateway/src/http/auth/jwt_sign.rs:80-84`); `jwtSign` defaults to RS256 (`jwt_sign.rs:74-76`).
- **A person's token with `client_id`.** RFC 9068 requires `client_id` (F1). No gateway source shows it in an issued token.

## The problem

A gateway can send vfs five identity shapes, and each means something different for grants. Nothing tells the host which.

- **Under an actor-only token the person disappears.** vfs makes kagent's `actor/<atespace>/session-<id>` the subject. Each Session is then a new principal with no grants, and files it writes are owned by a name the next Session does not hold. Signed ES256, as kagent's issuer signs, the token does not even verify under vfs's shipped verifier.
- **Under client credentials without `kind` one party is recorded as two.** The subject is a `user` named for the client, and the actor is a `service` named for the same client ([the agent-naming study](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/research/studies/01-what-names-the-agent-or-app-that-acts-for-a-person.md), "A token that names no person").
- **The docs promise a `service` actor that token exchange does not give.** No exchange source writes vfs's `kind` claim, so an exchanged token yields a `user`-kind actor, against the page.

At the reference deployment 1,000 people make about 150,000 verb calls a day through agents. Under passthrough or exchange each call is judged by one person's grants. Under the actor-only shape the same calls are judged by 2,000 to 5,000 throwaway names a day (1,000 people at 2 to 5 sessions each), which no grant can name. The difference is not cost. It is whether the grants mean anything.

## Decisions

1. Decided 2026-12-15: four shapes are supported: passthrough, token exchange, client credentials, and a person's token carrying `client_id`. The actor-only shape is documented as unsupported. Each supported shape lets a grant name a stable principal: the person, or the service itself. The actor-only shape gives no stable principal. This follows the kagent study's lesson 2 and memo lesson 7.4, which both find token exchange the one shape that judges the person and records the agent.

2. Decided 2026-12-15: each shape maps to exactly the `Authority` in this table, which is what the code does today. The reference text prints this table, and the test of decision 8 has at least one row per line.

| Shape | Claims that decide it | Subjects | Actor | Grants judged for | Status |
|---|---|---|---|---|---|
| (a) Passthrough | `sub` is the person; no `act`; no `client_id` | `{person}`, kind `user` | `service:mcp`, kind `service` | the person | supported |
| (b) Token exchange | `sub` is the person; `act.sub` names the agent | `{person}` | `act.sub`, kind from `act.kind`, `user` when absent; no scopes | the person | supported |
| (b) Nested exchange | as (b), with `act` inside `act` | `{person}` | the outer `act.sub` only | the person | supported |
| (c) Actor-only | `sub` is `actor/<atespace>/session-<id>` | `{that name}`, kind `user` | `actor_for_client(client_id)` when set, else `client_id`, kind `service`; `service:mcp` with no `client_id` | a name no grant holds | documented, unsupported |
| (d) Client credentials | `sub` is the service; `kind` is `service` | `{service}`, with its scopes | the service itself | the service | supported |
| (d) Without `kind` | `sub` is the service; `client_id`; no `kind` | `{service}`, kind `user` | `actor_for_client(client_id)` when set, else `client_id`, kind `service` | the service | runs; the text says to set `kind` |
| (e) Person with client | `sub` is the person; `client_id`; no `act` | `{person}` | `actor_for_client(client_id)` when set, else `client_id`; kind `service` | the person | supported |

3. Decided 2026-12-15: the precedence of the actor stays as it is, and the reference text states it in this order. An `act` claim wins, and then `client_id` is not read and the mapper is not called (`src/vfs/mcp/serve.py:672`). A `kind` of `service` makes the subject its own actor (`src/vfs/authority.py:428-431`). Otherwise `client_id`, through the mapper when set. Otherwise `service:mcp`. A passthrough token issued under RFC 9068 always carries `client_id`, so in practice passthrough arrives as shape (e); the text says so.

4. Decided 2026-11-25 and documented here: a nested `act` chain is not read past its first level. This is decision 3 of the verified-token spec, from RFC 8693 section 4.1, which calls nested actors informational, and it is the code (`src/vfs/authority.py:643-654`). Inner actors are recorded nowhere, and a malformed inner object is no error, because it is never read. The reference text says so, and the test of decision 8 pins it at the edge. This part does not depart from it.

5. Decided 2026-11-25 and carried: `act.kind`, like a subject's `kind`, accepts only `user` or `service` and is `user` when absent, and the issuer must control the claim (the verified-token spec, decision 4). One issuer serves one principal space, with ids unchanged (its choice 1). The reference text states both. What an agent should become when its issuer writes no `kind` at all is left open as choice 2, and a second issuer as choice 3.

6. Decided 2026-12-15: the actor-only shape gets no mapping hook in this part. It is documented as unsupported, with what it becomes and why. This is the additive side: a hook can be added later without changing any shape that works today, while a public hook, once shipped, is a promise. A useful hook would also need network I/O at the edge, because the only stable name behind a Substrate Actor JWT comes from kagent's `ResolveAgentIdentity` call, which returns the Agent and never the person (`../../../kagent/docs/architecture/agent-identity-lookup.md:3-10`, `:28-43`). The text tells a kagent host to use token exchange, or the person's token passed through. The door is unchanged: an RS256 actor-only token still verifies and runs, and reaches only what the mount's posture gives everyone plus files the same session made. It fails closed. Signed ES256, as kagent signs it, it is refused with HTTP 401 by `PyJWTVerifier`; whether part 3's verifier admits ES256 is part 3's ruling.

7. Decided 2026-12-15: no rule of identity changes, and the only change to `src/` is three docstrings. `vfs.mcp.serve`'s module docstring (`src/vfs/mcp/serve.py:21-23`) and `serve()`'s (`:294-296`) are corrected to say: the actor is the outer `act` principal, of the kind that `act` declares and `user` when it declares none; otherwise a `service` actor from `client_id`, optionally mapped through `actor_for_client`, or `MCP_DEFAULT_ACTOR`. `authority_from_token`'s docstring (`src/vfs/authority.py:391-394`) gains one sentence: the actor's kind is read as the subject's is, `user` when absent. No kind is inferred for client credentials, and `azp` and `cid` are not read; each is a choice to confirm.

8. Decided 2026-12-15: the mappings are pinned at the HTTP edge with real signed tokens, not a callback verifier. The test wraps the shipped verifier, `CallbackVerifier(verifier().verify_token)`, so each token passes a real RS256 check and the calls are counted (`tests/mcp/conftest.py:44-53`, `tests/support/tokens.py:50-53`). Each fixture takes its claim names and layout from the source lines above. Where a row departs from its source, the table says how: the algorithm is RS256 because the shipped verifier admits nothing else, and a claim the source does not show is marked unverified.

9. Decided 2026-12-15: the reference text carries three warnings, each from a fact above. First, `act.iss` must equal the top-level `iss`, or the token is refused with HTTP 400 (`src/vfs/authority.py:648-649`). Second, grants are keyed by name alone, so a client whose `sub` equals a person's `sub` holds that person's grants; the issuer must stop clients registering arbitrary identifiers (the agent-naming study, F3). Third, a gateway that signs its own tokens, as agentgateway's `jwtSign` does with claims computed from the request (`jwt_sign.rs:85-89`), becomes the issuer vfs trusts, and its key can then name anyone.

## Cost

The part adds nothing per verb call. It adds no statement, loop or structure to `src/`; the three changed passages are docstrings. Per file write, per index visit, per batch, per corpus and per lock it adds nothing.

A mapping hook, were one added later for the actor-only shape, would cost one host function call per authenticated request, as `actor_for_client` does today (`src/vfs/mcp/serve.py:681-683`). At the reference deployment's 150,000 calls a day that is 150,000 calls of host code, about 20 a second at peak, plus whatever network the hook makes; this part adds no hook.

The tests add about 60 in-process HTTP requests to the suite (9 + 4 + 2 + 44), each one RS256 signature check against the process's one test key. They make no network request and open no server engine.

For the record, the unsupported shape costs a deployment that sends it anyway 2,000 to 5,000 new subject names a day. Each compiles its rights once instead of hitting the cache, whose bound is `RIGHTS_CACHE = 1_024` entries (`src/vfs/storage/backends/database/rights.py:152`). That is at most 5,000 extra compiles against 150,000 calls, about 3%, each reading the grant rows of a name that has none. The same names take entries in the per-mount rights cache, bounded at `RIGHTS_CACHE = 1_024` and least recently used first out, which the reference deployment's 1,000 people already nearly fill. So they also evict people's entries and add compiles for people's calls. This is a further reason the shape is unsupported.

## Left as it is

- **`authority_from_token` and `_authenticate_bearer`.** Their behaviour is what the table documents. The plan gives part 4 these two functions, and this part changes neither.
- **`actor_for_client`.** It keeps its signature and place: a mapping from an authenticated `client_id` to a registered service name.
- **The stdio actor.** Over stdio there is no token; the host's `StdioTransport` names the authority (`src/vfs/mcp/serve.py:474-481`).
- **A host's own `TokenVerifier`.** The protocol already lets trusted host code return a claims mapping of its own (`src/vfs/authority.py:383-386`). This part neither documents nor tests rewriting claims there.

## Tests

Every test is written first. The part changes no behaviour, so each test passes on the tree as it is. Each is therefore seen failing once against a named mutation of `src/`, applied from a backup copy and restored the same way (AGENTS.md, "Git workflow"), before it is committed.

- `tests/test_authority.py::test_a_nested_actor_chain_is_never_read_past_its_first_level`, parametrized over nine inner values of `act.act`: the string `"x"`, an empty list, `null`, `{"sub": "system"}`, `{"sub": "group:x"}`, `{"sub": "w", "iss": "https://elsewhere.test"}`, `{"sub": "w", "kind": "robot"}`, `{"kind": "service"}` with no `sub`, and a chain 60 levels deep. Each returns an `Authority` equal to the one returned for `act={"sub": "worker"}` alone. Nine of nine equal. Mutation: make `_actor` call itself on `act["act"]` and refuse when the inner result is `None`.

- `tests/mcp/test_serve.py::test_each_identity_shape_a_gateway_sends_becomes_its_documented_caller`, parametrized with the ids below. A new fixture `shape_edge` builds `http_app` over `read_fs` with `CallbackVerifier(verifier().verify_token)`, an `actor_for_client` spy that returns `f"service:mapped:{client_id}"` and counts its calls, and the `_call_storage` spy of `auth_edge` (`tests/mcp/test_serve.py:712-763`). Each row signs `lawful_claims(...)` (`iss`, `aud`, `exp` and `sub`) with the change shown, posts one `stat` of `/open.md` to `/mcp/verbs`, and asserts: status 200; exactly one verifier call; exactly one dispatched authority; its `subject_names`, its `actor` (name, kind and scopes), `provenance == "edge"` and `source_identity`; and the mapper's call count.

| Id | Change to `lawful_claims` | Source of the shape | Subjects | Actor | Mapper calls |
|---|---|---|---|---|---|
| `passthrough` | `sub="alice"` | agentgateway `mod.rs:73-74`; claims unverified, the floor `PyJWTVerifier` requires | `("alice",)` | `Principal("service:mcp", kind="service")` | 0 |
| `exchange` | `sub="alice"`, `act={"sub": "agent-7"}`, `scope="read write"`, `client_id="gateway-client"` | kagent mock STS `mock_sts_server.go:184-190` for `scope`; `act` unverified, from RFC 8693 section 4.1; `client_id` unverified | `("alice",)` | `Principal("agent-7", kind="user")` | 0 |
| `exchange-with-kind` | as `exchange`, `act={"sub": "agent-7", "kind": "service"}` | `kind` unverified, vfs's own claim | `("alice",)` | `Principal("agent-7", kind="service")` | 0 |
| `exchange-nested` | `sub="alice"`, `act={"sub": "agent-7", "act": {"sub": "bob", "act": {"sub": "carol"}}}` | unverified, from RFC 8693 section 4.1's nested example | `("alice",)` | `Principal("agent-7", kind="user")` | 0 |
| `actor-only` | `sub="actor/support/session-0f8c"`, `aud=[AUDIENCE, "kagent-agent-info"]`, `iat=PAST`, `nbf=PAST`, `"actor.ate.dev": {"atespace": "support", "actorName": "session-0f8c", "actorUID": "uid-1"}`, header `kid` | kagent `issuer.go:70-75`, the Actor name `client.go:322-323`, `agent-identity-lookup.md:24`; signed RS256 where kagent signs ES256 (`substrate_init.go:98`, `:287`) | `("actor/support/session-0f8c",)` | `Principal("service:mcp", kind="service")` | 0 |
| `client-credentials` | `sub="etl"`, `kind="service"`, `client_id="etl"`, `scope="vfs:ingest"` | agentgateway `mod.rs:105-107`; `sub` and `client_id` from RFC 9068, `kind` vfs's own, all unverified | `("etl",)` | `Principal("etl", kind="service", scopes=frozenset({"vfs:ingest"}))` | 0 |
| `client-credentials-without-kind` | `sub="etl"`, `client_id="etl"` | as above, without `kind` | `("etl",)` | `Principal("service:mapped:etl", kind="service")` | 1 |
| `client-id` | `sub="alice"`, `client_id="ide-ext"` | unverified, from RFC 9068 section 2.2 | `("alice",)` | `Principal("service:mapped:ide-ext", kind="service")` | 1 |
| `client-id-without-mapper` | as `client-id`, served with no mapper | as above | `("alice",)` | `Principal("ide-ext", kind="service")` | 0 |

   Mutations: drop `"act" not in verified` from `src/vfs/mcp/serve.py:672` (the `exchange` row's mapper count becomes 1); default `act.kind` to `service` in `_actor` (the `exchange` row fails); read `act["act"]` in `_actor` (the `exchange-nested` row fails).

- `tests/mcp/test_serve.py::test_an_unusable_identity_shape_is_one_refusal_before_any_dispatch`, parametrized over four signed tokens. Three answer HTTP 400 with `vfs.invalid`: `act={"sub": "agent-7", "iss": "https://elsewhere.test"}`, `act={"sub": "system"}`, and `act="agent-7"`. The fourth is the `actor-only` claims signed ES256 with a P-256 key and the header `kid`, as kagent signs them (`issuer.go:80-81`); it answers HTTP 401 with `vfs.unauthenticated`. Each makes one verifier call and dispatches zero authorities.

- `tests/mcp/test_serve.py::test_an_actor_only_token_is_a_new_caller_for_each_session`: two actor-only tokens of the `actor-only` row's shape, whose `actorName` and `sub` name the sessions `session-0f8c` and `session-7a21` of one Agent, as kagent names a Session's actor (`client.go:322-323`). The two dispatched authorities have two different `subject_names` and two different `owner_key` values. Two of two distinct, so a grant to one does not reach the other.

- `tests/mcp/test_serve.py::test_no_identity_shape_reaches_a_grant_its_subject_does_not_hold`, the leak test. A new fixture `closed_fs` builds an `InMemoryStorage` router with posture `none` at `/`, one file in each of `/alice`, `/agent`, `/bob` and `/etl`, and a `read` grant on each folder to `alice`, `agent-7`, `bob` and `etl` in turn. It serves with `allow_anonymous=True` and an `actor_for_client` that returns `"bob"` for `"x"` and every other `client_id` unchanged, so the `client id named for a grantee` and `actor-only` rows run under the actor `agent-7`. Each row reads all four files through `/mcp/verbs` and asserts that the files it reads are exactly those shown. Every other read by a named row is `vfs.not_found`, as `read` at `none` is (`documentation/reference/access-levels.md:24-26`). Each named row also reads `/absent/nope.md`, and that refusal equals, as JSON, the refusal of each file the row may not read once each path string in both is replaced by one placeholder, so a hidden file cannot be told from an absent one (precedent `tests/mcp/test_serve.py:1000-1001`). A subject set of two is not a token shape: the door admits one subject, and sets come only from attestation, which this part does not touch.

| Row | Token | Files read |
|---|---|---|
| exchange | `sub="alice"`, `act={"sub": "agent-7"}` | `/alice` only |
| exchange, nested | `sub="alice"`, `act={"sub": "agent-7", "act": {"sub": "bob"}}` | `/alice` only |
| client id named for a grantee | `sub="alice"`, `client_id="agent-7"` | `/alice` only |
| client id mapped to a grantee | `sub="alice"`, `client_id="x"`, mapper returns `"bob"` | `/alice` only |
| actor-only | the `actor-only` row's claims, `client_id="agent-7"` | none |
| client credentials | `sub="etl"`, `kind="service"` | `/etl` only |
| control: the agent itself | `sub="agent-7"`, `kind="service"` | `/agent` only |
| control: bob | `sub="bob"` | `/bob` only |
| anonymous | no `Authorization` header | none; each refusal `vfs.unauthenticated` (`tests/mcp/test_serve.py:1030-1037`) |

   Counted across the nine rows: 44 reads; 7 return content; 33 are `vfs.not_found`, 25 of them for files and 8 for the absent path; 4 are `vfs.unauthenticated`; and no response body carries the text of a file its row may not read. The two controls show each grant is live, so each refusal is the shape's doing. Mutation: judge the actor in place of the subjects, `subjects = (authority.actor.sub,)` at `src/vfs/storage/backends/database/rights.py:372`. The two exchange rows and the `client id named for a grantee` and `actor-only` rows then read `/agent`, the `client id mapped to a grantee` row reads `/bob`, and the `control: bob` row, whose actor is `service:mcp`, reads nothing. Adding the actor to the subjects instead would not widen anything: a subject set is judged by the meet of its members' rights, not the union (`src/vfs/storage/grants.py:608-609`, `:628-630`), so that mutation only narrows.

- No Postgres leg is named. Nothing here touches storage: the mapping is done before any storage is called, and the rights judge it reaches is the one the Postgres leg already runs.

- The docstrings and the corrected section are checked by `scripts/docs.sh check`, which fails on a dead link or a docstring the renderer cannot draw (AGENTS.md, "Tooling").

## Scope

In:

- `tests/mcp/test_serve.py`: the fixtures `shape_edge` and `closed_fs`, and the four tests above, under a new banner "Identity shapes a gateway sends".
- `tests/test_authority.py`: the nested-chain test.
- `src/vfs/mcp/serve.py` and `src/vfs/authority.py`: the three docstrings of decision 7, and nothing else.
- `documentation/how-to/expose-over-mcp.md`: the section "Per-Request Authentication and Actor Derivation".

Out:

- The end-to-end how-to page: [part 6](part-6-a-how-to-page-shows-a-gateway-in-front-of-vfs-end-to-end.md).
- The discovery document and challenge text: part 2. The JWKS verifier, its flags and its algorithms: part 3. The trace columns: part 5.
- A mapping hook for actor-only tokens, or a kagent identity adapter: a separate spec if taken up (decision 6).
- Reading `azp` or `cid`, inferring a service kind, a default `service` kind for an agent, or a second issuer: Choices to confirm; each would be its own small spec.
- An executed run with agentgateway or kagent in front of vfs: named in the plan's "Not in this plan".

## What the docs must say

- **`documentation/how-to/expose-over-mcp.md`, "Per-Request Authentication and Actor Derivation" (lines 86-98).** The table of decision 2, in prose around it. The precedence of decision 3. The fallback named `Principal("service:mcp", kind="service")`. An actor from `act` takes the kind `act` declares, `user` when it declares none, and the issuer must control `kind`. A nested `act` is not read. One issuer serves one principal space. Only `client_id` is read, not `azp`. The three warnings of decision 9. The actor-only shape is unsupported, and why.
- **The docstrings of `vfs.mcp.serve`, `serve()` and `authority_from_token`**, as decision 7 words them.

## Not checked

- The specs of parts 2, 3, 5 and 6 did not exist in this folder when this spec was first written. Their links name the paths the plan gives them.
- Substrate's own source was not read, only kagent's test issuer and verifier. Whether the production Actor JWT carries `client_id` was not seen; it would change only row (c)'s actor, never its subjects.
- No source showed an issued token with `act`, with `kind`, or with `client_id` beside a person's `sub`. Those claims are marked unverified in the test table.
- Which issuers write `client_id`, `azp` or `cid` was not re-read; the agent-naming study is the source.
- No test was run, the Rust extension was not built, no gateway was run, and `scripts/docs.sh check` was not run.

## Choices to confirm

1. **A hook for actor-only tokens.** Options: document as unsupported; or add a host hook mapping a verified actor-only token to a stable service subject, through kagent's identity lookup. Taken: unsupported, because adding a hook later is additive, and a useful hook needs async network I/O with a cache and budget at the edge (decision 6).
2. **What kind an agent named in `act` gets from an issuer that emits no `kind` claim.** No exchange source writes `kind` (the sources section), so this is the case for every real exchanged token. Options: `user`, as today and as decision 4 of the verified-token spec rules; or `service`, which the agent-naming study's F39 favours, since every system it read types an acting app as an application. Taken: `user`, with the docs corrected to match, because it reverses no ruled decision. The change is one line in `_actor`. It moves only labels, because an actor holds no rights: the authored provenance (`src/vfs/authority.py:494-496`), the call log's `actor_kind`, and the session owner (`src/vfs/mcp/serve.py:572-580`). Taking `service` would be a named departure from that decision for `act` and waits for a ruling.
3. **A deployment with two issuers.** For example a gateway's issuer for people beside kagent's Substrate issuer for agents. Options: one issuer per principal space, as the verified-token spec's choice 1 takes and the code holds (`PyJWTVerifier` takes one `issuer`; `HttpTransport` one verifier); or a verifier over several issuers, with a rule for colliding names. Taken: one issuer. Two issuers admit two parties who can mint the same bare `sub`, so one could take the other's grants unless names are qualified, which would change every stored id. A multi-issuer verifier can be added later beside the one-issuer one. The second issuer in the example serves only the unsupported actor-only shape, so nothing supported waits on it.
4. **Inferring a service for client credentials.** Options: no inference, so an issuer writes `"kind": "service"`; or treat a token whose `sub` equals its `client_id` as a direct service. Taken: no inference, because decision 4 of the verified-token spec requires an issuer-controlled `kind`, and RFC 9068 has no standard marker (the agent-naming study, F3). Grants are the same either way; only the record differs.
5. **`azp` and `cid` beside `client_id`.** Options: read only `client_id`, the claim RFC 9068 requires; or fall back to `azp`, then `cid`. Taken: `client_id` only. The text tells a host whose issuer writes `azp` to add a `client_id` claim at the issuer or the gateway. A fallback added later is additive.

## Revised after review

[The review](reviews/2026-12-15-part-4-spec-review.md) of `92e3b33a` ended "Not yet". Each finding was applied as follows.

- **M1, the leak test's mutation narrowed rights.** Taken as the review wrote it: the mutation now judges the actor in place of the subjects, and the spec states the outcome row by row, with the reason the old mutation only narrowed.
- **M2, the actor-only fixture named an Agent.** Taken as the review wrote it: the fixture's `sub` and `actorName` are `session-0f8c`, the per-session test uses two sessions of one Agent, and the sources section, the problem and decision 2 cite `client.go:322-323` and `substrate_init.go:98` for the session form and the pool.
- **L1, the leak fixture's mapper.** Taken as written: `closed_fs` maps `"x"` to `"bob"` and leaves every other `client_id` unchanged.
- **L2, no anonymous row and no absent path.** Taken, with one change: the absent-path refusal is compared with each hidden file's after path strings are replaced by one placeholder, because a refusal may name its path. The counts are updated to 44 reads.
- **L3, two table cells and the row count.** Taken as written.
- **L4, cache eviction.** Taken as written, in Cost.
- **L5, today's tests.** Taken as written, in "What the code does today", with the callback-claims lines added.

## One line

Five identity shapes a gateway can send are pinned at the HTTP edge with signed tokens built from the gateways' own code, and written into the reference text, four supported and the actor-only shape documented as unsupported, with no rule of identity changed.
