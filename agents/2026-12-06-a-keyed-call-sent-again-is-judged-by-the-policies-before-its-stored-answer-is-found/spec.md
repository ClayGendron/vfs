# A keyed call sent again finds its stored answer before rights proofs and policies run

A specification updated on 2026-12-10 against `dev` at `4cfbc4a` (branch `specs/policy-part-1-and-mcp-serving`), replacing the 2026-12-06 problem statement now that stored keyed-call replay (PR #118) is built and merged on `dev` at `4cfbc4a`. It is not reviewed yet, and nothing in it is built. It serves roadmap story K5 (safe retries) and story H3 (policies) under gate b, and sits as Milestone 3A.4 immediately after [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (Milestone 3A.3). Every `path:line` citation below was checked against `dev` at `4cfbc4a`, backed by live replay probes in [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2 and prior art in [research/prior-art.md](../2026-11-22-a-policy-judges-each-step/research/prior-art.md) section 3.

## The outcome wanted

A caller commits a keyed call (`request_key=`), loses the reply, and sends the exact same call again with the same key. Even if a host `@policy` began to deny the step or the caller's grant was revoked in between, the caller gets the stored answer back with `vfs.replayed` — and no policy is called, no rights proof runs, and nothing changes again.

```python
first = await fs.move("/contracts/a.md", "/contracts/b.md", request_key="job-7/step-1", authority=alice)
# Reply lost; then /contracts is frozen by a @policy and alice's grant is revoked.
fs.add_policy(contracts_are_frozen)
await fs.revoke("/contracts", "alice", authority=Authority.system())

again = await fs.move("/contracts/a.md", "/contracts/b.md", request_key="job-7/step-1", authority=alice)
# again.success is True, again.rows == first.rows, [e.kind for e in again.errors] == [ErrorKind.replayed]
# contracts_are_frozen was called 0 times; admits was called 0 times; 1 SELECT ran.
```

Over two mounts where mount 1 committed and mount 2 rolled back before a crash, a resend returns mount 1's stored receipt without showing mount 1 to any policy, proves and judges only mount 2 as a narrowed step, and merges both mounts' answers in plan order.

## Builds on

| What | State on `dev` at `4cfbc4a` | What this spec takes from it |
|---|---|---|
| Stored keyed-call replay, PR #118 (`src/vfs/storage/backends/database/replays.py`, `backend.py:1661-1676`, `tests/support/replay_contract.py:353-387`) | built on `dev` at `4cfbc4a` | `ReplayStore.prepare` and `ReplayStore.lookup` (1 read-only `SELECT` on `vfs_replays` + `vfs_replay_pages`); owner-scoped `request_id = SHA-256(["vfs.replay.1", owner, request_key])`; effective-call `fingerprint`; `ErrorKind.replayed`; the pinned contract that revoking a grant does NOT withdraw a kept answer from its owner. |
| Request-key vocabulary and router checks (`src/vfs/ops.py:116-118`, `src/vfs/storage/request_keys.py`, `src/vfs/mounts.py:612-622`, `src/vfs/base.py:3012-3014`) | built on `dev` at `4cfbc4a` | `KEYED_OPS` (11 verbs: `write`, `edit`, `mkdir`, `delete`, `restore`, `copy`, `move`, `mkedge`, `rmedge`, `grant`, `revoke`), `keeps_answers`, `replay_refusal`, anonymous-caller refusal in `_gate_params`. |
| [The judgement spec](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md) (3A.1) | specified 2026-12-10; built before 3A.3 | `SupportsAdmits.admits` (takes no `request_key`, decision 6); `write_prelude` (`bodiless_refusals` + append checks, decision 2). |
| [The step-class spec](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md) (3A.2) | specified 2026-12-10; built before 3A.3 | Step classes carry no `request_key` field (decision 6). |
| [The policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (3A.3) | specified 2026-12-10; built immediately before this | `_admit` (decision 8, step 6 extension point), `_PlanSlot`, `_Admitted[A]`, and per-mount narrowing + plan-slot merge (decision 9). |

Build order: 3A.1 and 3A.2 land first, then 3A.3, then this spec (3A.4) immediately after 3A.3 so no release ships policies that silently break PR #118's stored-replay contract.

## Terms

- **Keyed call.** A call of one of the 11 verbs in `KEYED_OPS` (`src/vfs/ops.py:116-118`) carrying a non-`None` `request_key`.
- **Hit.** A live kept answer in `vfs_replays` matching the caller's `request_id` (derived from actor, sorted subjects, scopes, narrowing, and `request_key`), `op`, and effective-argument `fingerprint`.
- **Replay refusal.** A non-hit refusal produced by `ReplayStore` itself: `vfs.invalid` when a live key is reused with different arguments, `vfs.internal` when stored pages are damaged, or `vfs.unsupported` / `vfs.invalid` when the storage does not keep answers or rejects the key.
- **Miss.** No live kept answer exists for `request_id`.
- **Settled slot.** A mount slot in `_admit`'s `plan` whose `lookup_replay` returned a hit or replay refusal, removing it from `admits` proofs, policies, and dispatch.

## What the code does today

| Fact | How it is known |
|---|---|
| `DatabaseStorage._mutate` runs `await self._replays.lookup(keyed)` in one read-only `SELECT` BEFORE opening a writer transaction and BEFORE calling `fn(session)` (where every verb checks rights and `if_vid`). | READ, `src/vfs/storage/backends/database/backend.py:1661-1676`; EXECUTED, [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2. |
| On `dev@4cfbc4a`, revoking a caller's grant on `/team` (under posture `none`) after a keyed `move` or `append` committed does NOT withdraw the kept answer: resending with the same `request_key` returns `success=True`, the original rows, and `[vfs.replayed]` in exactly 1 `SELECT`. `tests/support/replay_contract.py:368-380` pins this contract on SQLite, `InMemoryStorage`, and Postgres. | READ; EXECUTED, [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2 cases 1 and 6. |
| Resending a live `request_key` with different arguments after a grant revoke returns `vfs.invalid` ("request_key was sent before with other arguments, and a key names one call") in 1 `SELECT` before checking rights. A different caller (`bob`) hashes to a different `request_id` and sees only its own rights refusal. | EXECUTED, [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2 cases 2 and 3. |
| Resending a keyed `write` whose `if_vid` is now stale because the first send advanced the file's version returns the stored answer (`[vfs.replayed]`) in 1 `SELECT`. | EXECUTED, [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2 case 7. |
| Router structural gates (`_gate_params`, path resolution, `_busy_guard`, `_gate_entry` including read-only permission maps, `routed_vids`, `replay_refusal`) run BEFORE storage dispatch: setting a mount read-only refuses a keyed resend with `vfs.read_only` and 0 SQL statements; reopening write permission restores the 1-`SELECT` replay hit even if the caller's grant was revoked. | EXECUTED, [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2 case 4. |
| A refused first send stores nothing and its key runs again cleanly once permissions are granted. | EXECUTED, [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2 case 5. |

## The problem

Once 3A.3 installs `_admit` before storage dispatch, any keyed resend on a verb covered by a policy runs `admits` (stripped of `request_key`) and the host's policies BEFORE `DatabaseStorage._mutate` ever executes `ReplayStore.lookup`. That creates three concrete failures:

1. **No-policy parity breaks.** Installing even a no-op allowing `@policy` causes `admits` to refuse a revoked caller's keyed resend with `permission_denied`/`not_found`, violating both 3A.3's parity invariant and PR #118's pinned contract (`ReplayContract::test_a_key_belongs_to_its_owner`).
2. **False `"nothing was changed"` refusals.** If a policy began denying the path after a keyed `move` or `append` committed (and the reply was lost), the resend returns `vfs.permission_denied.policy` ("so nothing was changed") when the first call committed — defeating the exact ambiguity `request_key` exists to settle.
3. **Duplicate policy side effects and false prompts.** A policy that counts mutations, calls an external rate limiter, or (in 3 Part 2) asks the caller for approval via `require_approval` fires a second time for an already-committed mount — including on the already-committed half of a two-mount partial batch.

At the reference deployment (~50,000 daytime organic writes/day and 100 nightly 10,000-file batches), automatic retries after transient network drops or `vfs.unavailable.in_doubt` commits are normal operating conditions. Prior art (Stripe `Idempotency-Key`, AWS `ClientToken`, IETF `draft-ietf-httpapi-idempotency-key-header-09`, and PR #118 itself; [research/prior-art.md](../2026-11-22-a-policy-judges-each-step/research/prior-art.md) section 3) converges on returning a committed receipt to its verified owner without re-executing the mutation's admission checks.

## Decisions

### 1. `SupportsReplayLookup` exposes a storage's read-only replay lookup beside `SupportsAdmits`

A new runtime-checkable protocol in `src/vfs/storage/protocol.py` (exported from `vfs.storage`, not in `_FAMILY_OPS`, not a routed verb, not in `capabilities()` or `storage_ops`, and not exported from `vfs`):

```python
@runtime_checkable
class SupportsReplayLookup(Protocol):
    async def lookup_replay(
        self, op: Op, *, request_key: str, authority: Authority | None = None, **arguments: Any
    ) -> Outcome | None: ...
```

On `DatabaseStorage` (`src/vfs/storage/backends/database/backend.py`):

- For `op not in KEYED_OPS`: returns `Outcome(ops=(op,), errors=[classified(ErrorKind.invalid, detail=f"lookup_replay checks a keyed verb; {op} is not one")])` with 0 SQL.
- Shares one internal helper `_prepare_keyed(op, request_key, authority, **arguments)` with all 11 keyed storage methods (`write`, `edit`, `mkdir`, `delete`, `restore`, `copy`, `move`, `mkedge`, `rmedge`, `grant`, `revoke`), so the effective `call` dictionary hashed by `fingerprint_of` is guaranteed identical between commit and lookup (including `plain(...)` on `grant`/`revoke`, `targets_of` on `edit`/`delete`/`restore`, and `measured_entries` on `write`).
- For `write`: runs `self._replays.refusal` first; then `measured_entries` and `write_prelude` (3A.1 decision 2). If `write_prelude` refuses (bodiless entry or invalid append), `lookup_replay` returns `None` rather than a refusal — a prelude refusal never committed, and letting `_admit` proceed to `admits` returns the exact prelude refusal with 0 SQL and 0 policy calls.
- Runs `self._host.ensure_ready()` (returning the schema/availability refusal as `ANSWERS[op]` if not ready), calls `self._replays.prepare(...)`, and on a `KeyedCall` awaits `self._replays.lookup(keyed)` in one read-only session (`op_execution_options(profile, writer=False)`):
  - **Hit:** returns the kept answer (`ANSWERS[op]` with `vfs.replayed` appended).
  - **Replay refusal** (changed arguments under a live key -> `vfs.invalid`; damaged pages -> `vfs.internal`; `refusal` -> `vfs.unsupported`/`vfs.invalid`): returns that refusal (`ANSWERS[op]`).
  - **Miss:** returns `None`. Takes no lock, opens no writer session, writes no claim.
- Unexpected or missing keyword arguments raise `TypeError`, matching `admits` (3A.1 decision 6).

`RecorderStorage` (`tests/support/base_doubles.py`) implements `lookup_replay`, recording `("lookup_replay", {"op": op, "request_key": request_key, **kwargs})` and returning `None` by default (configurable with a stored `Outcome` for tests).

### 2. `replay_lookup` in `src/vfs/mounts.py` mediates the kernel's call

```python
async def replay_lookup(
    mount: Mount, op: Op, who: Authority, request_key: str, arguments: Mapping[str, Any]
) -> Outcome | None: ...
```

- If `isinstance(mount.storage, SupportsReplayLookup)`: strips `request_key` from `arguments` (passing it as the explicit keyword), awaits `mount.storage.lookup_replay(op, request_key=request_key, authority=who, **args)`, catches `TransportError` -> `refused(op, classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")).with_mount(mount.path)`, and rebases any non-`None` answer via `answer.with_mount(mount.path)`. Returns `None` on miss.
- If a storage declares `replay: keyed` without implementing `SupportsReplayLookup` (a custom third-party storage): returns `None` so `_admit` falls through to `admits`, policies, and dispatch (where the storage still enforces its own idempotency). All three shipped database storages and `RecorderStorage` implement `SupportsReplayLookup`.

### 3. `_admit` checks stored replays before rights proofs and policies, reusing Choice 19's narrowing

Inside `AsyncVirtualFileSystem._admit` (3A.3 decision 8, step 6):

- **Fast path (zero cost):** when `call.get("request_key") is None`, step 6 is skipped completely — 0 awaits, 0 statements. (Step 6 also runs AFTER step 4's policy-coverage check and step 5's system-authority exemption, so keyless calls, unguarded verbs, and system-authority calls pay nothing.)
- **Keyed path (`request_key is not None` and at least one policy covers `op` and caller is non-system):**
  1. Run `replay_lookup(slot.mount, op, who, request_key, slot.arguments)` concurrently across all slots of `plan` via `gather_settled`.
  2. Partition slots into `settled: list[tuple[int, A]]` (every slot where `replay_lookup` returned a non-`None` `Outcome`, validated via `as_answer(..., answer)`) and `missed: list[tuple[int, _PlanSlot]]` (slots returning `None`).
  3. If `missed` is empty (every mount hit or returned a replay refusal): return `_Admitted(refusal=answer.merge([r for _, r in settled], op=op))` immediately. Zero `admits` proofs, zero policies asked, zero dispatches.
  4. If `missed` is non-empty: proceed to step 7 (`admits` rights proofs) on **`missed` slots ONLY**, recording any proof refusals in `proof_refusals`.
     - If no slot remains after `admits`: return `_Admitted(refusal=answer.merge(ordered_settled_and_proof_refusals, op=op))` in exact plan order. Zero policies asked, zero dispatches.
     - Otherwise, if `settled` or `proof_refusals` is non-empty, narrow `call` to the remaining admitted miss mounts via 3A.3 decision 9's `narrow(...)` helper, so policies see ONLY the uncommitted, rights-admitted part of the call.
  5. Ask policies over the step (decision 8 step 9):
     - If policies **allow**: return `_Admitted(kept=admitted_missed, proof_refusals=ordered_settled_and_proof_refusals)` — the route dispatches ONLY `admitted_missed`, reassembles dispatched answers beside `settled` receipts and `proof_refusals` in original plan order `0..len(plan)-1`, and merges via `answer.merge(slots, op=op)`.
     - If policies **deny**: dispatch **0** mounts; return `_Admitted(refusal=answer.merge([policy_refusal, *ordered_settled_and_proof_refusals], op=op))`. For a two-mount batch where mount 1 had already committed and mount 2 was denied on retry, mount 1's stored `Rows` + `vfs.replayed` receipt is still returned beside mount 2's `vfs.permission_denied.policy` refusal — accurately reporting that mount 1 committed earlier while mount 2 did not land.

### 4. Router structural gates remain ahead of replay lookup, and concurrent sends stay safe

- Router structural gates (`_gate_params`, path resolution, `_busy_guard`, `_gate_entry` including read-only permission maps, `routed_vids`, `replay_refusal`) continue to run before `_admit`, matching `dev@4cfbc4a` ([probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2 case 4).
- **Concurrent in-flight race:** if Send 1 is still committing when Send 2 calls `lookup_replay`, Send 2 sees a miss, runs `admits` and policies, and dispatches to storage, where PR #118's `lookup`/`claim` arbitrates cleanly (returning Send 1's kept answer if Send 1 committed, or retryable `conflict` if Send 1 is still running). No change can ever apply twice. If a policy denies Send 2 while Send 1 commits concurrently, a subsequent Send 3 hits `lookup_replay` and recovers Send 1's committed receipt.
- **Security boundary preserved:** `request_id` includes `(actor, sorted subjects, sorted scopes, narrowing)` and `request_key`, and `fingerprint` binds all effective arguments; another caller or a caller with different scopes never hits a stored receipt; kept answers carry only metadata (`Change`/`EdgeChange`/`Grants`), never file bodies (PR #118, `tests/support/replay_contract.py:353-387`).

### 5. `Step` classes and `SupportsAdmits.admits` remain unchanged

Neither 3A.1 (`SupportsAdmits.admits` without `request_key`) nor 3A.2 (step classes without `request_key`) changes. Keeping replay lookup on its own read-only protocol preserves clean separation between rights judgement, step canonicalization, and idempotency receipts.

## Cost

Costed against `AGENTS.md`'s reference deployment:

| Call shape | Awaits added | SQL statements added | Notes |
|---|---|---|---|
| Any keyless call, read, `exec`, `chmod`, `destroy`, `set_posture`, membership verb, system-authority call, or unguarded verb | 0 | 0 | Step 6 skipped entirely |
| Guarded keyed **hit** (resend of committed call) | 1 per mount | 1 PK `SELECT` per mount | Replaces `admits` (4+ `SELECT`s), policy execution, and dispatch — strictly faster than 3A.3 alone |
| Guarded keyed **miss** (first send of a keyed call on a verb with a covering policy) | 1 per mount | 1 PK `SELECT` per mount | No lock; `op_execution_options(writer=False)`. At 50,000 keyed daytime writes/day, +50,000 PK lookups/day (~2/sec at peak). Nightly 10,000-file batches run as `Authority.system()` (0 added), or as a named service add 100 PK lookups/night. |

**Digest doubling on a guarded miss (honest profile).** On a guarded keyed miss, `fingerprint_of` runs once in `lookup_replay` and once in the storage verb's `_keyed` (`offload_pool()`, off the event loop). For single-file writes this is sub-millisecond; for a 10,000-entry batch run as a named service under a `Mutation` policy it adds one extra ~35 ms off-loop hash hop (~3.5 s total across 100 nightly batches). Future direction if ever measurable: pass a verified `KeyedCall` token or cache the digest per `(op, id(call))` inside the request without changing `SupportsReplayLookup`.

**Per lock:** 0 locks taken (`lookup_replay` is an unfenced read). **Per index visit and per corpus:** 0.

## Left as it is

- `ReplayStore` schema, tables (`vfs_replays`, `vfs_replay_pages`), retention reclaim, claim lock timeout, and codec (`src/vfs/storage/backends/database/replays.py`).
- Router structural gate ordering (`_gate_params`, `_gate_entry`, `replay_refusal` stay before `_admit`).
- `SupportsAdmits.admits` and `src/vfs/steps.py` (neither takes `request_key`).
- Keyed calls with no covering policy (unchanged: dispatch directly to storage's `lookup`).

## Tests

Every test is written before the implementation and asserts counts and states (never elapsed time).

`tests/support/replay_contract.py` (runs on SQLite, `InMemoryStorage`, and Postgres in CI):

- `test_lookup_replay_matches_verb_on_hit_miss_mismatch_and_revoke`: for a keyed `write`, `move`, and `grant`: before first send `lookup_replay` returns `None` (1 `SELECT`, 0 writes); after first commit `lookup_replay` returns the kept answer with `[vfs.replayed]` in 1 `SELECT`, equal to the verb's replay; after the caller's grant is revoked under posture `none`, `lookup_replay` still returns the kept answer in 1 `SELECT`; with changed arguments under the live key, `lookup_replay` returns `vfs.invalid` in 1 `SELECT`; for another caller (`bob`), `lookup_replay` returns `None`; for a non-keyed op (`chmod` or `read`), `lookup_replay` returns `Outcome` with `ErrorKind.invalid` and 0 SQL.

`tests/storage/test_protocol.py::test_the_database_storages_answer_lookup_replay`: `SQLiteStorage`, `PostgresStorage`, and `InMemoryStorage` satisfy `SupportsReplayLookup`; `lookup_replay` is not in `storage_ops(...)` or `capabilities()`.

`tests/base/test_policies.py`:

- `test_a_keyed_resend_hits_before_policy_and_proof_after_policy_tightens`: Alice commits keyed `move("/contracts/a.md", "/contracts/b.md", request_key="k1")`; host adds denying `@policy` on `MoveStep`; Alice resends with `"k1"` -> `success is True`, equal rows + `[vfs.replayed]`, policy called **0** times, `admits` called **0** times, 1 `SELECT` on SQLite.
- `test_a_keyed_resend_hits_before_policy_and_proof_after_grant_revoked`: Alice commits keyed `move` under `/team` (`posture="none"`, granted `read_write`); host installs an allowing `Mutation` policy and revokes Alice's grant; Alice resends with `"k1"` -> `success is True`, `[vfs.replayed]`, policy called **0** times, `admits` called **0** times (preserving PR #118 parity!).
- `test_a_keyed_resend_with_changed_args_refuses_before_policy`: Alice commits keyed `write` under `"k1"`; resends `"k1"` with different content under a `Mutation` policy -> `vfs.invalid` ("request_key was sent before with other arguments..."), policy called **0** times, `admits` called **0** times.
- `test_a_refused_keyed_first_send_is_judged_again_on_resend`: first keyed `write` denied by a policy stores nothing; policy removed; resend with same key runs and commits (no `vfs.replayed`).
- `test_a_keyed_two_mount_partial_commit_replays_committed_mount_and_judges_missed_mount`: two separate SQLite mounts `/a` and `/b`; keyed `write([/a/1, /b/1], request_key="k-partial")` succeeds on `/a` and fails on `/b` (injected failure or temporary rights denial); on resend with `"k-partial"` under a recording `Mutation` policy:
  - Allowing policy: `/a` hits replay (0 writes on `/a`), policy is called **1** time with a narrowed step whose `paths == (Path("/b/1"),)`, `/b` commits once, merged answer carries both rows in plan order with `[vfs.replayed]` sourced at `/a`.
  - Denying policy: `/a` hits replay, policy denies narrowed `/b/1`, 0 writes on `/b`, merged answer carries `/a`'s replayed row + `[vfs.replayed]` AND `/b/1`'s `vfs.permission_denied.policy` refusal.
- `test_a_keyless_call_never_calls_lookup_replay`: spy on `lookup_replay` counts **0** on keyless `write` under a `Mutation` policy, and **0** on keyed `write` when no policy covers `WriteStep` or when caller is `Authority.system()`.
- `test_a_read_only_mount_still_refuses_before_replay_lookup`: keyed `write` committed on `/b`, then `update_mount("/b", permissions="read")` under a `Mutation` policy -> `vfs.read_only`, 0 `lookup_replay` calls, 0 policy calls.
- `test_a_keyed_write_prelude_refusal_reaches_no_policy`: keyed `write` with bodiless entry or invalid append under a `Mutation` policy -> `vfs.invalid`, 0 policy calls, 0 SQL.

## Scope

One pull request on `dev`, stacked immediately after 3A.3.

In:
- `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`: `SupportsReplayLookup`.
- `src/vfs/storage/backends/database/backend.py`: `_prepare_keyed` shared across the 11 keyed methods and `DatabaseStorage.lookup_replay`.
- `src/vfs/mounts.py`: `replay_lookup`.
- `src/vfs/base.py`: step 6 of `_admit` (parallel `replay_lookup`, settled-slot partitioning, narrowing miss mounts, plan-order merge with settled receipts).
- `tests/support/base_doubles.py`: `RecorderStorage.lookup_replay`.
- `tests/support/replay_contract.py`, `tests/storage/test_protocol.py`, `tests/base/test_policies.py`.
- Docstrings on `SupportsReplayLookup`, `DatabaseStorage.lookup_replay`, and `AsyncVirtualFileSystem` ("Sending a call twice").

Local gate before push: `uv run pytest tests/storage/database/test_replays.py tests/storage/test_protocol.py tests/base/test_policies.py tests/lint -q`, `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`, `uv run ty check src/ tests/`. CI Postgres legs run `ReplayContract`.

Out: everything in 3A.1, 3A.2, 3A.3; changing `ReplayStore` tables/codec/reclaim; passing a pre-hashed `KeyedCall` from `lookup_replay` into storage dispatch (future optimization).

## What the docs must say

- `AsyncVirtualFileSystem` class docstring ("Sending a call twice", `src/vfs/base.py:291-303`): add one sentence stating that a keyed resend whose storage already holds the committed answer returns that kept answer before rights proofs and policies run, so a policy added or a grant revoked after commit does not withdraw the receipt of a change that already landed, while a router permission map (`read_only`) still runs first.
- `SupportsReplayLookup` and `DatabaseStorage.lookup_replay` docstrings: read-only, lock-free lookup of a kept answer for one of `KEYED_OPS`; returns the kept answer or replay refusal on match, `None` on miss, never writes or claims.
- `documentation/reference/python-api/policies.md` (added by 3A.3): one note under "When a Policy Is Asked" stating that a resend of an already-committed keyed call returns its stored receipt without asking policies again.

## Earlier decisions this reverses

- **The 2026-12-06 draft of this file:** was an open problem statement written before PR #118 was built, leaving four options undecided. Now resolved decisively on option 1 (lookup before `_admit`), grounded in PR #118's live storage contract (`tests/support/replay_contract.py:368-380`), [probes/output.md](../2026-11-22-a-policy-judges-each-step/probes/output.md) section 2, and [research/prior-art.md](../2026-11-22-a-policy-judges-each-step/research/prior-art.md) section 3.

## Not checked

- Postgres was not run locally; `ReplayContract` runs on the Postgres legs in CI.
- `lookup_replay` was designed by reading `backend.py` and `replays.py` and probing live `DatabaseStorage` replay order, not yet compiled or executed in code.

## Choices to confirm

1. **Order of stored replay lookup vs rights proofs and policies.** Taken: lookup stored replay first (per mount, inside `_admit` before `admits` and policies). Preserves PR #118's live contract (`test_a_key_belongs_to_its_owner`), preserves no-policy parity, and prevents counting/approval policies from firing twice on network retries of committed work. The alternative (judge first + add a `"may have landed"` datum on keyed refusals) breaks no-policy parity under an allowing policy and prevents callers from recovering lost receipts of `append`/`move`.
2. **Third-party `replay: keyed` storage that does not implement `SupportsReplayLookup`.** Taken: fall through to `_admit` (safe and additive; storage still deduplicates at dispatch), while all three built-in `DatabaseStorage`s and `RecorderStorage` implement `SupportsReplayLookup`. The stricter alternative refuses `unsupported`, matching `SupportsAdmits` for grant-keeping storages.
3. **Multi-mount partial commit when policies deny the uncommitted mount on resend.** Taken: return the committed mount's replayed receipt alongside the uncommitted mount's `vfs.permission_denied.policy` refusal, because the committed mount already changed state and hiding its receipt would falsely report that nothing changed.

## One line

A keyed call sent again on a verb covered by a policy checks each mount's `SupportsReplayLookup.lookup_replay` before `_admit` proves rights or asks policies, returning committed mounts' stored receipts unjudged and narrowing rights proofs and policy evaluation to uncommitted mounts only.
