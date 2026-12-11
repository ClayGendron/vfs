# Spec 17: Entry `body_version` pointer and explicit `payload_kind`

## Goal

Eliminate per-write linear scans of `vfs_versions` and implicit payload-form flag decoding by:

1. Adding a nullable `body_version` column on `vfs_entries` that holds the version number at which the current body started (Ruling 4 / finding S-1).
2. Replacing `body_is_live` and `is_snapshot` on `vfs_versions` with a single explicit `payload_kind` column over the closed set `('live', 'snapshot', 'diff', 'tail')` (Ruling 4 + finding S-8).
3. Removing the dead, divergent `Version.reconstruct` method so tail-chain reconstruction has one production owner (finding S-8).

## Schema changes

### `vfs_entries.body_version` and schema version

- Column: `Column("body_version", BigInteger)` (nullable) in `src/vfs/models/rows.py`, placed beside `version` (matching `version`'s `BigInteger` type so `SET body_version = version + 1` requires no narrowing cast on Postgres).
- Add `"body_version"` to `ENTRY_ROW_ONLY_COLUMNS` in `src/vfs/models/rows.py`.
- Bump `SCHEMA_FORMAT_VERSION` from `34` to `35` in `src/vfs/models/rows.py` so older databases fail loudly with `ErrorKind.schema_mismatch`.
- Semantics by entry state:
  - **Directories** (root in `engine.py::_provision`, `mkdir` / implicit parents in `writes.py`, copied directories in `topology.py::_execute_copy`, minted restore parents in `trash.py::_mint_missing_parents`): explicit `body_version = None`.
  - **Newly created files** (`write`, non-replacing `copy`): `body_version = 1` (equal to initial `version = 1`).
  - **Body-changing mutations** (`write` overwrite, `write(append=True)`, `edit`, replacing `copy`, `accept_body`): `body_version = new_version` (`old_version + 1`), stamped inside the existing guarded `UPDATE vfs_entries` statement.
  - **Same-body metadata-only overwrites** (changed `executable` or `mime_type` with identical healthy body, where `versions.py` mints no new version row): `version` increments while `body_version` stays at `old_body_version`. If the pre-image turned out corrupted/missing and `versions.py` therefore did mint a new version row, `body_version` advances to `new_version`.
  - **Metadata-only mutations** (`move`, `chmod`, `delete`, `restore`, parent bumps): `version` increments while `body_version` stays unchanged.
  - **Tombstoned files**: retain their `body_version` across `delete` and `restore`.
  - **Unchanged no-op writes**: neither `version` nor `body_version` changes.
- Because `body_version` is a single column on `vfs_entries`, at most one version row can be the entry's live head. No partial unique index is added on `vfs_versions` (preserving HOT updates on Postgres).

### `vfs_versions.payload_kind`

- Column: `Column("payload_kind", String(16), nullable=False)` with `CheckConstraint("payload_kind IN ('live', 'snapshot', 'diff', 'tail')", name="ck_vfs_versions_payload_kind")`.
- Closed vocabulary in `src/vfs/models/version.py` (re-exported in `src/vfs/models/__init__.py`, NOT in top-level `vfs.__all__`):
  - `PayloadKind = Literal["live", "snapshot", "diff", "tail"]`
  - `PAYLOAD_KINDS: Final = frozenset({"live", "snapshot", "diff", "tail"})`
  - `'live'`: current head metadata row (`content`, `version_diff`, `data` all `NULL`).
  - `'snapshot'`: complete archived body (`content` for text or `data` for bytes; `version_diff` is `NULL`).
  - `'tail'`: archived append delta slice (`content` for text or `data` for bytes; `version_diff` is `NULL`).
  - `'diff'`: forward unified diff (`version_diff` set; `content` and `data` are `NULL`).
- Columns removed from `vfs_versions`: `body_is_live` and `is_snapshot`.

### `Version` model (`src/vfs/models/version.py`)

- Replace `is_snapshot: bool` and `body_is_live: bool` on `Version` with `payload_kind: PayloadKind = "snapshot"`.
- Update `_validate_shape` to validate payload columns against `payload_kind`:
  - `'live'`: `content`, `version_diff`, and `data` must all be `None`.
  - `'snapshot'` / `'tail'`: `version_diff` must be `None`; at most one of `content` or `data` may be set (hollow rows with both `None` stay allowed at model level so `stored_payload()` raises `"missing stored payload"`).
  - `'diff'`: `content` and `data` must be `None`.
- Update `Version.create` to set `payload_kind = "snapshot" if record.is_snapshot else "diff"`.
- Update `Version.stored_payload` to branch directly on `self.payload_kind` (`'live'` raises `ValueError`, `'diff'` returns `self.version_diff`, `'snapshot'` / `'tail'` returns `self.content`).
- Remove `Version.reconstruct` and the now-unused `reconstruct_version` import.

## Database backend changes

### Write, copy, and acceptance paths

1. **Snapshot fetch carries `body_version`**:
   - `writes.py::_fetch_committed` selects `entry.c.body_version`.
   - `topology.py::_OCCUPANT_COLUMNS` includes `"body_version"`.
   - `staging.py::StagedEntry` carries `base_body_version: int | None = None`, populated from `row["body_version"]` on `stage_update`.
   - `acceptance.py::_Candidate` carries `body_version: int | None` (read in `_fetch_entry` / `_prepare_acceptance` and verified in `_lock_entry` using `entry.c.body_version.is_(None)` when `None`, else `entry.c.body_version == candidate.body_version`).
2. **Entry `body_version` updates (both Postgres `VALUES` and SQLite `_guarded_stmt`)**:
   - Keep `body_version` out of `_CLOBBER_COLUMNS` and `_material_values` (so directory inserts never inherit a file's `body_version`).
   - `writes.py::_entry_values`: `"body_version": staged.version if staged.kind != "directory" else None`.
   - For updates in `writes.py`, compute `target_body_version = staged.base_body_version if same_body else staged.version`, where `same_body = staged.source == staged.base_source and staged.content_hash is not None and staged.content_hash == staged.base_content_hash and staged.base_body_version is not None`.
   - Stamp `body_version` in BOTH `_values_update_stmt` (Postgres `VALUES`, typed via `_typed_cell` so all-NULL chunks stay typed) and `_guarded_stmt` / `_guarded_params` (SQLite & generic).
   - If `mint_versions` actually minted a new live row for a `same_body` candidate (corrupt/missing pre-image), update `vfs_entries.body_version = staged.version` for those affected IDs.
   - `topology.py::_execute_copy`: `"body_version": 1 if row["kind"] != "directory" else None`.
   - `topology.py::_execute_replace_copy`: compute `same_body` identically against `occupant` and `src_full`; stamp `body_version = occupant["body_version"]` if `same_body` else `entry.c.version + 1`; if `same_body` and `mint_replaced_copy_version` reports `minted=True`, update `entry.body_version = occupant["version"] + 1`.
   - `acceptance.py::_update_entry`: `"body_version": new_version`.
   - `trash.py::_mint_missing_parents` and `engine.py::_provision`: explicit `"body_version": None`.
3. **Eliminate `_live_version_numbers` scan with zero-SELECT completion + fallback recovery**:
   - Delete `_live_version_numbers` from `versions.py`.
   - `_mint_replaced` / `_mint_replaced_page` read `live_num = staged.base_body_version`; `mint_replaced_copy_version` reads `live_num = occupant["body_version"]`.
   - `_live_row` sets `"payload_kind": "live"`; `_completed_fallback_row` accepts `payload_kind: PayloadKind = "snapshot"` (used with `"tail"` if an append tail misses its live row) and uses `archived_version = live_num if live_num is not None else old_version`.
   - Update `_insert_fallback_texts` to bind `payload_kind=bindparam("payload_kind")`.
   - `_apply_completions` verifies that each queued completion matched its row without issuing any `SELECT` in the steady state:
     - **Postgres (`supports_values_update`)**: execute a set-based `UPDATE vfs_versions ... FROM (VALUES ...) RETURNING entry_id` (typing `version_number` with `versions.c.version_number.type`, and nullable body columns via `_typed_cell`); any completion whose `entry_id` is absent from `RETURNING` queues its fallback row.
     - **SQLite / `supports_sane_multi_rowcount`**: execute `fill_stmt` and check `result.rowcount == len(chunk)`. Only on shortfall (`0 <= result.rowcount < len(chunk)`), probe with `pair_select_statements` to identify which pairs were missing and queue fallbacks for them.
     - **Single-row / generic fallback**: execute per row and check `result.rowcount == 0` -> queue fallback.
   - `acceptance.py::_record_versions`: read `live_num = candidate.body_version` (no `SELECT` on `vfs_versions`). If `live_num is not None`, execute PK `UPDATE vfs_versions SET payload_kind='snapshot', ... WHERE entry_id = :eid AND version_number = :live_num`; if `live_num is None` or `result.rowcount == 0`, insert `_completed_fallback_row` at `archived_version = live_num if live_num is not None else candidate.version`.
4. **Tail-anchor lookup (`versions.py::_recent_archived_meta` & `_tail_anchor`)**:
   - Select `v.c.payload_kind` instead of `is_snapshot` and `version_diff.is_(None)`, filtering `v.c.payload_kind != "live"` and `v.c.version_number < live_num`.
   - `_tail_anchor` treats `row["payload_kind"] == "snapshot"` as an anchor and `row["payload_kind"] == "tail"` as a chain link; any other value returns `None`.

### Read path (`version_reads.py`)

1. **Carry `entry_body_version: int | None` on `_Admitted`**:
   - Select `"body_version"` in BOTH `mappings_by_path(..., ALWAYS_ON_FIELDS | {"content_hash", "source", "body_version"})` and `_fetch_all_side_entries`.
2. **Unified PK lookup without binding `None`**:
   - Fold `live_items` and `exact_items` into one `_version_pair_statements` batch using:
     `lookup_v = item.entry_body_version if (item.target.version == item.entry_version and item.entry_body_version is not None) else item.target.version`.
   - All `VALUES` joins against `vfs_versions` type the version column with `versions.c.version_number.type` (`Integer`).
3. **Dispatch explicitly on `vrow["payload_kind"]`**:
   - `"diff"`: emit `Finding(..., "chain", ...)` for `PublicVersionTarget` or `not_found("this version is not stored whole")` for `VersionTarget` (removing the dead condition at `version_reads.py:100`).
   - `"live"` with `vrow["version_number"] != item.entry_body_version`: emit `Finding(..., "missing", None, body_field)` directly into `all_findings` (bypassing live-hash disagreement and body fetch).
   - `"live"` with `vrow["version_number"] == item.entry_body_version`: serve from `vfs_content`/`vfs_blobs` (with the existing live-hash disagreement check).
   - `"snapshot"` / `"tail"`: serve historical snapshot or reconstruct tail chain through `batch_tail_chains_statements` (selecting `v.c.payload_kind`, filtering `v.c.payload_kind != "live"`) and `_reconstruct_tail_chain` (requiring `payload_kind in ("snapshot", "tail")` and stopping at `"snapshot"`).

## Testing & Verification

1. **Counted zero-scan test (TDD first, both SQLite and Postgres):**
   - Write 50+ versions of a file, then assert **zero** `SELECT` statements touch `vfs_versions` during an overwriting `write`, an `edit`, a replacing `copy`, and an `accept_body`.
   - Verify `vfs_entries.body_version` across `write`, metadata-only overwrite (`executable=True`, same content), replacing copy with same content & different `mime_type`, `move`, `chmod`, `delete`, `restore`, `accept_body`, and directories (`None`).
   - Verify out-of-band deletion of `vfs_versions` triggers fallback archival on both SQLite and Postgres (overwrite, replacing copy, `accept_body`).
2. **Schema & model pins:**
   - Update `SCHEMA_FORMAT_VERSION` pins (`35`), `ENTRY_ROW_ONLY_COLUMNS`, `Version` model tests (`payload_kind`, removal of `Version.reconstruct`), pinned statement counts (`test_writes.py`), and direct-SQL tests.
3. **Gates:** 100% line coverage on every changed file, zero `ruff`/`format`/`ty`/`test_code_shape` errors, docs export/build check, and green runs on SQLite and Postgres 19.
