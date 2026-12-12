# Validation of findings C1 to C6 of the correctness and security review of pull request 130

Validated: findings C1 to C6 and the first suspected item of `reviews/2026-12-11-correctness-and-security-review.md`, each put through an attempt to refute it, against the pull request's head commit `8b3396a6` checked out at `/tmp/claude-0/s/426957257020/scratchpad/pr130` (WT below), with `origin/dev` at `4cfbc4a2` as the base. Run (EXECUTED, all as `uv run --no-sync python` in WT, on SQLite through `InMemoryStorage`, `mcp` 2.3.0): the six probes `probes/c1_*.py` to `probes/c6_*.py` unchanged; independent scratch scripts under `/tmp/claude-0/s/426957257020/scratchpad/cval/` (`v2_trash.py` for C2, `v3_sdk_parse.py` for C3, `v4_parity.py` for C4, `v5_session.py` for C5, `vs_fallback_asgi.py`, `vs_fallback_concurrent.py` and `vs_fallback_ctxvar.py` for the suspected item). Read: every cited `path:line`, the policy spec `agents/2026-11-22-a-policy-judges-each-step/spec.md`, the serve spec `agents/2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md`, the wire-adapter spec `agents/2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/spec.md`, the command-line spec `agents/2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/spec.md`, `documentation/reference/python-api/policies.md` and `steps.md`, `documentation/how-to/expose-over-mcp.md`, the `mcp` 2.3.0 sources under WT's `.venv` (`server/streamable_http.py`, `server/streamable_http_manager.py`, `server/runner.py`, `shared/_context_streams.py`), and `git show origin/dev:<path>` for every file a finding attributes to the pull request. C1 was settled mainly by re-running its probe and comparing with finding S1 of `reviews/2026-12-11-structural-design-validation-s1-s10.md`. Not reached: the Postgres engine leg, the stdio transport as a live process, the whole test suite (not run, per the machine's limits), and a real-socket race for the suspected item (it was attacked at the ASGI layer of the app `serve()` builds, and the SDK source settles it).

## Verdicts

### C1. `resources/read` returns a body that a `ReadStep` policy denies

Verdict: CONFIRMED WITH CORRECTIONS. Final severity: High.

Probe re-run, EXECUTED: `in-process read verb:   success=False errors=['vfs.permission_denied.policy']`; `in-process read_resource: text='TOP-SECRET'; policy calls made during it: 0`; `HTTP tools/call read:   success=False errors=['vfs.permission_denied.policy']`; `HTTP resources/read:    text='TOP-SECRET' error=None`. The in-process half calls `vfs.mcp.resources.read_resource` directly, an internal function; the HTTP half goes through the live `serve()` transport with a signed bearer token, a path a real client reaches.

Agreement with S1, READ: the structural validation's independent probe (`probes-structural/s1_resource_read_and_policy.py`) reached the same result on both endpoints, through the python-sdk client, for a denying and for a raising `ReadStep` policy, and found rights still enforced on the path (a caller without a grant was refused `resource not found`). Both validations cite the same lines: `resources.py:110` and `:127`, `base.py:2120-2154` with the storage call at `:2146`, and seven `_admit(` call sites (2519, 2591, 2638, 2692, 3052, 3214, 3317). The facts agree.

Declared intent, READ: S1 found no sentence exempting resource reads from policies; the policy spec's outcome sentence (`spec.md:16`) and `policies.md:3` are unqualified. The quote of `spec.md:293` in C1 is accurate.

Predates the pull request: no, READ: `src/vfs/mcp/resources.py` and `_read_bounded` are absent from `origin/dev`.

Correction, from S1's executed cases 3 and 4: the finding says "any authenticated MCP caller"; an anonymous caller on a server started with `allow_anonymous=True`, under a posture that grants anonymous reads, also reaches the body past the policy. The set of callers is wider than stated, not narrower, so High stands.

Proposed fix, INFERRED: correct and feasible. Admitting a `ReadStep` inside `_read_bounded` before `storage.read_bounded` keeps the bounded storage door the serve spec chose; the spec's count of seven call sites must change with it. S1 notes the alternative of routing through the `read` verb with a range can lose the in-engine byte bound on a storage without `read_range: engine`; the review's first option has no such gap.

### C2. A trash-view address passes a policy that guards the folder with `touches`

Verdict: CONFIRMED WITH CORRECTIONS. Final severity: High.

Probe re-run, EXECUTED: `read    /.vfs/trash/contracts/old.md : success=True errors=[] content= ['OLD TERMS']`; `stat ... success=True`; `restore /.vfs/trash/contracts/old.md : success=True errors=[]`; `live rows under /contracts after the aliased restore: ['/contracts/acme.md', '/contracts/old.md']`; `step shown to the policy: ('restore', ['/.vfs/trash/contracts/old.md'], True, False)`. Also printed and not mentioned by the finding: `tree    /.vfs/trash/contracts        : success=False errors=['vfs.not_found']`, so `tree` does not serve the trash view at all.

Independent repro, EXECUTED (`cval/v2_trash.py`), four policies over the same seeded tree. (1) The documented example, `contracts_are_frozen(step: DeleteStep | MoveStep)` with `touches("/contracts")`, is not bypassed: `delete /.vfs/trash/contracts/old.md: success=False errors=['vfs.invalid']`, `move trash->/other/x.md: errors=['vfs.invalid']`; the plain `delete` and `move` were refused by the policy. Every changing verb other than `restore` and `destroy` refuses a trash address before any policy: `copy trash->/other/c.md: errors=['vfs.invalid']`, `write /.vfs/trash/contracts/n.md: errors=['vfs.invalid']`. (2) A `Mutation`-typed freeze, the form `policies.md` names as covering all 16 write-gated verbs: `restore /contracts/old.md: errors=['vfs.permission_denied.policy']` but `restore /.vfs/trash/contracts/old.md: success=True`, then `live under /contracts: ['/contracts/acme.md', '/contracts/old.md']` and `restored body: ['OLD']`. The restore lands in the frozen folder. (3) A host can cover the alias today: a `Step` policy testing `touches("/contracts") or touches("/.vfs/trash/contracts")` refused `read`, `stat`, `restore` on the trash address, and `ls /.vfs/trash` and `glob /.vfs/trash/**`. (4) Rights still bind on the trash path, with no policy and posture `none`: `bob read trash: errors=['vfs.not_found']`, `bob restore trash: errors=['vfs.not_found']`; after a `read` grant on `/contracts`, `bob read trash: success=True` and `bob restore trash: errors=['vfs.permission_denied']`. Only the policy layer is passed, never a grant.

Declared intent, READ: the spec names the alias for `destroy` alone (`spec.md:165`: "a policy guarding a folder handles `DestroyStep` by type"). `RestoreStep.path`'s parameter doc (`steps.py:387`) declares that `restore` takes "the original path — or the exact trash-side path", which declares the input form, not that a policy sees the stored path. No spec, doc or test states that `touches` is blind to the trash form of `read`, `stat` or `restore`. The quote of `spec.md:141` is accurate.

Predates the pull request: no, READ: `src/vfs/steps.py` is absent from `origin/dev`; policies and `touches` are this change's.

Corrections. (a) The "documented idiom" at `policies.md:10-11` is typed `DeleteStep | MoveStep`, and that policy is not bypassed: `delete` and `move` refuse trash addresses as `vfs.invalid`. The bypass needs a policy typed for `ReadStep`, `StatStep`, `RestoreStep`, `Mutation` or `Step`; the `Mutation` form is documented and realistic, so High stands on the `restore` path. (b) `tree` on a trash path answers `vfs.not_found`, so the finding's list of verbs to document under its second option should drop `tree`. (c) A host can close the hole without a code change by testing both names, which the docs never tell it to do.

Who can trigger it: a caller whose grants allow the read or the restore of the deleted row, through the Python API, the served `read` and `restore` tools, or a shell line. Gain: a body the policy withholds, or a file put back into a folder a policy froze.

Proposed fix, INFERRED: feasible. Adding the stored path from `strip_trash_head` to `paths` makes `touches("/contracts")` true for the trash form. One consequence the fix must weigh: the trash head strips to `/`, so with `subtree` any folder policy typed for `Step` or `DestroyStep` would then refuse `ls /.vfs/trash` and the retention `destroy()` for every caller while any folder is guarded. That may be wanted, but it is a behaviour change and should be decided in the spec.

### C3. `from_call_tool_result` raises on replies a peer can send as valid JSON

Verdict: CONFIRMED WITH CORRECTIONS. Final severity: Low (from Medium).

Probe re-run, EXECUTED: `RAISED     foreign text block, lone surrogate: UnicodeEncodeError at adapter.py:1986 in _from_foreign_reply`; `RAISED     foreign structuredContent, 5000 nested arrays: RecursionError at adapter.py:991 in _normalize_json_value`; `C3 REPRODUCED: 8 JSON-reachable replies raise out of from_call_tool_result, and 4 are admitted without a warning and raise when the answer is projected onward`. The probe builds each reply with the standard library's `json.loads` and passes the mapping to the public function. A raw mapping is a declared input form (`adapter.py:1256`, docstring "Accepts either a decoded `mcp_types.CallToolResult` or a raw JSON mapping"; spec line 7).

Independent repro, EXECUTED (`cval/v3_sdk_parse.py`): each hostile reply wrapped in a JSON-RPC response and parsed by `types.jsonrpc_message_adapter.validate_json`, the call the SDK's own client transports make (`mcp/client/streamable_http.py:190`, `:407`, `:458`; `stdio.py:222`; `sse.py:110`):

```python
msg = types.jsonrpc_message_adapter.validate_json(wire, by_name=False)
ctr = types.CallToolResult.model_validate(msg.result)
from_call_tool_result(ctr, at="/mcp/tool")
```

Output: `SDK PARSE REFUSES  text lone surrogate: ValidationError`; `SDK PARSE REFUSES  structured lone surrogate: ValidationError`; `SDK PARSE REFUSES  structured 5000 nested: ValidationError`; `SDK PARSE REFUSES  structured 900 nested objects: ValidationError`; `SDK PARSE REFUSES  native row lone surrogate: ValidationError`; `SDK admits, inverse answers   structured 150 nested: errors=[]`. A peer's bytes that arrive through the official MCP client never reach the adapter in any of the probed shapes.

Declared intent, READ: the quotes of spec lines 7, 79 and 143-147 are accurate; no document declares the raise intended.

Predates the pull request: no, READ: the inverse adapter is new.

Reachability, READ and EXECUTED: nothing in `src/` calls `from_call_tool_result` (grep). A hostile peer reaches the raise only through a host that parses the peer's bytes with a parser that admits lone surrogates or deep nesting (the standard library's `json`) and hands over the mapping. The consequence is an exception in that host's own task; no right is passed and nothing is written.

