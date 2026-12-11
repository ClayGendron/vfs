# Structural design review of pull request 130

What was reviewed: the head commit `8b3396a6` of pull request 130 against `origin/dev` at `4cfbc4a2`, as the worktree `/tmp/claude-0/s/426957257020/scratchpad/pr130` (WT below), restricted to `src/` and `crates/` (59 files, 10,445 lines added, 1,213 removed; EXECUTED, `git diff --stat origin/dev...HEAD -- src crates`). Read whole: `src/vfs/steps.py`, `decisions.py`, `judging.py`, `params.py`, `mcp/serve.py`, `mcp/resources.py`, `mcp/cli.py`, `url.py`, `embedding/spec.py`, `shell/terminal.py`. Read in the parts cited: `base.py` (lines 196-445, 1153-1420, 2086-2720, 3416-3615), `mounts.py`, `storage/protocol.py`, `storage/backends/database/judgements.py`, `backend.py`, `point_reads.py`, `mcp/adapter.py` (lines 1-370, 1255-1390, and its outline), `mcp/schemas.py` (lines 1-736), `mcp/auth.py`, `cli.py`, `authority.py` (diff), `shell/host.py` (diff), the Rust diff of `crates/vfs-shell/src/machine`, `crates/vfs-shell-wasm/src/wire.rs` and `crates/vfs-core/src/shell_binding.rs`, and `tests/lint/test_code_shape.py`. Read for declared intent: `AGENTS.md`, `context/standards/how-we-code.md`, `context/standards/constitution.md`, `.claude/skills/ownership_review/SKILL.md`, and the specs `agents/2026-11-22-a-policy-judges-each-step/spec.md`, `agents/2026-12-10-the-wire-adapter-declares-the-mcp-tool-surface-schemas-and-hints/spec.md` and `agents/2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md` (the parts cited). Reference repositories studied on 2026-12-11, each a shallow clone under `/home/user/`, read-only, nothing copied: `cedar` (Apache-2.0, `9d6290a`), `pycasbin` (Apache-2.0, `e0c1ccc`), `opa` (Apache-2.0, `30bf6c6`, sparse: `v1/rego`, `v1/server`, `v1/topdown`, `docs/docs`), `kubernetes` (Apache-2.0, `b63bb47`, sparse: `apiserver/pkg/admission`, `apiserver/pkg/endpoints/handlers`, `api/admissionregistration/v1`), `botocore` (Apache-2.0, `c9e2376`), `python-sdk` (MIT, `77001c9`), `fastmcp` (Apache-2.0, `b141a8d`), `github-mcp-server` (MIT, `4a307cb`), `servers` (in transition from MIT to Apache-2.0 per its `LICENSE`, `172e0d5`; `src/filesystem` only). One probe was executed against WT's built environment (`uv run --no-sync`), quoted in S1. What was not reached is listed at the end.

## The design as built

Layer map (READ, `tests/lint/test_code_shape.py:63-100`; EXECUTED, `git diff origin/dev...HEAD -- tests/lint/test_code_shape.py tests/lint/allowlist.py`): the ladder changed. `LAYERS` gains `vfs.steps` on a rung of its own above `vfs.storage`, `vfs.decisions` on the next rung, `vfs.judging` on the shared rung with `vfs.params`, and above `vfs.sync` four new rungs in this order: `vfs.url`, `vfs.mcp`, `vfs.cli`, `vfs.mcp.__main__`. The first five are first placements of new top-level modules. `vfs.mcp.__main__` is a deeper name placed above the unit that contains it (see S11). `tests/lint/allowlist.py` is unchanged, and no line ceiling exists in `tests/lint`.

Size (EXECUTED, `wc -l` at `origin/dev` and at HEAD): `base.py` 3,357 to 3,777; `mcp/adapter.py` 151 to 2,141; `results/render.py` 1,119 to 1,417; `results/envelope.py` 939 to 1,122; `storage/backends/database/backend.py` 1,684 to 1,878; `params.py` 896 to 532; new: `steps.py` 846, `mcp/serve.py` 928, `mcp/schemas.py` 876, `cli.py` 660, `judgements.py` 567, `decisions.py` 301, `judging.py` 139.

Track A, policy allow and deny (READ):

| Noun or verb | Where | What it is | Connects to |
|---|---|---|---|
| `ParamSpec`, `param()` | `steps.py:83-142` | one parameter's row, carried in dataclass field metadata | `build_params()` (`steps.py:723-729`) makes `PARAMS` (`params.py:149`) |
| `Step`, `Mutation`, 26 `*Step` classes, `STEPS` | `steps.py:217-709` | a frozen value for one verb call; `paths`, `subtree`, `touches()` on the base | built by `steps.build()` (`steps.py:834-846`) from a `call` dict, inside `_admit` only |
| `Line` | `steps.py:209-214` | the shell line a step came from | set by `decisions.in_line` in `shell/host.py` |
| `Decision` | `decisions.py:37-66` | allow, or deny with a reason | returned by a policy |
| `Policy`, `policy` | `decisions.py:120-187` | a validated `async` function with a name, a timeout and the step classes its annotation covers | held in `PolicySet` |
| `PolicySet` | `decisions.py:195-245` | immutable ordered registry indexed by step class | `AsyncVirtualFileSystem._policies`, swapped under a lock (`base.py:825-845`) |
| `CallContext`, `in_line`, `within`, `consulting` | `decisions.py:253-301` | a context variable carrying the line, the kernels consulting a policy, and the kernels inside an inner call | read once by `_admit` |
| `judge`, `Verdict`, `Refusal`, `refused` | `judging.py:27-139` | asks each policy in order, fails closed, mints `vfs.permission_denied.policy` errors | called by `_admit` |
| `_admit`, `_PlanSlot`, `_Admitted`, `_narrow_batch_call`, `_merge_slots` | `base.py:264-328`, `2372-2454` | the admission seam: consulting guard, stored-replay lookup, rights proofs, step build, policy verdict | called from 7 route helpers (`base.py:2519`, `2591`, `2638`, `2692`, `3052`, `3214`, `3317`) |
| `admits_refusal`, `replay_lookup` | `mounts.py:414-458` | the kernel's calls on a storage's `admits` and `lookup_replay` | `SupportsAdmits`, `SupportsReplayLookup` (`storage/protocol.py:644-689`) |
| `judge_<verb>`, `Judged`, `admit_op` | `storage/backends/database/judgements.py` | one rights judgement per changing verb, called by the verb in its transaction and by `admits` in a read session | `DatabaseStorage.admits` (`backend.py:1406`) |

Track B, serving over MCP (READ):

| Noun or verb | Where | What it is | Connects to |
|---|---|---|---|
| `serve()` | `mcp/serve.py:855-928` | validates settings, inspects open postures, runs stdio or uvicorn | `_build_cli_server`, `_build_verbs_server`, `_build_http_app`, `_HTTPAuthMiddleware` (all private) |
| `RequestAuth`, `_effective_authority` | `mcp/serve.py:115-339` | the per-request authority, with attested members | `authority_from_token`, `authority_from_attestation` (`authority.py`) |
| `verb_tools`, `input_schema`, `call_args`, `ResultPayload` and nine `Wire*Payload` models | `mcp/schemas.py` | tool descriptors and JSON schemas from `PARAMS`; strict JSON argument parsing; one output schema | `serve.py:620`, `635` |
| `to_call_tool_result`, `WireBudgets` | `mcp/adapter.py:155-229` | an answer projected to one `CallToolResult` within budgets | `serve.py:637`, `667`; `mcp/cli.py:170-183` |
| `from_call_tool_result` | `mcp/adapter.py:1255-1311` and helpers to line 2141 | the inverse: a reply read back into an answer | no caller in `src/` |
| `call_cli`, `cli_tool_definition` | `mcp/cli.py` | the `cli` tool: validate, tighten the deadline, run a line, attach a terminal image | `fs.cli`, `capture_terminal_file` |
| `read_resource`, `vfs_uri`, `path_from_vfs_uri` | `mcp/resources.py`, `mcp/uri.py` | `resources/read` over `vfs:///` URIs | `fs.stat`, then `fs._read_bounded` |
| `TerminalCapture`, `capture_terminal_file` | `shell/terminal.py` | a context variable through which the `cli` tool obtains the row a final `cat` printed | `shell/host.py:390-436`, `host_components.py:147-167`, the Rust machine's `TerminalSpan` |
| `router_from_url`, `embedder_from_spec` | `url.py`, `embedding/spec.py` | a kernel from a database URL; an embedder from a string | `cli.py`, `vfs.mcp.__init__` |
| `vfs.cli.main` | `cli.py` | the `vfs` command: `serve`, `sh`, `rebuild` | loads `vfs.mcp` with `importlib.import_module` (`cli.py:422`) |
| `SupportsOpenPostures`, `SupportsReadBounded` | `storage/protocol.py:692-720` | two storage protocols that exist for serving | `serve.py:252-256`, `base.py:2139-2146` |

