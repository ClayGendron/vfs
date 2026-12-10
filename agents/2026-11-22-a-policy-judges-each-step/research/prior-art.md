# Prior art: admission hooks, multi-mount partial refusal, and idempotency vs policy order

Research memo written on 2026-12-10 for [the policy spec](../spec.md) (Milestone 3A.3) and [the keyed-resend ordering spec](../../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md) (Milestone 3A.4). It supplements the earlier memos in `agents/2026-11-22-a-job-is-interrupted-and-resumed/research/` (`cedar.md`, `approval-modes.md`, `langgraph.md`, `temporal.md`).

## 1. Admission and policy hooks

### Kubernetes `ValidatingAdmissionPolicy` and admission webhooks

Kubernetes executes API requests in a strict pipeline: Authentication -> Authorization (RBAC/webhook) -> Mutating Admission -> Schema Validation -> Validating Admission (`ValidatingAdmissionPolicy` CEL and validating webhooks) -> Persistence (`etcd`). Read requests (`GET`, `LIST`, `WATCH`) bypass admission control entirely; admission runs only on mutating operations after authorization has already succeeded, so policies never inspect mutations the caller had no right to attempt.

Failure semantics and bounds: `ValidatingAdmissionPolicy` and validating webhooks both default to `failurePolicy: Fail` (fail closed), rejecting any request when a CEL expression raises an evaluation error or a webhook errors or times out. Webhooks default to a 10-second timeout (`timeoutSeconds: 10`, configurable 1–30s). A timeout counts as a failure and triggers `failurePolicy`. Every validating policy matching the request runs, and denials are aggregated.

Re-entrancy and exemptions: Kubernetes admission webhooks that call back into the API server risk infinite admission loops if they mutate or trigger resources within their own scope. Operators avoid recursion by scoping webhooks out of control-plane namespaces or exempting trusted system identities (`system:masters`, control-plane service accounts via `AdmissionConfiguration` exemptions).

Takeaways for vfs: (a) run host policies strictly after authentication, argument validation, and per-mount rights authorization (`admits`), never inside a persistence transaction; (b) default to 10-second per-policy timeout and unconditional fail-closed semantics on exception, invalid return, or timeout; (c) evaluate every matching policy and aggregate refusals; (d) exempt `Authority.system()` and require a policy's own loopback calls to run as `Authority.system()`, eliminating re-entrancy by construction.

### OPA / Gatekeeper

