# Spec 15: Sliced trash retention, automatic emptying during `rebuild`, and deleted-file derived-row retention

Part of Item 7 ([overview](overview.md), Piece 6); amended after [Spec 15 design review](reviews/2026-12-09-spec-15-design-review.md). Implements:
- [2026-11-25 the trash retention pass reclaims in short slices, one transaction each](../../2026-11-25-the-trash-retention-pass-reclaims-in-short-slices-one-transaction-each/spec.md)
- [2026-11-24 the trash is emptied without being asked](../../2026-11-24-the-trash-is-emptied-without-being-asked/spec.md)
- [2026-11-24 a deleted file keeps only what a restore needs](../../2026-11-24-a-deleted-file-keeps-only-what-a-restore-needs/spec.md) (ruling: keep derived rows — chunks, postings, edges — on deleted files until destroyed so `grep`/`search` scoped to `/.vfs/trash` stays working, and document this explicitly).

## Outcome wanted

1. `destroy("/.vfs/trash")` runs as a loop of short serialized writer transactions, one slice of at most one membership budget (`B`) of expired roots or orphan keys per transaction, so rival topology verbs wait for one slice at most, no statement scans a whole table, and orphaned `vfs_versions` (with `vfs_version_subjects`) leave alongside `vfs_content` and `vfs_blobs`.
2. A pass stopped mid-way by a refusal, engine failure, in-doubt commit, or cancellation preserves committed slices, returns committed rows and warnings beside the failing slice's error (`success=False`, zero rows from an in-doubt slice), skips downstream replay and kernel-store reclaims, and resumes cleanly on the next call.
3. `trash_days` exceeding the representable past clamps the cutoff to `datetime.min` UTC rather than raising `OverflowError`.
4. `rebuild()` runs the sliced trash retention pass (and expired replay reclaim under `op="rebuild"`) automatically under `Authority.system()` after its index and embedding phases succeed, reporting a typed `RetentionReport(destroyed, orphans_reclaimed, ran_at)` on `Maintenance.retention` so deployments can observe when retention last ran and how much it removed without calling `destroy`. `refresh()` does not run retention.
5. Deleted files explicitly retain their body, version rows, and derived rows (chunks, postings, edges) until destroyed, documented on `delete`, `destroy`, and `trash.py`, and pinned by tests.

## Decisions

### 1. New module `src/vfs/storage/backends/database/retention.py`

- Export internal types and helpers (never re-exported from `vfs` or `vfs.storage`):
  - `RetentionPhase = Literal["roots", "content", "blobs", "versions"]`
  - `RETENTION_PHASES: Final[tuple[RetentionPhase, ...]] = ("roots", "content", "blobs", "versions")`
  - `ORPHAN_AGE_FENCE: Final = timedelta(hours=24)`
  - `class RetentionMark(NamedTuple): phase: RetentionPhase; after: str | None = None`
- `retention_cutoff(instant: datetime, trash_days: int) -> datetime`:
  - Normalize `instant` to UTC (`instant.replace(tzinfo=UTC)` if naive, else `instant.astimezone(UTC)`).
  - Compute `earliest = datetime.min.replace(tzinfo=UTC)` and `max_days = (instant - earliest).days`.
  - If `trash_days > max_days`: return `earliest` without constructing `timedelta(days=trash_days)`.
  - Otherwise return `instant - timedelta(days=trash_days)`.