## Prior art, and what it says about this design

**Question 1: what does a policy hook receive, and is it the object that then runs?** READ. Kubernetes builds one `admission.Attributes` value per request (`kubernetes/staging/src/k8s.io/apiserver/pkg/admission/interfaces.go:32`), from the same object the storage call then persists: `create.go:182` builds the attributes from `obj`, and `create.go:184-188` passes that `obj` to `r.Create` with the validating chain bound as a callback (`rest.AdmissionToValidateObjectFunc(admit, admissionAttributes, scope)`). botocore sends every generated client method through one funnel, `_make_api_call(operation_name, api_params)` (`botocore/botocore/client.py:600-627`, `1005`), and the `before-call` event (`client.py:1067-1068`) is emitted on the request dict the funnel then sends (`client.py:1057`). Cedar's request is one uniform value of four slots, principal, action, resource and context (`cedar/cedar-policy-core/src/ast/request.rs:38-51`). OPA's own authorizer builds one `input` document of path, method, params, headers and body (`opa/v1/server/authorizer/authorizer.go:179-207`). pycasbin takes the request as positional values matched to the model's request definition (`pycasbin/casbin/core_enforcer.py:577-584`). What follows for vfs: the `Step` has the right content, a uniform part (verb, authority, paths) that matches Cedar's slots plus typed per-verb fields that play the part of Cedar's context. Where vfs departs is that the step is a third description built beside two untyped ones and is not what the kernel routes or dispatches (S2).

**Question 2: where does the hook sit, and what happens when it breaks?** READ. Kubernetes runs a chain in order and skips a handler that does not handle the operation (`chain.go:31-45`, `47-61`, `Handles` at `interfaces.go:124-127`); a webhook carries `rules` for cheap matching, a `failurePolicy` of `Ignore` or `Fail`, and a `timeoutSeconds` that defaults to 10 (`api/admissionregistration/v1/types.go:90-93`, `818-823`, `914-916`). Cedar returns `Response { decision, diagnostics { reason, errors } }` (`authorizer.rs:650-680`) and skips a policy whose evaluation errors, recording the error (`authorizer.rs:129-137`, `ErrorHandling::Skip`), so an erroring `forbid` policy does not forbid. OPA's authorizer accepts a bare boolean or an object with `allowed` and `reason` (`authorizer.go:150-163`). pycasbin names its combining rule as an effect expression, allow-override or deny-override (`pycasbin/casbin/constant/constants.py:26-27`). What follows: vfs's shape is recognisable and on the strict side of each choice. `PolicySet.for_op` is `Handles`; the annotation-derived `covers` is the `rules` match; the 10-second `POLICY_TIMEOUT_SECONDS` (`decisions.py:30`) equals Kubernetes's default; `Verdict.refusals` and `Verdict.asked` are Cedar's diagnostics; every failure fails closed, which is Kubernetes's `Fail` and the opposite of Cedar's skip. Running the policy before any storage call, with no lock held, departs from Kubernetes, which validates inside the storage create; the departure is justified by SQLite's single writer and the per-lock rule of `AGENTS.md`.

**Question 3: one table, many per-kind consumers.** READ. botocore describes inputs as typed `Shape` objects (`botocore/botocore/model.py:56`, `221`, `263`), and each concern is one visitor class that dispatches on the shape's type name to a named method: validation at `validate.py:232-237` (`getattr(self, f'_validate_{shape.type_name}')`), serialization at `serialize.py:540`. An unknown type name raises `AttributeError` at the dispatch; none falls into another type's branch. botocore generates the client methods from the model (`client.py:600-627`), so a signature cannot drift from its model, at the price of untyped methods. What follows: vfs's hand-written typed signatures pinned to the table by a drift test are a justified departure, since typed signatures and docstrings are the product. The four `if kind ==` ladders over `ParamKind`, three of which end in an unlabelled fall-through, are not (S6).

**Question 4: how does an MCP server expose itself for composition?** READ. The python-sdk's high-level server returns its HTTP surface as a Starlette application (`python-sdk/src/mcp/server/mcpserver/server.py:1288-1319`, and the low-level `Server.streamable_http_app` at `lowlevel/server.py:732`), offers `run` with one typed overload per transport (`server.py:371-404`), and accepts tools and routes after construction (`add_tool` at `618`, `custom_route` at `1031`). fastmcp's `http_app(path, middleware, ...)` returns a Starlette application and takes ASGI middleware (`fastmcp/fastmcp_slim/fastmcp/server/mixins/transport.py:426-440`); `add_middleware` and `mount` compose servers (`server.py:845`, `2832`). github-mcp-server models a tool as one value, `ServerTool`, that holds the definition, its toolset, its handler and the oldest protocol version that may list it (`github-mcp-server/pkg/inventory/server_tool.go:131-170`), builds the served set with a `Builder` (`builder.go:88`, `106`, `118`, `144`, `202`), and names the protocol generation as a type, `ProtocolEra` (`typed_schema.go:19`). What follows: vfs's `serve()` is the only public noun of the serving front, so a host cannot mount the application, add middleware, or test a surface without importing private builders (S9), and the tool surface, its call rules and its revision gates are spread over three modules as bare strings and sets (S10, S15).

**Question 5: do resource reads pass the same checks as tool reads?** READ. The reference filesystem server states the rule in its resource module: every resource read goes through the same `validatePath` as the tools, "so a resource can reach nothing a tool cannot" (`servers/src/filesystem/file-resources.ts:8-13`, call at `199`). fastmcp gives its middleware a `check_resource_access` hook whose docstring says resource authorization policies live there "so reads and extension metadata use the same checks" (`middleware/middleware.py:246-253`), and `on_read_resource` calls it first (`255-261`). Both keep `resources/list` empty or template-only, as vfs does. What follows: vfs's `resources/read` fetches the body through a second door that host policies never see (S1).

**Question 6: who verifies a bearer token, and what does the verifier return?** READ. The python-sdk defines `TokenVerifier.verify_token(token) -> AccessToken | None` (`auth/provider.py:124-127`) with a typed `AccessToken` of `client_id`, `scopes`, `subject`, `resource` and `claims` (`provider.py:53-60`), and ships the bearer backend and the 401 challenge with `resource_metadata` (`auth/middleware/bearer_auth.py:44`, `91`, `139-140`) and the RFC 9728 routes (`auth/routes.py:219`). vfs defines its own `TokenVerifier` returning `Mapping[str, object] | ResultError` (`mcp/auth.py:92-95`) and its own ASGI middleware (`mcp/serve.py:386-477`). The serve spec puts RFC 9728 discovery out of scope (line 224), and the claims mapping is what `authority_from_token` consumes, so the departure is declared; its one structural cost is the split of the claims-to-actor rule (S18).

**Question 7: how is a read-only or reduced tool surface derived?** READ. The reference filesystem server withholds every tool whose registration does not say `readOnlyHint: true` (`servers/src/filesystem/server.ts:351-366`); github-mcp-server derives `IsReadOnly` from the same annotation (`server_tool.go:173-175`). vfs derives its hints from the kernel's op sets (`mcp/schemas.py:379-391`, `READ_OPS`, `DESTRUCTIVE_OPS`) and its surface from `AGENT_OPS & fs.capabilities()`. This is the same idea with the fact held one layer lower, and it holds.

## Findings, most severe first

### S1. A resource read fetches the body through a private kernel door that no policy sees

Severity: High.

Places: `src/vfs/mcp/resources.py:110`, `src/vfs/mcp/resources.py:127`, `src/vfs/base.py:2120-2154`, `src/vfs/storage/protocol.py:705-720`, `src/vfs/storage/backends/database/backend.py:450-480`, `src/vfs/storage/backends/database/point_reads.py:143-203`.

Claim: `resources/read` reads a file's body through `AsyncVirtualFileSystem._read_bounded`, which calls `storage.read_bounded` directly and never reaches `_admit`, so a policy typed for `ReadStep` is not asked, and the body is returned to a caller whose `fs.read` of the same path the policy refuses.