OPA Gatekeeper integrates with Kubernetes as a validating admission webhook evaluating Rego constraints after API-server RBAC. Notably, Gatekeeper historically defaulted its webhook to `failurePolicy: Ignore` (fail open) to protect cluster availability when webhook pods were unavailable, relying on asynchronous background audit to flag violations after the fact. Security reviews (including Gatekeeper's own "Failing Closed" guidance and admission-bypass demonstrations) document that fail-open admission turns any timeout, crash, or saturation of the policy evaluator into a direct security bypass. To eliminate external-webhook availability risk while failing closed, Gatekeeper added compilation to in-process Kubernetes `ValidatingAdmissionPolicy` (CEL).

Takeaways for vfs: host policies in vfs run in-process on the kernel's event loop rather than over an external webhook, removing network availability failures while keeping strict fail-closed semantics non-negotiable.

### AWS Cedar

As documented in `agents/2026-11-22-a-job-is-interrupted-and-resumed/research/cedar.md`, Cedar's core authorization model is two-valued (`Allow` / `Deny`) with forbid-overrides-permit semantics (strictest wins, independent of policy order). However, Cedar's error handling skipped policies that raised runtime evaluation errors rather than failing closed — a bug that silently allows requests when a guard breaks.

Takeaways for vfs: keep `Decision` strictly two-valued (`allow()` / `deny(reason)`), apply strictest-wins across all matching policies, and treat every policy failure (raised exception, wrong return type, or timeout) as a denial rather than skipping the broken policy.

### Envoy `ext_authz`

Envoy's HTTP/gRPC external authorization filter (`envoy.filters.http.ext_authz`) sits early in the HTTP filter chain before routing to upstream clusters. It supports a configurable `timeout` (commonly 250 ms) and `failure_mode_allow` (default `false`: fail closed with HTTP 403/500 when the authz service times out, disconnects, or returns an error). Envoy does not cache decisions in the filter itself; every request is evaluated fresh.

Takeaways for vfs: fail closed by default (`failure_mode_allow: false` equivalent), bound each evaluation by a timeout, and re-evaluate policies fresh on every call without caching past policy verdicts.

### Agent-framework hooks: LangGraph, OpenAI Agents SDK, Claude Code

- **LangGraph (`HumanInTheLoopMiddleware` / `interrupt()`):** Checks tool calls against a per-tool policy before executing side effects. Approval pauses via an explicit `interrupt()` call rather than returning a third decision enum, keeping simple allow/deny logic separate from durable suspension.
- **OpenAI Agents SDK (input, output, and tool guardrails):** Guardrail functions return a structured output (`GuardrailFunctionOutput` / `ToolGuardrailFunctionOutput`) with a `tripwire_triggered` flag. A documented pitfall (issue #991, parallel input guardrails) occurs when a guardrail runs concurrently with tool execution and a side effect begins before the tripwire fires; synchronous/blocking pre-execution gating avoids this race. The SDK also distinguishes between a tripwire verdict and an uncaught exception from a guardrail, requiring explicit fail-closed handling so crashes never leak through.
- **Claude Code hooks (`PreToolUse`):** Runs shell/HTTP/prompt hooks before a tool call. A widely reported operational failure mode is that exit code 1 logs an error and **fails open** (allowing the tool to execute), whereas only exit code 2 (or an explicit fail-closed `block` failure policy) blocks execution; timeouts likewise fail open unless configured to block. In addition, regex/text hooks over raw `Bash` command strings are repeatedly documented as bypassable (`approval-modes.md`, section 3).

Takeaways for vfs: (a) gate strictly before dispatch (never in parallel with storage execution); (b) fail closed on every error, bad return, and timeout with no fail-open exit code; (c) judge structured typed steps (`Step` subclasses), never raw shell command text (`cli` is not a step; each verb the line invokes is).

## 2. Multi-mount partial-refusal admission (Choice 19)

Distributed storage APIs with multi-shard or multi-object batch mutations fall into two established patterns when some targets fail authorization:

- **Per-shard / per-item partial execution** (AWS S3 `DeleteObjects`, DynamoDB `BatchWriteItem`, federated GraphQL mutations): items or shards are evaluated independently; unauthorized keys return per-key `AccessDenied` entries in the response while authorized keys execute and report success in the same envelope. This is vfs's existing no-policy contract across mounts (`src/vfs/base.py:2250-2264`, `:2681-2694`, `:2815-2830`, `:2908-2912`): each mount is an atomic unit (`src/vfs/storage/protocol.py:65-67`), and a multi-mount batch merges all mounts' answers in plan order.
- **Whole-batch rejection** (single-shard atomic transactions, Kubernetes single-object admission): any authorization failure aborts the entire request before execution.

When a policy layer sits in front of a per-mount partial-execution router, four strategies exist when mount A passes `admits` and mount B refuses `admits`:

1. **Refuse the whole batch whenever any mount's proof refuses.** Breaks no-policy parity: installing an allowing `@policy` stops mount A's lawful writes from landing where they would land without the policy.
2. **Bypass policies whenever any mount's proof refuses.** Violates the core security invariant: mount A's changes would land without policies ever being asked, and a stale refusing proof on a single mount would bypass policies entirely if the verb ran.
3. **Show policies the whole unnarrowed batch despite mount B's refusal.** Violates the authorization-before-admission invariant: stateful or counting policies see paths the caller had no right to touch, and a policy denial hides mount B's rights refusal.
4. **Narrow the plan to admitted mounts, keep refused mounts' proof refusals in their plan slots, and show policies only the narrowed step.** Preserves every invariant simultaneously: (a) no policy sees unauthorized mounts; (b) if policies allow, only admitted mounts dispatch and the merged answer matches no-policy dispatch in exact rows, errors, and plan order; (c) if policies deny, zero mounts dispatch and the answer reports the policy denial alongside the refused mounts' rights refusals; (d) no change ever lands on any mount without policies asked.

## 3. Idempotency-key replay vs authorization and policy changes (Milestone 3A.4)

Four major specifications and production APIs define how an idempotent resend interacts with authorization and validation:

- **Stripe (`Idempotency-Key`):** Scopes keys to the authenticated account and saves the response only after endpoint execution begins (validation failures before execution are not cached). On a retry with the same key and matching parameters within 24 hours, Stripe returns the saved status code and body without re-executing the endpoint; parameter mismatches return HTTP 400/422. Stripe explicitly recommends never retrying past the retention window and instead reconciling via read/dashboard if the outcome remains unknown.
- **AWS (`ClientToken`, EC2 / Amazon Builders' Library):** Keys the idempotency record by `(caller identity, ClientToken)` and persists the token atomically with the resource mutation. On retry, AWS checks whether the token has been seen and validates parameters against the stored request; a matching retry returns a semantically equivalent success response — even if another actor subsequently modified or deleted the resource — to uphold the principle of least astonishment for automatic SDK retries. A mismatched parameter set returns `IdempotentParameterMismatch`.
- **Google Cloud (`AIP-155` Request Identification and `AIP-211` Authorization Checks):** `AIP-155` requires that duplicate requests carrying a previously succeeded `request_id` return the previous success response (or current state if historical data is unavailable) with no new side effect. `AIP-211` independently specifies checking authorization before request validation to avoid existence leaks. Where a service runs an API-gateway authorization check before reaching the backend deduplication store, a revoked caller receives `PERMISSION_DENIED` rather than the stored receipt — creating the exact tension Milestone 3A.4 resolves.
- **IETF `draft-ietf-httpapi-idempotency-key-header-09` (November 2026):** Requires validating key syntax first (Section 5), scoping the cache lookup by a composite key combining the client's `Idempotency-Key` with server-known authenticated client attributes (to prevent cross-client key guessing and data leaks), checking the request fingerprint (HTTP 422 on mismatch, Section 2.4 & 2.7), returning HTTP 409 for in-flight concurrent retries, and returning the consistent prior response for completed duplicates (Section 2.6). It intentionally leaves authorization-vs-replay ordering on permission revocation to each resource's documented contract.

### Synthesis for vfs (with PR #118 already merged on `dev@4cfbc4a`)

In vfs, `DatabaseStorage` (PR #118, merged on `dev@4cfbc4a`) already resolved the storage-layer half of this tension explicitly and pinned it in `tests/support/replay_contract.py:353-387` (`test_a_key_belongs_to_its_owner`):
- `request_id` is `SHA-256(["vfs.replay.1", owner, request_key])`, where `owner` includes actor, sorted subjects, every principal's sorted scopes, and narrowing (`src/vfs/storage/backends/database/replays.py:190-201`).
- `DatabaseStorage._mutate` executes `ReplayStore.lookup` in one read-only `SELECT` **before** opening a writer transaction and **before** running the verb's rights gate (`src/vfs/storage/backends/database/backend.py:1664-1666`).
- Revoking a caller's grant after a keyed mutation committed does **not** withdraw the stored receipt from that exact owner; the resend returns the stored answer with `vfs.replayed` in 1 `SELECT`. Router-level structural gates (`_gate_params`, `_gate_entry` including read-only permission maps, `routed_vids`, `replay_refusal`) run before dispatch (`probes/output.md` section 2).

Once Milestone 3A.3 installs `_admit` (running `admits` + host policies before dispatch), judging a keyed resend before looking up its stored answer would break PR #118's live contract in three ways:
1. Installing even a no-op allowing `@policy` would break no-policy parity by causing `admits` to refuse a revoked caller's keyed resend before `DatabaseStorage` can return the stored receipt.
2. A policy added or tightened after a keyed write committed (or a rate-limiting / approval-asking policy) would refuse or double-count a network retry of work that already committed, returning `"so nothing was changed"` when the change in fact landed.
3. Under multi-mount partial commits (one mount committed, one rolled back), judging the committed mount again would falsely show already-committed work to policies alongside the uncommitted mount.

Checking stored replays per mount before `_admit` proves rights or invokes policies — reusing Choice 19's exact per-mount narrowing — reconciles PR #118 and Milestone 3A.3 cleanly:
- Committed mounts return their stored receipt (`vfs.replayed`) directly to their verified owner without running `admits` or policies (0 writes, 0 policy invocations, 0 double-counting).
- Uncommitted (miss) mounts proceed through `admits` and policies as a narrowed step covering only the mounts that will actually attempt a mutation.
- Router structural gates (bad arguments, invalid paths, read-only permission maps, unsupported `replay` trait) continue to run before lookup, matching `dev@4cfbc4a`.
