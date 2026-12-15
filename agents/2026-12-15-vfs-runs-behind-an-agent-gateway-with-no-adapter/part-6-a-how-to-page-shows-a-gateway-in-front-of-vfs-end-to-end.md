# A how-to page shows a gateway in front of vfs end to end

A draft, written on 2026-12-15 and revised the same day after [its review](reviews/2026-12-15-part-6-spec-review.md), which read it at `92e3b33a` and ended "Not yet" on two Medium and seven Low findings; each is applied, as "Revised after review" lists. It is not reviewed again, and nothing is built. It was checked against `dev` at `c279eb26`, and against parts 2 to 5 as they stand in this folder after their own reviews. It is part 6 of [the plan](plan.md) and reads that page first. It is built last, after parts 2 to 5. It serves lesson 7.1 of [the Solo.io research memo](../2026-12-15-solo-io-prior-art/2026-12-15-solo-io-governs-the-call-between-agent-and-tool-and-vfs-judges-the-rows-behind-it.md), "Say 'behind your agent gateway' and make the join concrete". It is one new page, one navigation entry, two links, and one test that reads the page's code example.

## The outcome wanted

A host that runs an agent gateway reads one page and puts vfs behind it. The page walks the path in the order a host sets it up: the token issuer both sides trust, the discovery document a client reads, the rotating keys vfs verifies against, the identity shape the gateway sends, and the trace id that joins the gateway's record to vfs's row. Each step states the few facts where the parts meet and links the reference text that holds the rest.

The host sees one page instead of four specs. The page states one idea first and again at its end: the gateway decides whether a call may happen, and vfs decides what the call may touch.

## Builds on

Every part below is specified in this folder, revised after its review, and not built. Part 6 is built after all four have landed on `dev`. Each fact the page states is quoted here by its part's decision number, so a disagreement can be read off this page. Where a part's built code differs from its spec, the page follows the code and this spec is corrected.

- **[Part 2, discovery](part-2-an-mcp-client-that-has-no-token-finds-the-issuer-from-the-document-vfs-serves.md).**
  - Terms: the resource URL is the URL a client uses to reach `/mcp`, and behind a gateway it is the gateway's public URL, not vfs's bind address.
  - Decision 1: `HttpTransport(resource_metadata=ResourceMetadata(resource_url, authorization_server))`, exported from `vfs.mcp`.
  - Decision 2: with no `resource_metadata`, nothing is served and every 401 stays plain `Bearer`.
  - Decisions 3 and 4: the resource URL is the token audience, and the one authorization server is the issuer the verifier trusts.
  - Decision 5: one document serves `/mcp` and `/mcp/verbs`.
  - Decision 9: `GET` only, with `cache-control: public, max-age=300`.
  - Decision 12: the metadata path is `/.well-known/oauth-protected-resource` followed by the resource URL's path; a gateway in front forwards it to vfs unchanged, or under uvicorn's `--root-path`, and vfs never rewrites a path.
  - Decision 14: every 401 carries `WWW-Authenticate: Bearer resource_metadata="<metadata URL>"` when `resource_metadata` is set.
  - Decision 15: `vfs serve --resource-url` (fallback `VFS_OAUTH_RESOURCE_URL`) is the audience; `--audience` or `VFS_JWT_AUDIENCE` beside it is a usage error; `--issuer` is published as the authorization server and must then pass the URL rule.
  - "What the code does today": agentgateway answers the well-known paths itself, with no token, and derives a document per request path (`../../../agentgateway/crates/agentgateway/src/mcp/auth.rs:25-38`, `:67-77`, as part 2 cites it).