Evidence, EXECUTED: a script that builds `AsyncVirtualFileSystem(policies=[no_reads])` with `@policy async def no_reads(step: ReadStep) -> Decision` returning `Decision.deny("bodies are not read here")`, writes `/a.txt` as the system authority, then as `Authority.of(Principal("alice"))` calls `fs.read("/a.txt")` and `vfs.mcp.resources.read_resource(fs, "vfs:///a.txt", authority=who)`, run in WT with `uv run --no-sync python`, printed `fs.read success: False ['vfs.permission_denied.policy'] asked: ['ReadStep']` and then `resources/read returned: ['secret body'] asked: []`.

Evidence, READ: `_read_bounded` (`base.py:2120-2154`) resolves the mount, checks `"read" in mount.caps` and `isinstance(storage, SupportsReadBounded)`, and awaits `storage.read_bounded(...)`; it contains no call of `_admit`, `_gate_params`, `_dispatch_read` or `_call_storage`. The seven `_admit` call sites are `base.py:2519`, `2591`, `2638`, `2692`, `3052`, `3214` and `3317`. `read_resource` first calls the public `fs.stat` (`resources.py:110`), so a policy typed for `StatStep` or `Step` is asked once, about a stat; no step is built for the read.

Cost if left: the policy spec's stated outcome is that a host function is shown "every verb call it is typed for, before the call changes or reads anything" (`agents/2026-11-22-a-policy-judges-each-step/spec.md:16`); a host that guards bodies with a `ReadStep` policy has a hole on every served endpoint, since both `/mcp` and `/mcp/verbs` serve `resources/read` (`serve.py:586-591`, `689-694`). The door also costs a parallel vertical slice: a storage protocol (`SupportsReadBounded`), a backend method, and a second single-target read implementation with its own screening, kind checks and body select (`point_reads.py:143` onward), beside `read_rows`. Every later rule added to `read` (a new gate, a new policy kind, a session's write guard, a run record) must be added twice or is silently absent on the resource path.

Prior art: Question 5. The reference filesystem server and fastmcp both route a resource read through the same check as a tool read.

Proposed design: no second door. The bound becomes a parameter of the one `read` verb, so it appears on `ReadStep`, in `PARAMS`, at the gate and in front of policies: either the existing `range` (`ReadStep.range`, an `(offset, length)` the engine already cuts in SQL where the storage declares `read_range: engine`, `storage/slicing.py:102-110`), asked as `(0, budget + 1)` after the stat names the body field, or a new `max_bytes` row on `read` that refuses with `budget_exhausted` and `data["size_bytes"]` inside the storage's snapshot. `read_resource` then calls `fs.stat` and `fs.read`, and `_read_bounded`, `SupportsReadBounded`, `DatabaseStorage.read_bounded` and `read_bounded_row` are removed.

### S2. The step is a third description of a call, built beside two untyped ones, and is not what the kernel routes

Severity: Medium.

Places: `src/vfs/steps.py:2`, `src/vfs/steps.py:834-846`, `src/vfs/base.py:1234-1260`, `src/vfs/base.py:1340`, `src/vfs/base.py:1394-1417`, `src/vfs/base.py:2202-2212`, `src/vfs/base.py:264-269`, `src/vfs/base.py:2443-2446`, `src/vfs/base.py:281-306`.

Claim: one verb call now exists in three forms at once, a hand-built `call` dict of the caller's raw arguments, the route's own keyword arguments and per-mount `_PlanSlot.arguments` dicts, and the typed `Step`; the step is built last, from the first, and only when a policy matches, so the object a policy judges is not the object any route reads or any storage receives.

Evidence, READ: `steps.py:2` calls the step classes "the single source of truth for every verb's arguments". Each of the 26 public verbs builds `call: dict[str, object] = {...}` by hand (EXECUTED: `grep -c 'call: dict\[str, object\] = ' src/vfs/base.py` prints 26) and then passes the same values again as separate arguments: `write` builds `call` at `base.py:1234-1247` and calls `_route_entry_batch(entries, call=call, if_vids=if_vids, if_absent=if_absent, parents=parents, request_key=request_key, authority=authority)` at `1252-1260`; `delete` does the same at `1394-1417`. Where a verb normalises an argument it must write the result twice to keep the two in step: `edits = ops` and `call["edits"] = ops` (`base.py:1339-1340`), `asked["cwd"] = directory.path` and `call["cwd"] = directory.path` (`base.py:2209-2210`). `_admit` builds the step from `call` or from `narrow(...)` (`base.py:2443-2446`), while dispatch reads `slot.arguments` (`base.py:2600-2603`). Narrowing a batch to the admitted mounts is a free function over the dict that re-resolves each `if_vids` key (`base.py:281-306`).

Evidence, INFERRED: nothing ties `call` to what is dispatched except each verb's discipline. A verb that normalises an argument and omits the store-back shows a policy a value the storage does not receive; a consumed generator is the case the spec itself names (`agents/2026-11-22-a-policy-judges-each-step/spec.md:180`).

Cost if left: every new verb, parameter or normalisation has three places to keep equal, and the failure is silent: the policy allows one thing and another runs. Later specs are declared to build on `_admit`, `_PlanSlot` and `_Admitted` (the same spec, lines 64-69), so the dict-shaped seam hardens with each.

Prior art: Question 1. Kubernetes, botocore and Cedar each pass one request value through the hook and on to execution.

Proposed design: the gate returns the step. One function, `gate(op, **raw) -> Step | ResultError`, validates against `PARAMS` and builds the frozen step for every call; the verb methods pass the step to their route; routes derive mount plans from the step's fields; `_admit(step, plan)` takes it; a narrowed batch is `dataclasses.replace(step, targets=...)`; `_PlanSlot.arguments` is derived from the step per mount by one function. The cost is one frozen dataclass per call, which at about 150,000 calls a day is not a reason to keep three forms; the spec's own measure for a 10,000-entry batch is two tuples of references (the same spec, line 535).

### S3. `admits` and `lookup_replay` enter the storage protocol as `op` plus untyped keyword arguments

Severity: Medium.

Places: `src/vfs/storage/protocol.py:661-667`, `src/vfs/storage/protocol.py:682-689`, `src/vfs/storage/backends/database/judgements.py:502-567`, `src/vfs/mounts.py:424-426`, `src/vfs/mounts.py:451-453`.

Claim: the two new storage methods a policy-bearing kernel depends on are declared `admits(self, op: Op, *, authority=None, **arguments: Any)` and `lookup_replay(self, op: Op, *, request_key, authority=None, **arguments: Any)`, so the storage protocol, a public extension point, states no parameter of any of the 16 judgements, and the implementation checks them at run time with `inspect.Signature.bind`.

Evidence, READ: `protocol.py:661-667` and `682-689` hold the two signatures. `judgements.py:523-528` builds `_ARG_SIGNATURES` from the keyword-only parameters of each `judge_<verb>` and `judgements.py:560` calls `_ARG_SIGNATURES[op].bind(**arguments)` before dispatching through the dict `_SESSION_JUDGES` (`502-516`); the two membership verbs go through a second dict, `_PURE_JUDGES` (`518-521`, `544-545`), and `write` and `destroy` are special-cased by `if op ==` before the bind (`546-558`). The kernel builds the arguments by filtering a dict (`mounts.py:424`, `451`). Every other verb family in the same protocol file declares one typed method per verb (for example `chmod` at `protocol.py:377`, `glob` at `411`).

Cost if left: a storage author has no signature to implement against and the type checker checks neither side; a change to a verb's judgement parameters breaks third-party storages at run time, on the first policy-covered call. The work directory `agents/2026-11-25-the-storage-protocols-are-regrouped-into-families-before-the-freeze` names a freeze of these protocols, after which the shape is costly to change.

Prior art: Kubernetes passes a dry run as an option on the same typed call and the same attributes (`create.go:182`, `dryrun.IsDryRun(options.DryRun)`), so a pre-flight has the signature of the operation it pre-flights. botocore's funnel is untyped by design and pays for it with a run-time validator; vfs's other protocols chose types.

Proposed design: one of two. Either a typed family, `SupportsAdmits` with one method per changing verb (`admits_write(entries, *, if_vids, if_absent, append, parents, authority)`, and so on), each a thin wrapper over the existing `judge_<verb>`; or one typed request value per verb, the mount-local form of the step from S2, passed to `admits(request)` and to the verb. Either removes `_ARG_SIGNATURES` and the string-keyed dispatch.

