# Code review of commit `b401429`: keyed replay lookup before rights proofs and policies

Independent adversarial review of commit `b401429` against [spec.md](../spec.md) and the repository standards in `AGENTS.md` and `context/standards/how-we-code.md`.

## Scope

Commit `b401429` ("Check stored replays before rights proofs and policies in `_admit`") touches 11 files (+846 / -49 lines): `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`, `src/vfs/storage/backends/database/backend.py`, `src/vfs/mounts.py`, `src/vfs/base.py`, `documentation/reference/python-api/policies.md`, `tests/support/base_doubles.py`, `tests/support/replay_contract.py`, `tests/storage/test_protocol.py`, `tests/storage/database/test_replays.py`, and `tests/base/test_policies.py`. It implements `SupportsReplayLookup`, shares `_KEYED_CALLS` / `_prepare_keyed` across all 11 keyed `DatabaseStorage` verbs and `DatabaseStorage.lookup_replay`, adds `replay_lookup` in `src/vfs/mounts.py`, wires step 6 into `AsyncVirtualFileSystem._admit`, and updates docstrings and docs. Nothing outside the spec's `In` scope was changed (`ReplayStore` schema/codec/reclaim, `SupportsAdmits.admits`, `src/vfs/steps.py`, and router structural gate ordering remain untouched).

## Acceptance criteria against evidence

| Spec requirement / test pin | Evidence | Status |
|---|---|---|
| `SupportsReplayLookup` protocol in `src/vfs/storage/protocol.py`, exported from `vfs.storage` only, absent from `vfs.__all__`, `storage_ops`, and `capabilities()` | `tests/storage/test_protocol.py::test_the_database_storages_answer_lookup_replay` passes for `SQLiteStorage`, `PostgresStorage`, and `InMemoryStorage` | Pass |
| `DatabaseStorage._prepare_keyed` / `_KEYED_CALLS` shared across all 11 `KEYED_OPS` and `lookup_replay`, guaranteeing identical fingerprints | Verified by reading `backend.py:152-235, 878-1305, 1390-1424` and live adversarial probe across all 11 verbs (`write`, `edit`, `mkdir`, `delete`, `restore`, `copy`, `move`, `mkedge`, `rmedge`, `grant`, `revoke`) plus cross-form equivalences (`path=` vs `paths=`, `src`/`dest` vs batch, `StrEnum` vs `str`, default vs explicit `provenance`) | Pass |
| `lookup_replay` on non-keyed ops returns `Outcome` with `ErrorKind.invalid` and 0 SQL; wrong/missing kwargs raise `TypeError` | `ReplayContract::test_lookup_replay_matches_verb_on_hit_miss_mismatch_and_revoke` plus adversarial probe over all 15 ops in `ALL_OPS - KEYED_OPS` and all 11 `KEYED_OPS` | Pass |
| `lookup_replay` on `write`: `self._replays.refusal` first, then `write_prelude` returning `None` with 0 SQL on prelude refusal, then `measured_entries` + `ensure_ready` + 1 read-only `SELECT` | `backend.py:1408-1424`, `ReplayContract`, `test_lookup_replay_refuses_not_ready_and_db_failure`, and adversarial probe across all 5 `write_prelude` refusal branches (bodiless, multi-entry append, directory append, executable append, `ABSENT` append) | Pass |
| `mounts.replay_lookup` strips `request_key`, catches `TransportError` -> `backend_unavailable` rebased to `mount.path`, rebases answers via `with_mount`, and returns `None` for storages without `SupportsReplayLookup` | `mounts.py:437-458`, `test_replay_lookup_transport_error_and_fallback_storage`, and adversarial probe verifying sub-mount `/sub` rebasing on both `Rows` and `Grants` hits, refusals, and `TransportError` | Pass |
| `_admit` step 6: zero-cost skip on keyless/unguarded/system calls; parallel `replay_lookup`; settled-slot partitioning; narrowing miss mounts; plan-order merge with settled receipts on allow, `admits` refusal, and policy denial | `base.py:2355-2409`, 8 new tests in `tests/base/test_policies.py`, and adversarial probes covering both 2-mount orderings (`/a` hit + `/b` miss and `/a` miss + `/b` hit), 3-mount mixed combinations, damaged pages, expired replays, scope/OBO isolation, and concurrent `replay:after-claim` races | Pass |
| Router structural gates (`read_only`, `replay_refusal`, `_gate_params`) still run ahead of `lookup_replay` | `test_a_read_only_mount_still_refuses_before_replay_lookup` and adversarial probe with `replay_hours=0` under a policy | Pass |
| Docs & docstrings (`AsyncVirtualFileSystem`, `SupportsReplayLookup`, `DatabaseStorage.lookup_replay`, `documentation/reference/python-api/policies.md`) | Verified exact wording in diff; `scripts/docs.sh export` succeeded cleanly (113 names, 753 members) | Pass |
| 100% line coverage on new/modified `src/` lines; `ruff check`, `ruff format --check`, `ty check`, and `tests/lint` at zero | Verified: 116 executed / 0 missed lines across all 5 modified `src/` files; `ruff check`, `ruff format --check`, `ty check`, and `tests/lint` (55 passed) all green | Pass |

