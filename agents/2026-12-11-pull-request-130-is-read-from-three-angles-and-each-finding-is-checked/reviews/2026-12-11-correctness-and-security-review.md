# Pull request 130: correctness and security review

Reviewed: pull request 130 at head commit `8b3396a6`, against `dev` at `4cfbc4a2`, 59 files and 10,445 added lines under `src/` and `crates/`. Method: attack by execution. Every probe was run from the worktree of the head commit as `cd /tmp/claude-0/s/426957257020/scratchpad/pr130 && uv run --no-sync python <probe>`, on Python 3.13.18, SQLAlchemy 2.0.52, PyJWT 2.15.1, `mcp` 2.3.0 and SQLite 3.53.1. Engines: SQLite only, through `InMemoryStorage` and the live `serve()` HTTP transport on a loopback port. Postgres was not run: no finding below depends on engine behaviour, and each one is decided in the facade, the step model, the wire adapter or the command line before any SQL is built. The whole test suite was not run. Six findings were made to happen (two High, one Medium, three Low). The areas listed under "Not reached" were not attacked. The probes are in `agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/`, sixteen files whose names begin with `c`. Labels: EXECUTED means a script ran and its output was observed; READ means the cited lines were read; INFERRED means reasoned from the two and not observed.

## Attack surface and what was tried

| Area | Attacks | Outcome |
|---|---|---|
| Policy admission: `_admit`, `steps.py`, `decisions.py`, `judging.py`, the 16 judgements | A `ReadStep` policy against every read route (verbs, shell programs and redirects, resources); a folder policy against aliases of the folder (trash view, `..`, doubled slashes, batches, pairs, edges); 484 calls by four callers over three mounts with no policy and with an allow-all policy; a policy that raises, returns a non-`Decision`, sleeps past a cancellation, re-enters the file system, or mutates its step; keyed resends across callers | Findings C1, C2, C4; the rest held |
| MCP resources: `mcp/resources.py`, `mcp/uri.py`, `_read_bounded` | Hidden against missing URIs; forged members; 200,000 fuzzed URIs; policy coverage of the bounded read | Finding C1; the rest held |
| Token verifier and token door: `mcp/auth.py`, `authority.py` | `alg: none`, HMAC with the public key as secret in three forms, PS256/RS384/RS512, wrong key, missing and wrong `exp`/`aud`/`iss`, list and prefix audiences, future `nbf`/`iat`, string, boolean, NaN, Infinity and null dates, duplicate keys, non-object payloads, 5,000-deep claims, `jku`/`x5u`/`jwk`/`crit`/`b64` headers, `kid` confusion, leeway bounds, reserved subjects and kinds, `act` shapes, attestation by a user with the scope, by an unscoped service and by a delegated service | Held |
| HTTP transport: `mcp/serve.py` | Every method on every path without a token; malformed `Authorization`; one caller's token on another caller's session; forged `dev.vfs/members` in `_meta` and in arguments; `authority`, `provenance`, `owner_id` as arguments; the withheld verbs (`set_posture`, `add_member`, `destroy`, `exec`); evil `Origin` and `Host`; batch arrays; a 5 MiB body; the stateless protocol path; 200 concurrent cross-tenant reads; 400 early-disconnect writes on another caller's session; lone surrogates, NUL and 3,000-deep nesting in arguments | Finding C5; the rest held |
| Wire adapter, forward: `to_call_tool_result` | 7,140 combinations of answer, revision and `WireBudgets`; round trip through the inverse | Held |
| Wire adapter, inverse: `from_call_tool_result` | 34 hostile native and foreign replies: bad, URL-safe and oversize base64, forged `_meta`, wrong types, lone surrogates, deep nesting, 200,000 rows, `isError` against `success` | Finding C3; the rest held |
| Rights, dev against the pull request | 6 ladder levels x 5 callers x 52 calls and the final state, run on dev's Python sources and on the head commit | Held: zero differing lines |
| URL constructor and command line: `url.py`, `cli.py` | Sixteen URLs carrying a password through `vfs sh`, `vfs serve` and `vfs rebuild`: unknown dialects, sync drivers, bad ports, bad query options, unreachable hosts, userinfo on SQLite | Finding C6; no password echoed in any run |
| Scale: a 10,000-entry batch under a policy | Statement counts for a 10,000-entry write, its keyed resend and a 10,000-path delete, with and without a policy | Held: 71 against 78, 11 against 11, 15 against 20 statements; largest statement 32,699 binds |