- **[Part 3, rotating keys](part-3-a-token-signed-by-a-rotating-key-is-verified-from-the-issuers-published-key-set.md).**
  - Decision 1: `JWKSVerifier`, in `vfs.mcp.jwks`, exported from `vfs.mcp`; `PyJWTVerifier` stays offline.
  - Decision 5: `JWKSVerifier(*, issuer, audience, jwks_url, leeway=0, refresh_interval=300, min_refresh_interval=30, max_key_set_age=86_400, fetch_timeout=5, transport=None)`.
  - Decision 7: `jwks_url` is `https`, or `http` to a loopback IP literal only.
  - Decision 14: when the verifier cannot tell whether a `kid` is the issuer's, the edge answers 500 with `vfs.internal`, never 401.
  - Decision 15: the verifier's owner opens it with `async with`; `verify_token` on a verifier not opened raises, and the edge answers 500.
  - Decision 17: entering the verifier runs one fetch, and a failure raises `KeySetUnavailable`.
  - Decision 19: RS256 alone; kagent's ES256 Actor JWT is refused with 401.
  - Decision 21: `vfs serve --jwks-url` (fallback `VFS_JWT_JWKS_URL`) chooses `JWKSVerifier` and excludes `--public-key`; no flag sets the intervals or the timeout.
  - Decision 22: `vfs serve` opens the verifier before the database, so an issuer it cannot reach exits 1 before the store is touched.
- **[Part 4, identity shapes](part-4-each-identity-shape-a-gateway-sends-becomes-one-documented-caller.md).**
  - Decision 1: four shapes supported; the actor-only shape not.
  - Decision 2: the table of shapes, printed in "Per-Request Authentication and Actor Derivation" of [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md).
  - Decision 5: one issuer per principal space, carried from the verified-token spec's choice 1, which that spec takes and its build kept.
  - Decision 6: kagent's Actor JWT is the actor-only shape.
  - Decision 9: a gateway that signs its own tokens becomes the issuer vfs trusts, and its key can then name anyone.
- **[Part 5, trace id](part-5-a-calls-row-carries-the-trace-id-its-request-arrived-with.md).**
  - Decision 1: `vfs_calls` gains `trace_id` (32 lowercase hex) and `parent_span_id` (16 lowercase hex), null together; with agentgateway in front, `parent_span_id` equals the `span.id` of the gateway's own log record.
  - Decision 5: over MCP the `traceparent` header wins, and `params._meta["traceparent"]` is read when the header is absent or invalid.
  - Decision 10: the trace is recorded and never read for rights.
  - Decision 11: no index on `trace_id`; a lookup by trace runs inside a time window, and without one it reads the whole table.
  - "What the docs must say": `documentation/reference/call-log.md` gains the two columns and the query "Every call of one trace".
- **The pages it sits beside, built on `dev`.** [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md), 292 lines, covers serving, and after parts 2 and 3 holds the subsection "Let a Client Find the Issuer" (part 2, "What the docs must say") and the `--jwks-url` example beside "Streamable HTTP Key Rotation and Clock Skew" (part 3, "What the docs must say"). [Take VFS to Production](../../documentation/how-to/take-vfs-to-production.md), 112 lines, covers storage and names no network.
- **The page test support, built on `dev`.** `tests/support/pages.py` reads a page's fenced blocks with `fences` (`tests/support/pages.py:36-42`, `:68`), and `tests/documentation/test_record_pages.py` holds pages to the code (`tests/documentation/test_record_pages.py:229`).

## The problem

Each of parts 2 to 5 documents its own surface in its own reference text. A host putting vfs behind a gateway needs all four, in one order, and needs to know where they meet. Four joins decide whether the deployment works, and no single page states them.

- **One issuer, three places.** The issuer that part 2 publishes, the issuer whose keys part 3 reads, and the issuer that writes part 4's identity shape must be one issuer. Otherwise a client fetches tokens vfs refuses.
- **One resource URL.** It is the gateway's public URL, it is the token audience, and the metadata path is derived from it. A gateway that rewrites the path, or a host that sets vfs's bind address as the resource URL, breaks discovery.
- **Two documents can answer.** A gateway that authenticates MCP itself, as agentgateway does, answers the well-known path before vfs sees it. If its document names another resource or issuer than vfs's, clients follow the gateway's.
- **An issuer outage is 500, not 401.** A host that reads 500s as a vfs fault, rather than as an unreachable issuer, looks in the wrong place.

Lesson 7.1 of the memo found that vfs should say outright that it sits behind a gateway, not in its place. This page says so, and states the four joins.

## Decisions

1. Decided 2026-12-15: the page is a new how-to, `documentation/how-to/put-an-agent-gateway-in-front-of-vfs.md`, titled "Put an Agent Gateway in Front of VFS". It is not a section of Expose VFS Over MCP: that page already spans serving end to end at 292 lines, and a gateway is a task a host does after serving works, across the issuer and the gateway as well as vfs. Nor is it a section of Take VFS to Production, which is about storage and names no network. Each how-to is one task under an imperative title in title case, and the project is "VFS" in prose ([how we name things](../../documentation/maintainers/how-we-name.md)).

