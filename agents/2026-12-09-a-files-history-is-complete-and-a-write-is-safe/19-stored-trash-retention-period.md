# Spec 19: Stored trash retention period and explicit orphan counts

Fulfills Ruling 1 (finding S-3) and fixes `orphans_reclaimed` counting in `rebuild()`.

## Problem

1. **Per-process retention period (Ruling 1 / S-3).** Today `trash_days` is stored only in memory on `DatabaseStorage._trash_days`. Two processes connected to the same database with `trash_days=90` and `trash_days=0` disagree on expiry: because `rebuild()` runs retention automatically, the process constructed with the shorter value destroys trashed files another process intended to keep.
2. **Fragile orphan count.** `DatabaseStorage._run_rebuild_retention` computes `orphans_reclaimed = len(outcome.errors)` (`backend.py:1441`). Any future warning added to `outcome.errors` would corrupt the reported orphan count.

## Decisions

### 1. Store `trash_days` on `vfs_meta`

- Add `Column("trash_days", Integer, nullable=False, default=90)` and `CheckConstraint("trash_days >= 0", name="ck_vfs_meta_trash_days_non_negative")` to `vfs_meta` in `src/vfs/models/rows.py`.
- Bump `SCHEMA_FORMAT_VERSION` from `35` to `36`.
- Provide one validation helper `checked_trash_days(value: object) -> int` (in `src/vfs/storage/backends/database/retention.py`, using `SQL_INT_MAX` from `slices.py` to respect the layer ladder) that rejects `bool`, non-`int`, `< 0`, or `> SQL_INT_MAX` with `ValueError`.
- Call `checked_trash_days` in `DatabaseStorage.__init__` before constructing `EngineHost`, in `EngineHost.__init__` (default `90`), and in `DatabaseStorage.set_trash_days`.

### 2. First-touch seeding and mismatch warning

- During `EngineHost._provision` (first setup only), insert `trash_days=self.trash_days` into the single `vfs_meta` row (`id = 1`).
- During `EngineHost._provisioning_pass`, select `meta.c.trash_days` alongside `schema_format_version`, `mount_identity`, `embedding_model`, and `embedding_dimension`.
- In `EngineHost._adopt(row)`, strictly **after** schema-format and native-embedding refusal checks succeed:
  - The stored `row.trash_days` always wins.
  - If `int(row.trash_days) != self.trash_days`, emit one `WARNING` log on the `vfs.storage.backends.database.engine` logger stating that the mount's stored `trash_days` overrides the constructor argument (naming both values and `set_trash_days()`).
  - First touch never overwrites an existing mount's stored `trash_days`.

### 3. Developer-plane `set_trash_days(days)` method

- Add `async def set_trash_days(self, days: int) -> Outcome` on `DatabaseStorage` (inherited by `SQLiteStorage`, `PostgresStorage`, and `InMemoryStorage`).
- Validates `days` via `checked_trash_days(days)` (raising `ValueError` on invalid values).
- Executes via `self._mutate("set_trash_days", ..., write_execution_options(self._host.profile), Outcome)`:
  - Ensures first touch / provisioning is complete via `ensure_ready()` and returns classified `Outcome(ops=("set_trash_days",), errors=[...])` on refusal or engine error.
  - Runs `UPDATE vfs_meta SET trash_days = :days WHERE id = 1` under `write_execution_options` (`READ COMMITTED` on Postgres so it waits briefly behind concurrent admin/relabel commits on `vfs_meta` without `40001` aborts; `vfs_writer=True` / `BEGIN IMMEDIATE` on SQLite).
  - Never takes `vfs_lock` and never stalls plain reads, file writes, or topology verbs; serializes for a single commit only with admin writes touching `vfs_meta`.
  - Omits `take_advisories` (matching `rebuild`/`refresh`), so planner-statistics advisories surface on routed mutating verbs rather than admin calls.
  - Not exposed as a VFS kernel verb (`AsyncVirtualFileSystem` / `VirtualFileSystem`), so only host code owning the storage instance can change retention.

### 4. Read `vfs_meta.trash_days` inside every `roots` retention slice

- Change `destroy_expired_roots`'s `cutoff` parameter in `src/vfs/storage/backends/database/trash.py` to accept `datetime | Callable[[AsyncSession], Awaitable[datetime]]`.
- Inside `destroy_expired_roots`, strictly **after** `serialize(session, tables.lock)`, `gate(session)`, and `posture_below_open(session, tables)` (preserving lock-first ordering and skipping `vfs_meta` reads on refused slices), resolve `cutoff_at = await cutoff(session) if callable(cutoff) else cutoff`.
- Remove the `trash_days` parameter from `run_retention` in `src/vfs/storage/backends/database/retention.py`.
- Inside `run_retention`'s `roots` phase, pass an async callback that executes `SELECT trash_days FROM vfs_meta WHERE id = 1` via `.scalar_one()` and returns `retention_cutoff(utc, int(stored_days))`.
- Reading inside each slice means a `set_trash_days` committed between slices takes effect on the very next slice, and two processes constructed with different `trash_days` values always apply the same database-stored period on both `destroy("/.vfs/trash")` and `rebuild()`.
- Orphan phases (`content`, `blobs`, `versions`) use `ORPHAN_AGE_FENCE` (24 hours) and issue zero `vfs_meta` reads.