## Findings, most severe first

### C1. `resources/read` returns a body that a `ReadStep` policy denies

Kind: security. Severity: High, a policy check is bypassed under a realistic condition.

Defect: `src/vfs/mcp/resources.py:127` calls `fs._read_bounded(...)`, and `src/vfs/base.py:2120-2154` dispatches `storage.read_bounded(...)` at line 2146 with no call to `_admit`. READ: `_admit` has exactly seven call sites in `src/vfs/base.py` (lines 2519, 2591, 2638, 2692, 3052, 3214, 3317) and none is on this path. The `stat` that `read_resource` runs first (`src/vfs/mcp/resources.py:110`) is shown to policies as a `StatStep`, so a policy typed `Step` or `StatStep` does stop the resource read; a policy typed `ReadStep` is shown nothing.

Contract broken: `documentation/reference/python-api/policies.md:3`, "VFS shows it each step it is typed for before any storage acts"; and `agents/2026-11-22-a-policy-judges-each-step/spec.md:293`, "Exactly 7 call sites in `src/vfs/base.py` cover all 26 verbs, each calling `_admit` after every zero-storage gate check (including `routed_vids` and `replay_refusal`) and before any storage dispatch". READ: no spec, docstring or test declares resource reads exempt from policies; `tests/mcp/test_resources.py` and `tests/mcp/test_serve.py` register no policy.

Probe: `agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c1_resources_read_skips_read_policies.py`. Command: `cd /tmp/claude-0/s/426957257020/scratchpad/pr130 && uv run --no-sync python /home/user/vfs/agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c1_resources_read_skips_read_policies.py`.

Observed (EXECUTED), with `@policy async def no_secret_reads(step: ReadStep)` denying `step.touches("/secret")`: `in-process read verb: success=False errors=['vfs.permission_denied.policy']`; `in-process read_resource: text='TOP-SECRET'; policy calls made during it: 0`; `HTTP tools/call read: success=False errors=['vfs.permission_denied.policy']`; `HTTP resources/read: text='TOP-SECRET' error=None`.

Who can trigger it: any authenticated MCP caller that holds read rights on the file, on either endpoint and either transport, by sending `resources/read` with the file's `vfs:///` URI in place of `tools/call read`. No special token, scope or timing is needed. Rights are still enforced; only the policy layer is passed.

Consequence at the reference deployment: every body a `ReadStep` policy withholds from the 1,000 callers is one request away for each of them, and a policy that counts, logs or rate-limits reads sees none of the reads made as resources.

