# Code Review: Commit `26e8f44a` (Spec 15 — Sliced Trash Retention, Auto-Empty in `rebuild`, Derived-Row Retention)

**Verdict:** **Fix first**

**Verification performed:**
- Reviewed `git show 26e8f44a` across all 23 changed files against `15-sliced-trash-retention-and-automatic-emptying.md`, `reviews/2026-12-09-spec-15-design-review.md`, `AGENTS.md`, and `context/standards/how-we-code.md`.
- Ran `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`, and `uv run ty check src/ tests/` (all 0 errors).
- Ran `uv run pytest` on `tests/lint/`, `tests/results/test_maintenance.py`, `tests/storage/test_protocol.py`, `tests/storage/database/test_atomicity.py` (112 passed), and all new Spec 15 test classes in `test_trash.py`, `test_coherence.py`, `test_races.py`, `test_rights.py` (23 passed).
- Ran `uv run --only-group docs python scripts/docs_export.py --out /tmp/probe_api.json` (succeeded: 86 names, 607 members).
- Executed 19 adversarial probes against live SQLite storage and PostgreSQL SQL compilation.

**What holds up well:**
- Sliced transaction boundaries, `retention:after-slice` seam placement (never fires after the final slice), `StaleSnapshot` / `CommitInDoubt` / cancellation / posture-narrowing rollback and resume semantics, and `membership_budget=1` cursor advancement across interleaved live/deleted/young/aged rows all passed adversarial probing.
- SQLite `EXPLAIN QUERY PLAN` verified 0 bare table scans and 0 `USE TEMP B-TREE` across 403 recorded statements with populated tables, multi-version orphans, and multi-candidate `IN` lists; `ix_vfs_entries_deleted_at` is used for `destroy_expired_roots` on SQLite and PostgreSQL.
- `ULIDKey` string ordering matches 16-byte binary/UUID ordering, `DateTime(timezone=True)` SQLite microsecond/boundary comparisons (`deleted_at == cutoff`, `created_at == fence`, `created_at IS NULL`) are exact, `fenced(...)` runs `hold_rights` on every slice of `destroy("/.vfs/trash")`, and `rebuild()` on a private (`posture="none"`) mount and with `trash_days=10**9` works cleanly.

---

## High

None found. No data corruption, silent data loss, or permission-bypass vulnerability was reproduced.

---

## Medium

### M1. `rebuild()` runs retention slices without fencing or pulsing the index lease
- **Where:** `src/vfs/storage/backends/database/backend.py:1372-1398` (`_run_rebuild_retention`), `src/vfs/storage/backends/database/maintenance.py:158-176` (`rebuild`)
- **Problem:** `_run_rebuild_retention` executes each slice via `self._execute_leased("rebuild", fn, Rows[Change])` and checks only `stop=lost.is_set`. Unlike `_land`, `_chunk_pass`, `publish_epoch`, and `_embed_step`, it does not wrap each slice in a lease check/heartbeat against `token` (`heartbeat_index_lease`). With the default `INDEX_LEASE_HEARTBEAT_SECONDS = 60.0`, if a rival steals `vfs_index_state.lease_holder` right before or between retention slices, `lost` remains unset until the next 60s heartbeat tick. `rebuild()` commits all retention slices, runs `self._replays.reclaim`, and returns `Maintenance(success=True, retention=RetentionReport(...))` with `lease_lost(res) == False`.
- **Fix:** Pass `token` into `context.run_retention(lost, token)` and fence each retention slice commit in `_run_rebuild_retention` by running `heartbeat_index_lease(session, tables, token)` inside the slice's transaction (rolling back and returning `refused("rebuild", *held.errors)` if `not held.success`), mirroring `lease_fenced`.

### M2. `reclaim_orphans` ignores `membership_budget`, and `destroy_expired_roots` does not bound `limit` by `membership_budget` (nor guard `limit <= 0`)
- **Where:** `src/vfs/storage/backends/database/retention.py:93-155` (`reclaim_orphans`), `src/vfs/storage/backends/database/trash.py:458-497` (`destroy_expired_roots`)
- **Problem:** `reclaim_orphans` never uses `membership_budget`; neither function bounds `limit` by `membership_budget` nor guards `limit < 1`.
- **Fix:** Validate `limit >= 1` and clamp `slice_limit = min(limit, membership_budget)` in both `reclaim_orphans` and `destroy_expired_roots`.

### M3. `reclaim_orphans(..., phase="versions")` rowcount check `deleted.rowcount >= len(aged)` silently misses lost entries and emits false reclaim warnings
- **Where:** `src/vfs/storage/backends/database/retention.py:143-174`
- **Problem:** When `e1` has 2 version rows and `e2` has 1, skipping `e2` yields `rowcount == 2 >= len(aged) == 2`, missing `StaleSnapshot` and emitting a false reclaim warning for `e2`.
- **Fix:** For `phase == "versions"`, replace `young_stmt` with a single grouped query over `(entry_id, func.count(), func.max(case((created_at >= fence, 1), else_=0)))` yielding exact `expected_rows = sum(counts[k] for k in aged)` and checking `deleted.rowcount == expected_rows`.

### M4. Flaky same-millisecond ULID ordering in `test_orphan_reclaim_guards_stale_snapshot_and_gate_refusal` (section 2) risks intermittent 100% coverage failure
- **Where:** `tests/storage/database/test_trash.py:2533-2550`
- **Problem:** If `orphan_id` sorts before `live_id` in the same millisecond, `limit=10` skips the empty-candidates branch (`retention.py:141`).
- **Fix:** Mint `orphan_id` deterministically after `live_id` (`ULID.from_timestamp(datetime.now(UTC) + timedelta(seconds=10))`), pass `limit=1`, and assert `res.success is True and res.errors == [] and mark is not None`.

---

## Low

### L1. `retention.py` module layout departs from `AGENTS.md` ("File organization")
- **Fix:** Add three-line section banners and move `_orphan_table` under a trailing `# Internal helpers` banner.

### L2. `retention_cutoff` does not guard negative `trash_days` (or year-1 positive-offset `astimezone(UTC)` overflow)
- **Fix:** Reject `trash_days < 0` with `ValueError` and clamp `astimezone(UTC)` overflow to `_EARLIEST_UTC`.

### L3. Stale "two reports" / missing retention wording in docstring and API results table
- **Fix:** Update `src/vfs/results/maintenance.py` module docstring and `documentation/reference/python-api/results.md:43`.

### L4. Missing test pins for replay-warning isolation in `rebuild()` and multi-version `EXPLAIN QUERY PLAN` assertions
- **Fix:** Add replay-warning isolation test in `rebuild()` and multi-version `EXPLAIN QUERY PLAN` assertions (`SEARCH ... USING [COVERING] INDEX`) in `test_trash.py`.

### L5. Structural / pre-existing notes
- Mirrored test file (`test_trash.py` vs `test_retention.py`) and pre-existing anonymous error-kind asymmetry at `TRASH_ROOT` noted for awareness.
