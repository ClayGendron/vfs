# The token verifier takes a key set by URL and a leeway, and one rule reads the caller from what it proved

A draft, written on 2026-12-08. It is not reviewed, and nothing is built. It was checked against `dev` at `c6a16bb4`, which `src/`, `tests/` and `pyproject.toml` of this checkout match with no difference. It is spec 3 of [the plan](plan.md) and serves [roadmap stories](../../context/standards/roadmap.md) I1 (the trust edge, built, extended here) and I2, gate b. It is converted from [the earlier draft of 2026-12-04](../2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/spec.md), which predates two rulings of 2026-12-08: the key set is fetched by URL, and the leeway defaults to 60 seconds. It rests on [the built token door](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), on [study 03](research/studies/03-servers-that-act-for-many-callers.md), on points 6, 7 and 9 of [the research memo](research/2026-12-08-serve-is-buildable-as-ruled-on-the-sdks-low-level-server-and-the-evidence-changes-fifteen-points-of-the-draft.md), and on five probes run for it, kept with their output under [experiments/03-key-set-fetch](research/studies/experiments/03-key-set-fetch/). It was brought into agreement with [spec 1](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md) as that draft stood on 2026-12-08, and cites it by decision number.

## The outcome wanted

A host builds one verifier from three facts about its identity provider: the issuer, the audience and the URL of the published signing keys. The provider rotates its signing key and no caller is refused and no server is restarted. A token stamped by a clock a few seconds ahead of the server's is proved. A token that fails is refused with one answer that says nothing of why, and the log says why in one word. Every call proved over HTTP then runs for the subject the token names, with an actor that is always named: the one the token carries, or `service:mcp`. No claim but the subject's own changes what the call may read or write.

This is seen in three places. `PyJWTVerifier(issuer=..., audience=..., jwks_url=...)` is the call of [the HTTP guide](../../documentation/how-to/serve-many-people-over-http.md), step 3. The claims table of [the reference page](../../documentation/reference/mcp-server.md), "The Caller of a Request", is what `authority_from_token(claims, default_actor=MCP_ACTOR)` returns. The log line of the guide's step 8, `actor=claude-code` for one caller and `actor=service:mcp` for another, is the actor this spec reads, written by the record of spec 1's decision 34.

## Builds on

- [A verified token becomes an authority at the edge and nowhere else](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), built on `dev`. Its decision 1 gives `authority_from_token`, its decision 5 the two refusals, its decision 6 the protocol, its decision 7 the one-key verifier this spec widens, and its decision 8 the 16 KiB token budget. The code is `src/vfs/mcp/auth.py:79-126` and `src/vfs/authority.py:286-333`.
- [A bare authority constructor is closed by a door token](../2026-11-25-a-bare-authority-constructor-is-closed-by-a-door-token/spec.md), built on `dev`. Each door passes `door=_DOOR` at exactly one site, and only the token door writes `provenance="edge"`; two lint tests hold both (`tests/base/test_authority.py:385-398`, `:401-414`).
- `pyjwt[crypto]>=2.10.1,<3` in the `mcp` extra (`pyproject.toml:66`); 2.15.1 is installed. The three library calls this spec uses were run at the floor and as installed, with the same result ([probe E](research/studies/experiments/03-key-set-fetch/e_pyjwt_floor.out)).
- It waits for nothing. [Spec 1](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md) waits for it and calls two things it owns, both in the `request_caller` of its decision 12: `await verifier.verify_token(token)` (decisions 2 and 18 here) and `authority_from_token(claims, default_actor=MCP_ACTOR)` (decisions 19 to 22 here). Its "Builds on" lists what it relies on by this spec's decision numbers, and each item was checked against the text below. Build order on the serving side: 3, 1, 2.

## Terms

- **Key set**: the JSON document an issuer publishes with its public signing keys, an object whose `keys` member is a list of keys (a JWK Set, RFC 7517).
- **`kid`**: the key id. A key in a key set may carry one, and a token's header may carry one to say which key signed it (RFC 7515 section 4.1.4).
- **Leeway**: the seconds of difference between the issuer's clock and the server's that a time check forgives.
- **Proven claims**: the mapping a verifier returns when it succeeds. Nothing else is ever handed to the token door.
- **Subject** and **actor**: the principal whose grants a call runs under, and the program recorded as making the call. The actor holds no grant of its own.
- **Plain reading** and **delegated reading**: the two ways the token door reads proven claims. The plain reading is the built one, in which a token with no `act` claim makes the subject its own actor. The delegated reading, added here, always names an actor other than by default.
- **Held**, **fresh**: a fetched key set is held for an hour after it was fetched and fresh for the first five minutes of that hour.
- **Fetch**: one HTTP GET of the key set, with its parse. A fetch is counted where it starts.

## What the code does today

