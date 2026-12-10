# Spec 18: Floor-seek version reads and target unification

Replaces Spec 03 decisions 3 and 4, fulfilling Ruling 2 and resolving finding S-9.

## Problem

1. **Gap-label instability (Ruling 2 / S-5).** After `write` (v1), `move` (v2), and `chmod` (v3), `stat` returns `version=3` and `read(path, version=3)` serves the live body. After one subsequent `write` (v4), `read(path, version=3)` returns `vfs.not_found ("no version 3")`, while `read(path, version=1)` succeeds and `read(path, version=2)` returns `vfs.not_found`. A single integer version space therefore carries two meanings: every version number `stat` returns at head, versus only the sparse body-start labels `versions()` lists after the head moves on.
2. **Unused private target surface (S-9).** `VersionTarget` and `SupportsVersions` have no production callers in `src/`, yet `VersionTarget` and `PublicVersionTarget` are re-exported in `vfs.__all__` and documented on the storage API page. `version_reads.py` carries eight `isinstance` branches distinguishing the two target types, plus `_fetch_all_side_entries` (an extra tombstone-lint allowlist entry) solely for the unused `VersionTarget`.

## Decisions

### 1. Floor-seek semantics for `read(path, version=N)`

For every integer `N` with `1 <= N <= entry.version` on a visible, readable, live file entry:

- `read(path, version=N)` resolves to the newest stored row in `vfs_versions` for `entry.entry_id` with `version_number <= N` (`ORDER BY version_number DESC LIMIT 1`).
- Let `V = int(vrow["version_number"])` be that floor row's stored version number (`1 <= V <= N`).
- The returned `EntryRow` carries the stored row's own `version = V` and `vid = vid_at(mint, entry_id, V)`.
  - Example: write at v1 (`body_version=1`), move at v2 (`entry.version=2, body_version=1`), chmod at v3 (`entry.version=3, body_version=1`).
    - `read(path, version=1)`, `read(path, version=2)`, and `read(path, version=3)` all resolve to `V = 1` and return `row.version == 1`, `row.vid == vid_at(mint, eid, 1)`, and the v1 body.
    - After a subsequent overwrite at v4 (`entry.version=4, body_version=4`), `read(path, version=1)`, `read(path, version=2)`, and `read(path, version=3)` continue returning `row.version == 1`, `row.vid == vid_at(mint, eid, 1)`, and the v1 body.
- When `N > entry.version`, `read(path, version=N)` refuses with `ErrorKind.not_found` (`detail=f"no version {N}"`).
- When `N < 1` or `N > SQL_INT_MAX` (or `bool`/non-`int`), `read(path, version=N)` refuses with `ErrorKind.invalid`.
- When `1 <= N <= entry.version` but no stored row exists with `version_number <= N` (for example, v1 was removed out of band), `read(path, version=N)` refuses with `ErrorKind.not_found` (`detail=f"no version {N}"`).

### 2. Interaction with salvage (`verify=False`), damage, `accepted_as_version`, and tombstones

- **Live vs. historical dispatch:** A floor row `V` is served from the live body tables (`vfs_content` / `vfs_blobs`) if and only if `vrow["payload_kind"] == "live"` and `entry.body_version is not None` and `V == entry.body_version`. Otherwise:
  - `payload_kind == "snapshot"` reads its stored payload from `vfs_versions`.
  - `payload_kind == "tail"` reconstructs forward from its snapshot anchor via `batch_tail_chains_statements`.
  - `payload_kind == "diff"` refuses with `ErrorKind.integrity` (`reason="chain"`, `Severity.error`, `retryable=False`) under both `verify=True` and `verify=False`.
  - A non-head `payload_kind == "live"` row (where `entry.body_version is None` or `V != entry.body_version`) refuses with `ErrorKind.integrity` (`reason="missing"`, `Severity.error`, `retryable=False`) under both `verify=True` and `verify=False`.
- **Damaged floor row is never skipped:** Floor-seek selects the single newest row `V <= N` regardless of payload health. If row `V` is corrupted, missing its body, or has a broken tail chain, `read(path, version=N)` surfaces the fault on `V` (refusing strictly under `verify=True`, or salvaging mismatch/unhashed/invalid-UTF-8 with a `Severity.warning` under `verify=False`) and never silently falls back to an older healthy version `V' < V`.
- **Finding attribution:** Integrity findings on a floor-resolved row carry `version = V` and `vid = vid_at(mint, entry_id, V)`, matching the stored row that holds the body. Inside `version_reads.py`, `vnum = int(vrow["version_number"])` drives `vid`, every `Finding`, `synthetic["version"]`, `page_finding_keys` lookups, and `_build_row`; `item.target.version` is used only for validation, `no version {N}` misses, and the floor-seek request key.
- **Rows carrying `accepted_as_version`:** An archived pre-acceptance row `V` (with `accepted_as_version = V_acc`) is a regular `payload_kind="snapshot"` row. Any `N` in `[V, V_acc - 1]` floor-seeks to `V`. Strict `read(path, version=N)` refuses `integrity:mismatch`; salvage `read(path, version=N, verify=False)` returns the preserved damaged body with `row.version == V`, `row.vid == vid_at(mint, eid, V)`, and an `integrity:mismatch` warning naming `version = V`.
- **Tombstoned files:** Public `read(path, version=N)` refuses both deleted live paths and `/.vfs/trash/...` paths with `ErrorKind.not_found`, unchanged.

### 3. Single unified floor-seek query path

`_fetch_version_meta` resolves every admitted target through one floor-seek path:

