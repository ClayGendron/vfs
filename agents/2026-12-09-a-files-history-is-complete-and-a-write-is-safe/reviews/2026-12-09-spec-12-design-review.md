# Design review: Spec 12 (append delta history and single-target edit row lock)

Reviewed on 2026-12-09 against branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Amend before build. Three blockers, four high findings, and three medium findings were identified against live code.

## Findings

### Blockers

1. **`admit(judging(...), [row])` redrives endlessly into `ErrorKind.conflict`, not `permission_denied` (and misses anonymous → `unauthenticated`).**
   - `admit()` (`authorized.py:287-293`) raises `StaleSnapshot(BEYOND_RIGHTS)`. Because `append=True` opens the gate under `ADDITIVE_WRITE` (`primary="add"`), raising `StaleSnapshot` redrives the whole transaction until retries exhaust and returns retryable `ErrorKind.conflict`.
   - Fix: Add a non-raising check helper (in `authorized.py` or `write_checks.py`) that checks `rights = judging(session, VERB_RUNGS["write"].primary)`: if `rights is not None and not rights.admits(row["path"], row["owner_id"], row["everyone_level"])`, return `refused("write", classified(ErrorKind.unauthenticated, target))` when `session.info[ATTEMPT_KEY].gate.authority.is_anonymous`, else `refused("write", denied(target))`. Run this right after `admit(judging(session, primary), [row])` (`writes.py:354`), before `required_refusal`, `verify_append_base`, `appended`, and `_measure`, using the same non-UTF-8 / NUL-byte predicate as `editing.py:76-84`.

2. **Single-target `edit` row lock permanently self-deadlocks 3 existing Postgres tests in `test_races.py`.**
   - `tests/storage/database/test_races.py:612-626`, `:722-737`, and `:878-896` run single-target `storage.edit(path=...)` and synchronously await a rival mutation on the same row inside `write:before-apply`. Under `SELECT ... FOR UPDATE`, the rival blocks waiting for the lock held by the paused coroutine.
   - Fix: Update those 3 tests to use multi-target `edit(paths=[target, other], ...)` so they continue pinning the unlocked version/path-guard redrive path while single-target `edit`'s locking is pinned by `test_concurrent_edits_of_one_file_all_land`.

3. **`versions.py::_apply_completions` does not update `is_snapshot`.**
   - `versions.py:705-719` updates `body_is_live`, `content_hash`, `lines`, `size_bytes`, `content`, and `data`, but never sets `is_snapshot`. Because `_live_row` inserts with `is_snapshot=True`, every completed tail row would stay `is_snapshot=True` while holding only the tail slice.
   - Fix: Add `is_snapshot=bindparam("u_is_snapshot")` to `fill_stmt` in `_apply_completions`, thread `is_snapshot: bool = True` through `_queue_archived`, and require `live_num is not None` before attempting tailing.

### High

4. **Prefix proof must validate the full chain down to the snapshot anchor, guard UTF-8 decoding, and offload large prefix hashing.**
   - Project `versions.c.version_diff.is_(None).label("no_diff")` (body-free) in the `LIMIT SNAPSHOT_INTERVAL` seek; walk from `prev` downward requiring every intermediate row to have `source == old_source and no_diff` and the anchor to have `source == old_source`.
   - For text, slice UTF-8 bytes (`occ_bytes = raw_body.encode()`) against `prev["size_bytes"]` (UTF-8 bytes) and guard `occ_bytes[prev_size:].decode()` against `UnicodeDecodeError` (falling back to a whole snapshot).
   - Offload encode + prefix SHA-256 + tail extraction in one worker call when `m.size_bytes >= MEASURE_OFFLOAD_BYTES`, and only attempt tailing inside the healthy occupant branch (`recorded_hash is not None and m.digest == recorded_hash`).

5. **`version_reads.py` needs body-free `has_diff`, distinct broken-chain handling, and batched tail-chain queries.**
   - Add `v.c.version_diff.is_not(None).label("has_diff")` to `_version_meta_columns` (keeping `_fetch_version_meta` body-free) and check `if not vrow["is_snapshot"] and (vrow["body_is_live"] or vrow["has_diff"]):` at line 99.
   - Return a distinct broken-chain set from `_fetch_page_bodies` (never `None` into `BodyCheck`, which would misclassify as `reason="missing"`): `PublicVersionTarget` appends `Finding(..., reason="chain", ...)` (confirmed, unsalvageable), `VersionTarget` appends `ErrorKind.not_found`.
   - Batch multi-target tail chains using Postgres `LATERAL` (`profile.target_seek == "lateral"`) and chunked `UNION ALL` (bounded by `arm_budget`) on SQLite/generic, always seeking by `int(item.vrow["version_number"])`.

6. **Existing pinned tests and lint allowlists require updates.**
   - Skip the `vfs_versions` prefix metadata seek when `live_num <= 1` so `test_writes.py:2338-2367` (`test_an_append_reads_the_old_body_once`) and `:2434` stay intact and first appends issue zero extra queries.
   - Update `test_writes.py:320-342` (`test_edit_statement_count_is_pinned_and_probes_no_misses`: single-target edit adds 1 `SELECT` → 10 statements / 4 SELECTs).
   - Update `tests/models/test_models.py:1011-1013` (`TestBytesVersions.test_a_bytes_diff_row_is_refused`) to accept bytes tail rows (`is_snapshot=False, data=b"x", version_diff=None`) while keeping `data` beside `content`/`version_diff` refused.
   - Extract a shared `_lock_live_path(session, entry, target, profile)` helper in `writes.py` and register `"_lock_live_path": ("live",)` in `tests/lint/allowlist.py` (`PATH_STATEMENT_SIDES["writes.py"]`).

7. **Zero-headroom module line baselines.**
   - `writes.py` (1290/1290), `backend.py` (1664/1664 — remove 1-call delegator `_execute_append` to save 5 lines and ratchet baseline), `base.py` (3201/3201), and `versions.py` (921/1000 — keep `< 1000`).

### Medium & Low

8. Correct multi-target `edit` isolation prose (`_execute_file_write` already uses `READ COMMITTED` on Postgres, matching `_execute_topology`).
9. Add tests for multibyte UTF-8 append chains, `chmod`/`accept_body` interleaved with appends, anonymous caller at `add` posture → `unauthenticated`, and `VersionTarget` tail reconstruction/holding/broken-chain.
10. Update `src/vfs/models/version.py:101-106` docstring and `documentation/reference/access-levels.md:43`.
