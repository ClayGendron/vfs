# A how-to page shows a gateway in front of vfs end to end

A draft, written on 2026-12-15. It is not reviewed, and nothing is built. It was checked against `dev` at `c279eb26`. It is part 6 of [the plan](plan.md) and reads that page first. It is built last, after parts 2 to 5. It serves lesson 7.1 of [the Solo.io research memo](../2026-12-15-solo-io-prior-art/2026-12-15-solo-io-governs-the-call-between-agent-and-tool-and-vfs-judges-the-rows-behind-it.md), "Say 'behind your agent gateway' and make the join concrete". It is documentation only: one new page, one navigation entry and two links.

## The outcome wanted

A host that runs an agent gateway reads one page and puts vfs behind it. The page walks the whole path in the order a host sets it up: the token issuer both sides trust, the discovery document a client reads, the rotating keys vfs verifies against, the identity shape the gateway sends, and the trace id that joins the gateway's record to vfs's row. Each step links to the reference text that holds its detail, and the page repeats none of it.

The host sees one page instead of four specs. The page states one idea first and again at its end: the gateway decides whether a call may happen, and vfs decides what the call may touch.

## Builds on

Every dependency below is specified in this folder and not built. Part 6 is built after all four have landed on `dev`. Where a part's built names differ from its spec, the page follows the code.

- **[Part 2, discovery](part-2-an-mcp-client-that-has-no-token-finds-the-issuer-from-the-document-vfs-serves.md).** Relied on, as the plan states it: vfs over HTTP serves an RFC 9728 protected-resource metadata document naming its resource and authorization servers, and every 401 points at it.
- **[Part 3, rotating keys](part-3-a-token-signed-by-a-rotating-key-is-verified-from-the-issuers-published-key-set.md).** Relied on, as the plan states it: an opt-in shipped verifier reads an issuer's JWKS over HTTPS, keeps it in a bounded cache, and keeps every check `PyJWTVerifier` makes.
- **[Part 4, identity shapes](part-4-each-identity-shape-a-gateway-sends-becomes-one-documented-caller.md).** Relied on: its decision 2, the table of five identity shapes, printed in the section "Per-Request Authentication and Actor Derivation" of [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md); its decision 1, four shapes supported and the actor-only shape not; and its choice 3, one issuer per principal space.
- **[Part 5, trace id](part-5-a-calls-row-carries-the-trace-id-its-request-arrived-with.md).** Relied on, as the plan states it: a call served over MCP stores the W3C trace id and parent span id it arrived with in its `vfs_calls` row.
- **The pages it sits beside, built on `dev`.** [Expose VFS Over MCP](../../documentation/how-to/expose-over-mcp.md), 292 lines, covers serving: transports, endpoints, authentication, the open-mount guard and the tools. [Take VFS to Production](../../documentation/how-to/take-vfs-to-production.md), 112 lines, covers storage: the root's database, the engine, retention and rebuild. Neither covers the network in front of vfs.

## The problem

Each of parts 2 to 5 documents its own surface in its own reference text. A host putting vfs behind a gateway needs all four, in one order, and needs to know how they meet: the issuer the discovery document names must be the issuer whose keys vfs reads, which must be the issuer that writes the identity shape. Nothing says that today, because none of the four exists yet, and when they do exist they will sit in four places. Lesson 7.1 of the memo found that vfs should say outright that it sits behind a gateway, not in its place. This page is where it says so.

## Decisions

1. Decided 2026-12-15: the page is a new how-to, `documentation/how-to/put-an-agent-gateway-in-front-of-vfs.md`, titled "Put an Agent Gateway in Front of VFS". It is not a section of Expose VFS Over MCP. That page already spans serving end to end at 292 lines, and a gateway is a task a host does after serving works, across the issuer and the gateway as well as vfs. Nor is it a section of Take VFS to Production, which is about storage and names no network. Each how-to is one task under an imperative title in title case ("Expose VFS Over MCP", "Take VFS to Production"), and the project is "VFS" in prose ([how we name things](../../documentation/maintainers/how-we-name.md)).

2. Decided 2026-12-15: the page is listed in `documentation/navigation.json` directly after `/how-to/expose-over-mcp`, because it begins where that page ends.

