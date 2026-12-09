# Non-laundering writes: edits and appends refuse damaged bases, overwrites heal and preserve evidence

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe` at `5c680ba4`. This is the second small spec of piece 2 in [this work directory](overview.md), completing landing 2 of [the non-laundering writes spec](../2026-11-25-every-written-row-reports-its-hash-and-no-verb-launders-a-damaged-body/spec.md) (`175-2`, roadmap story K3, kernel ruling 9 and D8), adapted to the piece-1 body-start version layout (`01-body-start-attribution-and-diff-stats.md`) and the ruling that `vfs_versions.content_hash` stays `NOT NULL`.

## The outcome wanted

No mutating verb silently launders a corrupted body under a fresh hash:

- `edit` and `write(append=True)` refuse a damaged file (`missing`, `unhashed`, `mismatch`) across two confirmation attempts with `vfs.unavailable.integrity` (`retryable=False`) before mutating any row in the mount batch.
- Plain `write` proves an apparent identical rewrite against the actual stored bytes before settling it as `unchanged`, so rewriting the original trusted bytes over a damaged or missing file repairs it instead of silently returning `unchanged`.
- An authorized whole-body overwrite over a damaged file succeeds (`success=True`), advances the version, preserves the damaged pre-image in `vfs_versions` under its old recorded hash as evidence (readable via `read(path, version=old, verify=False)`), and attaches one `ErrorKind.integrity` warning (`Severity.warning`) naming the displaced version and `vid`.
- Local `copy` on SQLite preserves raw text octets (including malformed UTF-8) verbatim without crashing or hashing.

## Builds on

- Landing 1 of `175-2` (already on `dev`): `written`, `observe_staged`, `observe_settled` in `src/vfs/storage/backends/database/serialized.py` populate `content_hash` on returned file observations from `write`, `edit`, `copy`, and `move`.
- [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md) — body-start rows (`body_is_live=True`) completed in place on replace in `src/vfs/storage/backends/database/versions.py:186-391`, with `vfs_versions.content_hash NOT NULL`.
- [04-salvage-read.md](04-salvage-read.md) — `BodyCheck`, `Finding`, and `read(path, version=N, verify=False)`.
- Deletes semantics (already on `dev`): deleted rows yield their live path so a new create has no live pre-image.

## What the code does today

- `edit_rows` (`src/vfs/storage/backends/database/writes.py:279-319`) and `_stage_edits` (`writes.py:1395`) read the live text body without verifying its hash against `vfs_entries.content_hash`; editing a corrupted file commits a new version and stamps a fresh hash over the corrupted text.
- `append_rows` (`writes.py:320-418`) extends the locked live body without checking its hash or presence, laundering corrupted prefixes under a new hash.
- `_same_material` (`src/vfs/storage/backends/database/staging.py:553`) compares only metadata digests, so writing the original bytes over a corrupted or missing body settles as `unchanged` and leaves the damage in place.
- `_upsert_layer` / `_catch_retry_layer` (`writes.py:595-768`) can absorb a rival's create without capturing the rival's pre-image hash.
- `_mint_replaced_page` (`src/vfs/storage/backends/database/versions.py:257-345`) reads pre-images as `Text` on SQLite, skips archiving when the measured pre-image matches the incoming digest, and emits no integrity warnings.
- `_copy_bodies` (`src/vfs/storage/backends/database/topology.py:577`) copies text rows as `Text` rather than preserving raw SQLite bytes.

## Decisions

1. **Verify every distinct edit target before applying any replacement.**
   - Keep admission, miss classification, required-`vid` checks, directory refusals, and bytes-source `wrong_kind` refusals ahead of body verification.
   - Fetch live text content via `CAST(content AS BLOB)` when `profile.content_bytes` is `True` so invalid UTF-8 reaches `BodyCheck` instead of crashing SQLite.
   - Verify each distinct live edit target's pre-image through a call-scoped `BodyCheck` (created outside `with_retry` in `DatabaseStorage.edit`). Stable damage confirms across two fresh snapshots and returns non-retryable `ErrorKind.integrity` per damaged target in input order, with zero committed mutations in the mount batch. A hash-matching non-UTF-8 text pre-image returns non-retryable `ErrorKind.unavailable` (`"the stored text is not UTF-8"`).
   - Run verification and edit application in the existing edit worker hop (`writes.py:310`), reusing verified pre-image metrics on `StagedEntry` so the history mint does not re-hash healthy edit bases.

2. **Verify the locked live body before appending.**
   - In `append_rows`, after locking the occupied live file and checking preconditions (`if_absent` / `if_vid` on non-empty tails), verify the live file's authoritative body (`vfs_content.content` for text, `vfs_blobs.data` for bytes; a rendering cannot stand in for a missing blob) through a call-scoped `BodyCheck` (even for an empty tail).
   - A confirmed fault (`missing`, `unhashed`, `mismatch`) aborts the attempt and returns `ErrorKind.integrity` (`retryable=False`) with zero mutations. For an empty tail with a stale `if_vid`, a healthy unchanged file stays a no-op while a damaged file fails the `if_vid` guard.
   - On a free path, authorized create-by-append proceeds directly with no pre-image check.

3. **Prove apparent no-op plain writes against actual stored bytes before dropping them.**
   - After `admit_staged` identifies live targets where `_same_material` suggests no change, page only those candidate entry IDs in byte-bounded pages (`BLOB_PAGE_BYTES`, `membership_budget`) and compare the authoritative stored bytes (using `CAST(content AS BLOB)` on SQLite) against the supplied payload.
   - Candidates whose stored bytes truly exist and equal the supplied bytes (with non-null matching `content_hash`) settle as `unchanged` (preserving version, even under a stale `if_vid`).
   - Candidates whose stored body is missing, unhashed, or differs from the supplied bytes remain staged as updates subject to their ordinary `if_vid` guard: writing the original bytes over a corrupted or missing file heals it, and writing supplied bytes that happen to match the corrupted bytes still advances the version, archives the damaged evidence, and emits the warning.
   - Carry verified pre-image disposition on `StagedEntry` so edit/append bases and proven no-ops are never checked twice.

4. **Redrive on an unseen competing create rather than clobbering without pre-image facts.**
   - Carry `base_source`, `base_version`, and `base_content_hash` (including explicit `None`) from the admitted snapshot on `StagedEntry`.
   - When an unconditional file create loses arbitration to a rival (either native upsert returning a rival `entry_id` or catch-and-retry hitting a rival occupant), roll back the attempt and raise `StaleSnapshot` so `with_retry` re-reads the fresh snapshot with the rival's true rights, version, and recorded hash (preserving exclusive-create `exists`, `wrong_kind`, and directory adoption).

5. **Archive damaged pre-images under the piece-1 body-start layout while keeping `vfs_versions.content_hash NOT NULL`.**
   - In `versions.py` (`_mint_replaced_page`), fetch pre-images with `CAST(content AS BLOB)` on SQLite when `profile.content_bytes` is `True`.
   - Classify each displaced live pre-image against the entry's admitted `base_content_hash` and `base_source` (reusing verified metrics in hand for edits/appends and applying `offloaded_per_call` across each page):
     - **Healthy identical pre-image:** never reaches replacement (settled by decision 3).
     - **Damaged `mismatch` pre-image** (recorded `base_content_hash` is non-null and differs from measured bytes): complete the displaced body-start row with the **old recorded `base_content_hash`** and the **raw pre-image bytes as found** (on SQLite, storing raw octets including invalid UTF-8 via `CAST(:raw AS TEXT)` so SQLite preserves the exact bytes without replacement decoding), `body_is_live=False`, `is_snapshot=True`, and `lines_added`/`lines_removed` (`None` when the raw pre-image is invalid UTF-8 or bytes); mint the new live-body row at the new version; return one `ErrorKind.integrity` warning (`Severity.warning`, `reason="mismatch"`, old `version` and `vid`, `expected_hash=base_content_hash`, `actual_hash=measured_hash`).
     - **Damaged `missing` pre-image** (body row absent): complete the displaced body-start row with `content=None`, `data=None`, `size_bytes=0`, `lines=0`, `is_snapshot=True`, `body_is_live=False`, and `content_hash = base_content_hash` (or `content_digest(b"")` if `base_content_hash` was also `None` so `NOT NULL` holds); emit `Severity.warning` with `reason="missing"`.
     - **Damaged `unhashed` pre-image** (`base_content_hash is None` with a present body): honoring the piece-1 ruling that `vfs_versions.content_hash` stays `NOT NULL`, complete the displaced body-start row with the pre-image payload and its recomputed digest (`content_digest(raw_body)`), and emit `Severity.warning` with `reason="unhashed"`, `expected_hash=None`, `actual_hash=None`.
   - Buffer mint warnings per attempt and attach them in `_finish` only after all guards, body writes, and parent bumps commit; a rolled-back batch exposes neither archived evidence nor warnings.

6. **Preserve raw text octets on SQLite local `copy`.**
   - In `topology.py::_copy_bodies`, select SQLite `vfs_content.content` via `CAST(content AS BLOB)` when `profile.content_bytes` is `True` and insert via `CAST(:content AS TEXT)` (or `INSERT ... SELECT` directly within SQLite) so malformed UTF-8 text copies verbatim without crashing or hashing, and the copy fails verification identically on read.

## Cost

- **Ordinary creates and different-hash overwrites:** Statement counts stay at their existing baselines (`test_write_statement_counts_are_pinned`); `_mint_replaced_page` already reads the displaced pre-image.
- **Apparent no-op plain writes:** Adds one byte-paged body proof `SELECT` over only the candidate unchanged entry IDs (bounded by `BLOB_PAGE_BYTES` and `membership_budget`). For a 10,000-row batch of apparent no-ops at the 4 KB median (~40 MB), body fetches stay bounded to `BLOB_PAGE_BYTES` per page with zero mutations.
- **Edits and appends:** One `content_digest` pass over the distinct live bases already fetched (in the existing edit worker hop, or offloaded at `MEASURE_OFFLOAD_BYTES` for appends); zero extra hash pass in the history mint. Stable damage costs two attempts and zero writes.
- **Locks:** No new table locks or serialization points; `writes.py` stays at or below its `MODULE_LINE_BASELINE` (`1431` lines) by placing pre-image proof/verification helpers in `integrity.py` or a dedicated `write_checks.py` module.

## Tests

Write before implementation; extend `IntegrityContract` (`tests/support/integrity_contract.py`) on memory, SQLite, and Postgres legs:

- `IntegrityContract::test_transfer_preserves_a_fault`: copy over mismatch, missing, unhashed, and (on SQLite) malformed UTF-8 text preserves exact bytes/hashes with zero digests and reads back as `integrity`.
- `IntegrityContract::test_edit_or_append_refuses_the_damaged_base`: covers `missing`, `unhashed`, `mismatch`, empty vs missing text, repeated edit targets, bytes append, missing blob beside a rendering, restamped invalid UTF-8, and repair between confirmation attempts.
- `IntegrityContract::test_overwrite_reports_and_archives_the_displaced_version`: overwrites damaged files with original bytes, different bytes, and as-found bytes (plus source switches); verifies healed live read, `Severity.warning` naming old `version`/`vid`, archived evidence in `vfs_versions` (salvageable via `read(path, version=old, verify=False)`), no warning on repeat identical write, and SQLite raw malformed UTF-8 archival.
- `IntegrityContract::test_a_failed_guard_discloses_no_body_fault`: denied authority, stale `if_vid`, create-only `if_absent` collision, and late-guard failure in a mixed batch disclose no damage and leave zero warnings or versions.
- `tests/storage/database/test_writes.py`: competing create arbitration redrive (`TestArbitration`), bounded proof/hash counts at small budgets and 10,000-row no-op/change mixtures (`TestWriteMechanics`, updating `test_an_identical_rewrite_runs_the_snapshot_and_nothing_else` for the added proof select).

## Scope

- **In:** `src/vfs/storage/editing.py`, `src/vfs/storage/backends/database/{backend,integrity,staging,writes,versions,topology}.py` (plus a new `write_checks.py` if needed to keep `writes.py <= 1431`), `src/vfs/base.py` docstrings (`write`, `edit`, `copy`, `move`), and the tests above. No `SCHEMA_FORMAT_VERSION` bump.
- **Out:** `accept_body` (Spec 06), delta-only append history (Piece 4), cross-mount copy (Piece 3), and ranged-read `range_verified` (Piece 5).

## One line

`edit` and `append` refuse damaged bases without mutating, apparent no-op writes prove stored bytes equal before dropping, and overwrites heal while archiving damaged pre-images with a warning.