## Findings, most severe first

### Low

- **Unpinned mutants in `tests/base/test_policies.py` for `_combine_answers` and `prior` slot sorting (`src/vfs/base.py:308-310, 2374, 2394`).** No test in `tests/base/test_policies.py` exercises a routed keyed `grant` or `revoke` (`Grants` answer, where `Grants.merge` raises `TypeError`) under a policy, so replacing `_combine_answers(op, answer, ...)` at `base.py:2374` with `answer.merge(...)` survives the policy test suite. Likewise, `test_a_keyed_two_mount_partial_commit_replays_committed_mount_and_judges_missed_mount` only tests slot 0 (`/a`) settled + slot 1 (`/b`) missed, where `[*settled, *proof_refusals]` is already in index order, so dropping `sorted(..., key=lambda item: item[0])` at `base.py:2394` also survives the suite. Both paths were verified correct via live adversarial probes, and adding one routed keyed `grant` resend + changed-args test and one reverse-order (`/a` miss + `/b` hit) multi-mount test would kill both mutants.
- **`bad_append` in `test_a_keyed_write_prelude_refusal_reaches_no_policy` (`tests/base/test_policies.py:1227-1236`) is intercepted by `_gate_params`, not `lookup_replay`.** Passing `entries=[a, b], append=True` to `fs.write(...)` is refused in `AsyncVirtualFileSystem.write` by `VALUE_RULES["write"]` (`OnlyWith("append", True, "entries", None, ...)`) before `_route_entry_batch` or `_admit` runs. The `bodiless` check right above it genuinely pins `lookup_replay`'s `write_prelude` short-circuit (and `ReplayContract` also pins bodiless directly), while the four invalid-append branches of `write_prelude` are not pinned directly on `storage.lookup_replay("write", ...)` in `ReplayContract`. Our adversarial probe confirmed all four return `None` with 0 SQL.

### Note

- **Defensive `plan` guard symmetry in `_admit` (`src/vfs/base.py:2358, 2373` vs `:2395`).** Line 2395 guards `if plan and not kept:`, whereas line 2358 checks `if isinstance(request_key, str):` and line 2373 exits on `if not missed:`. Today all 11 keyed verbs pass a non-empty `plan` (returning early on empty batches before `_admit`), so empty `plan` with a string `request_key` is unreachable through the public surface; guarding `if plan and isinstance(request_key, str):` would keep step 6 invariant-safe if `_admit` is ever called with an empty plan and a `request_key`.

## Lenses

### Contract

All 11 `KEYED_OPS` canonicalize identically between storage mutation (`_prepare_keyed`) and `lookup_replay` through the single `_KEYED_CALLS` dispatch table, including `targets_of(path, paths)` on `edit`/`delete`/`restore`, `plain(...)` on `grant`/`revoke`, default `provenance="system"` on `mkedge`, and `measured_entries` on `write`. `SupportsReplayLookup` stays strictly outside `capabilities()`, `storage_ops`, and `vfs.__all__`. `as_answer` enforces typed answer fidelity on every settled slot, `_combine_answers` protects unmergeable single-mount `Grants` answers, and `replay_lookup` rebases both kept answers and `TransportError` refusals via `with_mount(mount.path)`.

### Scale

Zero awaits and zero SQL statements are added on keyless calls, reads, non-keyed mutations, system-authority calls, and unguarded verbs. On a guarded keyed hit, 1 PK `SELECT` (`op_execution_options(profile, writer=False)`, 0 locks) replaces `admits`, policy execution, and dispatch. On a guarded keyed miss, 1 unfenced PK `SELECT` per mount is added with zero locks, matching the spec's cost profile. No statement grows with batch size; `measured_entries` and `fingerprint_of` remain offloaded through `offload_pool()`.

### Tests

All 10 test pins named in the spec plus 2 additional edge-case tests (`test_lookup_replay_refuses_not_ready_and_db_failure` and `test_replay_lookup_transport_error_and_fallback_storage`) are present and assert concrete states and SQL statement counts with zero clock assertions and zero database mocks. Every new/modified line in `src/` has 100% line coverage (116 executed, 0 missed). Two mutant-pinning gaps (routed `Grants` replay and reverse-order multi-mount partial commit) and direct `ReplayContract` pins for invalid-append preludes are noted under Findings.

### Ownership

Layer map: `vfs.base` (rung 17) imports `replay_lookup` from `vfs.mounts` (rung 14); `vfs.mounts` (rung 14) imports `SupportsReplayLookup` from `vfs.storage` (rung 8); `vfs.storage.backends.database.backend` (rung 11) imports `KEYED_OPS` from `vfs.ops` (rung 1) and `ANSWERS` from `vfs.results` (rung 5); `vfs.storage.__init__` re-exports from `vfs.storage.protocol` (same unit); ladder unchanged.

