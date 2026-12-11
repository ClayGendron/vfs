# Adversarial Code Review: Commit `c99469a1` (Spec 17)

Reviewed commit `c99469a1` against `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/17-body-version-pointer-and-payload-kind.md` and ran live adversarial probes against SQLite and PostgreSQL 19.

---

## High Severity

### 1. Dangling `vfs_entries.body_version` on same-body metadata overwrite / replacing copy when `body_version` is `NULL`
- **Files:**
  - `src/vfs/storage/backends/database/writes.py:1331-1346` (`_same_body_candidate`, `_target_body_version`) vs `src/vfs/storage/backends/database/versions.py:558-560` (`_mint_replaced_page`)
  - `src/vfs/storage/backends/database/topology.py:909-914, 934` (`_execute_replace_copy`) vs `src/vfs/storage/backends/database/versions.py:258-266` (`mint_replaced_copy_version`)
- **Defect:** Both `writes.py` and `topology.py` require `body_version is not None` for `same_body` to be `True`. When a damaged file row has `body_version = NULL` and undergoes a healthy same-body metadata overwrite or replacing copy, `vfs_entries` is updated to `(version=2, body_version=2)`. However, `versions.py` skips minting without checking `live_num is not None`, leaving `vfs_versions` with only `(1, 'live')` and no row at `version_number = 2`.
- **Fix:** Require `live_num is not None` before taking the same-body skip in `versions.py`.

### 2. `_apply_completions` omits the `supports_sane_multi_rowcount` check and single-row fallback, causing PK violations when `rowcount == -1`
- **File:** `src/vfs/storage/backends/database/versions.py:913-939` (`_apply_completions`)
- **Defect:** Unconditionally running `executemany` and checking `result.rowcount == len(batch)` fails on drivers with `supports_sane_multi_rowcount == False` (returning `rowcount == -1`): a 1-row batch enters `if len(batch) == 1:` and queues a fallback `INSERT` for an already-existing row, raising `IntegrityError`, and multi-row batches always run the shortfall `SELECT`.
- **Fix:** Branch on `dialect.supports_sane_multi_rowcount`: when `False`, execute per item (`session.execute(fill_stmt, item)`) and append fallback only when `result.rowcount == 0` (or probe via `pair_select_statements` when `not dialect.supports_sane_rowcount`); when `True`, only shortcut `len(batch) == 1` when `result.rowcount == 0`.

---

## Medium Severity

### 3. Unbounded per-row `UPDATE vfs_entries` loop in `writes.py::_apply` violates the 10k-batch contract
- **File:** `src/vfs/storage/backends/database/writes.py:616-622`
- **Defect:** When `_same_body_candidate(staged)` entries mint a new version row (corrupt/missing pre-images), `_apply` executes one individual `UPDATE vfs_entries` statement per row in a Python loop.
- **Fix:** Replace the loop with a chunked set-based `UPDATE vfs_entries SET body_version = version WHERE entry_id IN (...)` bounded by `membership_budget`.

### 4. `body_version = NULL` after a metadata tick orphans the existing `payload_kind='live'` row on overwrite, replacing copy, and `accept_body`
- **Files:**
  - `src/vfs/storage/backends/database/versions.py:487-489` (`_mint_replaced_page`)
  - `src/vfs/storage/backends/database/versions.py:193-194` (`mint_replaced_copy_version`)
  - `src/vfs/storage/backends/database/acceptance.py:338` (`_record_versions`)
- **Defect:** If a file has undergone a metadata tick (`version=2`, `vfs_versions` holds `(1, 'live')`) and `body_version` is `NULL`, defaulting `archived_version = old_version` misses `(entry_id, 1)`, inserts a fallback `'snapshot'` at `2`, and leaves `(1, 'live')` orphaned.
- **Fix:** Only when `body_version is None` (damaged-row slow path — zero steady-state `SELECT`s), look up the existing `payload_kind = 'live'` row before falling back to `old_version`.

---

## Low Severity

### 5. `_completion_values_stmt` matches `RETURNING` on `entry_id` alone instead of `(entry_id, version_number)`
- **File:** `src/vfs/storage/backends/database/versions.py:811, 889-892`
- **Fix:** Return `(versions.c.entry_id, versions.c.version_number)` and match pairs symmetrically with the SQLite shortfall path.

### 6. Stale comments
- `tests/storage/database/test_topology.py:770` and `tests/support/history_contract.py:193` still mention `body_is_live`.