2. Decided 2026-12-15: the page is listed in `documentation/navigation.json` directly after `/how-to/expose-over-mcp`, because it begins where that page ends.

3. Decided 2026-12-15: the page holds these sections, in this order, each in prose as [how we document](../../documentation/maintainers/how-we-document.md) requires, each stating the facts listed under it and linking where shown.
   - **An opening paragraph.** The gateway decides whether a call may happen, and VFS decides what the call may touch. agentgateway and kagent's egress layer are two examples of what sits in front of VFS, beside any gateway that follows the MCP authorization specification. The page claims no affiliation with either and endorses neither.
   - **"Before You Begin".** VFS served over Streamable HTTP, linking [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md); one token issuer that publishes a JWKS over HTTPS; a gateway.
   - **"Step 1: Choose the Token Issuer".** One issuer per principal space, as the verified-token spec's choice 1 rules and part 4's decision 5 carries, and why: grants are keyed by bare name, so a second issuer could mint another's name. The same issuer is published in Step 2, read in Step 3 and writes the shape of Step 4. A gateway that signs its own tokens, as agentgateway's `jwtSign` does, is then that issuer, and its key can name anyone (part 4, decision 9).
   - **"Step 2: Let a Client Find the Issuer".** The resource URL is the gateway's public URL of `/mcp`, and it is the token audience (part 2, Terms and decision 3). The metadata path and the challenge (decisions 12 and 14). One document serves both endpoints (decision 5). `--resource-url` with its fallback `VFS_OAUTH_RESOURCE_URL`, given instead of `--audience` (decision 15). The gateway forwards the metadata path to VFS unchanged (decision 12). Where the gateway serves its own document: see decision 4 below. Links "Let a Client Find the Issuer" in Expose VFS Over MCP.
   - **"Step 3: Verify Tokens Against the Issuer's Rotating Keys".** `--jwks-url` with its fallback `VFS_JWT_JWKS_URL`, which excludes `--public-key` (part 3, decision 21). HTTPS only (decision 7). The defaults: a refresh every 300 seconds, at most one fetch every 30 seconds for an unknown key, a key set trusted for a day without a successful fetch, a 5-second fetch timeout (decision 5). RS256 alone, so kagent's ES256 tokens are refused (decision 19). `vfs serve` will not start when the first fetch fails, and exits 1 (decisions 17 and 22). An issuer that cannot be reached while serving gives 500 with `vfs.internal`, not 401 (decision 14). Links Step 6 of Expose VFS Over MCP for the command line. The section ends with the page's one code example (decision 5 below).
   - **"Step 4: Send an Identity Shape VFS Supports".** Token exchange when an agent acts for a person; client credentials with `"kind": "service"` for a pipeline; never the actor-only shape, which kagent's Actor JWT is (part 4, decisions 1 and 6). The table is linked in "Per-Request Authentication and Actor Derivation" of Expose VFS Over MCP and not copied. agentgateway's backend authentication kinds `Passthrough`, `oauthTokenExchange`, `oauthClientCredentials` and `jwtSign` are named as the means to each shape (`../../../agentgateway/crates/agentgateway/src/http/auth/mod.rs:74`, `:101`, `:104`, `:107`, read at `17c9baa`), with part 4's `jwtSign` warning repeated where `jwtSign` is named. kagent's token passthrough and token exchange are named as its two supported means (the kagent study, lesson 2).
   - **"Step 5: Follow One Call From the Gateway to Its Row".** The columns `trace_id` and `parent_span_id` (part 5, decision 1). The `traceparent` header wins over `_meta` (decision 5). With agentgateway, `parent_span_id` is the `span.id` of its log record (decision 1). There is no index, so the lookup takes a time window, as the query "Every call of one trace" on [Call Log](../../documentation/reference/call-log.md) shows (decision 11). The trace is never read for rights (decision 10).
   - **"What Stays With the Gateway".** Rate limits, tool allowlists, LLM traffic and tool federation, one sentence each, from the plan's list.
   - **"What You Did".** One line per step, in the form Take VFS to Production ends with, and the opening idea said again.