- **Single distinct pair (`len(pairs) == 1`):** Issues one direct PK range seek:
  ```sql
  SELECT entry_id, version_number, payload_kind, content_hash, size_bytes, source, created_at
  FROM vfs_versions
  WHERE entry_id = :eid AND version_number <= :target_v
  ORDER BY version_number DESC
  LIMIT 1
  ```
  No CTE, no `VALUES` clause, and no subquery on the common single-file `read(path, version=N)` path. Populates `floor_by_pair[(eid, target_v)] = row` and shares the `for item in admitted:` fan-out loop so duplicate targets in one batch all resolve.
- **Multiple distinct pairs (`len(pairs) > 1`):** Uses `batch_floor_meta_statement` (Postgres `VALUES ... JOIN LATERAL ... LIMIT 1`; SQLite `MATERIALIZED req` + covering index seek), chunked by `min(membership_budget, (parameter_budget - 2) // 2)`. Because this uses `VALUES` rather than row-value `IN (...)`, it serves 10,000+ targets without hitting Postgres's row-constructor stack depth limit.

This removes the dual exact-vs-floor split in `_fetch_version_meta` and removes the now-unused `_version_pair_statements` call for metadata lookup (`_fetch_page_bodies` continues using `pair_select_statements` for historical snapshot body pages).

### 4. Target unification and public API cleanup (S-9)

- Remove `VersionTarget`, `PublicVersionTarget`, and `SupportsVersions` from:
  - `src/vfs/__init__.py` (`__all__` and imports)
  - `src/vfs/storage/__init__.py` (`__all__` and imports)
  - `src/vfs/storage/protocol.py` (dropping the now-unused `Vid` import)
  - `documentation/reference/python-api/storage.md`
- Introduce one internal `NamedTuple`, `VersionReadTarget(path: Path, version: int, columns: frozenset[str] | None = None, verify: bool = True)`, inside `src/vfs/storage/backends/database/version_reads.py` (not exported in `vfs.__all__` or `vfs.storage.__all__`).
- Rename `DatabaseStorage.read_versions` to internal `DatabaseStorage._read_versions(*, targets: Sequence[VersionReadTarget], authority: Authority | None = None) -> Rows[EntryRow]` so no public method on `DatabaseStorage` exposes the unexported `VersionReadTarget` type to `scripts/docs_export.py`.
- Remove all `isinstance(..., PublicVersionTarget)` and `isinstance(..., VersionTarget)` branches, the `holding` skip path, `_build_row`'s unused `include_body` flag, `_admit_targets`'s unused `mint` parameter, and `_fetch_all_side_entries` from `src/vfs/storage/backends/database/version_reads.py`. Import `SQL_INT_MAX` from `slices.py` in place of the local `_INT_CEILING`.
- Remove the obsolete `_fetch_all_side_entries` allowlist entries from `tests/lint/test_code_shape.py` and `tests/lint/allowlist.py`.
- Keep `mounts.py::version_read_refusal` checking `"versions" in mount.caps` and `traits.get("read_version") == "verified"` unchanged (`read_version` trait already lets a backend decline verified historical reads).

### 5. `accept_body` warning label (`CA-3`)

In `src/vfs/storage/backends/database/acceptance.py`:
- `_record_versions` returns the archived `live_num` (the version number of the completed pre-acceptance row, e.g., `1` after a `chmod` ticked `entry.version` to `2`).
- `accept_body` stamps `live_num` and `vid_at(host.mint, candidate.entry_id, live_num)` on its returned `integrity:mismatch` warning, matching overwrite warnings. Drop the now-unused `vid` field from `_Candidate`. Both `read(path, version=warning_version, verify=False)` and `read(path, version=entry_version_before_accept, verify=False)` then resolve cleanly to that completed row with `row.version == live_num`.

## Affected files and tests

- `src/vfs/__init__.py`, `src/vfs/storage/__init__.py`, `src/vfs/storage/protocol.py`
- `src/vfs/storage/backends/database/version_reads.py`
- `src/vfs/storage/backends/database/backend.py`
- `src/vfs/storage/backends/database/acceptance.py`
- `src/vfs/base.py` and `src/vfs/params.py` (docstrings for `read(..., version=...)` describing floor-seek behavior)
- `documentation/reference/python-api/storage.md`
- `tests/lint/test_code_shape.py`, `tests/lint/allowlist.py`
- `tests/support/history_contract.py` (update gap assertions from `not_found` to floor-seek returning prior stored version + vid, and verify post-move head returns `version=1` both before and after subsequent write)
- `tests/storage/database/test_version_reads.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_history.py`, `tests/storage/database/test_integrity.py`

## Verification

- SQLite and Postgres 19 tests for:
  - Floor-seek across move/chmod/delete+restore/metadata-only overwrite gaps, verifying `row.version` and `row.vid` stay identical before and after a subsequent write, including `columns` projection on gap versions.
  - Floor-seek with `verify=False` on damaged floor rows (never skipping to an older healthy version), on post-move/chmod live heads with hash disagreement (both matching and tampered live bodies, emitting one warning carrying `version == V`), on `entry.body_version = None` (`integrity:missing`), and on `accepted_as_version` pre-acceptance rows (`CA-3` with both populated and `None` `body_version`).
  - Batch reads with duplicate targets (same pair and distinct gap versions `N1 != N2` resolving to the same floor `V`, mixed `verify=True`/`verify=False`).
  - Single-target PK seek plan on SQLite (`EXPLAIN QUERY PLAN` confirms PK seek without CTE/scan) and multi-target batch floor-seek on SQLite and Postgres 19 (including 7,300 targets in one statement).
  - Refusal of `N > entry.version`, `N < 1`, deleted files, `/.vfs/trash/...` paths, and out-of-band missing v1 row.
  - 100% line coverage on every touched `src/vfs/` file, zero `ruff`/`format`/`ty`/`test_code_shape`/`test_docs_export`/docs build errors.