### S4. Two storage protocols exist for one transport, and the MCP module calls a storage directly

Severity: Medium.

Places: `src/vfs/storage/protocol.py:692-720`, `src/vfs/mcp/serve.py:233-280`, `src/vfs/mcp/serve.py:79`, `src/vfs/base.py:2139-2150`, `src/vfs/base.py:3581-3582`.

Claim: `SupportsOpenPostures` ("a host-side check") and `SupportsReadBounded` ("an internal serving seam") are added to the storage contract for the serving front alone, and `serve.py` answers a kernel question, which prefixes are anonymously writable, by walking `fs.mounts()` and calling `mount.storage.open_postures()` itself.

Evidence, READ: the two docstrings at `protocol.py:694-700` and `707-712` state the single consumer. `_check_open_postures` (`serve.py:233-280`) reads `mount.storage`, tests `"grants" in storage.capabilities() or isinstance(storage, SupportsGrants)` and `isinstance(storage, SupportsOpenPostures)`, awaits `storage.open_postures()` (`serve.py:256`), rebases the prefixes onto the mount path (`260`), and compares the mount topology before and after (`265-268`); `serve.py:79` imports `vfs.storage.protocol` for it. `_call_storage`'s docstring says "Every call on a storage comes here" (`base.py:3581-3582`); the pull request adds four storage calls that do not: `mounts.py:426`, `mounts.py:453`, `base.py:2146` and `serve.py:256`, each with its own handling of a failed transport (`mounts.py:427-429`, `454-456`, `base.py:2147-2150`, and a bare `except Exception` at `serve.py:257`). `rights_refusal` (`mounts.py:391-411`) is an earlier precedent for a direct call from `mounts.py`; the call from the MCP package has none.

Cost if left: the open-posture inventory is unavailable to every other front (the `vfs` command's `sh` and `rebuild`, a future HTTP or A2A front, a host's own start-up check), and its rules (what counts as open, how a prefix is rebased, what an unverifiable storage means) live in a transport module. The storage contract grows by one protocol per serving need, before a freeze.

Prior art: Question 5 for the read; github-mcp-server keeps its server package free of storage calls by building an inventory from dependencies passed in (`pkg/inventory/builder.go:202`).

Proposed design: a kernel method, `AsyncVirtualFileSystem.open_postures() -> tuple[OpenPosture, ...]` (mount path, full prefix, level, or the reason a mount cannot be verified), reading one snapshot of the mount table and calling the storages through the kernel's own seam; `serve()` and any other front ask it and decide. `SupportsReadBounded` goes with S1. If the grant family is the right home for the inventory, `open_postures` belongs on `SupportsGrants`' family and not on a protocol of its own.

### S5. The admission seam lives inside the kernel class, does four jobs, and returns a success in a field named `refusal`

Severity: Medium.

Places: `src/vfs/base.py:264-328`, `src/vfs/base.py:2372-2454`, `src/vfs/base.py:2400-2420`, `src/vfs/base.py:2519-2521`.

Claim: `_admit` and its five helpers are a unit of their own (about 160 lines of the 420 the pull request adds to a 3,777-line module) that mixes the consulting guard, the stored-replay lookup, the rights proofs and the policy verdict, and its result type cannot say which of them answered: a stored replay that succeeded is returned as `_Admitted(refusal=...)`.

Evidence, READ: `_admit` reads the call context and refuses a non-system call made while a policy is consulted (`base.py:2385-2390`), returns early for an inner call, an uncovered verb or the system authority (`2391-2398`), looks up stored replays per mount (`2400-2420`), proves rights per mount (`2422-2437`), builds the step and asks the policies (`2443-2453`). At `2419` every slot found a stored answer and the method returns `_Admitted(refusal=_combine_answers(op, answer, [r for _, r in settled]))`; `SupportsReplayLookup` documents that a hit is "the kept answer (carrying `vfs.replayed`)" of a call that committed (`protocol.py:672-680`), which is a success. Every call site reads it as `if admitted.refusal is not None: return admitted.refusal` (`2520-2521`, `2598-2599`, `2639-2640`, `2693-2694`). The replay lookup runs only when a policy covers the verb, because it sits after the `if not matched` return at `2394-2395`; with no policy the storage finds the replay inside its own transaction, so the same question has two paths.

Cost if left: a later change that logs, counts or audits "refused at admission" by testing `admitted.refusal` records committed replays as refusals. The four jobs cannot be tested without a kernel. The kernel module, already the largest in the package, keeps growing with each of the five specs that extend `_admit`.

Prior art: Kubernetes keeps admission in its own package with its own interfaces and a chain type (`apiserver/pkg/admission/interfaces.go`, `chain.go`), apart from the request handlers that call it.

Proposed design: a module `vfs/admission.py` on a rung between `vfs.mounts` and `vfs.base`, holding `PlanSlot`, the narrowing and merging helpers, and `admit(...)`, whose result is a union of two types, `Answered(answer)` for a call that is over (a refusal or a stored replay) and `Proceed(kept, prior)` for one that dispatches. The kernel passes its policy set, default authority and identity; `base.py` keeps the seven call sites.

### S6. A closed vocabulary of 19 parameter kinds is dispatched by four hand-kept ladders in three modules, three of which end in a silent fall-through

Severity: Medium.

Places: `src/vfs/steps.py:50-70`, `src/vfs/params.py:328-386`, `src/vfs/mcp/schemas.py:504-624`, `src/vfs/mcp/schemas.py:651-736`, `src/vfs/steps.py:807-831`.

Claim: what a `ParamKind` means is written four times, as Python validation, as JSON Schema, as strict JSON parsing and as conversion to a frozen field, each an `if kind ==` ladder, and three of the four treat any kind they do not name as another kind.

Evidence, READ: `ParamKind` is a `Literal` of 19 strings (`steps.py:50-70`). `_check_value` (`params.py:328-386`) ends with an unconditional set-of-strings check commented `# str_set` (`384-386`). `_kind_schema` (`schemas.py:504-624`) ends with an unconditional edges schema commented `# kind == "edges"` (`609-624`). `_parse_param` (`schemas.py:651-736`) ends with `return _parse_edges(label, value)` (`736`). `_convert_field` (`steps.py:807-831`) ends with `return raw`. The integer bounds, the choices check, the vid check and the string-map check are each implemented in both `params.py` (`346-359`, `374-383`) and `schemas.py` (`662-669`, `678-692`, `713-721`) with different wording. The kernel's own op dispatch ends in `assert_never` and says why: "a verb added to `ops.py` fails the type check until it has a branch here" (`base.py:3566-3568`, `3698`).

Cost if left: a twentieth kind added to the `Literal` passes the gate as a set of strings, is advertised to MCP clients as an array of edges, and is parsed as edges, with no failing type check. Each new kind or domain rule is edited in three modules.

Prior art: Question 3. botocore gives each concern one visitor that dispatches on the type name to a named method and raises on an unknown one.

Proposed design: the kind becomes a small value, `Kind`, with the four operations as its methods or as four tables keyed by kind and checked for completeness against `get_args(ParamKind)` at import: `check(value, spec)`, `schema(spec)`, `parse_json(value, spec)`, `freeze(value)`. The MCP-specific two can stay in `vfs.mcp.schemas` as tables; every ladder ends in `assert_never`. The shared domain checks (integer bounds, choices, vid, string map) get one home that both the Python gate and the JSON parser call.

### S7. `mcp/adapter.py` is three modules in one file and reaches into private names of `vfs.results`

Severity: Medium.

Places: `src/vfs/mcp/adapter.py:181-1035`, `src/vfs/mcp/adapter.py:1037-1222`, `src/vfs/mcp/adapter.py:1224-2141`, `src/vfs/mcp/adapter.py:76-77`, `src/vfs/mcp/adapter.py:89`, `src/vfs/mcp/adapter.py:1674`, `src/vfs/mcp/adapter.py:1683`.

Claim: the module grew from 151 to 2,141 lines and holds three separable jobs, projecting an answer to a reply, selecting and encoding media and resource links, and reading a reply back into an answer, and it imports five private members of the layer beneath it.

