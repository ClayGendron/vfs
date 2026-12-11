# Adversarial code review: Spec 11 (`a8919f40`)

Reviewed on 2026-12-09 against commit `a8919f40` on branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Needs fixes (0 High, 2 Medium, 3 Low). Core production changes (`src/vfs/models/edge.py`, `src/vfs/base.py:272`), documentation, and `scripts/docs.sh check` passed cleanly; two test-pin gaps remain.

## Findings

### Medium

1. **Multi-mount replay test weakens Send 2 assertions and uses `.verbs()` instead of `counted()` on Send 3 (`tests/base/test_dispatch.py:2548-2564`).**
   - Send 2 does not pin exact row equality between mount 1's row in `second.rows` and `first.rows[0]`, `version == 1` on both mounts, zero mutations on `mount_a` during Send 2, or zero `replays`/`replay_pages` rows on `mount_b` after Send 1's rollback.
   - Send 3 uses `stmts.verbs() == ["SELECT"]` rather than `counted(stmts) == ["SELECT"]` (`tests/support/replay_contract.py:159-161`), which filters Postgres driver `SET` statements.
   - Fix: Strengthen Send 2/3 assertions and use `counted(...)` for the statement verb check.

2. **Missing Spec 11 tests for finite SQLite/JSON round-trip and `model_copy(update=...)` bypass (`tests/storage/database/test_edges.py`, `tests/base/test_dispatch.py`).**
   - Add `edge.model_copy(update=...)` to `test_non_finite_edge_values_are_refused_before_dispatch` and add a finite `weight`/`distance` round-trip test (including `1.7976931348623157e308` and `5e-324`) across `mkedge`, SQLite `traverse`, and JSON serialization in `tests/storage/database/test_edges.py`.

### Low

3. Direct `DatabaseStorage.mkedge`/`rmedge` accept bypassed `Edge.model_construct` per the storage-seam contract (router `_route_edge_batch` re-validates).
4. `-0.0` vs `+0.0` have distinct replay hex fingerprints; SQLite normalizes `-0.0` to `+0.0` on read while numeric equality holds everywhere.
5. Key-privacy test (`tests/base/test_authority.py`) can assert full `bob_*_keyed.errors == bob_*_plain.errors` equality and also probe altered arguments under the first caller's key.