Corrections: the finding's "any MCP server whose reply is handed to the function" holds only for a host that bypasses the SDK's parser; through the SDK client every probed case is refused at the transport. Given no caller in the tree, the SDK guard and a bounded consequence, the defect is a wrong edge-case behaviour on a declared input form: Low. Medium is defensible only if the raw-mapping form is the main way the function is fed, which no caller shows yet.

Proposed fix, INFERRED: right and complete; an iterative depth bound and a per-block guard that quarantines `UnicodeEncodeError`, `RecursionError` and the serialization error keep the no-raise promise regardless of the parser in front.

### C4. A registered policy changes the refusal list of a call that reaches no policy

Verdict: CONFIRMED. Final severity: Low.

Probe re-run, EXECUTED: `mkedge, two edges: no policy -> 1 errors [('vfs.not_found', '/d/a.txt')]`; `mkedge, two edges: allow-all -> 2 errors [('vfs.not_found', '/d/a.txt'), ('vfs.not_found', '/d/a.txt')]`; `copy, chained pair, anonymous caller: no policy -> 3 errors` against `allow-all -> 4 errors`; `policy calls made for the refused steps: 0`. The probe uses only public verbs.

Independent repro, EXECUTED (`cval/v4_parity.py`, a `Mutation`-typed allow-all policy, caller `carol` with no grants under posture `none`): `DIFFERS mkedge x->y,y->x | no policy: [('vfs.not_found', '/x.txt'), ('vfs.not_found', '/y.txt')] | policy: [('vfs.not_found', '/x.txt'), ('vfs.not_found', '/y.txt'), ('vfs.not_found', '/y.txt'), ('vfs.not_found', '/x.txt')]`. Held equal: a self-edge, a batch `move` of two pairs, a chained `move` (whose two `/z.txt` errors differ in kind, so the join keeps both on either path), and a single `delete`. The difference starts only where one judgement emits the same (kind, path) twice, as the finding says.