- `reclaim_orphans(session, tables, profile, membership_budget, phase, *, path, fence, after, limit, open_only, gate) -> tuple[Rows[Change], RetentionMark | None]`:
  - Runs `await serialize(session, tables.lock)`, then `gate(session)` if given, then `if open_only and await _posture_below_open(session, tables): return refused("destroy", classified(ErrorKind.permission_denied, path)), None`.
  - Selects key window from the phase's table (`vfs_content`, `vfs_blobs`, or `vfs_versions` with `.distinct()`): `WHERE entry_id > after` (when `after is not None`) `ORDER BY entry_id LIMIT limit + 1`.
  - Look-ahead row: `has_more = len(keys) > limit`; `window = keys[:limit]`; `next_mark = RetentionMark(phase, window[-1]) if has_more else None`.
  - Empty `window` → return empty `Rows[Change](ops=("destroy",)), None` (2 statements: lock + window).
  - Entries read: `SELECT entry_id FROM vfs_entries WHERE entry_id IN (window)` through `membership` (no liveness filter so deleted files' bodies are never orphans). `candidates = [k for k in window if k not in present]`. If empty → return empty rows, `next_mark` (3 statements).
  - Age probe: `SELECT DISTINCT entry_id FROM <table> WHERE entry_id IN (candidates) AND created_at >= fence`. `aged = [k for k in candidates if k not in young]`. Null `created_at` counts as aged; an orphaned file's version rows go together only once none is younger than `fence`. If `aged` is empty → return empty rows, `next_mark` (4 statements).
  - Guarded delete: `DELETE FROM <table> WHERE entry_id IN (aged) AND NOT EXISTS (SELECT 1 FROM vfs_entries WHERE entry_id = <table>.entry_id)`. Rowcount check: `0 <= rc != len(aged)` for `content`/`blobs`, `0 <= rc < len(aged)` for `versions` → raise `StaleSnapshot`.
  - For `versions`: also run the guarded delete on `tables.version_subjects` for `aged` with no rowcount check (system-authored versions write 0 subject rows; 6 statements total, 5 for `content`/`blobs`).
  - Emit one `ErrorKind.internal` warning per `entry_id` in `aged` (`severity=Severity.warning`, `detail=f"destroy reclaimed an orphaned {table.name} row for entry {entry_id}"`, `data={"entry_id": entry_id}`).
- `run_retention(...) -> Rows[Change]`:
  - Caller-agnostic private loop handed `commit`, `tables`, `profile`, `membership_budget`, `trash_days`, `authority`, `gate`, `mint`, `instant`, `path=TRASH_ROOT`, and optional `stop: Callable[[], bool] | None = None`.
  - Computes `cutoff = retention_cutoff(instant, trash_days)` and clamped `fence = earliest if instant - earliest < ORPHAN_AGE_FENCE else instant - ORPHAN_AGE_FENCE` once per pass.
  - Walks `RETENTION_PHASES` (`roots`, `content`, `blobs`, `versions`):
    - `roots`: runs `destroy_expired_roots(..., cutoff=cutoff, limit=membership_budget)` per slice while `has_more` is True.
    - Orphan phases: runs `reclaim_orphans(..., fence=fence, after=mark.after, limit=membership_budget)` per slice while `next_mark is not None`.
    - Between two committed slices (before starting any slice after the first committed slice): if `stop is not None and stop()`, stop early and return committed rows + warnings; otherwise `await seam("retention:after-slice")`. Never fire `retention:after-slice` after the pass's final slice.
    - If a slice returns `not slice_result.success`: stop immediately and return `Rows[Change](ops=("destroy",), rows=committed_rows, errors=[*committed_warnings, *slice_result.errors])` (no rows from the failing/in-doubt slice).
  - Takes no held advisories (caller responsibility).

### 2. Roots slice in `src/vfs/storage/backends/database/trash.py`

- Add `destroy_expired_roots(session, tables, profile, membership_budget, *, path, cutoff, authority, gate, mint, limit) -> tuple[Rows[Change], bool]`:
  - Runs `await serialize(session, tables.lock)`, then `gate(session)` if given, then `open_only and await _posture_below_open(session, tables)`.
  - Selects `select(*snapshot_columns(entry)).where(entry.c.deleted_at < cutoff, tombstoned_roots(entry)).order_by(entry.c.deleted_at).limit(limit + 1)`.
  - `has_more = len(found) > limit`; `roots = list(found[:limit])`.
  - If `not roots`: return `(Rows[Change](ops=("destroy",)), False)` immediately without calling `_purge`.
  - Purges `roots` in one chunk via `_purge(session, tables, profile, membership_budget, scope, still_tombstoned, open_only=open_only)` (whole set per root; if `open_only` rejects any row in the slice, returns refused `permission_denied`, rolling back the slice).
  - Sort `roots` before `_observe_destroyed` by `(root["path"], root["deleted_at"])` so `deleted_at` is non-Optional for `ty check` and order matches `(trash_path, deleted_at)`.
  - Returns `(Rows[Change](ops=("destroy",), rows=rows), has_more)`.
- Remove `_reclaim_orphan_content`, `trash_days`, and the head branch from `destroy_rows` (keeping `_destroy_newest` for `destroy("/.vfs/trash/<path>")` and `invalid` non-trash addresses); update direct callers in `tests/storage/database/test_coherence.py:436,644`.
- Document in `trash.py` module docstring that deleted files retain their body, version rows, and derived rows (chunks, postings, edges) until destroyed so `/.vfs/trash` remains searchable via `grep`/`search`.

### 3. Wiring `DatabaseStorage.destroy`, `ReplayStore.reclaim`, and `METHOD_ATOMICITY`

- `src/vfs/storage/backends/database/replays.py::ReplayStore.reclaim`: add `op: str = "destroy"` parameter (default `"destroy"`), using `ops=(op,)` and `await execute(op, chunk)` so `rebuild()`'s replay reclaim carries `op="rebuild"`.
- `src/vfs/storage/backends/database/backend.py::DatabaseStorage.destroy`:
  - For `path != TRASH_ROOT`: unchanged (`_execute_topology("destroy", ...)` -> `destroy_rows`).
  - For `path == TRASH_ROOT`:
    - Build `commit = lambda fn: self._mutate("destroy", fenced(fn, self._host), topology_execution_options(self._host.profile), Rows[Change])`.
    - Run `outcome = await run_retention(...)`.
    - Take held advisories once on the final answer: `outcome = self._host.take_advisories(outcome)`.
    - Run `self._replays.reclaim(outcome, ...)` (runs only when `outcome.success` is True).
- `src/vfs/storage/protocol.py`:
  - Change `METHOD_ATOMICITY["destroy"]` from `"whole_batch"` to `"resumable"`.
- Update `tests/storage/test_protocol.py` (`test_the_resumable_methods_are_posture_the_two_index_passes_and_destroy`) and `tests/storage/database/test_atomicity.py` (`SCENARIOS["destroy"]` prepares with `trash_days=0` + `delete(A)` and calls `destroy("/.vfs/trash")`; also add missing `"accept_body"` scenario to `SCENARIOS`).

### 4. Automatic emptying during `rebuild()` and `RetentionReport` on `Maintenance`

- `src/vfs/results/maintenance.py`:
  - Import `datetime` at runtime (top-level, not under `TYPE_CHECKING`).
  - Add frozen `RetentionReport(BaseModel)` (`destroyed: int = 0`, `orphans_reclaimed: int = 0`, `ran_at: datetime`).
  - Add `retention: RetentionReport | None = None` to `Maintenance`, validated/quarantined in `_validated_items`.
  - Export `RetentionReport` in `src/vfs/results/__init__.py` and `src/vfs/__init__.py`.
- `src/vfs/storage/backends/database/maintenance.py` & `backend.py`:
  - Add `run_retention: Callable[[asyncio.Event], Awaitable[tuple[RetentionReport | None, list[ResultError]]]] | None = None` on `MaintenanceContext` (wired only for `rebuild`, `None` for `refresh`).
  - Inside `DatabaseStorage._maintenance_context("rebuild")`:
    - Runs `run_retention(..., stop=lost.is_set)` as `Authority.system()` with `commit = lambda fn: self._mutate("rebuild", fn, topology_execution_options(self._host.profile), Rows[Change])` (never takes held advisories).
    - If `lost.is_set()`: skip replay reclaim, return `(None, [*outcome.errors, *lease_lost_result().errors])`.
    - If `not outcome.success`: skip replay reclaim, return `(None, list(outcome.errors))`.
    - Otherwise capture `orphans_reclaimed = len(outcome.errors)` BEFORE calling `self._replays.reclaim(outcome, lambda op, fn: self._execute_maintenance(op, fn, Rows[Change]), op="rebuild")`, and return `(RetentionReport(destroyed=len(outcome.rows), orphans_reclaimed=orphans_reclaimed, ran_at=instant), list(outcome.errors))`.
  - Inside `maintenance.py::rebuild`: after `_embedded`: if `not result.success`, return `result`; if `lost.is_set()`, return `Maintenance(ops=result.ops, errors=[*result.errors, *lease_lost_result().errors], rendering=result.rendering, embedding=result.embedding)`; otherwise run `context.run_retention(lost)` and attach `retention=report` + merged errors onto `result`.
- Update `documentation/reference/python-api/index.md` and `documentation/reference/python-api/results.md`, plus `src/vfs/base.py` (`delete` and `destroy` docstrings), `src/vfs/storage/protocol.py` (`SupportsRebuild`), and `src/vfs/storage/backends/database/backend.py`.

## Tests (write first, confirm failure)

1. `tests/storage/database/test_trash.py` (`TestRetentionSlices`):
   - `test_a_pass_opens_one_transaction_per_slice` (budget 100, 300 expired roots: 6 retention transactions starting with `vfs_lock` — 3 roots + 3 orphan phases, 2 statements per empty orphan slice — plus 2 replay reclaim transactions).
   - `test_every_statement_of_a_pass_stays_within_one_budget` (limit 101, max keys <= 100).
   - `test_a_slice_costs_the_same_statements_at_any_garbage_size` (300 vs 1,000 roots).
   - `test_a_root_set_larger_than_the_budget_is_destroyed_in_one_slice` (directory of 250 files, 1 transaction, 3 entry deletes, 0 leftover rows).
   - `test_a_root_deleted_during_a_pass_waits_for_the_next_pass`.
   - `test_a_pass_answers_slice_by_slice_and_by_trash_path_within_a_slice`.
   - `test_a_pass_cancelled_between_slices_keeps_whole_slices`.
   - `test_no_statement_the_pass_adds_scans_a_table_on_sqlite` (0 table scans without `USING COVERING INDEX`, 0 `USE TEMP B-TREE`, `SEARCH ... USING [COVERING] INDEX` for all keyed windows, roots, entries read, age probe, and guarded deletes).
   - `test_the_loop_runs_the_same_slices_for_a_caller_that_is_not_the_verb` (advisories untouched by direct `run_retention`, taken once by `destroy`; retention slice counts equal).
   - `test_a_retention_past_the_representable_past_expires_nothing` (`retention_cutoff` edges + `trash_days=800_000` pass succeeds with 0 entry/body/version deletes).
   - `test_a_slice_in_doubt_ends_the_pass_and_the_next_call_reports_only_what_it_destroys`.
   - `test_a_pass_that_ends_early_reclaims_no_replay_row`.
   - `test_rebuild_empties_expired_trash_automatically_and_reports_retention` (`trash_days=0` expired roots removed by `rebuild()` with `Maintenance.retention`, lease-loss mid-retention returns `success=False` + `retention=None`, `refresh()` leaves `retention=None`, unexpired deleted files retain chunks/edges after `rebuild()` so `/.vfs/trash` grep/search stays working).
2. `tests/storage/database/test_coherence.py` (`TestOrphanWindows`):
   - `test_a_pass_reclaims_aged_orphan_version_rows_with_their_subjects`.
   - `test_the_orphan_phases_walk_three_families_in_windows`.
   - `test_a_file_with_one_young_version_row_keeps_all_its_rows`.
   - `test_aged_orphans_of_three_families_are_reclaimed_on_every_server_engine` (parametrized over `ENGINE_LEGS`).
3. `tests/storage/database/test_races.py` (`TestPurgeWindows`, parametrized over `ENGINE_LEGS` + local SQLite):
   - `test_a_restore_between_retention_slices_survives_whole`.
   - `test_a_create_at_an_expired_name_between_slices_survives`.
   - `test_a_rival_delete_lands_between_two_retention_slices`.
   - `test_two_passes_at_once_destroy_each_root_once`.
4. `tests/storage/database/test_rights.py`:
   - `test_a_refused_retention_pass_names_no_row_and_destroys_nothing`.
   - `test_a_posture_change_between_slices_ends_the_pass_with_what_committed`.
5. `tests/kernel_store/test_destroy.py`:
   - `test_a_retention_pass_that_fails_a_slice_runs_no_store_pass`.
6. `tests/storage/test_protocol.py`, `tests/storage/database/test_atomicity.py`, `tests/results/test_maintenance.py`, `tests/storage/database/test_replays.py`:
   - Updated pins for `METHOD_ATOMICITY["destroy"] == "resumable"`, `"accept_body"` scenario, and `Maintenance.retention` / `RetentionReport`.
