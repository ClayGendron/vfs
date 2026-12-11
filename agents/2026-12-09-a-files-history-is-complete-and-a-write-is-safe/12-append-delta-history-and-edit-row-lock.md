# Append delta history, append source-change guard, and single-target `edit` row lock

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe`; amended after [Spec 12 design review](reviews/2026-12-09-spec-12-design-review.md). This is the third small spec of piece 4 in [this work directory](overview.md), adapting [the 2026-11-21 append-hardening draft](../2026-11-21-an-append-keeps-only-what-it-added/spec.md) to today's live-body version attribution (Spec 01) and verified historical reader (Spec 03).

## The outcome wanted

1. **Append delta history (`is_snapshot=False` tail rows):** Appending to a file stores only the bytes added by that version (a tail row with `is_snapshot=False`, `version_diff=None`, and the tail in `content` or `data`) whenever the version immediately below proves the prefix and fewer than `SNAPSHOT_INTERVAL - 1` (9) valid tail rows stand above a matching-source snapshot anchor; every 10th version stores a full snapshot. Reading any historical version through `read(path, *, version=N)` or `read_versions` reconstructs the full body forward from the nearest snapshot (at most `SNAPSHOT_INTERVAL` rows) and verifies its SHA-256 against the target row's `content_hash`.
2. **Append source-change guard:** A caller holding `add` (below `contribute` and not the file's owner) cannot turn another caller's text file into a bytes file by appending non-UTF-8 (or NUL-containing) bytes; the call is refused `ErrorKind.permission_denied` (or `ErrorKind.unauthenticated` for an anonymous caller at `add` posture) before any row is mutated or body read/joined. A caller holding `contribute` (or the file's owner) can still make that change, and appending valid UTF-8 bytes without NUL at `add` continues to succeed and keep `source="text"`.
3. **Single-target `edit` row lock:** An `edit` targeting a single file runs through `_execute_topology` (`READ COMMITTED` on Postgres) and locks its entry row with `_lock_live_path` (`SELECT ... FOR UPDATE` on Postgres, plain `SELECT` on SQLite) before reading its body, so concurrent single-file edits serialize cleanly and all land instead of losing with `conflict`. Multi-target `edit` keeps its existing unlocked `_execute_file_write` + version-guard path so no lock is held across a batch's matching.

## Builds on

- Spec 01 (`versions.py` live-body head row completed on replacement), Spec 03 (`version_reads.py` verified historical read), Spec 04 (`verify=False` salvage read), and `writes.py::append_rows` (`locked_lookup` + `_execute_topology`).

## Decisions

1. **Tail rows in `vfs_versions` (`models/version.py`, `models/rows.py`, `staging.py`, `versions.py`, `writes.py`):**
   - Lift the "a bytes version is always a snapshot" check in `Version._validate_shape` (`src/vfs/models/version.py:153-155`), update `Version`'s docstring (`:101-106`), and update the comment in `src/vfs/models/rows.py`, because a bytes append stores its appended tail bytes in `data` with `is_snapshot=False` and `version_diff=None`. Keep `body_is_live=True` requiring `is_snapshot=True` and null payload, and `content`/`version_diff`/`data` mutually exclusive. No SQL `CHECK` constraint change or `SCHEMA_FORMAT_VERSION` bump is needed.
   - Add `is_append: bool = False` on `StagedEntry` (`staging.py`), set `True` by `append_rows` when appending to an existing live file (`verified_base is not None`).
   - Update `versions.py::_apply_completions` (`:705-719`) to bind `is_snapshot=bindparam("u_is_snapshot")` in `fill_stmt`, and thread `is_snapshot: bool = True` through `_queue_archived`.
   - In `versions.py` (completion of the live head row for a replaced file, inside the healthy occupant branch where `recorded_hash is not None and m.digest == recorded_hash`):
     - Only when `staged.is_append` is `True`, `live_num is not None and live_num > 1` (skipping the metadata seek on a file's first append v1 → v2!), and `old_source == new_source`:
       - Fetch up to `SNAPSHOT_INTERVAL` most recent archived (`body_is_live=False`, `version_number < live_num`) version metadata rows for `entry_id` ordered by `version_number DESC`: `(version_number, is_snapshot, source, size_bytes, content_hash, version_diff.is_(None).label("no_diff"))` (body-free).
       - Walk from the first returned row (`prev`) downward:
         1. Require `prev` exists, `prev["source"] == old_source`, and `0 <= prev["size_bytes"] <= m.size_bytes`.
         2. Walk down while `not r["is_snapshot"]`: every intermediate tail row must have `r["source"] == old_source and r["no_diff"]`, counting `tails_above`. Stop when `r["is_snapshot"]` is `True` (requiring `r["source"] == old_source`) or rows exhaust.
         3. Require a valid matching-source snapshot anchor was found AND `tails_above < SNAPSHOT_INTERVAL - 1`.
       - Compute prefix proof & tail slice (offloaded in one worker call when `m.size_bytes >= MEASURE_OFFLOAD_BYTES`):
         - For `old_source == "text"`: encode `occ_bytes = raw_body.encode()` (UTF-8 bytes, never character length), hash `memoryview(occ_bytes)[:prev_size]`, compare to `prev["content_hash"]`, extract `tail_bytes = occ_bytes[prev_size:]`, and verify `tail_bytes.decode()` succeeds (catching `UnicodeDecodeError` → fall back to whole snapshot).
         - For `old_source == "bytes"`: hash `memoryview(raw_body)[:prev_size]`, compare to `prev["content_hash"]`, extract `tail_bytes = raw_body[prev_size:]`.
       - When prefix proof succeeds: complete the displaced live row as a **tail row**: `is_snapshot=False`, `version_diff=None`, and store only the tail slice (`tail_text` for text when `not profile.content_bytes`, `tail_bytes` for `profile.content_bytes` or `old_source == "bytes"`), keeping `size_bytes = m.size_bytes` and `content_hash = archived_hash` as the full body's size and SHA-256.
       - Otherwise: complete as a whole snapshot (`is_snapshot=True`) as today.
     - Keep `versions.py < 1,000` lines (extract pure chain/prefix helpers if needed).

2. **Forward tail-chain reconstruction in `version_reads.py`:**
   - In `_version_meta_columns` (`:339-350`), project `v.c.version_diff.is_not(None).label("has_diff")` (body-free) instead of raw `version_diff`.
   - At `version_reads.py:99`, change `if not vrow["is_snapshot"]:` to `if not vrow["is_snapshot"] and (vrow["body_is_live"] or vrow["has_diff"]):` so unified-diff rows and corrupt `body_is_live=True, is_snapshot=False` rows are still refused immediately, while valid tail rows (`is_snapshot=False, body_is_live=False, has_diff=False`) proceed (including `VersionTarget` `holding` hash-match skips).
   - In `_fetch_page_bodies` (`:467-514`), separate tail items (`not vrow["is_snapshot"]`) from whole-snapshot items:
     - For 1 tail item: one indexed PK seek (`WHERE entry_id = :eid AND body_is_live IS FALSE AND version_number <= :vnum ORDER BY version_number DESC LIMIT SNAPSHOT_INTERVAL`) using `int(item.vrow["version_number"])`.
     - For multiple tail items: batch without N+1 queries using Postgres `LATERAL` (`profile.target_seek == "lateral"`, matching `batch_floor_meta_statement`) and chunked `UNION ALL` (bounded by `arm_budget`) on SQLite/generic.
     - For each tail item, validate the chain descending from `int(item.vrow["version_number"])`: `chain[0]["version_number"] == target_vnum`, every row down to the anchor has `source == target_source`, every intermediate tail row has `version_diff is None`, every row carries non-null body (`content` for text / `data` for bytes), and a snapshot anchor (`is_snapshot=True`) is reached within `SNAPSHOT_INTERVAL` rows.
     - If valid: concatenate forward from anchor to target (`b"".join` for bytes or `profile.content_bytes`, `"".join` for text) and hand to `BodyCheck.check_items` for SHA-256 verification against `vrow["content_hash"]`.
     - If broken: return the item in a distinct `broken_chains` set (never passing `None` into `BodyCheck`, which would misclassify as `reason="missing"`):
       - `PublicVersionTarget`: append `Finding(..., reason="chain", ...)` to `all_findings` (confirmed via `check.confirm`; `"chain"` is unsalvageable even under `verify=False`).
       - `VersionTarget`: append `classified(ErrorKind.not_found, item.target.path, detail=...)` to `errors`.

3. **Append source-change rung check (`write_checks.py` / `authorized.py`, `writes.py`):**
   - Add a small non-raising helper (in `write_checks.py` or `authorized.py`, keeping `writes.py <= 1,290`):
     - Predicate matching `editing.py:76-84`: returns `True` when `row["source"] == "text"` and `isinstance(body, bytes)` and (`b"\x00" in body` or `body.decode()` raises `UnicodeDecodeError`).
     - When `True`, inspect `rights = judging(session, VERB_RUNGS["write"].primary)` (`"contribute"` with owner floor): if `rights is not None and not rights.admits(row["path"], row["owner_id"], row["everyone_level"])`:
       - If `session.info[ATTEMPT_KEY].gate.authority.is_anonymous`: return `refused("write", classified(ErrorKind.unauthenticated, target))`.
       - Else: return `refused("write", denied(target))` (`ErrorKind.permission_denied`).
   - Run this right after `admit(judging(session, primary), [row])` at `writes.py:354`, BEFORE `required_refusal`, `verify_append_base`, `appended`, and `_measure` — so `permission_denied`/`unauthenticated` takes precedence over `conflict`/`integrity`, zero redrives occur, and no multi-MB body is read or joined on refusal.

4. **Single-target `edit` row lock (`backend.py`, `writes.py`, `tests/lint/allowlist.py`):**
   - In `src/vfs/storage/backends/database/backend.py`:
     - Remove the 1-call delegator `_execute_append` (`backend.py:1594-1598`, replacing its single caller at `:811` with `_execute_topology`) to free 5 lines.
     - In `DatabaseStorage.edit` (`:878`): when `len(targets) == 1`, run through `self._execute_topology("edit", run, keyed)`; otherwise keep `self._execute_file_write("edit", run, keyed, Rows[Change])`.
     - Update `MODULE_LINE_BASELINE["src/vfs/storage/backends/database/backend.py"]` to match the exact new line count (`<= 1,664`).
   - In `src/vfs/storage/backends/database/writes.py`:
     - Extract shared `_lock_live_path(session, entry, target, profile)` called by both `append_rows` and single-target `edit_rows` (`len(targets) == 1`) before `_fetch_committed(...)`.
     - Register `"_lock_live_path": ("live",)` (replacing `"append_rows": ("live",)`) in `tests/lint/allowlist.py` (`PATH_STATEMENT_SIDES["writes.py"]`) and keep `writes.py <= 1,290` (lowering baseline if shorter).

5. **Docs & existing test updates:**
   - Update `documentation/reference/access-levels.md:43`: keep the existing version-history clause and add `"An append that would turn a text file into a bytes file needs contribute, as a write does."`
   - Update `append_rows` docstring (`writes.py`) and `edit` docstring (`base.py`, keeping `base.py == 3,201`).
   - Update 3 existing `write:before-apply` tests in `tests/storage/database/test_races.py:612-626, 722-737, 878-896` to use multi-target `edit(paths=[target, other], ...)` so they continue testing unlocked version/path-guard redrives without self-deadlocking under single-target `FOR UPDATE` on Postgres.
   - Update `tests/storage/database/test_writes.py:320-342` (`test_edit_statement_count_is_pinned_and_probes_no_misses`: 10 statements / 4 SELECTs for single-target edit) and `tests/models/test_models.py:1011-1013` (`TestBytesVersions.test_a_bytes_diff_row_is_refused`).

## Cost

- **Per append:** 0 extra queries on v1 → v2; 1 indexed metadata seek (`LIMIT 10`) on `(entry_id, version_number DESC)` + 1 prefix hash (offloaded at `>= MEASURE_OFFLOAD_BYTES`) on v2+. Reduces 200 × 10 B appends on a 10 KB file from ~2.2 MB to ~222 KB (~10× reduction).
- **Per historical read of a tail version:** 1 seek of at most `SNAPSHOT_INTERVAL` (10) rows (batched via `LATERAL` on Postgres and chunked `UNION ALL` on SQLite for multi-target calls) + forward join + existing SHA-256 verification.
- **Per single-target edit:** 1 row-level `FOR UPDATE` on Postgres (readers and other files never wait); multi-target edit takes no lock first.

## Tests

- `tests/storage/database/test_versions.py::test_appends_keep_their_tails`: 200 appends of 10 bytes to a 10,001-byte file (text, multibyte UTF-8 emoji/CJK, and bytes) keep ~20 snapshots and ~180 tail rows; total stored version bytes equal snapshot sizes + tail bytes; every version reads back whole via `read(version=N)` and `read_versions` (`VersionTarget`, including `holding` skip and broken chain → `not_found`) and passes hash verification; `chmod` metadata gaps and `accept_body` interleaved with appends behave cleanly; broken prefix falls back to a whole snapshot; broken tail chain refuses `vfs.unavailable.integrity` (`reason="chain"`, unsalvageable even with `verify=False`); mismatched reconstructed tail body refuses `mismatch` and salvages with `verify=False`.
- `tests/storage/database/test_ladder.py::test_add_cannot_turn_anothers_text_file_into_bytes`: `bob` at `add` appending `b"\xff"` or `b"a\x00b"` to `carol`'s text file is refused `permission_denied` (and anonymous at `add` posture is refused `unauthenticated`) with `carol`'s file untouched; `bob` at `contribute` and `carol` (owner) succeed; UTF-8 bytes appended at `add` stay text and succeed.
- `tests/storage/database/test_races.py::test_concurrent_edits_of_one_file_all_land` (SQLite + Postgres) and `test_reads_and_other_writes_return_while_an_edit_holds_its_lock` (Postgres).
- `tests/storage/database/test_writes.py::test_an_edit_of_many_targets_takes_no_lock_first` (pinning zero `FOR UPDATE` on multi-target edit and `FOR UPDATE` on single-target edit via Postgres SQL compilation).

## Scope

- **In:** `src/vfs/models/{version,rows}.py`, `src/vfs/storage/backends/database/{staging,write_checks,writes,versions,version_reads,backend}.py`, `documentation/reference/access-levels.md`, `src/vfs/base.py` (docstring), `tests/lint/allowlist.py`, and the tests above.
- **Out:** Byte-bounded delta chains, trash sweep slicing (Piece 6).

## One line

Appends archive only added tail bytes within `SNAPSHOT_INTERVAL` with verified forward reconstruction, `add`-rung callers cannot flip another user's text file to bytes, and single-target `edit` takes a row lock so concurrent edits of one file all land.