Declared intent, READ: `spec.md:355` ("same rows, same errors in exact plan order") and `policies.md:18` ("answer identically to no-policy execution") are quoted accurately and apply. `refused(op, *proof.errors, ...)` at `base.py:2434` and the two-list sums at `judgements.py:236-237` and `:298-299` are as cited; `merge` folds "each distinct error once" (`envelope.py:240`).

Predates the pull request: no, READ: `judgements.py` and the proof path are absent from `origin/dev`.

Who can trigger it: a caller without rights, on a file system with any policy typed for the step; nothing is gained. Proposed fix: right; folding the proof refusal through the envelope's join is the smaller change.

### C5. A session accepts any valid token, and another caller can end it

Verdict: CONFIRMED WITH CORRECTIONS. Final severity: Low.

Probe re-run, EXECUTED: `bob's token on alice's session reads /bob.txt: http=200 success=True`; `bob's token on alice's session reads /alice.txt: success=False (rights follow the token)`; `bob DELETEs alice's session: http=200`; `alice on her session afterwards: http=404 body={"jsonrpc":"2.0","id":null,"error":{"code":-32600,"message":"Session not found"}}`. The probe drives the live `serve()` HTTP transport.

Mechanism, READ: the SDK binds a session to its opener only when the ASGI scope carries an `AuthenticatedUser` (`streamable_http_manager.py:266-279`: "A session can only be used with the credential that created it"); `_HTTPAuthMiddleware` (`serve.py:386-433`) sets only `scope["vfs.mcp.request_auth"]`, so every requestor and every owner compare as `None`.

