# Spec Design Review: Spec 19 (`19-stored-trash-retention-period.md`)

Reviewed against the live codebase. Core design is sound; 2 High, 4 Medium, and 3 Low amendments applied before implementation.

## High Findings
- **H-1 (`trash.py` / `retention.py` transaction boundary):** `serialize(session, tables.lock)`, `gate`, and `posture_below_open` run inside `destroy_expired_roots` (`trash.py:627-631`). Resolve `cutoff: datetime | Callable[[AsyncSession], Awaitable[datetime]]` inside `destroy_expired_roots` right after `posture_below_open`, passing an async `vfs_meta.trash_days` reader callback from `retention.py`.
- **H-2 (`close()` semantics):** `DatabaseStorage.close()` is revivable (verbs re-provision/re-open). Test classified failure via an `ensure_ready` refusal or engine failure instead.

## Medium Findings
- **M-1 (Postgres isolation on `vfs_meta`):** Run `set_trash_days` via `self._mutate("set_trash_days", ..., write_execution_options(self._host.profile), Outcome)` (`READ COMMITTED` on Postgres, `vfs_writer=True` on SQLite) so it waits briefly for concurrent admin/relabel commits on `vfs_meta` without `40001` aborts.
- **M-2 (`vfs_meta` `NOT NULL` defaults and raw SQL test):** Declare `Column("trash_days", Integer, nullable=False, default=90)` (matching `grant_revision`), add check-constraint test in `test_rows.py`, and include `trash_days` in raw SQL `INSERT` at `tests/storage/database/test_sqlite_vec.py:186`.
- **M-3 (Retry-safe `orphans_reclaimed` accumulation & direct test call sites):** Reset `slice_reclaimed = 0` at the top of each retry attempt and add to `orphans_reclaimed` only after `slice_result.success`. Update direct `run_retention`/`reclaim_orphans`/`fail_retention` callers in `test_trash.py`.
- **M-4 (`_url()` pre-provisioned template & contract helpers):** Switch the 22 non-default `trash_days` sites in `test_trash.py`, `test_rights.py:1427`, and `test_races.py:2896-2898` to `_fresh_url()` or `set_trash_days(...)`; make `_impatient` async in `storage_contract.py` and migrate `grants_contract.py` / `replay_contract.py` / `test_atomicity.py`.

## Low Findings
- **L-1:** Shared `checked_trash_days` helper using `SQL_INT_MAX` from `slices.py`; log `_adopt` mismatch warning only after refusal checks pass.
- **L-2:** Use `.scalar_one()` on `SELECT trash_days FROM vfs_meta WHERE id = 1`.
- **L-3:** Update class docstrings (rendered by `scripts/docs_export.py`) on `DatabaseStorage`, `SQLiteStorage`, `PostgresStorage`, `InMemoryStorage`.
