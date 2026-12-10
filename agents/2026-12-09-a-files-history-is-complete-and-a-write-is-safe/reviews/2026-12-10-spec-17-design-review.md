# Spec 17 Design Review: `body_version` pointer & `payload_kind`

Reviewed `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/17-body-version-pointer-and-payload-kind.md` against the live tree at `682f7bda`. Five High, five Medium, and three Low findings were raised and amended into Spec 17 before implementation.

## High-Severity Findings

### H1. Metadata-only overwrites (changed `executable` / `mime_type`, identical body) corrupt `body_version`
- **Live files:** `writes.py:599-614`, `staging.py:575-591`, `versions.py:577-578`, `topology.py:883-946`, `versions.py:251-257`, `tests/storage/database/test_versions.py:133-136`.
- **Issue:** Unconditionally stamping `body_version = new_version` in `_update_materials` and `_execute_replace_copy` leaves a dangling `body_version` whenever `versions.py` skips minting for a healthy identical body with changed `executable` or `mime_type`.
- **Resolution:** Treat `same_body` updates as preserving `base_body_version` in `_update_materials` / `_execute_replace_copy`, and have `mint_versions` / `mint_replaced_copy_version` return which entry IDs actually minted a new live row so the rare corrupt-pre-image same-body case updates `body_version = new_version`.

### H2. `versions.py::_apply_completions` silently drops archived bodies when a head row is missing
- **Live files:** `versions.py:792-858`, `tests/storage/database/test_versions.py:199-228`, `tests/storage/database/test_topology.py:770-779`.
- **Issue:** With `live_num` read from `vfs_entries.body_version`, out-of-band deletion of `vfs_versions` causes `UPDATE` to match 0 rows without triggering `_completed_fallback_row`.
- **Resolution:** On Postgres (`supports_values_update`), complete via set-based `UPDATE vfs_versions ... FROM (VALUES ...) RETURNING entry_id` and queue fallbacks for any ID absent from `RETURNING`. On SQLite / `supports_sane_multi_rowcount`, execute `fill_stmt` and only probe via `pair_select_statements` on `0 <= rowcount < len(chunk)`. On single-row / generic fallback, check `rowcount == 0`. `_completed_fallback_row` accepts `payload_kind` and preserves `archived_version = live_num if live_num is not None else old_version`.

### H3. `writes.py` wiring misses SQLite `_guarded_stmt` and pollutes `_material_values` for directories
- **Live files:** `writes.py:931-953`, `writes.py:1059-1080`, `writes.py:1277-1328`.
- **Issue:** SQLite runs `_guarded_stmt` rather than `_values_update_stmt`, and `_entry_values` merges `_material_values` (which would stamp `body_version = 1` on directories).
- **Resolution:** Keep `body_version` out of `_CLOBBER_COLUMNS` and `_material_values`; set it explicitly in `_entry_values`, `_values_update_stmt` (with `_typed_cell`), and `_guarded_stmt` / `_guarded_params`.

### H4. `SCHEMA_FORMAT_VERSION` bump and `ENTRY_ROW_ONLY_COLUMNS` update omitted
- **Live files:** `src/vfs/models/rows.py:86-91, 143`, `tests/models/test_rows.py`, `tests/storage/database/test_versions.py`, `tests/support/cursor_contract.py`.
- **Resolution:** Add `"body_version"` to `ENTRY_ROW_ONLY_COLUMNS` and bump `SCHEMA_FORMAT_VERSION` from `34` to `35` along with its pinned test assertions.

### H5. `version_reads.py` live-head lookup fails on `body_version = NULL` and misses `_fetch_all_side_entries`
- **Live files:** `version_reads.py:46-52, 92-146, 258-267, 331-355, 423-482, 571-684`.
- **Resolution:** Add `entry_body_version: int | None` to `_Admitted`, select `body_version` in both `mappings_by_path` and `_fetch_all_side_entries`, fold live/exact lookups into one PK pair batch without binding `None`, and handle non-head `payload_kind == "live"` rows as `integrity:missing` before live-hash disagreement or body fetch.

## Medium-Severity Findings

- **M1:** `acceptance.py::_lock_entry` must use `entry.c.body_version.is_(None)` when `candidate.body_version is None`; `_record_versions` uses `archived_version = live_num if live_num is not None else candidate.version`; update `_Candidate` construction in `tests/storage/database/test_integrity.py`.
- **M2:** Update `versions.py::_insert_fallback_texts` to bind `payload_kind` instead of `is_snapshot`/`body_is_live`.
- **M3:** Type Postgres `VALUES` joins against `vfs_versions` with `versions.c.version_number.type` (`Integer`), while keeping `vfs_entries.body_version` as `BigInteger` matching `vfs_entries.version`.
- **M4:** Export `PayloadKind` and `PAYLOAD_KINDS` in `vfs.models` (not `vfs.__all__`), remove unused `reconstruct_version` import in `models/version.py`, and update docstrings.
- **M5:** Update pinned statement-count tests (`test_writes.py:343, 2428`) and direct-SQL tests (`test_trash.py`, `test_coherence.py`, `test_identity_portability.py`, `integrity_contract.py`, `test_versions.py`, `test_version_reads.py`).

## Low-Severity Findings

- **L1:** Use actual names `topology.py::_OCCUPANT_COLUMNS`, `acceptance.py::_fetch_entry` / `_prepare_acceptance`, and `topology.py::_execute_copy`.
- **L2:** Stamp explicit `"body_version": None` on directory inserts in `trash.py::_mint_missing_parents` and `engine.py::_provision`.
- **L3:** Keep hollow-row allowance in `Version._validate_shape` so `Version.stored_payload()` raises on missing text payload.