Evidence, READ: the module's own banners mark the three parts: "The reply" and "Per-answer projection" (`181-1035`), "Media blocks and resource links" (`1037-1222`), "The inverse" (`1224-2141`). It imports `_sanitize_bytes` and `_sanitize_error_bytes` from `vfs.results.envelope` (`76-77`) and `_hint_of` from `vfs.results.render` (`89`), and calls the private class methods `cls._row_type()` (`1674`) and `cls._from_payload_indexed(payload)` (`1683`). The per-answer dispatch is an `isinstance` ladder (`219-229`) parallel to the renderer's `fit_run`, `fit_result`, `fit_graph` and `fit_grants`, and a second ladder over the same answer types picks the class on the way back (`_select_native_class`, `1364-1386`).

Cost if left: the server path imports and carries 900 lines of client-side decoding; a change to a private helper of `vfs.results` breaks a module two packages away with no public contract to consult; the module is past the size at which a reader holds its invariants (the text budget, the byte budget, the media budget and the elision warning are each maintained across all five projections).

Prior art: github-mcp-server and the python-sdk keep the server's reply building and the client's reply reading in separate packages (`python-sdk/src/mcp/server` and `src/mcp/client`).

Proposed design: `vfs/mcp/reply.py` (`to_call_tool_result`, `WireBudgets`, the five projections), `vfs/mcp/media.py` (media and link admission), and the inverse in the module of its first consumer (S8). The five names `vfs.results` lends become public there (`sanitize_bytes`, `hint_of`, `Rows.row_type()`, `Outcome.from_payload_indexed`) or the logic that needs them moves into `vfs.results` behind one public function.

### S8. `from_call_tool_result` and its 900 lines have no consumer in the package

Severity: Medium.

Places: `src/vfs/mcp/adapter.py:1224-2141`, `src/vfs/mcp/adapter.py:1255-1311`.

Claim: the inverse projection is built, exported from no package `__init__`, and called by nothing under `src/`.

Evidence, EXECUTED: `grep -rn "from_call_tool_result" src/` outside `adapter.py` prints nothing; `to_call_tool_result` has five call sites (`mcp/cli.py:170`, `182`, `183`, `mcp/serve.py:637`, `667`). READ: `vfs/mcp/__init__.py:28-32` exports `PyJWTVerifier`, `TokenVerifier`, `router_from_url` and `serve`. The function's foreign branch maps a reply from any MCP server to `Rows[EntryRow]` at `at/<i>` (`adapter.py:1274-1277`), which is the need of a mounted MCP server, the subject of `agents/2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts`, which this pull request does not build.

Cost if left: 43% of the largest new module is carried, covered to 100% and kept in step with `to_payload` with no caller to show whether its shape (the `at` parameter, the `answer` override, the foreign mapping to rows) is the one its consumer needs. `AGENTS.md` names speculative generality and dead code among the smells to answer.

Prior art: Question 4; the python-sdk's client-side result handling lives with the client.

Proposed design: the inverse lands with its first consumer, in that consumer's module (`vfs/mcp/client.py` or the storage that mounts a server), where its signature is driven by a real call. If it must land now for a round-trip test of the wire format, it is a test-support module under `tests/support/`, as the oracles are.

### S9. `serve()` is the serving front's only public noun, and its transport settings are a set of flags validated in three places

Severity: Medium.

Places: `src/vfs/mcp/serve.py:855-868`, `src/vfs/mcp/serve.py:155-230`, `src/vfs/mcp/serve.py:734-778`, `src/vfs/cli.py:338-417`, `src/vfs/cli.py:185-203`, `src/vfs/mcp/serve.py:131-152`, `src/vfs/cli.py:44-46`, `src/vfs/mcp/auth.py:63-66`.

Claim: a host can only call `serve(fs, transport=..., ...)`, which binds uvicorn itself; the ASGI application, the two MCP servers and the bearer middleware are private, and the ten settings are loose keyword arguments whose lawful combinations are enforced by hand in `serve.py`, again in `cli.py`, and for the verifier a third time in `auth.py`.

Evidence, READ: `serve()` takes `transport`, `authority`, `token_verifier`, `host`, `port`, `tools`, `allow_open`, `allow_anonymous`, `actor_for_client`, `budgets` (`serve.py:855-868`). `_validate_config` refuses each cross-combination one by one: for stdio, a `token_verifier`, `allow_anonymous`, an `actor_for_client`, a missing authority; for http, an `authority`, a missing verifier (`serve.py:194-228`). `_handle_serve` enforces the same exclusions on the flags (`cli.py:359-382`), the same port range (`cli.py:386-393` and `serve.py:223-225`), and the same tools rule with a second message: "on stdio, --tools cannot combine 'cli' with other tools" (`cli.py:199-201`) against "tools on stdio cannot combine 'cli' with other tools" (`serve.py:149-151`). `cli.py:44-46` redefines `_POSTURE_CHOICES`, `_MAX_LEEWAY_SECONDS = 300.0` and `_MAX_PUBLIC_KEYS = 8`, which are `GRANT_LEVELS` (`storage/grants.py:77`, already imported at `cli.py:28`), `MAX_LEEWAY_SECONDS = 300` and `MAX_PUBLIC_KEYS = 8` (`mcp/auth.py:63-66`). EXECUTED: the tests import the private builders, `grep -c "_build_http_app"` prints 13, 5 and 3 for `tests/mcp/test_serve.py`, `test_wire.py` and `test_tools.py`.

Cost if left: a host with an ASGI application of its own cannot mount vfs beside it, add middleware (rate limiting, tracing, its own authentication), choose a server other than uvicorn, or serve one surface at another path; each such need is a change to `serve()`'s signature. A rule changed in one validator and not the other two gives a command line that accepts what the function refuses, or the reverse. The tests' reliance on a private name shows the seam is needed.

Prior art: Question 4. The python-sdk and fastmcp both return the application and let the host run it, and the python-sdk types `run` per transport.

Proposed design: three public nouns. `StdioTransport(authority)` and `HttpTransport(token_verifier, host, port, allow_anonymous, actor_for_client)`, frozen values that validate themselves, so an unlawful combination cannot be written; `build_app(fs, http, *, tools, budgets) -> ASGIApp` and `build_server(fs, surface, ...) -> Server`, public; and `serve(fs, transport, *, tools, allow_open, budgets)` as the convenience that checks open postures, builds and runs. The command line constructs the same values and catches their `ValueError`, and imports its limits from where they are defined.

### S10. Two near-identical server builders, and the rules of a verb call over the wire live in the transport handler

Severity: Medium.

Places: `src/vfs/mcp/serve.py:538-601`, `src/vfs/mcp/serve.py:604-704`, `src/vfs/mcp/serve.py:626-673`, `src/vfs/mcp/serve.py:526-535`, `src/vfs/mcp/serve.py:100`, `src/vfs/mcp/adapter.py:141`, `src/vfs/mcp/serve.py:665`.

Claim: the `cli` surface and the verbs surface are built by two functions that repeat the three resource handlers and the server construction word for word, and the verbs handler holds per-verb wire rules that belong with the tool definitions.

Evidence, READ: `on_list_resources`, `on_list_resource_templates` and `on_read_resource` at `serve.py:572-591` are repeated at `675-694`, and `Server(name=..., cache_hints=..., on_list_tools=..., ...)` at `593-601` is repeated at `696-704`. The verbs `on_call_tool` (`626-673`) decides the projection order from the raw `columns` argument (`639-648`), stamps `mkedge`'s `provenance` from the actor's kind (`650-651`), decides which listing calls are pageable and clamps `limit` (`653-663`), and dispatches with `getattr(fs, op)(**parsed)` (`665`). `_clamp_list_limit_schema` edits the `limit` maximum inside schemas that `schemas.verb_tools` produced (`526-535`). `_PAGEABLE_OPS = frozenset({"ls", "tree", "glob"})` (`serve.py:100`) and `_LISTING_OPS = frozenset({"ls", "tree", "glob"})` (`adapter.py:141`) are the same set under two names. The shell host has the same by-name dispatch (`shell/host.py:514`, `getattr(self._fs, name)`).