Proposed fix: admit the bounded read as a `read`. Either `_read_bounded` calls `_admit("read", ...)` for the resolved path before `storage.read_bounded` (an eighth call site, and the spec's count changes with it), or `read_resource` asks admission for a `ReadStep` on the path before the bounded fetch. Add a test that registers a `ReadStep`-typed policy and reads the same file as a resource over the wire.

### C2. A trash-view address passes a policy that guards the folder with `touches`

Kind: security. Severity: High, a policy check is bypassed under a realistic condition.

Defect: `src/vfs/steps.py:753-755` (`_paths_of`) records the address as the caller wrote it, and `src/vfs/steps.py:231-245` (`touches`) compares only those paths. `/.vfs/trash/contracts/old.md` addresses the deleted row stored at `/contracts/old.md` (`src/vfs/paths.py:818-828`), and `touches("/contracts")` is false for it. `read`, `stat` and `restore` accept that address.

Contract broken: `agents/2026-11-22-a-policy-judges-each-step/spec.md:141`, "`touches(path)` | `bool` | Whether the step reaches `path`."; and the documented idiom at `documentation/reference/python-api/policies.md:10-11`, `if step.touches("/contracts"): return Decision.deny("Contracts are frozen until Friday.")`. READ: the spec declares the alias for one verb only, at `spec.md:165`: "A `destroy` names a trash-view path (`/.vfs/trash/...`), not beneath the original folder; a policy guarding a folder handles `DestroyStep` by type." Nothing declares it for `restore`, `read` or `stat`, and a `restore` puts a file back inside the guarded folder. `tests/test_steps.py:355` pins that a restore step's `paths` holds the trash address; no test asks `touches` about the folder the address names.

Probe: `agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c2_trash_view_address_defeats_touches.py`. Command: `cd /tmp/claude-0/s/426957257020/scratchpad/pr130 && uv run --no-sync python /home/user/vfs/agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c2_trash_view_address_defeats_touches.py`.

Observed (EXECUTED), with a `Step`-typed policy denying `step.touches("/contracts")`: `read /contracts/acme.md: success=False errors=['vfs.permission_denied.policy']`; `restore /contracts/old.md: success=False errors=['vfs.permission_denied.policy']`; `read /.vfs/trash/contracts/old.md: success=True errors=[] content= ['OLD TERMS']`; `restore /.vfs/trash/contracts/old.md: success=True errors=[]`; `live rows under /contracts after the aliased restore: ['/contracts/acme.md', '/contracts/old.md']`; `step shown to the policy: ('restore', ['/.vfs/trash/contracts/old.md'], True, False)`.

Who can trigger it: any caller whose own rights allow the read or the restore, through the Python API, the served `read` and `restore` tools, or a shell line. The caller needs only to write the path with the `/.vfs/trash` head.

Consequence at the reference deployment: about 450,000 deleted rows stand at any time (5,000 deletes a working day at 90-day retention). Every one of them that lies under a policy-guarded folder is readable past the policy, and restorable into the folder the policy froze.

Proposed fix: make the step carry both names. `_paths_of` adds, for every path inside the trash view, the stored path `strip_trash_head` returns, so `touches("/contracts")` is true for `/.vfs/trash/contracts/...` and the trash head with `subtree` touches every path. The `destroy` caveat at `spec.md:165` then goes away. If the alias is kept as built, the spec and `policies.md` must say so for `restore`, `read`, `stat`, `ls` and `tree`, and the documented folder example must handle the trash head.

### C3. `from_call_tool_result` raises on replies a peer can send as valid JSON

Kind: correctness, with a bounded denial of service of the calling task. Severity: Medium, a declared contract is broken on a reachable input without a rights breach.

Defect: `src/vfs/mcp/adapter.py:1986` (`len(txt.encode("utf-8"))` on a text block), `src/vfs/mcp/adapter.py:1000` (`_json_safe`), `src/vfs/mcp/adapter.py:984` (`_model_to_dict`) and `src/vfs/mcp/adapter.py:991` (`_normalize_json_value`, recursive). A lone surrogate that `json.loads` yields from `"\ud800"` cannot be encoded as UTF-8, and 5,000 nested arrays, which `json.loads` admits on this interpreter, exhaust the recursion limit.

Contract broken: `agents/2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/spec.md:79`, "Input validation (before inspecting content, raising Python exceptions on caller type errors, matching `to_call_tool_result`)", with every malformed block given a quarantine in the table at `spec.md:143-147` ("Missing/non-str `text` → quarantine warning"); and `spec.md:7`, a client "hands it to `from_call_tool_result` with a base path and budgets and gets back a typed `Outcome`".

Probe: `agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c3_inverse_adapter_raises_on_json_reachable_replies.py`. Command: `cd /tmp/claude-0/s/426957257020/scratchpad/pr130 && uv run --no-sync python /home/user/vfs/agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c3_inverse_adapter_raises_on_json_reachable_replies.py`. The wider table of 34 replies is `probes/c_held_inverse_adapter_hostile_replies.py`.

Observed (EXECUTED): `RAISED foreign text block, lone surrogate: UnicodeEncodeError at adapter.py:1986 in _from_foreign_reply`; `RAISED foreign structuredContent, lone surrogate: PydanticSerializationError at adapter.py:1000 in _json_safe`; `RAISED foreign structuredContent, 5000 nested arrays: RecursionError at adapter.py:991 in _normalize_json_value`; `ADMITTED, THEN RAISES ON RE-PROJECTION native Rows, lone surrogate in a row body: errors=[]; PydanticSerializationError`; summary line `C3 REPRODUCED: 8 JSON-reachable replies raise out of from_call_tool_result, and 4 are admitted without a warning and raise when the answer is projected onward`. The two control replies (a well-formed text block, a bad base64 image) answer and quarantine as the spec says.

Who can trigger it: any MCP server whose reply is handed to the function. READ: nothing in `src/` calls `from_call_tool_result` yet, so no served path reaches it at this commit; it is a public name of `vfs.mcp`, written for connected servers and mounted peers.

Consequence: one hostile or buggy peer turns a `tools/call` into an uncaught exception in the calling task, where the contract promises a typed answer with warnings. The four admitted cases carry the unencodable string into an answer that then fails when it is rendered to the wire.

Proposed fix: bound nesting depth with an iterative walk before `_json_safe`, and treat a string that is not encodable as UTF-8 as malformed: quarantine the block or row with a `vfs.internal` warning. A guard around each block's conversion that turns `UnicodeEncodeError`, `RecursionError` and a serialization error into that quarantine keeps the no-raise promise for shapes not yet thought of.

### C4. A registered policy changes the refusal list of a call that reaches no policy

Kind: correctness. Severity: Low, a wrong edge-case answer with small consequence.

Defect: `src/vfs/base.py:2434` builds the proof refusal as `refused(op, *proof.errors, answer=answer)` from the errors `admit_op` returns unfolded (`src/vfs/storage/backends/database/judgements.py:565`). `judge_mkedge` (`judgements.py:236-237`) and `_judge_transfer` (`judgements.py:298-299`) each add the refusals of two target lists, so a path named in both lists is refused twice. INFERRED: with no policy the same judgement runs inside the verb and its answer passes through the envelope's join, which keeps "each distinct error once" (`src/vfs/results/envelope.py:240`); the proof path skips that join.

Contract broken: `agents/2026-11-22-a-policy-judges-each-step/spec.md:355`, "A call that no policy denies answers identically to the same call with no policy installed (same rows, same errors in exact plan order)"; and `documentation/reference/python-api/policies.md:18`, "unauthorized calls never reach a policy and answer identically to no-policy execution".

Probe: `agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c4_a_registered_policy_changes_a_refusal_list.py`. Command: `cd /tmp/claude-0/s/426957257020/scratchpad/pr130 && uv run --no-sync python /home/user/vfs/agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c4_a_registered_policy_changes_a_refusal_list.py`.

Observed (EXECUTED): `mkedge, two edges: no policy -> 1 errors [('vfs.not_found', '/d/a.txt')]`; `mkedge, two edges: allow-all -> 2 errors [('vfs.not_found', '/d/a.txt'), ('vfs.not_found', '/d/a.txt')]`; `copy, chained pair, anonymous caller: no policy -> 3 errors` against `allow-all -> 4 errors`, with `/d/c1.txt` twice; `policy calls made for the refused steps: 0`. In the rights matrix the same difference is 17 of 1,590 lines, all batch `copy` and batch `mkedge` refusals, with equal success flags and equal final state.

Who can trigger it: a caller without rights that sends a batch `mkedge` or a chained `copy` on a file system with any policy typed for that step. No right is gained and nothing is written.

Proposed fix: fold the proof refusal's errors the way the verb's own answer is folded, or have the two judgements return each distinct refusal once. Add the two calls to the no-policy parity test.

### C5. A session accepts any valid token, and another caller can end it

Kind: security. Severity: Low.

Defect: `src/vfs/mcp/serve.py:386-427` (`_HTTPAuthMiddleware`) sets only its private scope key and never an authenticated user on the ASGI scope, so the SDK's session-owner check has nothing to compare, and the two `StreamableHTTPSessionManager`s (`serve.py:752-753`) serve a session id to whichever valid token presents it.

Contract and its limit: `agents/2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md:128`, "legacy session bookkeeping conveys negotiated revision only and never vouches for the next request's authority". That sentence held in every run: rights followed the token on each request. What no sentence declares is that one caller may terminate, or occupy the event stream of, a session another caller opened.

Probe: `agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c5_a_session_is_not_bound_to_the_token_that_opened_it.py`. Command: `cd /tmp/claude-0/s/426957257020/scratchpad/pr130 && uv run --no-sync python /home/user/vfs/agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c5_a_session_is_not_bound_to_the_token_that_opened_it.py`.

Observed (EXECUTED): `bob's token on alice's session reads /bob.txt: http=200 success=True`; `bob's token on alice's session reads /alice.txt: success=False (rights follow the token)`; `bob DELETEs alice's session: http=200`; `alice on her session afterwards: http=404 body={"jsonrpc":"2.0","id":null,"error":{"code":-32600,"message":"Session not found"}}`. EXECUTED in a scratch run: a `GET` event stream opened with the second token on the first caller's session answers 200 and receives none of the first caller's replies.

Who can trigger it: a caller with a valid token of its own that has learned another caller's `Mcp-Session-Id`, a random 128-bit value sent in headers. No data crosses.

Proposed fix: set the authenticated user on the scope from the verified subject and actor so the SDK refuses a session presented under another identity, or record in the serve spec that a session id is not a credential and that any authenticated caller may end a session it can name.

### C6. A URL the engine refuses leaves `vfs sh`, `vfs serve` and `vfs rebuild` as a Python traceback

Kind: correctness. Severity: Low.

Defect: `src/vfs/url.py:102` constructs `DatabaseStorage` in the SQLite branch with no handler, so SQLAlchemy's `ArgumentError` for a SQLite URL with userinfo escapes `router_from_url`; `src/vfs/cli.py:444-446` (`serve`), `src/vfs/cli.py:554-556` (`sh`) and `src/vfs/cli.py:603-605` (`rebuild`) catch only `ImportError`, `TypeError` and `ValueError` from it. For a Postgres URL with a query option the driver refuses, the exception surfaces at first touch inside `fs.cli(...)` (`src/vfs/cli.py:496`) and inside the rebuild, where nothing catches it; `vfs serve` catches the same failure as a one-line `RuntimeError`.

Contract broken: `agents/2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/spec.md:20`, "`EX_CONFIG` (`78`) marks refused mount postures, missing extras, invalid URLs, invalid embedder specs, or unreadable/invalid verifier key configurations"; and `spec.md:103`, step "(4) `router_from_url(...)` (`EX_CONFIG = 78`, password-free message)".

Probe: `agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c6_an_invalid_url_leaves_the_command_as_a_traceback.py`, about 40 seconds. Command: `cd /tmp/claude-0/s/426957257020/scratchpad/pr130 && uv run --no-sync python /home/user/vfs/agents/2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/probes/c6_an_invalid_url_leaves_the_command_as_a_traceback.py`.

Observed (EXECUTED): `serve sqlite+aiosqlite://user:<pw>@/tmp/x.db exit=1 traceback=True password_echoed=False`; `sh postgresql+asyncpg://user:<pw>@127.0.0.1:1/db?bogus_option exit=1 traceback=True password_echoed=False | TypeError: connect() got an unexpected keyword argument 'bogus_option'`; `rebuild postgresql+asyncpg://user:<pw>@127.0.0.1:1/db?ssl=bogus exit=1 traceback=True`; `password echoed in 0 of 15 runs`; `C6 REPRODUCED: 7 runs ended in an uncaught Python traceback with exit 1`. The traceback prints the URL with its password as `***`, so the password half of the contract held. `vfs serve` wrote zero bytes to standard output in the traceback case.

Who can trigger it: only whoever starts the command, by a mistyped URL. The exit code is 1 where 78 is declared, and the message is a stack trace.

Proposed fix: in `router_from_url`, turn SQLAlchemy's `ArgumentError` from any storage constructor into `ValueError("invalid database URL")` with the cause suppressed; in the `sh` and `rebuild` runners, catch a driver's configuration error at first touch and print one line with a declared exit code, as `serve` does.

## Suspected, not reproduced

- The request-authority fallback at `src/vfs/mcp/serve.py:304-306` reads a context variable when the scope key is absent. INFERRED: on a legacy session the handler runs in the session's task, whose context was copied when the session was opened, so if the middleware's `finally` removed the scope key before the handler read it, the handler would act under the authority of the request that opened the session. EXECUTED without effect: 400 writes sent with a second caller's token on the first caller's session, each connection closed after 0 to 2 ms, left `/alice.txt` reading `ALICE-ONLY` (`probes/c_held_stateless_path_and_disconnect_race.py`). The window was not hit; the fallback stays a path worth removing or proving unreachable.
- `vfs sh -c 'ls /'` against an unreachable Postgres prints `ls: cannot access '/': No such file or directory` and exits 2, while `cat` on the same mount prints `Input/output error`. EXECUTED on the head commit. Whether this change introduced it was not established: the lines that print it are not in the change's diff, and dev's shell could not be run beside the head commit's native module for comparison.
- A policy that awaits a verb on the same file system under the system authority returned normally and its step was allowed (EXECUTED, the `reenter` line of `probes/c_held_policy_failures_batch_statements_uri_codec.py`). Whether the nested call was itself judged, refused or exempt was not examined.

## Attacked and held

- Token verifier and token door (EXECUTED, `probes/c_held_jwt_verifier_and_token_door.py`, 134 lines of output): no forged, unsigned, re-signed, expired, mis-addressed or malformed token was accepted; `jku`, `x5u`, `jwk` headers fetched nothing; reserved subjects and kinds were refused at the door; a user holding the attestation scope, a service without it and a delegated service could attest no members. A token with `typ: id_token` is accepted when its audience matches, which the audience reservation declares.
- HTTP transport (EXECUTED, `probes/c_held_http_transport_and_attestation.py`): every method on `/mcp`, `/mcp/verbs`, their trailing-slash and case variants and `/` answered 401 without a token; a foreign `Origin` 403; a foreign `Host` 421; a 5 MiB body 413; a batch array 400. `cli` is served only at `/mcp` and the verbs only at `/mcp/verbs`. `set_posture`, `add_member`, `destroy` and `exec` are not served. `authority`, `provenance`, `_meta` and `owner_id` were refused as arguments. Malformed member lists answered `-32602`; an attested room of two members read only what both may read. A hidden file and a missing file answered `resources/read` with the same error.
- Stateless path and concurrency (EXECUTED, `probes/c_held_stateless_path_and_disconnect_race.py`): the stateless revision enforced the same rights; 200 concurrent requests, each reading the other tenant's file, succeeded zero times.
- Hostile arguments to served tools (EXECUTED, `probes/c_held_served_tools_take_hostile_arguments.py`): lone surrogates and 3,000-deep nesting in a request body answered `-32700`; wrong-typed, huge and reserved arguments answered a classified refusal; both sessions answered afterwards.
- Rights regression (EXECUTED, `probes/c_held_rights_matrix_dev_against_pull_request.py`): 1,590 canonical lines from dev's Python sources and from the head commit are identical, across 6 ladder levels, 5 callers (two users, anonymous, a room, a service for one user) and 52 calls with the final live and trash state.
- Policy parity (EXECUTED, `probes/c_held_policy_parity_differential.py`): 484 calls with no policy and with an allow-all policy raised no exception and ended in equal state; the three differing answers are finding C4.
- Policy failure modes, batch size, keyed resends and the URI codec (EXECUTED, `probes/c_held_policy_failures_batch_statements_uri_codec.py`): a policy that raises, returns `True` or `None`, or is cancelled mid-sleep refused the step and wrote nothing, and its exception text did not reach the answer; a step's entries could not be mutated in place; a 10,000-entry write issued 71 statements with no policy and 78 with one, its keyed resend 11 and 11, a 10,000-path delete 15 and 20, and one policy call saw all 10,000 paths; a keyed write resent by another user, by anonymous and by a room was refused with and without a policy; 200,000 fuzzed `vfs:///` URIs raised only `ValueError` or decoded to a canonical path that round-trips, 36,642 accepted.
- Forward wire budgets (EXECUTED, `probes/c_held_wire_budgets_forward_and_roundtrip.py`): across 7,140 cases the structured payload, the media block count and the media bytes stayed inside `WireBudgets`. Two apparent overruns were refuted: text exceeds its budget only when the budget is smaller than the cut marker, which decision 4 of the character-budget spec declares, and the link-metadata overrun was an error in the probe's own measure.
- Inverse adapter, apart from C3 (EXECUTED, `probes/c_held_inverse_adapter_hostile_replies.py`): bad, URL-safe, unpadded and whitespace base64 was quarantined; 40 MiB of legacy row data was not decoded; `isError` against a claimed success reconciled to failure; bad `Run` fields exited 126; 200,000 rows were read without error.
- Password echo (EXECUTED, `probes/c6_an_invalid_url_leaves_the_command_as_a_traceback.py` and a wider scratch run of 16 URLs x 3 commands): the password appeared in no standard output, standard error or traceback.

## Not reached

- Postgres, on any leg: not run. The `admits` read session, the bounded resource read's SQL and the keyed replay lookup were exercised on SQLite only. pgvector and Docker were not tried.
- The window between an `admits` proof and the verb's own judgement under concurrent rights changes, on either engine.
- The served `cli` tool's `deadline_ms` and output limits (`src/vfs/mcp/cli.py`), and the stdio transport as a live process.
- The open-posture refusal at start (`_check_open_postures`) for a mount added, or a posture opened, after the server is running.
- `embedder_from_spec` and the echo of `OPENAI_API_KEY`.
- The Rust changes (`crates/vfs-shell/src/programs/mod.rs`, `text/lines.rs`) and the terminal capture in `src/vfs/shell/terminal.py`, beyond reading.
- `src/vfs/mcp/schemas.py` line by line; the served schemas were attacked only through the wire.
- Multi-mount narrowing beyond the three-mount differential, and policies under cancellation beyond the one case run.