- `PyJWTVerifier(*, issuer, audience, public_key)` takes one RSA public key as PEM and parses it once (`src/vfs/mcp/auth.py:103-106`, `:145-156`). `audience` is one nonblank string (`:105`, `:138-142`); a list is refused (`tests/mcp/test_auth.py:338`).
- It decodes with `algorithms=[ALGORITHM]`, which is `"RS256"`, and with the literal `leeway=0` (`src/vfs/mcp/auth.py:51`, `:116`, `:119`). A test pins the zero (`tests/mcp/test_auth.py:223-233`).
- It never reads the token's header: a `kid`, `jku` or `x5u` selects nothing and no socket is touched (`src/vfs/mcp/auth.py:7-9`; `tests/mcp/test_auth.py:257-287`).
- Every failure returns the same `classified(ErrorKind.unauthenticated)` and nothing is logged (`src/vfs/mcp/auth.py:110-126`, `:134-135`).
- Run on this tree: a token whose `iat` is two seconds ahead is refused, and a token signed by a second key of the same issuer is refused ([study 03's probe](research/studies/experiments/03-actor-and-leeway/probe.out), answers 1 and 2).
- `authority_from_token(claims)` makes the subject its own actor when the token has no `act` claim (`src/vfs/authority.py:324`). It reads `sub`, `kind`, `scope` and the outer `act` object, and no `client_id` or `azp` (`:318-320`, `:483-494`). Run: claims with `client_id` and `azp` and no `act` give the actor `alice`, the subject ([the same probe](research/studies/experiments/03-actor-and-leeway/probe.out), answer 3).
- A defective actor refuses the whole token: `act` as a string, an `act.sub` of 300 characters and an `act.sub` of `system` are each `vfs.invalid` (`src/vfs/authority.py:325-326`; the probe's answers 4 and 5; `tests/test_authority.py:456`).
- A principal id read from a token is a nonblank string of at most `MAX_PRINCIPAL_ID_LENGTH`, 255, characters, with no NUL and no unpaired surrogate, and never `system`, `anon`, `*` or a `group:` name; the length is read before any scan (`src/vfs/authority.py:79`, `:454-462`). The actor of a write is stored in a column of that width (`src/vfs/models/rows.py:564`).
- Rights are judged from the subjects' names alone: the judge returns everything for the system actor and otherwise reads `authority.subject_names` (`src/vfs/storage/backends/database/rights.py:364-366`). The actor's name is recorded on a version (`src/vfs/storage/backends/database/versions.py:184`), and it is part of two identities that are not rights: the owner of a kept answer (`src/vfs/storage/backends/database/replays.py:190-198`) and the owner key (`src/vfs/authority.py:422-442`). No code under `src/vfs` reads `Principal.scopes` or a `kind` other than `system` and `anonymous` to decide a right (searched on 2026-12-08).
- `TokenVerifier` is a protocol of one coroutine, `verify_token(token) -> Mapping[str, object] | ResultError` (`src/vfs/mcp/auth.py:79-85`).

## The problem

Four things are missing, and at the reference deployment each is felt by all 1,000 callers at once (`AGENTS.md:80-83`).

1. **One key.** An issuer signs with a new key from one moment on. A verifier holding the old key then refuses every token, about 20 calls a second at peak, until the server is restarted with the new key. No configuration proves both.
2. **Zero leeway.** A token stamped two seconds ahead of the server's clock is refused, and the refusal is the same as a forged token's, so the operator sees refusals and no cause.
3. **No actor from the tokens providers issue.** Entra, Okta, Auth0 by default and Keycloak for a person's token carry no `act` and no `client_id`; three of the four carry `azp` ([study 03](research/studies/03-servers-that-act-for-many-callers.md), section 5, from search summaries). The built door then records the person as their own actor, which ruling 2 of 2026-12-05 says a served call never is ([the approval spec](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md), line 12).
4. **A broken actor claim refuses a proven caller.** A client that registers a long URL as its id, or an issuer that writes `act` as a string, locks out a caller whose proof and whose rights are both good, although the actor decides no right.

PyJWT ships a key-set client, and it cannot be used as it stands. Run against a loopback server ([probe A](research/studies/experiments/03-key-set-fetch/a_pyjwkclient.out)): it read a document of 5,243,317 bytes whole; with its cache expired and the endpoint answering 503 it refused a key it had held, and ten look-ups made ten HTTP requests; it could not serve a token with no `kid` from a set of one key with no `kid`; and it bound `PS256` to an RSA key whose own `alg` member said so. It also holds one lock across the fetch on every look-up (`.venv/lib/python3.13/site-packages/jwt/jwks_client.py:277`), so a look-up of a key already held waits behind a fetch in flight, and it reads the clock itself (`jwk_set_cache.py:45`), so a test must patch the library's time source.

## Decisions

### The verifier

1. Decided 2026-12-08: everything of the verifier stays in `src/vfs/mcp/auth.py`, and these constants are declared there, each with a docstring. `ALGORITHM = "RS256"` and `MIN_RSA_KEY_BITS = 2048` stay. New: `DEFAULT_LEEWAY_SECONDS = 60`, `MAX_LEEWAY_SECONDS = 300`, `KEY_SET_FRESH_SECONDS = 300`, `KEY_SET_REFETCH_SECONDS = 30`, `KEY_SET_HELD_SECONDS = 3600`, `KEY_SET_FETCH_TIMEOUT_SECONDS = 5`, `KEY_SET_FETCH_DEADLINE_SECONDS = 10`, `MAX_KEY_SET_BYTES = 64 * 1024`, `MAX_JWKS_URL_LENGTH = 2048`, and `MCP_ACTOR` (decision 22). The reason is one home: the module is 161 lines today, the test file mirrors it, and a second module would split one object's state across two files.

2. Decided 2026-12-08: the constructor is the one below, every argument by keyword, and `verify_token` keeps its signature.

   ```python
   class PyJWTVerifier:
       def __init__(
           self,
           *,
           issuer: str,
           audience: str | Collection[str],
           jwks_url: str | None = None,
           jwks: Mapping[str, object] | None = None,
           public_key: bytes | None = None,
           leeway: float = DEFAULT_LEEWAY_SECONDS,
       ) -> None: ...

       async def verify_token(self, token: str) -> Mapping[str, object] | ResultError: ...
   ```

   This is the signature the reference page documents under "The Token Verifier". The constructor reaches no network and reads no clock. Every refusal of an argument is a `ValueError` raised in `__init__`, before a token is seen, with `__cause__` unset. Its message begins "a token verifier needs", names the setting, and never repeats a value, a key's bytes or a URL. The precedent is the built constructor (`src/vfs/mcp/auth.py:138-156`) and the rule that a constructor argument raises `ValueError` at construction (`context/standards/how-we-code.md`, "Exceptions at two places only").

3. Decided 2026-12-08: exactly one of `jwks_url`, `jwks` and `public_key` is given, where given means not `None`. None of them, any two, or all three raise `ValueError("a token verifier needs exactly one of jwks_url, jwks and public_key")`. The count is checked first, before any of the three is validated. The reason: two sources would need a rule for which one proves a token, and a verifier that silently preferred one would prove tokens the host believed it had stopped trusting. fastmcp refuses the same combination the same way (`fastmcp/fastmcp_slim/fastmcp/server/auth/providers/jwt.py:273-277`).

4. Decided 2026-12-08: `issuer` is one nonblank string compared exactly, as built. `audience` is one nonblank string, or a non-empty `Collection` of nonblank strings that is not `str`, `bytes` or a `Mapping`; it is stored as a tuple in the order given. A token is admitted when its `aud`, a string or an array of strings, holds any one of them. Anything else raises `ValueError("a token verifier needs a nonblank audience string, or a collection of them")`. The reason is memo point 9: the two addresses are two resources, and a client asks for a token for the address it connects to. PyJWT admits on any one match (`jwt/api_jwt.py:562`), run at both ends of the supported range ([probe E](research/studies/experiments/03-key-set-fetch/e_pyjwt_floor.out)). The claims returned carry `aud` as the token had it, a string or an array. The verifier proves that the token carries one of the audiences and is told no address, and nothing after it compares the two: spec 1's decision 14 decides that the server makes no check of a token's audience against the address it was sent to, and that `request_caller` reads no claim, `aud` included. What that leaves true: a host that serves both lists gives the verifier both audiences, and a token made for either address of one server is then admitted at both. A verifier given one audience admits tokens of that audience at every address the server routes. A token made for another server is refused here, which is the check that stands. A host that must keep a token to one list runs two servers, each with a verifier of one audience (the same decision).

5. Decided 2026-12-08: `leeway` is an `int` or a `float`, never a `bool`, finite, and from 0 to `MAX_LEEWAY_SECONDS` inclusive; the default is `DEFAULT_LEEWAY_SECONDS`, 60. Any other value, a `timedelta` included, raises `ValueError("a token verifier needs a leeway of 0 to 300 seconds")`. It applies to the three time claims and to nothing else: a token is refused when `exp <= now - leeway`, when `nbf > now + leeway`, or when `iat > now + leeway` (`jwt/api_jwt.py:482`, `:496`, `:512`). The default was ruled on 2026-12-08, and two other verifiers default to 60 (`workers-oauth-provider/src/ema/constants.ts:31`; agentgateway by its library's default, study 03 section 6). The ceiling follows RFC 9068 section 4, "some small leeway, usually no more than a few minutes" (`rfc9068.txt:419-420` of the mirror study 03 names): a leeway is time added to every token's life, and five minutes is the most that is still a clock difference and not a second expiry. Run: with 60, a token issued 2 seconds ahead, one expired 30 seconds ago and one valid in 30 seconds are admitted, and one expired 90 seconds ago and one valid in 90 seconds are refused; with 0 all five are refused ([probe C](research/studies/experiments/03-key-set-fetch/c_leeway_and_cost.out), answers 1 and 2).

6. Decided 2026-12-08: `public_key` is as built: the PEM, as `bytes`, of one RSA public key of at least `MIN_RSA_KEY_BITS`, parsed once in the constructor, with the built message on refusal (`src/vfs/mcp/auth.py:147`). With this source the token's `kid` chooses nothing. The reason: one key the host vouches for proves a token whatever the token calls the key, and the built test of that stays true (`tests/mcp/test_auth.py:281-284`).

7. Decided 2026-12-08: `jwks` is the parsed key set, a `Mapping` whose `keys` member is a `list`. The usable keys are parsed once in the constructor and the mapping is not kept, so a later change to it changes nothing. A key is usable when all of these hold: it is a mapping; `kty` is `"RSA"`; `use` is absent or `"sig"`; `alg` is absent or `"RS256"`; `key_ops` is absent or a list holding `"verify"`; `kid` is absent or a string; it has no member `d`; and `jwt.algorithms.RSAAlgorithm.from_jwk` builds from it an `RSAPublicKey` of at least `MIN_RSA_KEY_BITS`. An unusable key is skipped, as RFC 7517 section 5 asks (`rfc7517.txt:546-549`) and as fastmcp and agentgateway do (`jwt.py:404-409`; `agentgateway/crates/agentgateway/src/http/jwt.rs:390`). Among usable keys with the same `kid` the first wins. `ValueError` is raised when the value is not such a mapping, when no key is usable, or when any RSA key carries the private member `d`; the message is "a token verifier needs jwks as a key set: a mapping whose keys list holds an RSA public key of at least 2048 bits, and no private key". A private key handed to a verifier is a mistake to stop on, as the built constructor stops on a private PEM (`tests/mcp/test_auth.py:342`). A JSON text is not accepted: the host parses it. The key's algorithm is never taken from the key: every usable key is an RS256 key, which is what keeps PyJWT's binding of an RSA key to `PS256` out ([probe A](research/studies/experiments/03-key-set-fetch/a_pyjwkclient.out), answer 6). Run: of eight entries, one plain RSA key and seven that break one rule each, exactly the plain one is kept ([probe B](research/studies/experiments/03-key-set-fetch/b_prototype.out), line 16). Entra publishes its keys with `use` and no `alg`, which the rule admits ([probe D](research/studies/experiments/03-key-set-fetch/d_public_key_sets.out)).

8. Decided 2026-12-08: `jwks_url` is a string of ASCII with no whitespace and no control character, at most `MAX_JWKS_URL_LENGTH` characters, that parses to a scheme, a host and a valid port, with no user name, no password and no fragment. The scheme is `https`. The scheme `http` is admitted only when the host is `localhost` or an address literal for which `ipaddress.ip_address(host).is_loopback` holds. Anything else raises `ValueError("a token verifier needs an https jwks_url of at most 2048 characters, with a host and no credentials or fragment; http is admitted for a loopback host alone")`. Each case is decided for a reason.
   - **Plain `http://` is refused off loopback.** Whoever can answer that request in the issuer's place chooses the keys, and with them every caller's name. On loopback nothing is on the path, and a local identity provider and the test server both live there.
   - **A private address is admitted.** The URL is the host's configuration and never a caller's input: no token header chooses a URL, and `jku` and `x5u` stay unread. An identity provider on a private network is ordinary. fastmcp's guard against private addresses is off by default for the same host-configured case (`jwt.py:241`).
   - **A redirect is not followed** (decision 13).
   - **Credentials in the URL are refused**, because a URL is a setting that is printed and logged.

### The proof

9. Decided 2026-12-08: `verify_token` runs these steps in order, and the first that fails returns the one refusal of decision 18.
   1. Admission, as built: a `str`, nonempty, at most `MAX_TOKEN_BYTES` characters with the length read first, and ASCII (`src/vfs/mcp/auth.py:110`).
   2. The header is read with `jwt.get_unverified_header(token)`.
   3. The header's `alg` equals `ALGORITHM`; it has no `crit` member; its `kid` is absent or a string.
   4. A key is chosen (decision 11). This is the only step that can wait, and only with `jwks_url` (decision 15).
   5. `jwt.decode(token, key, algorithms=[ALGORITHM], issuer=..., audience=..., leeway=..., options=_OPTIONS)`, with the built options (`src/vfs/mcp/auth.py:58-68`): `iss`, `exp` and `aud` required, and `sub` and `jti` left to the door.
   6. Each of `exp`, `nbf` and `iat` that is present is a finite number and not a boolean, as built (`:124`).

   The steps are the same for all three key sources, so the header is read even with `public_key`. The built catch of decoder failures (`:71`) covers steps 2 and 5. The cheap checks come first so that a token that cannot be proved costs no signature check and starts no fetch: run, an HS256 token with an unknown `kid` started no fetch, and 1,000 tokens with unknown `kid`s cost no signature check ([probe B](research/studies/experiments/03-key-set-fetch/b_prototype.out), lines 5 and 11).

10. Decided 2026-12-08: RS256 is the one algorithm, and the token's header never chooses outside it. The list handed to the decoder is the literal `[ALGORITHM]` and is never built from a header or from a key (RFC 8725 section 3.1, `rfc8725.txt:285-287`). Step 3 refuses another `alg` before a key is looked for, and PyJWT refuses it again at step 5 (`jwt/api_jws.py:415-416`). A header with `crit` is refused by the verifier itself, since it understands no critical extension (RFC 7515 section 4.1.11, `rfc7515.txt:737-742`): PyJWT 2.10.1, the floor of the extra, admits a token with an unknown critical extension, and 2.15.1 refuses it ([probe E](research/studies/experiments/03-key-set-fetch/e_pyjwt_floor.out)). The header members `jku`, `x5u`, `jwk` and `x5c` are never read. A second algorithm is a later, additive change.

11. Decided 2026-12-08: the key that proves a token is chosen by this table, and no token is ever tried against more than one key.

    | Key source | The token names a `kid` | The token names none |
    |---|---|---|
    | `public_key` | the configured key; the `kid` is not read | the configured key |
    | `jwks`, `jwks_url` | the usable key with that `kid`, else no key | the one usable key when the set holds exactly one, else no key |

    No key is the refusal of decision 18. The reason for never trying keys in turn: the number of signature checks a token costs would then be chosen by whoever sent it, up to one for every key in the set. fastmcp and the Cloudflare library refuse the same ambiguous case (`jwt.py:466-472`; `workers-oauth-provider/src/ema/signature.ts:42-50`), and agentgateway refuses any token with no `kid` (`jwt.rs:663-667`). A key with no `kid` in a set of several is therefore reachable by no token. The four key sets fetched for this spec carry a `kid` on every key ([probe D](research/studies/experiments/03-key-set-fetch/d_public_key_sets.out)).

### The fetch and the cache

12. Decided 2026-12-08: the key set is fetched with the standard library, `urllib.request`, in a worker thread of the event loop's default executor, started with `loop.run_in_executor(None, ...)`. No dependency is added. Three reasons. The ruling says the keys are fetched off the event loop, and a thread is that, literally. This spec waits for nothing, and an HTTP client would make it wait for the move of the serving dependencies in spec 1's decision 2, which declares no HTTP client by name, or add `httpx2` to the extra ahead of it. And `urllib` honours the proxy and certificate settings of the environment: run in a sandbox whose only way out is `HTTPS_PROXY` with a private certificate bundle in `SSL_CERT_FILE`, it fetched three issuers' key sets ([probe D](research/studies/experiments/03-key-set-fetch/d_public_key_sets.out)). PyJWT's `PyJWKClient` is not used, for the five facts under "The problem". The tree already runs blocking work in an executor (`src/vfs/embedding/provider.py:135-136`). The worker parses the JSON and builds the keys as well, so the event loop receives a finished key set and swaps one reference. The verifier's state is read and written on the event loop only; the worker touches none of it. A verifier serves one running event loop, as the rest of vfs does.

13. Decided 2026-12-08: one fetch is one GET, built as follows.
    - Headers: `Accept: application/json` and `User-Agent: vfs-py`. No other header, and never a credential. No `Accept-Encoding`, so the body is never decompressed and its size on the wire is its size in memory.
    - Timeout: `KEY_SET_FETCH_TIMEOUT_SECONDS`, 5, on each socket operation.
    - Status: only 200 is a key set. Every other status is a failed fetch.
    - Redirect: never followed; a 3xx is a failed fetch. A redirect would move the trust the host placed in one URL to wherever the answer points, to plain HTTP included. PyJWT's client and fastmcp's guarded fetch refuse redirects too (`jwt/jwks_client.py:21-31`; `fastmcp/fastmcp_slim/fastmcp/server/auth/ssrf.py:505`).
    - Size: a `Content-Length` above `MAX_KEY_SET_BYTES` fails before the body is read. The body is read in pieces of at most 8,192 bytes, and the fetch fails as soon as the bytes read pass `MAX_KEY_SET_BYTES`, so at most 64 KiB and one piece is ever in memory. The cap is the Cloudflare library's and fastmcp's (`constants.ts:22`; `jwt.py:494`). The largest of the published sets measured was 11,250 bytes for seven keys, so the cap is more than five times it ([probe D](research/studies/experiments/03-key-set-fetch/d_public_key_sets.out), and a second read of the same URL minutes earlier).
    - Deadline in the worker: between two pieces the worker gives up when `KEY_SET_FETCH_DEADLINE_SECONDS`, 10, have passed since it began.
    - TLS: `ssl.create_default_context()`, made in the worker for each fetch, so certificates and host names are verified against the system's store and `SSL_CERT_FILE`.
    - Proxy: the environment's, as `urllib` reads it, except for a loopback host, which is always reached directly.

    Run against a loopback server with the prototype's fetch: a 200 with two keys is read; a 404, a 302, and a body one byte over the cap with and without a declared length are each a failed fetch; a body exactly at the cap is read; a port with nothing listening is a failed fetch ([probe B](research/studies/experiments/03-key-set-fetch/b_prototype.out), lines 14 and 15).

14. Decided 2026-12-08: a fetched key set is fresh for `KEY_SET_FRESH_SECONDS`, 300, and held for `KEY_SET_HELD_SECONDS`, 3600, both counted from the moment the fetch landed. A fetch may start only when all three hold: no fetch is in flight; the worker of an earlier fetch that passed its deadline has ended; and at least `KEY_SET_REFETCH_SECONDS`, 30, have passed since the last fetch started, whatever started it and however it ended. Five minutes and thirty seconds are the ruling's numbers, and they are PyJWT's and the Cloudflare library's (`jwt/jwks_client.py:41`, `:45`; `constants.ts:28`, `:41`). The hour is fastmcp's whole lifetime for a key set (`jwt.py:343`). Nothing fetches on a timer: a fetch is started by a token, so a server that receives no token fetches nothing.

15. Decided 2026-12-08: a token whose key is held never waits, and tokens that need a fetch share one.
    - **The key is in the held set.** It is returned at once, with no `await`. If the set is no longer fresh and a fetch may start, one is started and left to run behind the call.
    - **The token names no `kid` and the held set has several keys.** No key, at once, and no fetch: a fetch cannot make the token name a key.
    - **The key is not in the held set, or no set is held.** The call joins the fetch in flight, or starts one if one may start, and waits for it; then it looks once more in whatever set is held. If no fetch is in flight and none may start, the answer is no key, at once.

    A fetch is one `asyncio.Task` that the verifier holds. A waiter awaits it under `asyncio.shield`, so a cancelled request does not cancel the fetch the others wait for. The tree does the same for its statistics pass (`src/vfs/storage/backends/database/engine.py:385-390`, `:411`). Inside the task the worker's future is awaited under `asyncio.wait_for(asyncio.shield(future), KEY_SET_FETCH_DEADLINE_SECONDS)`. When the deadline passes, the fetch has failed and its waiters go on; the worker runs to its own end and its result is dropped; no fetch starts while it lives, so a verifier never has more than one worker. Run with no sleep ([probe B](research/studies/experiments/03-key-set-fetch/b_prototype.out), with identical lines on Python 3.11, 3.13 and 3.14, [recorded here](research/studies/experiments/03-key-set-fetch/b_prototype.versions.out)): 50 tokens arriving together with nothing held made 1 fetch and all 50 were admitted (line 1); a held key answered with no `await` (line 2); an unknown `kid` 10 seconds after a fetch started none, and 50 tokens of a new `kid` 31 seconds after it shared 1 (lines 3 and 4); 1,000 tokens each with a different unknown `kid` inside the 30 seconds made 0 fetches (line 5); five minutes on, the call was answered with no `await` while the refresh ran in its thread (line 6); a waiter cancelled mid-fetch did not stop the fetch (line 13).

16. Decided 2026-12-08: a failed fetch changes nothing that is held. A fetch fails with one of six reason words: `network` (no connection, a timeout, a TLS failure), `status`, `too_large`, `deadline`, `not_json`, and `no_usable_key` (the document is not an object with a `keys` list, or decision 7 keeps none of its keys). A private key in a fetched set is skipped and does not fail the fetch. What a token meets meanwhile:
    - A token whose key is in the held set is proved as before, for as long as the set is held.
    - A token whose key is not in it is refused: after the wait if it had joined the failed fetch, at once for the next 30 seconds.
    - When the set is an hour old it proves nothing, and every token is refused until a fetch lands.
    - When no fetch has ever landed, every token is refused, and the next fetch starts with the first token to arrive 30 seconds after the failed one started.

    The reason for keeping the held set: the keys did not change because the endpoint failed, and dropping them at five minutes would turn every fault of the issuer's key endpoint into a refusal of all 1,000 callers. The reason for the hour: a key the issuer has withdrawn must stop proving tokens even when the fetch that would say so cannot land, and an access token rarely lives longer than an hour, so little that is still valid is lost. Run: with the endpoint failing for 300 seconds and a call every 15, the held key was admitted 20 times of 20 and 10 fetches were started, one every 30 seconds; at an hour the held key was refused; when the endpoint came back it was admitted again; and a fetch that outlived its deadline refused its waiter, blocked the next fetch while its worker lived, and let one start once it had ended ([probe B](research/studies/experiments/03-key-set-fetch/b_prototype.out), lines 7, 8, 9 and 12).

17. Decided 2026-12-08: two private names in `vfs.mcp.auth` are the seams a test replaces, and nothing else is. `_monotonic` is bound to `time.monotonic` and is the only clock the cache reads, always through the module's name, so a test sets a counter in its place and advances it. `_fetch_document(url: str) -> bytes` is the blocking fetch of decision 13; it returns the body or raises the private `_KeySetUnavailable(reason)`, a control-flow signal caught only by the worker function, which never raises and returns the key set or the reason word. `KEY_SET_FETCH_DEADLINE_SECONDS` is read at the call, so a test sets it to 0 to pass the deadline with no wait. The precedent is the built tests, which replace `vfs.mcp.auth.load_pem_public_key` and `jwt.decode` the same way (`tests/mcp/test_auth.py:276`, `:231`). The token's own times are checked by PyJWT against the wall clock (`jwt/api_jwt.py:401`), and the tests keep them decided by the claims alone, in 1970 and 2096 (`tests/support/tokens.py:21-22`).

### What a failure says

18. Decided 2026-12-08: every way a token fails is the same `classified(ErrorKind.unauthenticated)`, with no path, no source, no data and no detail, as built. The reason goes to the log and nowhere else.

    | The token | Reason word |
    |---|---|
    | is not a string, is empty, is over 16 KiB or not ASCII; has a header or payload that does not decode; has `crit`; has a `kid` that is not a string; makes the decoder raise anything not named below | `malformed` |
    | names an `alg` other than RS256, or none | `algorithm` |
    | has no key by decision 11, a fetch that failed or could not start included | `key` |
    | has a signature the chosen key does not prove | `signature` |
    | has a missing or wrong `iss` | `issuer` |
    | has a missing, ill-typed or wrong `aud` | `audience` |
    | has an `exp` at or before now less the leeway | `expired` |
    | has an `nbf` or `iat` after now plus the leeway | `not_yet_valid` |
    | lacks `exp`, or has a time that is not a finite number | `claims` |

    The words come from PyJWT's exception classes, the most specific first (`ExpiredSignatureError`, `ImmatureSignatureError`, `InvalidAudienceError`, `InvalidIssuerError`, `MissingRequiredClaimError`, `InvalidIssuedAtError`, `InvalidAlgorithmError`, `InvalidSignatureError`), and everything else is `malformed`. The logger is `vfs.mcp.auth`, a child of `vfs.mcp`, the logger spec 1's decision 34 gives the server. A refused token writes one `DEBUG` record, `token refused: <word>`. A failed fetch writes one `WARNING`, `key set fetch failed: <word> (host <host>)`, which is at most one in 30 seconds. A fetch that lands when none had landed before, or after a failed one, writes one `INFO`, `key set loaded: <n> keys (host <host>)`. No record holds a token, a claim's value, a token's `kid`, the path or query of the URL, or an exception's text. `DEBUG` is the level of a refusal so that a flood of bad tokens writes nothing at the default level.

    What spec 1 may show a client is the kind and nothing more: the status and the challenge it owns, and never a reason word, in a header or in a body. Its decision 12 answers every failed proof with the one 401 `invalid_token` and a refusal of the door with 400, and its decision 23 writes the challenge. A forger learns nothing from it. The time a refusal takes differs between a token with no key and one with a bad signature, and that tells only whether a `kid` is published, which the issuer's key set says to anyone. `verify_token` raises nothing but the cancellation of its own caller. It can take up to `KEY_SET_FETCH_DEADLINE_SECONDS` when it waits on a fetch, and spec 1's request handling allows for that: its decision 12, "A proof that waits", puts no clock of its own around a proof, and its decision 38 counts no proof's wait in the grace of a stop.

### The caller a proven token names

19. Decided 2026-12-08: the rule is one keyword on the built door, and no second door.

    ```python
    def authority_from_token(
        claims: Mapping[str, object], *, default_actor: Principal | None = None
    ) -> Authority | ResultError: ...
    ```

    With `default_actor` left out the door is the plain reading, exactly as built, to the byte of every existing test. With `default_actor` given it is the delegated reading: the subject is read as built (decision 20), and the actor by decision 21. `default_actor` must be a `Principal` of kind `service`; anything else raises `ValueError("authority_from_token needs default_actor to be a service principal")` before any claim is read, since only host code passes it. The provenance is `edge`, the narrowing is nothing and `source_identity` is the signed `sub`, in both readings. The reason for one door: the authority must say `edge`, only the token door may write that, and a keyword keeps one door, one `door=_DOOR` site and one `provenance="edge"` site, so the two lint tests stand unchanged (`tests/base/test_authority.py:385-398`, `:401-414`). The spike's way was to pass the door's result through `Authority.on_behalf_of` (`spike/serve_spike.py:193-200`; [study 07](research/studies/07-what-the-tree-already-does.md), section 3), which writes `constructed` for a caller proven at the edge (`src/vfs/authority.py:223-234`). The door stays in `vfs.authority` and names no transport: the actor's name is the caller's argument.

20. Decided 2026-12-08: the subject is read in the delegated reading exactly as in the plain one, and a defect in it refuses. `sub` is the one subject, kept as signed, and must pass the principal-id rule of `src/vfs/authority.py:454-462`. `kind` is `user` or `service`, and `user` when absent (`:465-470`). `scope` is absent, giving no scopes, or a string of at most `MAX_TOKEN_BYTES` characters in RFC 6749's grammar (`:473-480`). A `sub`, `kind` or `scope` that fails returns `classified(ErrorKind.invalid, detail="invalid token identity")`. Nothing falls through here, for there is nothing to fall to: the subject is who the rights belong to, and a call with no lawful subject is no call. A broken `scope` refuses and is not read as empty, because a scope may one day narrow what a subject does, and a parse failure must not then decide a right.

21. Decided 2026-12-08: in the delegated reading the actor is the first usable of three claims, in this order, and `default_actor` when none is usable. No actor claim ever refuses a token.

    | Order | Claim | Usable when | The actor |
    |---|---|---|---|
    | 1 | `act` | it is a JSON object; its `sub` passes the principal-id rule (`src/vfs/authority.py:454-462`); and its `iss`, if it has one, is a string equal to the token's own `iss` | `Principal(act["sub"], kind="service")` |
    | 2 | `client_id` | it passes the principal-id rule, and every character of it is in `%x20-7E` | `Principal(client_id, kind="service")` |
    | 3 | `azp` | the same as `client_id` | `Principal(azp, kind="service")` |
    | 4 | none usable | | `default_actor` |

    - **The shape of `act`.** Only the outer object is read, and of it only `sub` and `iss`. An `act` nested inside it is history and is never read (RFC 8693 section 4.1, as the built door has it at `src/vfs/authority.py:299-300`). An `act` that is a string, a list, `null`, or an object with no usable `sub` is passed over. `act.kind` is not read.
    - **Passed over means the next claim is tried.** An unusable `act` beside a usable `client_id` gives the `client_id`. The ruling's words are that the actor is `service:mcp` "when the token names none", and a token with one usable claim names one.
    - **An unusable claim.** For every claim: not a string, blank, longer than `MAX_PRINCIPAL_ID_LENGTH` characters (`src/vfs/authority.py:79`), holding a NUL or an unpaired surrogate, or one of `system`, `anon`, `*` or a `group:` name. The length is read before any scan. A longer name could not be stored as a version's actor (`src/vfs/models/rows.py:564`).
    - **The extra rule for `client_id` and `azp`.** RFC 6749 defines a client id as visible ASCII, `client-id = *VSCHAR` with `VSCHAR = %x20-7E` (`rfc6749.txt:3940`, `:3954` of the mirror). A client can choose its own id, by registering itself or by publishing a metadata document, so the id of a client is the one name in a token that the party being named writes. Holding it to its own grammar keeps a line break, a control character and a look-alike letter out of a name that is printed in the log of every call. `act.sub` is written by the issuer and is held to the tree's rule alone.
    - **Every actor is of kind `service`.** Ruled on 2026-12-06 for a call over MCP ([the approval spec](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md), ruling 4), and no provider found issues a `kind` (study 03, section 5).
    - **An actor holds no scope.** Its scopes are empty, as built for `act`.
    - **An actor may repeat the subject's name.** A token a client got for itself carries the same value in `sub` and `client_id` (RFC 9068 section 2.2, study 03 section 5). The authority then names that one service as subject and as actor, which is what happened, and nothing is special-cased.
    - **Claims that are not read.** `cid` and `appid` are vendor names for the same thing and are not read. A host whose provider issues only those wraps the verifier and copies the value into `client_id` in the mapping it returns.

    The reason an actor claim falls through where a subject claim refuses: the actor is a label on the record and decides no right, so a defect in it is no reason to lock out a caller whose proof and rights are good (memo point 6). The built refusal stays in the plain reading.

22. Decided 2026-12-08: `MCP_ACTOR: Final = Principal("service:mcp", kind="service")` is declared in `src/vfs/mcp/auth.py` and exported from `vfs.mcp`. It is the `default_actor` spec 1's decision 12 passes for every token. The name was ruled on 2026-12-06 and again on 2026-12-08. It lives in `vfs.mcp` and not in `vfs.authority` so that the core door names no transport.

23. Decided 2026-12-08: nothing else in a token is read, and nothing an actor carries opens a path. The delegated reading reads `sub`, `kind`, `scope`, `act`, `client_id`, `azp`, and `iss` only to compare it with `act.iss`. Groups are never read from a token: `groups`, `roles`, `wids`, `scp`, `permissions` and every other claim change nothing, and membership comes from the rows `add_member` writes. An actor can never be the system or the anonymous principal, because every actor the door builds is of kind `service` and both reserved names are unusable; this matters because the system actor is the one actor the rights judge reads (`src/vfs/storage/backends/database/rights.py:364-365`). A grant to an actor's name is held by a subject of that name and by no call that merely has it as actor (`rights.py:366`). The actor's name does enter two identities that are not rights, the owner of a kept answer and the owner key (`src/vfs/storage/backends/database/replays.py:190-198`; `src/vfs/authority.py:422-442`). Both always include the proven subjects, so a different actor separates two calls of one subject and can never join the calls of two.

### The protocol

24. Decided 2026-12-08: `TokenVerifier` does not change. It stays one coroutine, `verify_token(token: str) -> Mapping[str, object] | ResultError`, runtime-checkable, and it gains no method to warm, refresh or close a verifier. A host's own verifier written against it today keeps working. The shipped verifier needs no close: the one task it may leave ends by itself within the fetch's deadline. The worker thread of a fetch in flight ends at its own bounds (decision 13) and is not cancelled by a stop. The event loop's close waits for the threads of its default executor (`asyncio.run` calls `shutdown_default_executor`; read, not run), so a process stopped during a fetch can take that fetch's remaining seconds longer to exit, after `serve` has returned. Spec 1 makes no fetch at start and calls no method but `verify_token` (its "Builds on" and its "Left as it is").

## Cost

Nothing here adds a SQL statement, a row, a bind or a lock, on SQLite or on Postgres. Every cost is CPU and memory in the serving process, and HTTP requests to the issuer.

| What | Rides on | Arithmetic | Bound |
|---|---|---|---|
| One proof: the header read, one dictionary look-up, one clock read, one RS256 check with the claim checks | per HTTP request that carries a token: spec 1's Cost, "Proofs", counts about 165,000 a day and 22 a second at peak, which is the 150,000 verb calls (`AGENTS.md:82`, `:95`) and three more requests for each of 15,000 connections | measured on one four-core machine for a token of 630 characters: 32 µs for the header read and 70 µs for the proof, medians ([probe C](research/studies/experiments/03-key-set-fetch/c_leeway_and_cost.out), answer 3). 165,000 × 102 µs is 17 seconds of CPU a day. 22 × 102 µs is 2.2 ms in each second at peak, 0.2% of one core | the token's 16 KiB; at most one signature check a token (decision 11); no `await` when the key is held (decision 15) |
| The header is read twice, once to choose the key and once inside the decoder | per proof | the 32 µs above is that second read | the token's 16 KiB |
| The actor rule: at most three claims, each a length read, then one scan | per proof | at most 3 × 255 characters scanned | `MAX_PRINCIPAL_ID_LENGTH` |
| One key set in memory | per process | measured sets hold 2 to 7 keys in 1,033 to 11,250 bytes. The smallest RSA-2048 key in JSON is about 374 bytes, so a 64 KiB document holds at most 175 | `MAX_KEY_SET_BYTES`; two sets exist for the moment of a swap |
| A fetch in the worker: the body and its parse | per fetch | at most 64 KiB and one 8 KiB piece in memory; 175 keys × 5 µs to build is under 1 ms ([probe C](research/studies/experiments/03-key-set-fetch/c_leeway_and_cost.out), answer 3) | `MAX_KEY_SET_BYTES`; one worker thread a verifier |
| Fetches to the issuer in ordinary running | per process, while tokens arrive | one in 300 seconds is 288 a day. Eight processes behind one address make 2,304 a day, under two a minute | `KEY_SET_FRESH_SECONDS` |
| Fetches under a flood of unknown `kid`s, or while the endpoint fails | per process | one start in 30 seconds is at most 2,880 a day, whatever the number of tokens | `KEY_SET_REFETCH_SECONDS` |
| A flood of tokens with unknown `kid`s | per token sent | one header read each; no signature check, no fetch beyond the row above, and nothing kept: the verifier stores no `kid` it was sent. Run: 1,000 such tokens made 0 fetches and 0 signature checks and left the held `kid`s as they were ([probe B](research/studies/experiments/03-key-set-fetch/b_prototype.out), line 5) | the token's 16 KiB; the size of a request and of its headers is bounded by the limits of spec 1's decision 41, and the number of connections by the proxy |
| Calls that wait on a fetch | per lock, in the sense of `AGENTS.md:100`: everyone who waits, times how long | a held key never waits, so the three calls in four that are reads never wait behind a refresh or a failing endpoint. At a rotation a fetch of about 0.1 second holds about 2 calls at peak. At a cold start, or when a new `kid` meets a hanging endpoint, at most 22 a second × 10 seconds is 220 requests, each for at most 10 seconds, and then at least 20 seconds of refusals with no wait, until 30 seconds have passed since the fetch started. What each waiting request holds is costed in spec 1's Cost, "Requests waiting on a proof" | `KEY_SET_FETCH_DEADLINE_SECONDS` |
| Log records | per failed fetch | at most 2,880 `WARNING` records a day in each process; a refusal writes at `DEBUG` only | `KEY_SET_REFETCH_SECONDS` |

A 10,000-file batch sent as one call is one proof. Nothing rides on a file write, an index visit, a batch or the corpus. The five-second timeout bounds each socket operation and not the whole of a response's head, so a server that sends its status and headers one byte at a time can hold the one worker past the deadline; the waiters are released at ten seconds whatever it does, and no second worker starts beside it.

## Left as it is

- **RS256 alone, and no check of the header's `typ`.** RFC 9068 asks for `at+jwt`; the audience reserved for this resource is what tells an access token from another here, as built (`src/vfs/mcp/auth.py:14-16`).
- **One issuer, compared exactly, and `jti` unread.** One issuer serves one principal space, as built.
- **The 16 KiB token budget** (`src/vfs/authority.py:83`).
- **The plain reading of the door**, with every test it has.
- **No discovery.** The verifier does not read an OpenID configuration document to find the keys. The host names the URL, which is one fetch and one statement of trust fewer.
- **No argument for a TLS context, extra headers or a proxy.** The environment sets them (decision 13). A host with other needs fetches the set itself and passes `jwks`, or wraps a verifier it rebuilds when its set changes.
- **No fetch at start.** A URL that answers 404 is found by the first token and logged then. A network call in a constructor would make a verifier that cannot be built off-line.
- **The message of the `ImportError`** that names the `mcp` extra (`src/vfs/mcp/auth.py:40`). Spec 1's decision 2 removes the extra and makes the guarded import a plain one, after this spec has landed, and changes nothing else in the file.

## Tests

Written first and seen failing. They count fetches, signature checks, parses, records and states. No test sleeps and no test asserts on a duration: the cache's time is the counter of decision 17, and a token's times are decided by its claims. A new support module, `tests/support/key_sets.py`, holds what the tests share: `jwk_of(key, kid=None, **members)`, `key_set(*jwks)`, a `Clock` that replaces `_monotonic` and is advanced by hand, an `Issuer` that replaces `_fetch_document` (it serves a document or raises a reason, counts its calls, and can block on a `threading.Event`), and a loopback HTTP server for the real fetch. `tests/support/tokens.py` gains a `headers` path for `kid` and two more keys.

The verifier's settings, in `tests/mcp/test_auth.py`.

- `test_exactly_one_key_source_is_given`: none, each of the three pairs, and all three each raise the `ValueError` of decision 3; each one alone is admitted. An `Issuer` counts 0 fetches.
- `test_invalid_configuration_fails_at_construction` (extended): rows for an empty audience collection, a collection holding a blank, `bytes` and a mapping as audience; `jwks` as a string, as `bytes`, as a list, with no `keys` list, with no usable key, and with an RSA private key; `jwks_url` with `http` off loopback, with `file`, `ftp` and `data` schemes, with no host, with a user name, with a fragment, with a bad port, with a space, with a non-ASCII letter, 2,049 characters long, and not a string; `leeway` of `-1`, `301`, `True`, `"60"`, `nan`, `inf`, `None` and a `timedelta`. The row `audience-not-a-string` goes. Every message matches "verifier", has no cause, and holds neither a key's bytes nor the URL.
- `test_a_lawful_configuration_reaches_no_network`: audiences as a tuple, list, set and frozenset; `https://issuer.test/keys`; `http://127.0.0.1:8080/keys`, `http://localhost/keys` and `http://[::1]:9/keys`; a leeway of `0`, `2.5`, `60` and `300`; a `jwks` in Entra's shape. With `socket.socket.connect` and `socket.getaddrinfo` replaced by a recorder, nothing is reached.
- `test_the_decoder_is_handed_the_configured_leeway` (replaces `test_dates_are_checked_with_no_leeway`): a spy on `jwt.decode` sees `[60]` by default, `[0]` and `[300]` when set, one decode for each admitted token, and no clock is read. Mutant: a literal `leeway=0` fails it.
- `test_any_one_configured_audience_admits`: with two audiences, a token for either, and one whose `aud` array holds either among others, is admitted; a token for a third and one with an empty array are refused.

The proof, in `tests/mcp/test_auth.py`.

- `test_a_key_set_proves_a_token_by_the_key_its_kid_names`: a `jwks` of two keys. Each key's token is admitted; a token signed by the first and naming the second is refused after exactly one signature check; a token naming a third `kid` is refused after none. The count is a spy on `RSAAlgorithm.verify`.
- `test_a_token_with_no_kid_is_proved_only_by_a_set_of_one_key`: admitted against one key, with and without a `kid` on the key; refused against two with 0 signature checks. Mutant: trying each key in turn admits it.
- `test_only_usable_rsa_signing_keys_are_kept`: the eight entries of probe B's line 16 and one key in Entra's shape; the two plain ones prove their tokens and tokens naming each of the others are refused; of two keys with one `kid` the first proves.
- `test_the_header_never_chooses_the_algorithm`: tokens with `HS256` keyed by the public key's own bytes, `PS256`, `RS384`, `none` and no `alg`, each with a `kid`, against each key source. All refused, with 0 signature checks and 0 fetches. A token signed by a stranger's key that carries that key in a `jwk` header, and one that names a `jku`, are refused and reach no socket.
- `test_a_critical_header_is_refused`: a token whose header lists `crit` is refused with 0 signature checks.
- `test_a_given_key_or_key_set_is_parsed_once` (replaces `test_the_verifier_uses_one_configured_key`, keeping its counts): with `public_key`, one PEM parse, one signature check for each admitted token, an unknown `kid` hint admitted, no socket. With `jwks`, `RSAAlgorithm.from_jwk` is called once for each RSA key at construction and never by a token.
- `test_the_byte_budget_precedes_the_header_read` (replaces `test_the_byte_budget_precedes_decode`): a token one character over the budget is refused with 0 header reads and no scan; one at the budget is read once.
- `test_verification_failures_are_indistinguishable` (extended): the built rows, and rows for an unknown `kid`, no `kid` against two keys, a `kid` that is a number, `crit`, and a token signed by a key the set no longer holds; run against each key source. Every refusal equals the one error whole.
- `test_a_refusal_logs_one_reason_word_and_nothing_of_the_token`: for one token of each row of decision 18's table, exactly one `DEBUG` record on `vfs.mcp.auth` whose word is the row's; the token, a canary `kid` and a canary claim are in no record.
- `test_every_decoder_failure_is_the_one_refusal`, `test_a_lawful_token_yields_its_claims_alone`, `test_a_signed_malformed_subject_is_left_to_the_door` and `test_the_shipped_verifier_meets_the_protocol` stay, the last run for each key source. `test_the_protocol_is_one_method` pins that `TokenVerifier` declares `verify_token` and nothing else.

The fetched key set, in `tests/mcp/test_auth.py`, with the `Issuer` and the `Clock`.

- `test_tokens_arriving_together_share_one_fetch`: 50 calls gathered with nothing held; 1 fetch, 50 admitted.
- `test_a_held_key_answers_without_waiting`: the coroutine of a call for a held key ends on its first `send`; and with a refresh blocked in its worker, a call for a held key is admitted before the worker is released.
- `test_an_unknown_kid_refetches_at_most_once_in_thirty_seconds`: 29 seconds after a fetch, an unknown `kid` is refused with 0 new fetches; at 30 seconds, 50 tokens of a newly published `kid` share 1 fetch and are admitted, and the old `kid` still is.
- `test_a_flood_of_unknown_kids_starts_no_fetch_and_keeps_nothing`: 1,000 distinct unknown `kid`s inside the 30 seconds; 0 fetches, 0 signature checks, and the verifier's held `kid`s are the same set object's.
- `test_the_key_set_is_refreshed_behind_the_first_call_after_five_minutes`: at 299 seconds, 0 fetches; at 300, the call is admitted on its first `send` and 1 fetch has started; once it lands, a withdrawn `kid` is refused and a new one admitted.
- `test_a_failed_fetch_keeps_the_keys_already_held`: for each of the five reasons an `Issuer` can give, across 300 failing seconds with a call every 15, the held key is admitted every time, an unknown one never, exactly 10 fetches start, and each writes one `WARNING` with its word and the host and no path.
- `test_a_key_set_an_hour_old_proves_nothing`: admitted at 3,599 seconds, refused at 3,600; after a fetch lands, admitted, with one `INFO` record.
- `test_a_first_fetch_that_fails_is_tried_again_after_thirty_seconds`: refused; refused at 29 seconds with no fetch; a second fetch at 30.
- `test_a_fetch_past_its_deadline_refuses_its_waiters_and_blocks_the_next`: with the deadline set to 0 and the worker blocked, the waiter is refused; 31 seconds on, with the worker alive, 0 new fetches; the worker released and ended, the next token starts 1.
- `test_a_cancelled_waiter_does_not_cancel_the_fetch`: the one waiter is cancelled while the worker is blocked; the key set is held once the worker is released.
- `test_the_fetch_runs_in_another_thread`: the `Issuer` records a thread id that is not the event loop's.

The blocking fetch, in `tests/mcp/test_auth.py`, called directly against the loopback server.

- `test_the_fetch_reads_a_key_set_and_sends_no_credential`: the body is returned; the server saw one GET with `Accept` and `User-Agent: vfs-py` and no `Authorization`, `Cookie` or `Accept-Encoding`.
- `test_the_fetch_takes_only_one_small_200`: a 404, a 500, a 302 whose target then counts 0 requests, a body one byte over the cap with and without `Content-Length`, a closed port, and text that is not JSON each give their reason word; a body exactly at the cap is read.
- `test_the_opener_verifies_certificates_and_skips_the_proxy_on_loopback`: the opener built for an `https` URL has a context with `verify_mode == ssl.CERT_REQUIRED` and `check_hostname` set, and is never opened; with `HTTP_PROXY` set in the environment, the opener for a loopback URL holds no proxy.

The caller rule, in `tests/test_authority.py`.

- `test_the_delegated_reading_names_the_first_usable_actor`: one row for each of `act` alone; `act`, `client_id` and `azp` together; `client_id` and `azp`; `azp` alone; none; an unusable `act` beside a usable `client_id`; unusable `act` and `client_id` beside a usable `azp`; all three unusable; `client_id` equal to `sub`; `cid` and `appid` alone; and an `act` with `kind` of `user`. Each gives the one subject `member-7`, provenance `edge`, and the actor named, of kind `service` with no scope.
- `test_an_unusable_actor_claim_is_passed_over_and_never_refuses`: every bad id of the built table (`tests/test_authority.py:498-500`) in each of the three positions, with a line break, a tab and a non-ASCII letter for `client_id` and `azp`; `act` as `None`, a string, a list, an empty object, with a foreign `iss` and with an `iss` that is not a string. Each gives the very authority of the claim's absence. Mutant: refusing on a bad `act` fails it.
- `test_the_delegated_reading_refuses_only_for_the_subject`: every `sub`, `kind` and `scope` row of the built table is the same `vfs.invalid` with `default_actor` given; every `act` row is an authority.
- `test_a_delegated_actor_is_never_system_or_anonymous`: `act` of `{"sub": "system", "kind": "system"}`, `client_id` of `system` and `azp` of `anon` give `is_system` and `is_anonymous` false and the default actor.
- `test_unnamed_claims_change_nothing_in_either_reading` (extends `test_the_ignored_claims_give_the_very_authority_of_their_absence`): `groups`, `roles`, `wids`, `scp`, `permissions`, `cid` and `appid` in both readings, and `client_id` and `azp` in the plain one.
- `test_the_default_actor_is_a_service_principal`: a string, a `user` principal, the system principal and the anonymous principal each raise `ValueError`, also when the claims themselves are invalid.
- The built nodes for the plain reading stay as they are and stay green, and so do `tests/base/test_authority.py::test_each_door_passes_the_token_at_exactly_one_site` and `::test_only_the_token_door_mints_edge`, unedited.

The whole edge, and the leak test.

- `tests/mcp/test_auth.py::test_a_bearer_read_for_mcp_always_names_an_actor`: the built composition of verifier, door and one `read` (`tests/mcp/test_auth.py:96-124`), with the door called with `default_actor=MCP_ACTOR`. The twelve built cases, with `service:mcp` as the expected actor wherever the token names none and case 9 now admitted with that actor, and three more: `client_id` alone, `azp` alone, and a token signed by a second key of a two-key set. A refusal still counts 0 dispatches.
- `tests/mcp/test_auth.py::test_the_mcp_actor_is_service_mcp`: `MCP_ACTOR == Principal("service:mcp", kind="service")`, and `vfs.mcp` exports it.
- `tests/storage/database/test_rights.py::test_no_actor_and_no_unnamed_claim_discloses_a_hidden_row`, beside the built leak test (`:1380-1400`) and with its layout: posture `none` at `/`, files `/hidden/a.md` and `/open.md`, and `read` on `/hidden` granted to `group:private`, `worker`, `cursor`, `portal` and `service:mcp`. Four tokens for `member-7`, read in the delegated reading, carry `groups`, `roles` and `scp` and name the actor through `act` (`worker`), `client_id` (`cursor`), `azp` (`portal`) and nothing (`service:mcp`). For each, what a glob lists, the refusal of the hidden read and of an absent sibling, and the absence of any body equal those of a token with none of the claims. A write to `/hidden/b.md` by each, after `read_write` is granted to the four actor names, is refused and leaves the row count as it was. Adding `member-7` to `group:private` then admits the read with the same tokens.
- `tests/storage/database/test_trash.py::TestRevive::test_an_edge_overwrite_under_a_client_id_records_the_client_as_actor`: the built round trip (`:446-475`) with a token that carries `client_id` and no `act`; the stored version says actor `cursor`, provenance `edge`, source identity and subjects `member-7`.
- `tests/test_package.py::test_core_identity_imports_without_the_serving_extra` (extended): with `jwt` and `vfs.mcp` blocked, the door is called with a `default_actor` and returns an authority.

No storage code changes, so no engine leg is named. The leak test runs on SQLite through `DatabaseStorage`, as the test it stands beside does; the rights judge it exercises is untouched.

## Scope

In: `src/vfs/mcp/auth.py`; `src/vfs/mcp/__init__.py`, for the export of `MCP_ACTOR` and the example in its docstring; `src/vfs/authority.py`, for the keyword on `authority_from_token`, the reading of `client_id` and `azp` and their docstrings; `tests/mcp/test_auth.py`, `tests/support/tokens.py`, the new `tests/support/key_sets.py`, `tests/test_authority.py`, `tests/storage/database/test_rights.py`, `tests/storage/database/test_trash.py` and `tests/test_package.py`; and the docstrings and page named under "What the docs must say". `pyproject.toml` and `uv.lock` do not change.

Of [the seven folded directories of spec 1](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md), this spec carries one, the 2026-12-04 draft it is converted from. The other six are placed by the Scope of spec 1, which carries or names each.

Out, each with where it belongs.

- `serve`, the HTTP statuses and the challenge (spec 1's decisions 12 and 23), the record of a call (its decision 34) and what `local_mcp` is (its decision 11): spec 1.
- A check that a token's `aud` holds the address it was sent to: not made by this spec and not made by the server, by spec 1's decision 14. A token the verifier proves is admitted at every address of the server (decision 4). Spec 1 lists the other side as its choice 4.
- The options `--issuer`, `--audience`, `--jwks-url` and `--public-key`, and reading a PEM from a file: spec 8.
- A function by which a host renames a client id, which the 2026-12-06 ruling allows and the accepted pages give no argument for. A host wraps the verifier and rewrites `client_id` in the mapping it returns.
- A principal id that holds a control character, in `sub` or `act.sub`: [its own draft](../2026-12-04-a-principal-id-is-printed-as-signed-control-characters-included/spec.md).
- A second algorithm, a second issuer, opaque tokens proved by introspection, and discovery of the key URL: not specified anywhere, and each is additive on this constructor.
- An attested list of members on the wire: [its own spec](../2026-11-25-a-trusted-subsystem-names-the-members-of-a-room-and-the-authority-says-attested/spec.md).

## What the docs must say

The pages are not edited by this spec. Four sentences of [the reference page](../../documentation/reference/mcp-server.md) need other words before they are true of what is built here.

- "The Caller of a Request": "A value that cannot be a principal's name, such as one longer than 255 characters, is passed over, and the actor is `service:mcp`." As decided, the next claim is tried first. Wording that can be built: "A value that cannot be a principal's name, such as one longer than 255 characters, is passed over and the next claim is tried. When none is left, the actor is `service:mcp`."
- The same section: "An actor named by `client_id` or `azp` is of kind `service`." It is true and it leaves out `act`. Wording: "An actor read from a token is always of kind `service`." The claims table also leaves out one claim the door reads, as built: `kind`, the subject's kind, `user` or `service`, and `user` when absent.
- "The Token Verifier", the `jwks_url` row: "The keys are fetched off the event loop, kept for five minutes, and fetched again when a token names a key the verifier has not seen, at most once in 30 seconds." Keys dropped at five minutes would refuse every caller whenever the issuer's endpoint failed. Wording: "The keys are fetched off the event loop and fetched again after five minutes, or sooner when a token names a key the verifier has not seen, at most once in 30 seconds. While a fetch fails, the keys already held go on proving tokens, for up to an hour. The URL is `https`; `http` is accepted for the machine's own address alone."
- "What the HTTP Server Answers", the 400 row: "its subject is a reserved name such as `system`, or is not a name at all." A `scope` or a `kind` the door cannot read gives the same refusal. Wording to add: "or its `scope` or `kind` claim is not one the server can read."

One more sentence is spec 1's finding and is not repeated here: the audience each address's token carries (the how-to, lines 62 and 93, and the reference, line 244), which its "What the docs must say", item 4, restates from its decision 14 and from decision 4 above.

Three additions the same page can carry: under `leeway`, that it is from 0 to 300 and applies to `exp`, `nbf` and `iat`; after "Exactly one of", that a token that names a key by `kid` is proved by that key alone, and a token that names none only when the set holds one key; and under "The Log", that the verifier writes a warning to `vfs.mcp.auth` when a fetch of the keys fails, and at debug level one word for why a token was refused.

Docstrings and the Python API page: the module docstring of `src/vfs/mcp/auth.py`, which says the verifier makes no network request and has one key; the docstring of `PyJWTVerifier`, with each argument, the key-choice table, the cache's three times and what a failed fetch does; the docstring of `authority_from_token`, with the two readings and the actor order; the example in `src/vfs/mcp/__init__.py`; and "From a Verified Token" in `documentation/reference/python-api/authority.md` with the sentence about the verifier in `docs/reference/authority.md:122`. None names this spec.

## Earlier decisions this reverses

- [The built token door](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), decision 7: one RSA key, no key discovery and zero leeway become a key set by URL or given, and a leeway of 60. Its choice 5 said a key set could be added without broadening a configuration; `public_key` alone still means what it meant, except that its leeway is now 60 and not 0.
- The same decision: "Request headers can select neither a key, URL nor algorithm." A header's `kid` now selects a key among a key set's. It still selects no URL and no algorithm, and nothing with `public_key`.
- The same spec's tests `test_dates_are_checked_with_no_leeway`, `test_the_verifier_uses_one_configured_key` and `test_the_byte_budget_precedes_decode` are replaced as named under Tests, and the row that refused a list as `audience` goes.
- The same spec's decision 3, for the delegated reading alone: a defective `act` no longer refuses the token, `act.kind` is not read, and a token with no `act` no longer makes the subject its own actor. The plain reading keeps all three.
- [The earlier draft of 2026-12-04](../2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/spec.md). It left four decisions to make, and each is made here. The first offered `public_keys`, a sequence of PEMs tried in turn or chosen by `kid`; taken: keys come as the issuer publishes them and are chosen by `kid`, never tried in turn (decisions 7 and 11). The second left open whether a key endpoint is ever fetched; it is, by ruling (decision 12). The third offered a default leeway of zero with the zero-leeway test as the default's pin; the default is 60, by ruling, and the test is replaced (decision 5). The fourth offered a host-written verifier as the whole answer; not taken, though the protocol keeps it possible (decision 24). Its scope left out the mapping from a token to an authority; the plan gives this spec the actor rule. Its two unchecked points are answered: the MCP SDK ships a verifier protocol and no key-set handling (`python-sdk/src/mcp/server/auth/provider.py:124-127`), and no provider's recommended leeway was found, only RFC 9068's "a few minutes" and the 60 seconds of two other verifiers (decision 5).
- [The approval spec](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md), ruling 4 of 2026-12-06: the order `act`, `client_id`, `service:mcp` gains `azp` after `client_id`, by the ruling of 2026-12-08. Its host function that renames a client id is not built here.

## Not checked

- None of the decided code exists. Probe B is a prototype written for this spec and is not the code to land; its fetch ran against loopback HTTP only.
- The delegated reading was not run: an authority that says `edge` can be built only inside `vfs.authority`, which this spec does not edit. The spike's version of the order ran with `constructed` provenance.
- No token from a live identity provider was decoded. Which providers issue `client_id`, `azp`, `cid` and `appid` is study 03's reading of search summaries, and whether any issues a `client_id` outside visible ASCII was not found out.
- The decided fetch was not run against an HTTPS issuer. Probe D reached three with `urllib`'s plain `urlopen` through the sandbox's proxy and certificate bundle; `token.actions.githubusercontent.com` was not reached. No private certificate authority and no proxy that needs credentials was tried.
- A slow endpoint was not simulated. That the timeout bounds each socket operation and not a whole response is the standard library's documented behaviour, read and not run.
- PyJWT was run at 2.10.1 and 2.15.1 and at no version between. Probe B ran on Python 3.11, 3.13 and 3.14, and not on 3.12.
- The memory of a parsed RSA key inside the cryptography library was not measured; the 175-key ceiling is arithmetic on the document's size.
- The reference clones were read at the commits `research/studies/refresh.log` records for 2026-12-08 and were not fetched a second time. `python-sdk` and `github-mcp-server` hold no key-set fetch to read: the first ships a verifier protocol and no JWT verifier (`python-sdk/src/mcp/server/auth/provider.py:124-127`), and the second does not verify tokens itself (study 03, section 1).
- The RFCs were read as text from the mirror study 03 names, `michaelrsweet/moauth/specs/`, and not from the RFC Editor, which was not reachable.
- That the close of an event loop waits for a worker thread still in a fetch was read in CPython's `asyncio` and not run, and how long a stop then takes was not measured.
- Spec 1 was read as the draft of 2026-12-08. Its decision numbers are cited as they stood then, and a renumbering there is not followed here.
- No test of this spec was run, the gate was not run, and the docs site was not built.

## Choices to confirm

1. **A failing key endpoint.** Taken: the keys already held go on proving tokens for up to an hour (decision 16). The other side: drop them at five minutes, as PyJWT's client and the Cloudflare library do. Taken because one fault at the issuer would otherwise refuse every caller, and because the hour is one constant to lower.
2. **Plain `http://` for the key URL.** Taken: refused off loopback (decision 8). The other side: admitted with a warning, for an identity provider reached inside a cluster. Taken because admitting it later is additive and refusing it later would break a running server.
3. **One door with a keyword.** Taken: `authority_from_token(claims, default_actor=...)` (decision 19). The other side: a second door with a name of its own. Taken because it adds no public name and changes no lint, and a second door can still be split out.
4. **An unusable actor claim falls to the next claim.** Taken (decision 21). The other side, which the reference page's sentence can also be read as: it falls straight to `service:mcp`. Taken as the reading of "when the token names none".
5. **An `act` actor is of kind `service`, and `act.kind` is unread over MCP.** Taken, from the 2026-12-06 ruling (decision 21). The other side: read `act.kind` as the plain reading does, `user` when absent. Reading it later changes only a recorded kind.
6. **A client id must be visible ASCII to be an actor.** Taken (decision 21). The other side: the tree's rule alone, which admits a line break. Taken because loosening it later is additive, and an id it passes over costs only a less exact actor.
7. **The subject's `kind` claim is still read, and a value other than `user` and `service` still refuses.** Taken, as built (decision 20). The other side: not read over MCP, so that an issuer that uses `kind` for something else is not refused. Taken because ceasing to read it later only admits more tokens.
8. **No fetch at start.** Taken (decision 24 and "Left as it is"). The other side: `serve` proves the URL once before it listens. Taken because it changes no protocol and can be added by spec 1 with one call, once the shipped verifier is given a method to call: decision 24 gives the protocol none, and spec 1 takes the same side and makes no fetch at start (its "Left as it is").

## One line

`PyJWTVerifier` proves an RS256 token against one key, a given key set or a key set fetched by URL in a worker thread and refreshed every five minutes, with a leeway of 60 seconds, and `authority_from_token(claims, default_actor=MCP_ACTOR)` reads the subject as signed and the actor from `act`, `client_id` or `azp`, so that a key rotation, a small clock difference and a broken actor claim no longer refuse a caller, and no claim but the subject's decides a right.