Cost if left: a rule of the wire dialect is found in whichever of `schemas.py`, `serve.py` or `adapter.py` its author happened to be in: the schema says one `limit` maximum and the transport rewrites it; a pageable verb added to one set and not the other pages without a cursor or shows a cursor it cannot resume. A third surface (a session surface, a host's own tool) means a third copy of the builder.

Prior art: Question 4. github-mcp-server's `ServerTool` holds a tool's definition, handler and oldest protocol version as one value, and one registration routine serves any selection of them (`pkg/inventory/server_tool.go:131-170`, `registry.go:266-270`).

Proposed design: a `Tool` value in `vfs.mcp` (name, descriptor for a revision, `call(fs, arguments, authority, revision, budgets) -> CallToolResult`, whether it is shielded on disconnect), with `VerbTool(op)` owning `call_args`, the provenance stamp, the pageable rule and the limit clamp, and `CliTool` owning what `mcp/cli.py` does today; a `Surface` is a named, ordered selection of tools; one `build_server(fs, surface, ...)` registers the resource handlers once. The two fronts that call a verb by name share one kernel entry, `fs.call(op, **arguments)` or, with S2, `fs.run(step)`.

### S11. The `vfs` command owns the MCP serve command, and the layer ladder is bent to let `vfs.mcp.__main__` import it

Severity: Medium.

Places: `tests/lint/test_code_shape.py:95-98`, `src/vfs/mcp/__main__.py:7-10`, `src/vfs/cli.py:422`, `src/vfs/cli.py:275-283`, `src/vfs/cli.py:318`, `src/vfs/cli.py:90-118`, `src/vfs/cli.py:338-468`.

Claim: about 240 of `cli.py`'s 660 lines are the option table, validation and runner of `vfs serve`, a command of the optional MCP package, so the core command module reaches up into `vfs.mcp` through `importlib` with every value typed `Any`, and `python -m vfs.mcp` reaches back down for a private function, which the ladder accommodates with a rung for a single submodule.

Evidence, READ: `LAYERS` ends `("vfs.url",), ("vfs.mcp",), ("vfs.cli",), ("vfs.mcp.__main__",), ("vfs",)` (`test_code_shape.py:95-99`): a module of `vfs.mcp` is placed two rungs above `vfs.mcp`. `mcp/__main__.py:7` is `from vfs.cli import _main_serve`. `cli.py:422` is `vfs_mcp = importlib.import_module("vfs.mcp")`, and the functions that use it take `vfs_mcp: Any` and return `Any` (`cli.py:275-283`, `318`), so `vfs_mcp.serve(fs, **serve_kwargs)` and the `PyJWTVerifier` construction are unchecked. The duplicated limits of S9 (`cli.py:45-46`) exist because the module cannot import `vfs.mcp.auth` at its top. The ownership procedure (`.claude/skills/ownership_review/SKILL.md`, step 0) ranks a `LAYERS` change that adds a deeper name as a misplacement at Medium.

Cost if left: the serve command's options and the `serve()` function's parameters are kept in step by hand across a boundary the type checker cannot see; the rule "all imports at the top" is met in letter by `importlib`; each further optional front adds its command to the core module the same way.

Prior art: the python-sdk gives its server package its own `__main__` (`src/mcp/server/__main__.py`), and github-mcp-server keeps each command beside the package it runs.

Proposed design: `vfs/mcp/command.py` owns `add_serve_parser(subparsers)` and `run_serve(args) -> int`, importing `serve`, `PyJWTVerifier` and their limits at its top like every other module of the package; `vfs/mcp/__main__.py` calls it; `vfs.cli` registers the `serve` subcommand through one guarded top-level import of `vfs.mcp.command`, answering exit 78 with the install hint when the extra is absent. The ladder then needs no rung for `vfs.mcp.__main__`, and `vfs.cli` sits above `vfs.mcp` for a real import.

### S12. A wire presentation need reaches the shell host and the Rust machine through a context variable

Severity: Medium.

Places: `src/vfs/shell/terminal.py:77-104`, `src/vfs/mcp/cli.py:173-182`, `src/vfs/shell/host.py:350-378`, `src/vfs/shell/host.py:390-391`, `src/vfs/shell/host.py:434-436`, `src/vfs/shell/host_components.py:147-167`, `crates/vfs-shell/src/machine/mod.rs` (`TerminalSpan`), `crates/vfs-core/src/shell_binding.rs` (`terminal_span`).

Claim: the fact "the last thing this line printed is the bytes of the file at this path" is computed by the machine and the host on every line, but it leaves `fs.cli` only through an ambient slot that the MCP `cli` tool enters beforehand, and entering the slot changes which columns the shell's own read asks for.

Evidence, READ: `call_cli` wraps `fs.cli(...)` in `with capture_terminal_file(max_bytes=cap_bytes) as capture` and afterwards reads `capture.row` and `capture.wire_stdout` (`mcp/cli.py:178-182`). `_driven` picks the slot up with `active_capture()` and clears it for the duration of the line (`host.py:390-391`), passes it to the host (`407`), and after the line ends writes the row and a rewritten stdout into it (`_finalize_terminal_capture`, `350-378`, called at `434-436`). The file cache asks for `_TERMINAL_COLUMNS` in place of the body columns when a capture is active and the open is marked terminal (`host_components.py:147`), and records the row (`166-167`). The machine reports the span on every completed line (`shell_binding.rs`, getter `terminal_span`; `wire.rs`, the `terminal` object on a done step). `Run` has no field for it.

Cost if left: a Python caller of `fs.cli`, the `vfs sh` command and any later front cannot learn the fact without importing a private hook of `vfs.shell` and repeating the MCP tool's dance; the shell's storage reads differ by an ambient flag, which a reader of `fs.cli`'s signature cannot see; the slot needs a clear-and-restore pair (`terminal.py:97-104`) to stay out of nested lines, which is the mark of state that wanted to be an argument or a return value. With `decisions._CTX` and `_REQUEST_AUTH` this is the third context variable the pull request adds to steer a call.

Prior art: the reference filesystem server returns an image or audio block from a dedicated tool that reads the file itself (`servers/src/filesystem/server.ts:443-510`, `read_media_file`); nothing studied passes a presentation need down through ambient state.

Proposed design: the fact is part of the answer. `Run` gains an optional `terminal: TerminalFile | None` (path, vid, the stdout span), set by `_driven` from the machine's span on every line at the cost of no extra read; the wire adapter, given a `Run` with `terminal`, emits a resource link or, where the budget allows, fetches the bytes with one `fs.read` under the caller's authority (which also puts that read in front of policies). `capture_terminal_file`, `TerminalCapture` and the widened column set are removed.

### S13. The step classes rename the `paths` parameter to `targets` and `roots`, and the rename is special-cased by name

Severity: Medium.

Places: `src/vfs/steps.py:152-161`, `src/vfs/steps.py:224`, `src/vfs/steps.py:270`, `src/vfs/steps.py:483`, `src/vfs/steps.py:816`, `src/vfs/params.py:530-531`, `src/vfs/steps.py:753-797`.

Claim: because the base class takes the name `paths` for "every path the step acts on", the caller's `paths` argument is exposed on eight step classes as `targets` and on three as `roots`, a public naming that differs from the verb's own signature and from the MCP tool's schema, and the conversion recognises the scope form by the string `"paths"`.

Evidence, READ: `Step.paths` is the derived tuple (`steps.py:224`, `227-229`). `_targets()` declares `param("path_seq", name="paths", ...)` and `_scope_paths()` declares `param("str_seq", name="paths", ...)` (`152-161`); `ReadStep.targets` (`270`) and `GlobStep.roots: tuple[Path, ...] | None` (`483`) carry them. `_convert_field` canonicalises a root by the test `kind == "str_seq" and row_name == "paths"` (`816`). The kind `str_seq` for roots also selects `_present`'s rule that an empty sequence is absent (`params.py:530-531`), so the choice between `str_seq` and `path_seq` encodes a behaviour the name does not state. `_paths_of` then restates, in an `isinstance` ladder over all 26 classes, which fields are the acted-on paths (`753-797`), although each field's row already says it is a path.

Cost if left: after release the three names are frozen. A policy author who knows `fs.delete(paths=[...])` and the tool's `paths` property must learn that the step calls it `targets`, and that `step.paths` is something else; documentation must explain the mapping (`documentation/reference/python-api/steps.md:5` does). A new verb with a path field must be added to the ladder by hand, and the module docstring's steps for adding a verb (`steps.py:9-14`) do not mention it.

Prior art: Kubernetes's `Attributes` exposes the request's own names (`GetName`, `GetNamespace`, `GetResource`) and gives derived facts their own names (`interfaces.go:32-44`); botocore's hooks see the parameters under the names the caller used.

Proposed design: the caller's argument keeps its name on the step, `paths`, with the type the verb gives it; the derived union takes a name of its own (`reach`, `affected` or `all_paths`) and `touches()` reads it. Which fields are acted on becomes row metadata, `param("path", acts_on=True)`, so the derived tuple is computed from the table and the ladder goes; a scope root gets a kind of its own (`root_seq`) so presence and canonicalisation follow the kind.

### S14. The output schema is a hand-written mirror of the answer models, and one schema describes every tool

Severity: Medium.

Places: `src/vfs/mcp/schemas.py:139-335`, `src/vfs/mcp/schemas.py:188-202`, `src/vfs/mcp/schemas.py:338`, `src/vfs/mcp/schemas.py:363-370`, `tests/mcp/test_schemas.py:167`.

Claim: ten `Wire*Payload` models restate the fields and types of the row models, reports and envelope that already exist as Pydantic models, kept in step by a test of field names only, and every tool advertises the same `ResultPayload`, the union of all seven answer types.

Evidence, READ: `WireRowPayload` (`schemas.py:178-234`) lists the union of the six row models' fields; its `render_status` copies the ten-value literal (`188-202`) that `vfs/models/media.py:23` defines as `RenderStatus`. `WireGrantPayload`, `WireMembershipPayload`, `WireRelabelPayload`, `WireRenderingPayload` and `WireEmbeddingPayload` (`250-309`) mirror `Grant`, `Membership`, `RelabelReport`, `RenderingReport` and `EmbeddingReport`. `output_schema` returns a copy of the one cached schema for any op (`338`, `363-370`), so `read` advertises `grants`, `stdout` and `exit_code`. The pin is `set(WireRowPayload.model_fields) - {"populated"} == ROW_FIELDS` (`tests/mcp/test_schemas.py:167`). The spec records the single schema as a choice taken "for simplicity" and reversible before the release (`agents/2026-12-10-the-wire-adapter-declares-the-mcp-tool-surface-schemas-and-hints/spec.md:216`).

Cost if left: a row field whose type changes, or a status literal that gains a value, leaves the mirror stale with the test green, and a client that validates `structuredContent` against `outputSchema` then rejects a correct answer. The per-verb answer types (`ANSWERS`) are lost at the wire, so a client learns nothing from a tool's output schema about that tool.

Prior art: the python-sdk derives a tool's output schema from the function's return annotation (`python-sdk/src/mcp/server/mcpserver/utilities/func_metadata.py:125-143`, `tools/base.py:61-62`), one schema per tool.

Proposed design: the schema is derived. `output_schema(op)` starts from `ANSWERS[op]`'s own JSON schema and applies one transformation that states the wire's differences (no `data`, `populated` without `data`, open objects); the mirror models go, or shrink to that transformation's test fixture. The envelope keys shared by success and failure stay common to every tool.

### S15. A protocol revision is a bare string, tested against three sets in two modules

Severity: Low.

Places: `src/vfs/mcp/adapter.py:126-132`, `src/vfs/mcp/schemas.py:52-55`, `src/vfs/mcp/adapter.py:189`, `src/vfs/mcp/adapter.py:1019`, `src/vfs/mcp/schemas.py:363`, `src/vfs/mcp/schemas.py:379`, `src/vfs/mcp/cli.py:149`.

Claim: what a negotiated revision allows (structured content, annotations, audio, links, `_meta`) is spread over `STRUCTURED_REVISIONS`, `TEXT_ONLY_REVISIONS` and `ANNOTATED_REVISIONS`, with `_KNOWN_REVISIONS` defined twice, and `revision: str` is threaded through seven public functions.

Evidence, READ: `adapter.py:126-132` defines two sets and `_KNOWN_REVISIONS`; `schemas.py:52-55` defines the third and `_KNOWN_REVISIONS` again from the adapter's two; `to_call_tool_result`, `output_schema`, `tool_annotations`, `tool_descriptor`, `verb_tools`, `cli_tool_definition` and `call_cli` each take `revision: str`; the adapter reduces it to `structured: bool` (`_carries_structure`, `adapter.py:1019`) and passes the flag on.

Cost if left: a new revision is added to up to three sets in two files, and one missed set gives a client the wrong shape for that revision.

Prior art: github-mcp-server types the generation as `ProtocolEra` and records on each tool the oldest version that may list it (`typed_schema.go:19`, `server_tool.go:155-157`).

Proposed design: a frozen `Revision` value in `vfs/mcp/revisions.py` with the facts as attributes (`structured`, `annotations`, `audio`, `links`, `meta`), one table of the known ones, and `Revision.of(text)` raising on an unknown string; functions take the value.

### S16. "Reaches beneath its path" has two definitions with different members under one word

Severity: Low.

Places: `src/vfs/steps.py:732-734`, `src/vfs/steps.py:800-804`, `src/vfs/permissions.py:281-290`, `src/vfs/base.py:2500-2501`.

Claim: `Step.subtree` is true for `restore`, `destroy`, the grant writes and the listing and search verbs, while the kernel's own `subtree` flag, from `reaches_beneath`, is true only for `move`, `copy` and a cascading `delete` and its docstring says a restore and a destroy are judged "at their own path alone".

Evidence, READ: `_SUBTREE_VERBS` and `_subtree_of` at `steps.py:732-734`, `800-804`; `reaches_beneath` at `permissions.py:281-290`; `subtree = reaches_beneath(op, terminal.rel, kwargs)` passed to `_gate_entry(..., subtree=subtree)` at `base.py:2500-2501`. The policy spec states the step's is "deliberately wider" (`spec.md:175`).

Cost if left: the same call is a subtree call to a policy and a single-path call to a permission map; a reader meets one word with two truths, and a verb added to one set is not prompted in the other.

Prior art: none bears on it directly.

Proposed design: one declared fact per step class (a class variable or row metadata) with two named readings, `reads_or_changes_beneath` for policies and `rewrites_beneath` for permission maps, each documented once, and `reaches_beneath` computed from the same declaration.

### S17. Step fields are typed `str` where the verb's signature has a literal type

Severity: Low.

Places: `src/vfs/steps.py:429`, `src/vfs/steps.py:487-488`, `src/vfs/steps.py:506`, `src/vfs/steps.py:526`, `src/vfs/steps.py:559`, `src/vfs/steps.py:629`, `src/vfs/steps.py:655`, `src/vfs/base.py:1786-1787`, `src/vfs/base.py:1888`, `src/vfs/base.py:2222`, `src/vfs/base.py:2293`.

Claim: `case_mode`, `kind`, `output_mode`, `method`, `level`, `posture` and `provenance` are `str` on the public step classes, although the kernel types them `CaseMode`, `ObjectKind`, `GrepOutputMode`, `GrantLevel`, `Posture` and a `Literal`, and `steps.py` already imports those types to build its choice sets.

Evidence, READ: `GlobStep.case_mode: str` and `kind: str | None` (`steps.py:487-488`) against `case_mode: CaseMode`, `kind: ObjectKind | None` (`base.py:1786-1787`); `SetPostureStep.posture: str` (`655`) against `posture: Posture` (`base.py:2293`); `CASE_MODES = frozenset(get_args(CaseMode))` (`steps.py:76`).

Cost if left: a policy that compares `step.posture == "read_wirte"` type-checks; the step API is weaker than the verb API it describes.

Prior art: none needed.

Proposed design: annotate each field with the literal type the verb uses; `param()` can then derive `choices` from the annotation and the two cannot disagree.

### S18. Which actor a token names is decided in two places, and two modules import a private helper to do it

Severity: Low.

Places: `src/vfs/mcp/serve.py:448-473`, `src/vfs/authority.py` (`authority_from_token`, the `default_actor` branch), `src/vfs/mcp/serve.py:68`, `src/vfs/cli.py:25`, `src/vfs/authority.py:528`.

Claim: the HTTP middleware reads `act`, `kind` and `client_id` from the verified claims to choose a fallback actor, then `authority_from_token` reads `act` and the subject's kind again to decide whether to use it, and both `serve.py` and `cli.py` import `_principal_id` from `vfs.authority`.

Evidence, READ: `serve.py:449-454` tests `"act" not in verified and verified.get("kind", "user") == "user" and "client_id" in verified ...`; `authority_from_token` applies `if "act" in claims: ... elif default_actor is not None and subject.kind == "user": ...` (diff of `authority.py`). `from vfs.authority import ..., _principal_id, ...` at `serve.py:68` and `cli.py:25`; the function is defined private at `authority.py:528`.

Cost if left: a change to the delegation rule (a new claim, a service subject with a client) must be made in both conditionals; the identifier rules are public behaviour reached through a private name.

Prior art: the python-sdk reduces a token to one typed `AccessToken` with `client_id` and `subject` at the verifier, and one function names the principal from it (`auth/provider.py:53-66`).

Proposed design: `authority_from_token(claims, *, default_actor=None, actor_for_client=None)` owns the whole rule, reading `client_id` itself; the middleware passes the two settings and maps the `ResultError`. `principal_id` is made public, or `Principal.parse(text)` replaces it.

### S19. `decisions.within` and `CallContext.inner` are built and read with nothing that sets them

Severity: Low.

Places: `src/vfs/decisions.py:260`, `src/vfs/decisions.py:282-291`, `src/vfs/base.py:2391-2392`.

Claim: the admission seam has a branch for calls made "inside" a kernel, and a context manager to enter it, and no code under `src/` enters it; only tests do.

Evidence, EXECUTED: `grep -rn "within(" src/vfs` prints the definition at `decisions.py:283` and otherwise only the unrelated `_within` of `shell/host.py` and `arms_within` of the dialects module; `grep -rn "\.within(" tests --include=*.py` prints two uses, `tests/test_decisions.py:347` and `tests/base/test_policies.py:878`. READ: the policy spec lists `decisions.within` among what later specs take (`spec.md:64`, `69`).

Cost if left: an untested-in-anger bypass of every policy sits in the admission path: any code that enters `within(fs)` silences policies for everything beneath it, and no caller exists to show what the lawful uses are.

Prior art: none needed.

Proposed design: the branch and the context manager land with the spec that first enters them, with that spec's test of what is and is not suppressed.

### S20. Three things are named `cli`, and the public constructor says "router" for what the glossary calls the kernel

Severity: Low.

Places: `src/vfs/cli.py:1`, `src/vfs/mcp/cli.py:1`, `src/vfs/base.py:2090`, `src/vfs/url.py:40`, `src/vfs/mcp/__init__.py:30-32`, `src/vfs/judging.py:14`, `src/vfs/judging.py:125`, `src/vfs/judging.py:33`.

Claim: `vfs.cli` is the operating-system command, `vfs.mcp.cli` is the MCP tool that runs a shell line, and `fs.cli` is the kernel method that tool calls; `router_from_url` returns an `AsyncVirtualFileSystem`; `judging.refused` shadows `results.refused`; and `Refusal.failed` is one of three bare strings.

Evidence, READ: the three module and method definitions cited. `router_from_url` (`url.py:40-48`) is exported from `vfs.mcp` (`mcp/__init__.py:30-32`), which needs the MCP extra, and not from `vfs`, although its docstring says it lives in the core install for the maintenance commands. EXECUTED: `grep -n -i router documentation/reference/glossary.md` prints nothing. `judging.py:14` imports `refused as results_refused` to define its own `refused` (`125`); `Refusal.failed: str | None` (`33`) takes `"raised"`, `"returned"` or `"timeout"`, which also reach the wire as `data["failed"]` (`132-133`).

Cost if left: `from vfs import cli`-style confusion in reading and in stack traces; a public function name that documentation must explain; a wire-visible vocabulary with no type.

Prior art: none needed.

Proposed design: `vfs/command.py` (or `vfs/__main__.py`) for the command and `vfs/mcp/line_tool.py` for the tool; `AsyncVirtualFileSystem.from_url(...)` exported from `vfs`; `judging.policy_refusal(...)`; `Refusal.failed: Literal["raised", "returned", "timeout"] | None`.

## What is well designed

- **One rights judgement per changing verb, with two callers.** `judge_<verb>` in `judgements.py` is called by the verb inside its transaction and by `admits` in a read session (`judgements.py:1-15`, `backend.py:925-1277`), so the pre-flight and the real check cannot disagree by construction, and `Judged[P]` hands the verb the plan the judgement already computed. READ.
- **Where the policy runs.** After the storage-free gate, after a rights proof that has ended, before any storage is asked to act, with no transaction, connection or lock held (`base.py:2372-2454`). This matches Kubernetes's order of authorization before admission while avoiding its in-storage validation, which SQLite's single writer and the per-lock rule of `AGENTS.md` forbid. READ, INFERRED.
- **Match cheaply, then evaluate.** `Policy.covers` is derived once from the annotation and `PolicySet.by_step` gives the policies of a step class in one lookup (`decisions.py:82-117`, `221-227`, `243-245`), so a verb no policy covers pays one dictionary miss, the equivalent of `Handles(operation)`. READ.
- **Fail closed, and say everything.** A raise, a non-`Decision`, a timeout and a held loop each refuse (`judging.py:59-100`); every policy is asked so the caller reads every reason; `Verdict` keeps who was asked. This is stricter than Cedar's skip and the same default as Kubernetes's `Fail`. READ.
- **The refusal is a child kind.** `vfs.permission_denied.policy` (`result_errors.py`) inherits the shell's exit status and every dotted-family mapping without a change to those tables. READ.
- **Values, validated at construction.** `Decision` refuses a non-`bool` and a blank reason (`decisions.py:44-56`); `Policy` refuses a non-coroutine, an unannotated parameter and an annotation that covers nothing at definition time (`82-117`); `PolicySet` is immutable and swapped by one reference assignment under a lock (`base.py:832-833`), so the read path takes no lock. READ.
- **The step's content.** A uniform part (verb, authority, paths, `touches`) with typed per-verb fields is Cedar's four-slot request with types added, and `__repr__` shows no body (`steps.py:247-251`). The findings above concern how it is built and named, not what it holds. READ.
- **`PARAMS` generated from the step classes, pinned by a fixture.** One declaration now feeds the gate, the MCP input schema and the reference page (`steps.py:712-729`, `params.py:149`, `schemas.py:346-360`). READ.
- **The module order of track A.** `steps` imports only models, ops, paths and storage types; `decisions` imports `steps`; `judging` imports `decisions` and `results`; each is on the rung that says so. READ.
- **The MCP surface is derived, and identity never rides the wire.** Tools come from `AGENT_OPS & capabilities`, hints from the kernel's op sets, `authority` and `provenance` are withheld from every schema and refused if sent (`schemas.py:57`, `443-448`). The authority of a request is set in one middleware before any handler (`serve.py:386-433`). READ.
- **Small single-purpose modules.** `mcp/uri.py` (113 lines) owns the URI codec; `mcp/resources.py` owns the not-found uniformity; `url.py` builds a kernel with no MCP import and never echoes a credential. READ.
- **`resources/list` stays empty with one template**, the same choice as the reference filesystem server (`servers/src/filesystem/file-resources.ts:8-13`), so a corpus of ten million files is never enumerated. READ.
- **`WireBudgets` is one frozen value that can only lower ceilings** (`adapter.py:155-174`), and `isError` is `not answer.success`, so a line that exits 1 is not a tool error. READ.
- **`authority_from_attestation` is a sixth door in `authority.py`**, behind the same door token, and not a constructor call in the serving module. READ.

## Not reached

- The Rust crates beyond the terminal-span and deadline hunks of the diff: `crates/vfs-shell/src/machine/exec/*`, `programs/text/lines.rs`, `tests/statuses.rs`.
- The bodies of `mcp/adapter.py` between lines 370 and 1255 and after 1390 (the row, graph and grants projections, the byte-budget helpers, the media admission loop, the native and foreign inverse), read by outline and signature only; the fit functions added to `results/render.py` and the indexed validation added to `results/envelope.py`, read by name only.
- The diffs of `storage/backends/database/trash.py`, `rights.py`, `rights_reads.py`, `modes.py` and `writes.py`, and the judgement functions other than `judge_write`, `judge_edit`, `judge_chmod` and `admit_op`.
- `shell/budgets.py`, `shell/host_components.py` beyond the capture lines, `results/cut.py`, `results/execution.py`, `results/graph.py`, `results/ranking.py`.
- The documentation pages and the tests, beyond the searches quoted.
- The five milestone specs other than the three cited, and every `research/prior-art.md` and `reviews/` file in the work directories; none of their claims is relied on above.
- SQLAlchemy's statement objects and events, Django middleware, and click or pydantic command models, which were not cloned; OPA beyond its own server authorizer; Kubernetes beyond the admission package, the create handler and the webhook types.
- No proposed design was built or measured; each is INFERRED from the reading and the prior art cited with it.