3. Decided 2026-12-15: the page holds these sections, in this order, each in prose as [how we document](../../documentation/maintainers/how-we-document.md) requires.
   - An opening paragraph: the gateway decides whether a call may happen, and VFS decides what the call may touch.
   - "Before You Begin": VFS served over Streamable HTTP as Expose VFS Over MCP shows, one token issuer that the gateway and VFS both trust, and a gateway.
   - "Step 1: Choose the Token Issuer": one issuer per principal space, from part 4's choice 3, and why: grants are keyed by bare name.
   - "Step 2: Let a Client Find the Issuer": part 2's settings, as built, and what a client does with the document.
   - "Step 3: Verify Tokens Against the Issuer's Rotating Keys": part 3's verifier and flags, as built.
   - "Step 4: Send an Identity Shape VFS Supports": a short paragraph naming the recommendation (token exchange when an agent acts for a person; client credentials with `"kind": "service"` for a pipeline; never the actor-only shape), and a link to part 4's table in Expose VFS Over MCP. The table is not copied.
   - "Step 5: Follow One Call From the Gateway to Its Row": part 5's columns, as built, beside the call log's actor and subjects.
   - "What Stays With the Gateway": rate limits, tool allowlists, LLM traffic and tool federation, each one sentence.
   - "What You Did": one line per step, in the form Take VFS to Production ends with.

4. Decided 2026-12-15: the page names two gateways by their own terms, and configures neither in full. For agentgateway it names the backend authentication kinds `Passthrough`, `oauthTokenExchange`, `oauthClientCredentials` and `jwtSign` (`../../../agentgateway/crates/agentgateway/src/http/auth/mod.rs:74`, `:101`, `:104`, `:107`, read at `17c9baa`). For kagent it names token passthrough, the Actor JWT and token exchange (the kagent study, lesson 2). A configuration file for either would be written from their documentation, would drift with their releases, and was never run against vfs (the plan, "Not in this plan"). The page links each project's own documentation instead.

5. Decided 2026-12-15: the page holds one code example, a Python `HttpTransport` built with part 2's and part 3's settings as built, and no other. The example is the one place the four parts meet in code. Its names are copied from the landed code when the page is written, never from a spec.

6. Decided 2026-12-15: two existing pages each gain one link and no other change. The section "Per-Request Authentication and Actor Derivation" of Expose VFS Over MCP ends with a sentence linking to the new page. The "Before You Begin" of the new page links back. Take VFS to Production gains one sentence in "What You Did" pointing a host that serves agents over HTTP to the new page.

## Tests

The page has no behaviour, so its test is the docs gate. `scripts/docs.sh check` exports the API, builds the site, type-checks the app and runs its tests, and fails on a dead link, a page missing from navigation, or a glossary link to an undefined term (AGENTS.md, "Tooling"). It is run before the pull request and passes. The one code example uses only names a test already pins: part 2's and part 3's construction tests, which those parts own.

## Scope

In: `documentation/how-to/put-an-agent-gateway-in-front-of-vfs.md`, `documentation/navigation.json`, and one sentence each in `documentation/how-to/expose-over-mcp.md` and `documentation/how-to/take-vfs-to-production.md`.

Out: every surface of parts 2 to 5 and its reference text, which those parts write; part 4's table, which stays in Expose VFS Over MCP; and any configuration file for a gateway (decision 4).

## Not checked

- Parts 2, 3 and 5 were not written when this spec was, and part 4 was being written beside it. The page's settings and columns are therefore not named here.
- `scripts/docs.sh check` was not run, and `bun` was not checked on this machine.
- No gateway was run in front of vfs.

## Choices to confirm

1. **A new page or a section.** Options: a new how-to; a section of Expose VFS Over MCP; or a section of Take VFS to Production. Taken: a new how-to (decision 1). A page is cheaper to fold into another later than a long section is to lift out, since links to a section anchor would break.
2. **Gateway configuration on the page.** Options: name each gateway's mechanisms and link its documentation; or give a working configuration for one gateway. Taken: name and link (decision 4), until an executed run with a gateway exists to copy from.

## One line

One new how-to page, built last, walks a host through putting vfs behind an agent gateway (issuer, discovery, rotating keys, identity shape, trace id), linking each part's reference text and repeating none of it.
