# Adversarial Code Review: Commit `3bf8a9fc` (Spec 19 — Stored `trash_days`, `set_trash_days`, Explicit Orphan Counts)

**Reviewed commit:** `3bf8a9fcd8e3833f4788489c5b2ed47037bc8251`
**Basis:** `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/19-stored-trash-retention-period.md`, `AGENTS.md`, live code inspection, targeted pytest runs, and live probes against SQLite and PostgreSQL 19 (`VFS_TEST_POSTGRES_URL`).

**Verdict: Changes requested**

---

## High Findings

### H-1. Broken test `test_schema_v35_refuses_v34_mount` fails on commit `3bf8a9fc`
- **Location:** `tests/storage/database/test_versions.py:301-316`
- **Issue:** Commit `3bf8a9fc` updated line 303 to `assert SCHEMA_FORMAT_VERSION == 36`, but left line 315 asserting `assert result.errors[0].data == {"found": 34, "expected": 35}` (as well as the stale function name `test_schema_v35_refuses_v34_mount` and docstring). This breaks the green-tree invariant in `AGENTS.md`.
- **Remediation:** Update line 315 to `{"found": 34, "expected": 36}` (or `SCHEMA_FORMAT_VERSION`) and align the test name and docstring with format version 36.

---

## Medium Findings

### M-1. Spurious and repeated `trash_days` mismatch warnings after `set_trash_days()` + `close()` / revive
- **Location:** `src/vfs/storage/backends/database/engine.py:483,492,955-957`; `src/vfs/storage/backends/database/backend.py:175-178,1397-1404`
- **Issue:** `DatabaseStorage`'s docstring states a mismatching constructor argument "logs one `WARNING`", and `engine.py:120` states the warning is "Logged once at first touch". However, `close()` and `_rearm()` reset `self._ready = False` without recording that adoption already warned or updating `self.trash_days` after `set_trash_days()`:
  1. A storage constructed with `trash_days=90` that calls `await storage.set_trash_days(30)`, calls `await storage.close()`, and later revives logs `WARNING: mount already stores trash_days=30; ignoring constructor trash_days=90 (call set_trash_days() to change it)`.
  2. A storage opened with a mismatching `trash_days` logs the warning again on every `close()` + revive cycle (and if `_first_touch()` retries after `_adopt()` ran before a failed commit).
- **Remediation:** Guard the mismatch warning with a once-per-host latch emitted only after `_verify_or_provision()` commits cleanly, and update `self._host.trash_days` after `set_trash_days()` commits.

### M-2. `set_trash_days()` silently succeeds when the `vfs_meta` row (`id = 1`) is absent
- **Location:** `src/vfs/storage/backends/database/backend.py:1400-1402`
- **Issue:** `set_trash_days()` runs `UPDATE vfs_meta SET trash_days = :days WHERE id = 1` without checking `CursorResult.rowcount` and unconditionally returns `Outcome(ops=("set_trash_days",))`. If the `vfs_meta` row is absent (e.g. removed externally after `_ready` latched), `set_trash_days(30)` reports `success=True` while updating zero rows; the next `destroy("/.vfs/trash")` or `rebuild()` then fails inside `stored_cutoff` (`retention.py:255-256`) at `.scalar_one()` with `NoResultFound`.
- **Remediation:** Check `cast("CursorResult[Any]", result).rowcount == 0` and return a classified refusal (`refused("set_trash_days", classified(ErrorKind.unavailable, detail=...))`).

### M-3. Opening an actual v35 database lacking `vfs_meta.trash_days` classifies as a SQL error instead of `ErrorKind.schema_mismatch`
- **Location:** `src/vfs/storage/backends/database/engine.py:622-628,646`
- **Issue:** `_provisioning_pass` selects `meta.c.trash_days` in the same initial `SELECT` as `meta.c.schema_format_version`. When opening a true v35 database whose `vfs_meta` table predates the `trash_days` column, SQLite raises `OperationalError: no such column: vfs_meta.trash_days` (`ErrorKind.unavailable`) and PostgreSQL 19 raises `UndefinedColumnError` (`42703`, `ErrorKind.internal`) instead of `ErrorKind.schema_mismatch`.
- **Remediation:** Check `meta.c.schema_format_version` before selecting columns added in newer schema format versions (or catch a missing-column failure by inspecting `meta.c.schema_format_version` under a savepoint), returning `ErrorKind.schema_mismatch`.

---

## Low Findings

### L-1. `checked_trash_days` preserves `int` subclasses instead of normalizing to plain `int`
- **Location:** `src/vfs/storage/backends/database/retention.py:89-93`
- **Remediation:** Return `int.__int__(value)`.

### L-2. Public docs export references internal `SQL_INT_MAX` and differs on default rendering across storage classes
- **Location:** `src/vfs/storage/backends/database/backend.py:210,1395`; `src/vfs/storage/backends/{sqlite,postgres,memory}.py`
- **Remediation:** Name `2_147_483_647` in `set_trash_days`'s docstring and use `trash_days: int = 90` consistently across storage constructors.

### L-3. New retention/validation tests in `TestStoredTrashRetention` mostly run on SQLite only
- **Location:** `tests/storage/database/test_trash.py:3359-3483`
- **Remediation:** Add regression tests for H-1, M-1, M-2, M-3, L-1 and verify on both SQLite and PostgreSQL 19.

---

## Verified Clean Areas

- Concurrent first-touch race (SQLite & PostgreSQL 19): winner seeds `vfs_meta.trash_days`, loser adopts with one warning.
- Refusal ordering in `EngineHost._adopt`: `schema_mismatch` and `invalid` embedding refusals emit zero mismatch warnings.
- PostgreSQL 19 lock and isolation semantics for `set_trash_days`: waits cleanly behind `set_posture` without `40001` aborts; never blocks plain reads, writes, deletes, or `destroy("/.vfs/trash")`.
- `destroy_expired_roots` callable `cutoff` & `retention_cutoff` clamping: lock/gate/posture run strictly before `cutoff`; orphan phases issue 0 `vfs_meta` reads; `SQL_INT_MAX` clamps cleanly on SQLite and PostgreSQL 19.
- Explicit `orphans_reclaimed` accounting: exact under retries, partial failures, `CommitInDoubt`, `stop()`, and unrelated/replay warnings.
- API surface, static checks, and cleanup: zero leftover `_trash_days` references.