4. Decided 2026-12-15: where the gateway can serve its own protected-resource document, one document is served per deployment, and the page tells the host which. A gateway that authenticates MCP requests itself answers the 401 a client sees, and so serves the document the client reads; agentgateway does, at the well-known paths, with no token (part 2, "What the code does today"). Then the gateway's document must name the same resource URL and the same issuer that VFS is given with `--resource-url` and `--issuer`, and VFS's own document, still served, is not reached; `--resource-url` stays, because it is VFS's audience (part 2, decision 15). A gateway that passes requests through without authenticating them forwards the metadata path to VFS, and VFS serves the document (part 2, decision 12). The rule follows from where the 401 comes from: the party that refuses the call is the party whose challenge and document the client reads. The page states both cases in one paragraph of Step 2.

5. Decided 2026-12-15: the page holds one code example, a Python fence that closes Step 3, and no other. It imports `HttpTransport`, `JWKSVerifier`, `ResourceMetadata` and `serve` from `vfs.mcp`, opens the verifier with `async with JWKSVerifier(issuer=..., audience=..., jwks_url=...) as verifier:`, and calls `serve(fs, transport=HttpTransport(token_verifier=verifier, resource_metadata=ResourceMetadata(...)))` inside that block, as part 3's decision 15 requires: `serve` and `HttpTransport` never open the verifier. The audience is the resource URL (part 2, decision 3). No line is wider than 64 characters. Steps 2 and 3 name `--resource-url` and `--jwks-url` in prose with their fallbacks, and link Step 6 of Expose VFS Over MCP for the command line, so the page shows no second command. Names are copied from the landed code when the page is written, never from a spec.

6. Decided 2026-12-15: the example is checked by a new test that reads it, not run. Running it needs a reachable JWKS and a server, which a page fence cannot carry; parsing it is cheap and catches the failures that matter: a name that left `vfs.mcp`, a keyword that does not exist, and a verifier left unopened. The test is `tests/documentation/test_gateway_page.py`, decided under Tests. It sits under `tests/`, so the pull request that adds it runs the Tests workflow (`.github/workflows/test.yml:14-22`), and so does every later change to `src/vfs/mcp`.

7. Decided 2026-12-15: the page names two projects by their own terms and configures neither in full. A configuration file for either would be written from their documentation, would drift with their releases, and was never run against vfs (the plan, "Not in this plan"). The page links each project's own documentation instead.

8. Decided 2026-12-15: two existing pages each gain one link and no other change. The section "Per-Request Authentication and Actor Derivation" of Expose VFS Over MCP ends with a sentence linking to the new page. Take VFS to Production gains one sentence after its "What You Did" list, pointing a host that serves agents over HTTP to the new page. The new page's "Before You Begin" links back to Expose VFS Over MCP.

## Tests

- `tests/documentation/test_gateway_page.py::test_the_gateway_pages_example_names_only_what_vfs_mcp_exports`. It takes the page's Python fences with `tests.support.pages.fences` and asserts there is exactly one. It parses it with `ast.parse` and compiles it with `ast.PyCF_ALLOW_TOP_LEVEL_AWAIT`, so a syntax error fails. It asserts that every name imported from `vfs.mcp` is in `vfs.mcp.__all__`, and that the set imported is exactly `{"HttpTransport", "JWKSVerifier", "ResourceMetadata", "serve"}`. Four of four.
- `tests/documentation/test_gateway_page.py::test_the_gateway_pages_example_passes_only_real_keywords`. For each call in the fence to `JWKSVerifier`, `HttpTransport`, `ResourceMetadata` and `serve`, every keyword is a parameter of `inspect.signature` of the imported object. A keyword count of zero unknown.
- `tests/documentation/test_gateway_page.py::test_the_gateway_pages_verifier_is_opened_around_serve`. The one `JWKSVerifier(...)` call is the context expression of an `async with`, and the one `serve(...)` call lies inside that block's body, by the AST. One of one each. A fence that builds the verifier without `async with` fails here, which is the 500-on-every-call failure of part 3's decision 15.
- `uv run pytest tests/scripts/test_docs_site.py`: holds every code line of every page to 64 characters (`tests/scripts/test_docs_site.py:40`, `:70`), which `scripts/docs.sh check` does not.
- `scripts/docs.sh check`: exports the API, builds the site, type-checks the app and runs its tests; it fails on a dead link, a page missing from navigation, or a glossary link to an undefined term (AGENTS.md, "Tooling"). It neither runs nor parses a Python fence under `documentation/`, which is why the three tests above exist.
- Each of the three tests is seen failing before it is committed, against a copy of the page with the fault put in: an import of a name not exported, an unknown keyword, and a verifier built outside `async with`.

