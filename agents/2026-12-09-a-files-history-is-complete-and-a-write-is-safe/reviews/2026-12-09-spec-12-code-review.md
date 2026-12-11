# Spec 12 Code Review

Reviewed commit `f258f83d` on branch `a-files-history-is-complete-and-a-write-is-safe` against `12-append-delta-history-and-edit-row-lock.md`.

## Verdict

Needs fixes.

Audit found 2 High and 2 Medium findings, all reproduced via live probes against `DatabaseStorage` and `Version`. Forward tail-chain reconstruction (`version_reads.py`), Postgres `LATERAL` / SQLite `UNION ALL` / `_lock_live_path` SQL compilation, `SNAPSHOT_INTERVAL` boundary counting, `chmod` gaps, source switches, single-target `edit` locking, and `tests/lint/` (55/55 passed) are otherwise solid.

## Findings

1. **[High] Healthy versions permanently corrupted when an append follows a recovery overwrite of a mismatch-damaged file**
   - **Location:** `src/vfs/storage/backends/database/versions.py:559-602`, `667-703` (`_mint_replaced_page`, `_recent_archived_meta`, `_tail_anchor`)
   - **Details:** When a mismatch-damaged live file (`v1` stored `"lineX\n"` with `content_hash=sha256("line1\n")`) is overwritten with healthy `v2="line1\nline2\n"`, `v1` is archived as a snapshot holding `"lineX\n"` beside `content_hash=sha256("line1\n")`. A subsequent append (`v3`) inspects only `v1`'s metadata, proves `sha256("line1\nline2\n"[:6]) == v1.content_hash`, and archives `v2` as a tail (`"line2\n"`), discarding `"line1\n"`. Reading `v2` then reconstructs `"lineX\nline2\n"` and fails `mismatch`; even `verify=False` returns `"lineX\nline2\n"`.
   - **Fix:** When anchoring the first tail directly onto a snapshot (`tails_above == 0`), fetch and verify the snapshot anchor's stored payload hashes to `prev["content_hash"]` (offloaded at `>= MEASURE_OFFLOAD_BYTES`) before accepting it as an anchor; fall back to `is_snapshot=True` if it does not match.

2. **[High] Healthy versions permanently turned unreadable (`reason="chain"`, unsalvageable) when anchoring onto a NULL-payload archived row**
   - **Location:** `src/vfs/storage/backends/database/versions.py:667-703` (`_recent_archived_meta`, `_tail_anchor`)
   - **Details:** When a missing-body live file (`v1` archived with `is_snapshot=True, content=None, size_bytes=0, content_hash=sha256(b"")`) is overwritten with healthy `v2="hello"`, a subsequent append (`v3`) checks only metadata, trivially matches `sha256(b"")`, and archives `v2` as a tail anchored on NULL-payload `v1`. Reading `v2` fails `reason="chain"` (unsalvageable even with `verify=False`). The same applies to `bytes` files and any intermediate tail row with a NULL payload.
   - **Fix:** Project `v.c.content.is_not(None).label("has_content")` and `v.c.data.is_not(None).label("has_data")` in `_recent_archived_meta` and require payload presence on every row walked in `_tail_anchor`.

3. **[Medium] Refused `add`-rung source-flip append still SQL-joins `vfs_content`/`vfs_blobs` and transfers the full stored body**
   - **Location:** `src/vfs/storage/backends/database/writes.py:366-380` (`append_rows`)
   - **Details:** Spec 12 requires refusal before any body is read or joined. `append_rows` called `_fetch_committed(..., with_data=True)` (joining `vfs_content` and `vfs_blobs`) before running `append_source_change_refusal`.
   - **Fix:** Project `(entry_id, path, kind, source, owner_id, everyone_level)` in `_lock_live_path` (still one `SELECT ... FOR UPDATE` on `vfs_entries`, zero extra queries on the happy path) and run `admit(judging(session, primary), [locked])` + `append_source_change_refusal(...)` before `_fetch_committed(..., with_data=True)`.

4. **[Medium] `Version.stored_payload()` and `Version.reconstruct()` fail on valid append tail `Version` instances**
   - **Location:** `src/vfs/models/version.py:207-250` (`Version.stored_payload`, `Version.reconstruct`)
   - **Details:** `Version._validate_shape` and its docstring allow append tail rows (`is_snapshot=False, version_diff=None, content=...`), but `stored_payload()` still assumes `self.content if self.is_snapshot else self.version_diff`, raising `ValueError` on valid text tail rows and breaking `Version.reconstruct()`.
   - **Fix:** Return `self.content` in `stored_payload()` for text tail rows (`not self.is_snapshot and self.version_diff is None and self.content is not None`), and reconstruct tail slices forward alongside unified diffs in `Version.reconstruct()`.
