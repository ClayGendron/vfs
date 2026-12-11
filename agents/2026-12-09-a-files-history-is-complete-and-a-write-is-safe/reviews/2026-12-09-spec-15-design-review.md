# Spec 15 Design Review Report

Audit of `15-sliced-trash-retention-and-automatic-emptying.md` against the live codebase (`src/vfs/` and `tests/`).

## Blocking Issues & Required Amendments

1. **`self._replays.reclaim` opens 2 extra transactions on every successful `destroy("/.vfs/trash")`:** `ReplayStore.reclaim` (`replays.py:426-454`) runs on any tuned host (`if not outcome.success or not self._host.tuned: return outcome`), opening 2 writer transactions without `vfs_lock` and executing 2 `DELETE FROM vfs_replay*` statements even when empty. `TestRetentionSlices` must distinguish retention-slice transactions (which begin with `vfs_lock`) from the 2 downstream replay-reclaim transactions, and count entry/body/version deletes separately from replay deletes.
2. **Index lease loss (`lost.is_set()`) during `rebuild()`'s retention step:** When `lost.is_set()` triggers before or during retention in `rebuild()`, skip `self._replays.reclaim` and return `Maintenance(..., retention=None, errors=[*existing_errors, *lease_lost_result().errors])` (`success=False`). Capture `orphans_reclaimed = len(outcome.errors)` before calling `self._replays.reclaim` so replay warnings never inflate `orphans_reclaimed`.
3. **`op` label during `rebuild()` replay reclaim (`test_indexing.py:203-244`):** Add `op: str = "destroy"` to `ReplayStore.reclaim` and pass `op="rebuild"` from `rebuild()`'s retention callback so `test_the_full_pass_answers_as_rebuild` sees `labels == {"rebuild"}`.
4. **SQLite `EXPLAIN QUERY PLAN` for first orphan windows (`after is None`):** SQLite 3.53 plans `SELECT [DISTINCT] entry_id FROM <table> ORDER BY entry_id LIMIT 101` as `SCAN <table> USING COVERING INDEX sqlite_autoindex_...`. Assert zero table scans (no `SCAN` line without `USING COVERING INDEX`), zero `USE TEMP B-TREE`, and `SEARCH ... USING [COVERING] INDEX` for all keyed windows (`after is not None`), roots, entries read, age probe, and guarded deletes.
5. **Existing direct callers of `destroy_rows`:** `tests/storage/database/test_coherence.py:436` and `:644` pass `trash_days=90` to `destroy_rows`; update both when removing `trash_days` and the head branch from `destroy_rows`.
6. **Pre-existing gap in `test_atomicity.py`:** `METHOD_ATOMICITY` includes `"accept_body": "whole_batch"` without a matching entry in `SCENARIOS`; add an `"accept_body"` scenario alongside updating `"destroy"` to `"resumable"` and `destroy("/.vfs/trash")`.

## Implementation Guards

- Short-circuit `destroy_expired_roots` on empty `roots` before calling `_purge` (avoids spurious `WHERE 1 != 1` statement).
- Sort `roots` before `_observe_destroyed` by `(root["path"], root["deleted_at"])` so `ty check` sees non-Optional `deleted_at`.
- Do not rowcount-check `vfs_version_subjects` deletes (system-authored versions have 0 subject rows).
- Clamp `fence = earliest if instant - earliest < ORPHAN_AGE_FENCE else instant - ORPHAN_AGE_FENCE`.
- Import `datetime` at runtime (not under `TYPE_CHECKING`) in `src/vfs/results/maintenance.py` so Pydantic resolves `RetentionReport.ran_at: datetime`; add `RetentionReport` to `_validated_items`, `vfs.results.__all__`, `vfs.__init__.__all__`, `test_maintenance.py`, `test_replays.py` (`_ROWLESS_RULES`), and `documentation/reference/python-api/{index,results}.md`.
- Update `AsyncVirtualFileSystem.destroy` (`base.py:1356`), `delete` (`base.py:1245-1255`), `SupportsRebuild` (`protocol.py:830-855`), and `backend.py:179-180` docstrings.