## Scope

In: `documentation/how-to/put-an-agent-gateway-in-front-of-vfs.md`; `documentation/navigation.json`; one sentence each in `documentation/how-to/expose-over-mcp.md` and `documentation/how-to/take-vfs-to-production.md`; `tests/documentation/test_gateway_page.py`.

Out:

- Every surface of parts 2 to 5 and its reference text, which those parts write.
- Part 4's table, which stays in Expose VFS Over MCP.
- Any configuration file for a gateway (decision 7).
- `docs/how-to/expose-over-mcp.md` and the rest of the mkdocs tree under `docs/`. The page is written in `documentation/` alone, which the docs app publishes.

## Not checked

- Parts 2 to 5 were read in their revised text in this folder, not as built. A name that changes in a build changes this spec and the page.
- agentgateway's behaviour when it serves the well-known path was read from part 2's citations, not from agentgateway's source again, and was not run.
- `scripts/docs.sh check` was not run, `bun` was not checked on this machine, and the three tests were not run.
- No gateway was run in front of vfs.

## Choices to confirm

1. **A new page or a section.** Options: a new how-to; a section of Expose VFS Over MCP; or a section of Take VFS to Production. Taken: a new how-to (decision 1). A page is cheaper to fold into another later than a long section is to lift out, since links to a section anchor would break.
2. **Gateway configuration on the page.** Options: name each project's mechanisms and link its documentation; or give a working configuration for one gateway. Taken: name and link (decision 7), until an executed run with a gateway exists to copy from.
3. **Checking the example by reading or by running.** Options: parse it and hold its names and its `async with` to the code (taken); or run it against a fake JWKS transport, which would put a `transport=` argument into the example that no host writes. Taken: parse, because the example then stays what a host would type. Running it is additive later through a fixture that patches the network.

## Revised after review

[The review](reviews/2026-12-15-part-6-spec-review.md) of `92e3b33a` ended "Not yet". Each finding was applied as follows.

- **M1, no fact of parts 2, 3 and 5 named.** Builds on now quotes each fact the page states by its part's decision number. Decision 3 lists the facts and links of each step. New decision 4 rules which party serves the document when the gateway can. The problem names the four joins. Not checked is brought up to date.
- **M2, no gate reads the example.** Decision 5 states the `async with` lifecycle from part 3's decision 15. New decision 6 and three tests in `tests/documentation/test_gateway_page.py` parse the fence and hold its imports, keywords and `async with` to the code. Tests names `tests/scripts/test_docs_site.py` beside `scripts/docs.sh check`.
- **L1, a choice cited as a ruling.** Step 1 now cites the verified-token spec's choice 1 and part 4's decision 5.
- **L2, `jwtSign` without its warning.** Steps 1 and 4 carry part 4's decision 9.
- **L3, kagent framed as a gateway.** The opening names agentgateway and kagent's egress layer as examples beside any gateway following the MCP authorization specification, claims no affiliation, and Step 4 ties kagent's Actor JWT to the unsupported shape.
- **L4, a pointer inside "What You Did".** The sentence goes after that list (decision 8).
- **L5, parts 2 and 5 named part 4 as the writer.** Already corrected in those parts' own revisions (part 2, "Revised after review", L1; part 5, "Revised after review", M1); both now name part 6. Nothing more to apply here.
- **L6, the `docs/` tree.** Scope's Out names it.
- **L7, the example has no step.** The example closes Step 3; Steps 2 and 3 name the flags in prose and link Step 6 of Expose VFS Over MCP (decision 5).

## One line

One new how-to page, built last, walks a host through putting vfs behind an agent gateway (issuer, discovery, rotating keys, identity shape, trace id), states the four joins where the parts meet with each fact cited to its part, and a test holds its one code example to the code.