Independent repro, EXECUTED (`cval/v5_session.py`, server started with `allow_anonymous=True`, on both endpoints): `/mcp/verbs anonymous tools/list on alice's session: http 200`; `/mcp/verbs anonymous DELETE of alice's session: http 200`; `/mcp/verbs alice afterwards: http 404`; the same three lines for `/mcp`. A caller with no token at all can end a named caller's session when anonymous access is on.

Declared intent, READ: `expose-over-mcp.md:134` says "`serve()` keeps no per-client session state across calls", and the serve spec line 128 keeps legacy sessions for revision negotiation only and says they never vouch for authority; that held. No sentence addresses who may end or occupy a session.

Predates the pull request: no, READ: `src/vfs/mcp/serve.py` is absent from `origin/dev`.

Correction: the finding limits the trigger to "a caller with a valid token of its own"; with `allow_anonymous=True` any unauthenticated client holding the session id can do the same. The session id is a `uuid4().hex` the SDK mints and sends only to its opener, so the attacker must still learn it; no data crosses. Low stands.

Proposed fix, INFERRED: the first option (set `scope["user"]` to an `AuthenticatedUser` derived from the verified subject and actor) uses the SDK's existing owner check and is feasible; anonymous sessions would remain shared among anonymous callers, which needs a sentence either way.

### C6. A URL the engine refuses leaves `vfs sh`, `vfs serve` and `vfs rebuild` as a Python traceback

Verdict: CONFIRMED. Final severity: Low.

Probe re-run, EXECUTED: `sh       sqlite+aiosqlite://user:<pw>@/tmp/x.db exit=1 traceback=True password_echoed=False`, and the same for `serve` and `rebuild`; `sh ... postgresql+asyncpg://user:<pw>@127.0.0.1:1/db?bogus_option exit=1 traceback=True ... TypeError: connect() got an unexpected keyword argument 'bogus_option'`; `serve` on that URL `exit=1 traceback=False ... vfs serve: failed to inspect open postures`; `rebuild ... ?ssl=bogus exit=1 traceback=True`; `password echoed in 0 of 15 runs`; a malformed port exits 78 with `invalid database URL` on all three commands. The probe runs the real command line in subprocesses.

Declared intent, READ: the spec's terms line 20 assigns `EX_CONFIG` (78) to "invalid URLs", and step (4) at line 103 to `router_from_url` failures, quoted accurately. The SQLite URL with userinfo fails inside `router_from_url` (`url.py:102`) and escapes the `except (ImportError, TypeError, ValueError)` at `cli.py:445`, `:555`, `:604`: a direct breach. The Postgres query-option cases parse as URLs and fail at first touch, which the spec covers less plainly, but they still end as an uncaught traceback in `sh` and `rebuild`.

Predates the pull request: no, READ: `src/vfs/url.py` and `src/vfs/cli.py` are absent from `origin/dev`.