### 5. Explicit `orphans_reclaimed` count from `run_retention`

- Introduce `RetentionOutcome(NamedTuple)` in `src/vfs/storage/backends/database/retention.py`:
  ```python
  class RetentionOutcome(NamedTuple):
      result: Rows[Change]
      orphans_reclaimed: int
  ```
- `reclaim_orphans` returns `tuple[Rows[Change], RetentionMark | None, int]` where the third element is `len(aged)` (the exact number of orphaned entry keys reclaimed in that slice, `0` on empty/no-aged/refused slices).
- In `run_retention`, reset `slice_reclaimed = 0` at the top of each retry attempt inside `run_orphan_slice`, and increment `orphans_reclaimed += slice_reclaimed` only after `slice_result.success` is confirmed (never double-counting retried or failed slices).
- `DatabaseStorage.destroy` returns `outcome.result`; `DatabaseStorage._run_rebuild_retention` builds `RetentionReport(destroyed=len(outcome.result.rows), orphans_reclaimed=outcome.orphans_reclaimed, ran_at=instant)` without counting `len(outcome.result.errors)`.

### 6. Documentation and test-template updates

- Update class docstrings on `DatabaseStorage`, `SQLiteStorage`, `PostgresStorage`, and `InMemoryStorage` (which `scripts/docs_export.py` renders) to state that `trash_days` seeds the mount at first setup, the stored value governs every process, and `set_trash_days()` updates it afterward.
- Update raw SQL `INSERT` in `tests/storage/database/test_sqlite_vec.py:186` to include `trash_days`.
- Update non-default `trash_days` test setups over pre-provisioned `_url()` templates (`test_trash.py`, `test_rights.py`, `test_races.py`) to use `_fresh_url()` or `await storage.set_trash_days(...)`.
- Replace direct `storage._trash_days = 0` mutations in `tests/support/storage_contract.py` (making `_impatient` async), `tests/support/grants_contract.py`, `tests/support/replay_contract.py`, and `tests/storage/database/test_atomicity.py` with `await storage.set_trash_days(0)`.

## Affected files and tests

- `src/vfs/models/rows.py` (`vfs_meta.trash_days`, `CheckConstraint`, `SCHEMA_FORMAT_VERSION = 36`)
- `src/vfs/storage/backends/database/engine.py` (`EngineHost.trash_days`, `_provision`, `_provisioning_pass`, `_adopt` warning)
- `src/vfs/storage/backends/database/trash.py` (`destroy_expired_roots` callable `cutoff`)
- `src/vfs/storage/backends/database/retention.py` (`checked_trash_days`, `RetentionOutcome`, per-slice `vfs_meta.trash_days` read, retry-safe explicit `orphans_reclaimed`)
- `src/vfs/storage/backends/database/backend.py` (`set_trash_days`, `_run_rebuild_retention`, `destroy`, drop `_trash_days`)
- `src/vfs/storage/backends/{sqlite,postgres,memory}.py` (class docstrings)
- `tests/models/test_rows.py`, `tests/support/cursor_contract.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_sqlite_vec.py`
- `tests/storage/database/{test_trash,test_rights,test_races,test_atomicity,test_engine}.py`
- `tests/support/{storage_contract,grants_contract,replay_contract}.py`

## Verification

- SQLite and Postgres 19 tests for:
  - Two storages on one database constructed with `trash_days=90` (first) and `trash_days=0` (second): second logs one `WARNING` on first touch, and `rebuild()` / `destroy("/.vfs/trash")` on the second keep trashed files (stored `90` wins).
  - `await storage.set_trash_days(0)` updates `vfs_meta`, and both storages immediately observe `0` on the next `rebuild()` / `destroy("/.vfs/trash")` — including mid-pass between slices via `retention:after-slice`.
  - `set_trash_days` validation (`-1`, `True`, `SQL_INT_MAX + 1` raise `ValueError`; `ensure_ready` failure returns classified `Outcome(ops=("set_trash_days",), errors=[...])`).
  - `ck_vfs_meta_trash_days_non_negative` rejects `trash_days = -1` at the SQL layer.
  - `orphans_reclaimed` stays exact independent of unrelated warnings in `outcome.result.errors` and does not double-count retried slices.
  - 100% line coverage on every touched `src/vfs/` file, zero `ruff`/`format`/`ty`/`test_code_shape`/`test_docs_export` errors.