Size: `src/vfs/base.py` 3,707 to 3,732; `src/vfs/mounts.py` 661 to 686; `src/vfs/storage/protocol.py` 928 to 950; `src/vfs/storage/backends/database/backend.py` 1,673 to 1,839; allowlist unchanged.

Every concern sits in its owning module: protocol in `storage/protocol.py`, mount mediation and rebasing in `mounts.py`, admission orchestration in `base.py`, and key preparation plus read-only lookup in `storage/backends/database/backend.py`.

### Adversarial

Seven live adversarial probes executed against real SQLite / `InMemoryStorage` mounts verified: (1) commit-vs-`lookup_replay` parity and routed resend under a blanket denying `Mutation` policy + grant revocation across all 11 keyed verbs (including `if_vid`/`if_absent`/`append`/`parents`, `path=` vs `paths=`, single vs batch `move`/`copy`/`mkedge`/`rmedge`, default vs explicit `provenance`, `StrEnum` vs `str`, and changed-args refusal in 1 `SELECT` with 0 policy and 0 `admits` calls); (2) multi-mount partial commits in both `/a` hit + `/b` miss and `/a` miss + `/b` hit orderings across `move` (with `if_vids`), `copy`, `edit`, and `mkedge`, plus both-hit and 3-mount mixed hit + `admits`-refusal + policy allow/deny; (3) corrupted `vfs_replay_pages` (`vfs.internal` before policy), expired replays (fall through to policy), scope and `on_behalf_of` isolation, `replay_hours=0`, and sub-mount `/sub` `Grants` rebasing and `TransportError` rebasing; (4) all 15 non-keyed ops returning `vfs.invalid` with 0 SQL, strict `TypeError` on unknown/missing kwargs across all 11 `KEYED_OPS`, all 5 `write_prelude` refusals returning `None` with 0 SQL, and invalid key formats returning `vfs.invalid` with 0 SQL; (5) concurrent in-flight race paused at `replay:after-claim` where Send 2 arbitrates safely in storage and Send 3 hits `lookup_replay` under a denying policy; (6) zero `lookup_replay` calls on reads, `chmod`, keyless calls, and `Authority.system()`; (7) `default_authority`, cross-form `write` (`path=` -> `entries=`), and `Session` keyed resend under denying policies. All 7 probes passed with zero defects found.

## Security

Caller isolation is preserved intact: `request_id_of` hashes `(actor, sorted subjects, sorted scopes, narrowing, request_key)`, so another caller (`bob`), a caller with narrower/different scopes, or an `on_behalf_of` actor hashes to a distinct `request_id` and never sees another caller's kept receipt. Anonymous callers and malformed request keys are refused before any SQL runs (`_gate_params` on the router, `ReplayStore.refusal` directly on `lookup_replay`). Kept answers contain only metadata rows (`Change`, `EdgeChange`, `Grants`), never file bodies. Router structural gates (`permissions="read"`, `deny_ops`, `replay_refusal`) continue to run ahead of `lookup_replay`, and policy re-entry (`ctx.consulting`) still refuses non-system callers before `lookup_replay`.

## Standards checks

- `uv run ruff check src/ tests/`: 0 errors.
- `uv run ruff format --check src/ tests/`: 425 files already formatted.
- `uv run ty check src/ tests/`: 0 errors.
- `uv run pytest tests/lint -q`: 55 passed.
- Targeted suites (`tests/storage/database/test_replays.py`, `tests/storage/test_protocol.py`, `tests/base/test_policies.py`, and `ReplayContract` conformance): all passed, 100% line coverage across all 116 new/modified executable lines in `src/`.
- `scripts/docs.sh export`: passed (`113 names, 753 members`); `bun install --frozen-lockfile` in `scripts/docs.sh check` could not run locally due to VM `bun` v1.2.14 vs lockfileVersion 2 and will be verified by CI's `Docs site` workflow.
- No document citations in `src/`, no `Rows[Any]` or answer casts, no database mocks, no wall-clock assertions.

## Disposition

All items addressed in the follow-up polish commit: added routed keyed `grant` replay hit/changed-args and reverse-order (`/a` miss + `/b` hit) multi-mount partial-commit tests in `tests/base/test_policies.py` to kill both mutants, added direct invalid-append prelude pins on `lookup_replay` in `tests/support/replay_contract.py`, and added the defensive `if plan and isinstance(request_key, str):` guard in `src/vfs/base.py`.

## Verdict

Lands. Commit `b401429` cleanly satisfies every requirement, invariant, cost bound, and security boundary in [spec.md](../spec.md) with 100% coverage of all new and modified source lines, zero lint/type/shape violations, and all seven adversarial probes passing.