Who can trigger it: only the operator starting the command. Proposed fix: right; mapping SQLAlchemy's `ArgumentError` from the storage constructor to `ValueError("invalid database URL")` inside `router_from_url` closes the SQLite case for all three commands at once.

## The suspected item

Verdict: NOT REPRODUCED, and the review's premise for it does not hold at the pinned SDK.

The premise, as written: on a legacy session the handler runs in the session's task, whose context was copied when the session was opened, so if the middleware's `finally` removed the scope key first, the fallback at `serve.py:304-306` would read the opener's authority.

SDK source, READ: in `mcp` 2.3.0 (pinned `mcp>=2.3,<2.4`, `pyproject.toml:69`; `uv.lock` 2.3.0) the HTTP transport's inbound stream is a context stream (`streamable_http.py:1044`, `create_context_streams`), whose send side "snapshots `contextvars.copy_context()` on every `send()`" (`shared/_context_streams.py:29-37`), and the runner dispatches each message in its sender's context (`server/runner.py:655-658`, `_sender_context`). The POST is sent from inside the middleware, after `_REQUEST_AUTH.set(req_auth)`, so the handler's context holds that request's own authority; the middleware's later `reset` changes only its own context. Every HTTP message also carries its Starlette `Request` (`streamable_http.py:249-250`), so `ctx.request` is never `None` on HTTP.

Observation, EXECUTED (`cval/vs_fallback_ctxvar.py`, the app `_build_http_app` builds, driven at the ASGI layer; a spy wrapped `_request_auth_for` for observation only): alice opened the session, bob's token wrote on it, and the handler saw `(scope-key authority, context-variable authority) = (bob, bob)`. The context variable in the handler is the requester's, not the opener's.

Race attempts, EXECUTED: `vs_fallback_asgi.py` delivered `http.disconnect` to bob's `tools/call write /alice.txt` on alice's session after 0 to 39 event-loop yields following the body, 200 tries: `handler calls 200 with scope key 200`, `fallback hits=0`, `/alice.txt` unchanged. `vs_fallback_concurrent.py` ran 20 rounds of 40 such writes interleaved with 40 of alice's `resources/read` on the same session, each with a random 0 to 6 yield disconnect: `handler calls 1600 without scope key 0 fallback hits []`, and no write landed. Earlier, the review's own 400 real-socket attempts also missed.

Conclusion, INFERRED from the source and the observations: on HTTP the fallback is not reached in these runs, and if it were reached it would return the same request's authority, not the opener's; it fails closed (`missing request authority`) when the variable is unset. The fallback is still dead weight that depends on an SDK detail; removing it, so that an HTTP handler without the scope key refuses, would make the guarantee local to vfs. The modern `2026-07-28` stateless path starts its server task from inside the request (`streamable_http_manager.py:220-255`), so it carries the request's own context too (READ, not run separately).

## Summary table

| Finding | Original severity | Verdict | Final severity | Reason |
|---|---|---|---|---|
| C1 `resources/read` skips `ReadStep` policies | High | CONFIRMED WITH CORRECTIONS | High | Reproduced over HTTP and agrees with S1; anonymous callers reach it too when anonymous access is on |
| C2 trash-view address passes `touches` | High | CONFIRMED WITH CORRECTIONS | High | A `Mutation` freeze is bypassed by `restore` into the frozen folder; the documented `DeleteStep \| MoveStep` example is not bypassed, `tree` does not serve the trash, and a host can cover both names today |
| C3 inverse adapter raises on JSON-reachable replies | Medium | CONFIRMED WITH CORRECTIONS | Low | The SDK client's own JSON parser refuses every probed hostile shape; reachable only through a host that parses with stdlib `json`; no caller in the tree |
| C4 a policy changes a refusal list | Low | CONFIRMED | Low | Reproduced on batch `mkedge` and chained `copy`; held on other verbs; breaks a declared parity invariant with no gain |
| C5 session not bound to its token | Low | CONFIRMED WITH CORRECTIONS | Low | The SDK's owner check is never fed; with anonymous access on, a caller with no token can also end a session |
| C6 invalid URL ends in a traceback | Low | CONFIRMED | Low | SQLite userinfo URL escapes `router_from_url` with exit 1 where 78 is declared; no password echoed |
| Suspected: `_REQUEST_AUTH` fallback | not reproduced | NOT REPRODUCED | none | The SDK dispatches each message in its sender's context, so the fallback would yield the request's own authority; 1,800 ASGI race attempts never reached it |
