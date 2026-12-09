# Body-start attribution and text diff sizes are recorded on every file version

Built on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe` against `dev` at `c6a16bb41`. It is the first small spec of piece 1 in [this work directory](overview.md), serving [roadmap story K8](../../context/standards/roadmap.md) and drawing on decision 5 of [the 2026-11-25 version-listing draft](../2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each/spec.md). It rests on the landed vid mint, the landed deletes schema and the version mint in `src/vfs/storage/backends/database/versions.py`.

## The outcome wanted

Every file created, copied, overwritten, edited or appended leaves a body-start row in `vfs_versions` credited to the authority that wrote that body, with its edit timestamp, body source (`text` or `bytes`) and, for text files, the number of lines added and removed. The current body is stored once, in `vfs_content` or `vfs_blobs`, never duplicated into `vfs_versions` until a later write replaces it. When a later write replaces the body, the previous live-body row is completed in place with the replaced pre-image bytes and cleared of its live flag, while the new body opens a fresh live-body row under the entry's new version.

## Builds on

- Landed on `dev`: `vfs_versions` and `vfs_version_subjects` in `src/vfs/models/rows.py:555-586`, `SCHEMA_FORMAT_VERSION = 32` (`src/vfs/models/rows.py:143`), `Version` and `measure_text`/`measure_bytes`/`content_digest` (`src/vfs/models/version.py:48-194`), `mint_versions` (`src/vfs/storage/backends/database/versions.py:67-213`), `_apply` (`src/vfs/storage/backends/database/writes.py:510-555`), `_execute_copy` (`src/vfs/storage/backends/database/topology.py:487-563`) and `offloaded_per_call` (`src/vfs/offload.py`).
- Builds before [02-versions-listing.md](02-versions-listing.md) and [03-prior-version-read.md](03-prior-version-read.md), which read the rows this spec writes.

## Terms

- **Body-start label.** The entry revision at which a file's body and source were first stored. Metadata-only updates, `chmod`, `move`, `delete` and `restore` advance `vfs_entries.version` without changing the body, leaving a gap between body-start labels.
- **Live-body row.** A `vfs_versions` row with `body_is_live=True`, `is_snapshot=True`, and all three payload columns (`content`, `version_diff`, `data`) null. Its body lives in `vfs_content` or `vfs_blobs`.
- **Completed row.** A `vfs_versions` row with `body_is_live=False` whose replaced body is stored in `content` (text) or `data` (bytes).
- **Diff size.** The pair `(lines_added, lines_removed)` on a text version row, counting lines inserted and removed relative to the previous text body.

## What the code does today

- `vfs_versions` has no `source`, `body_is_live`, `lines_added` or `lines_removed` column, and `SCHEMA_FORMAT_VERSION` is 32 (`src/vfs/models/rows.py:143`, `:555-576`).
- `mint_versions` runs only on replaced rows (`src/vfs/storage/backends/database/writes.py:545-550`), skips creates and copies (`src/vfs/storage/backends/database/topology.py:521-562`), stamps `version_number = staged.version - 1` (`src/vfs/storage/backends/database/versions.py:146`), and credits the *replacing* authority rather than the author of the replaced body (`versions.py:184-187`).
- A move between writes shifts `staged.version - 1` onto the move's revision rather than the revision that originally stored the body.
- `Version.stored_payload()` assumes every row carries a non-null `content` or `version_diff` (`src/vfs/models/version.py:196-202`).
- `writes.py` is at its exact `MODULE_LINE_BASELINE` of 1,435 lines (`tests/lint/allowlist.py:35`), so write-path version wiring must stay within that budget or move helpers into `versions.py`.

## The problem

Today `vfs_versions` loses the creator of v1, attributes every replaced body to the next writer instead of its own writer, mislabels a body replaced after a move or `chmod`, and records no diff size. Any `versions()` listing or `read(version=N)` built on today's rows would report the wrong writer, the wrong revision label and no change summary.

At the reference deployment of `AGENTS.md`, 10,000,000 files and 1,050,000 writes per day are the multiplier. Duplicating every live body into `vfs_versions` at creation would add 3 to 7 TB of storage, and computing an unbounded diff on an enormous file on the event loop would stall concurrent readers.

## Decisions

1. **Extend `vfs_versions` and advance `SCHEMA_FORMAT_VERSION` to 33.** Add four columns to `vfs_versions` (`src/vfs/models/rows.py:555-576`): `source` (`String(8)`, `nullable=False`, default `"text"`), `body_is_live` (`Boolean`, `nullable=False`, default `False`), `lines_added` (`Integer`, `nullable=True`) and `lines_removed` (`Integer`, `nullable=True`). Keep `content_hash` `nullable=False`. Mirror the four fields on `Version` (`src/vfs/models/version.py:96-122`), with defaults `source: Source = "text"`, `body_is_live: bool = False`, `lines_added: int | None = None`, `lines_removed: int | None = None`. Validate on `Version` that a `body_is_live=True` row carries `is_snapshot=True` and all three payload columns (`content`, `version_diff`, `data`) equal to `None`. Update `Version.stored_payload()` to raise `ValueError` naming a live-body row if called on one. Advance `SCHEMA_FORMAT_VERSION` from 32 to 33 (`src/vfs/models/rows.py:143`); existing format-32 mounts are refused on first touch as today. Decided 2026-12-09: keeping `content_hash` `NOT NULL` ensures every stored version row is hash-verifiable on read; if a live file row ever holds a null hash when replaced, its pre-image hash is recomputed from the stored bytes before archiving.

2. **Mint a live-body row when a file body is created or copied.** Every fresh file created by `write` (and `write(append=True)` creating a new file) and every file copied by `_execute_copy` (`src/vfs/storage/backends/database/topology.py:487-562`) inserts one live-body row in `vfs_versions` at `version_number = 1` with `body_is_live=True`, `is_snapshot=True`, `content=None`, `version_diff=None`, `data=None`, its `source`, `content_hash`, `size_bytes`, `lines`, `created_at=now`, `grant_revision`, the writer's attribution (`actor`, `provenance`, `source_identity`), and its `vfs_version_subjects` rows, in the same transaction. Normalize `authority=None` to `Authority.system()` so trusted storage calls credit `system` with empty subjects, preserving `anon` with its sole subject. For a text create or copy, set `lines_added = lines` and `lines_removed = 0`; for a bytes create or copy, set `lines_added = None` and `lines_removed = None`. Directories mint no version rows. For a copied file whose source somehow had a null `content_hash`, compute `content_digest` from the copied body bytes while `_copy_bodies` holds them.

3. **On a material replacement, complete the previous live-body row in place and open a new live-body row.** When `_apply` replaces a file's body or source (an overwrite, `edit`, `append`, `absorb`, or a create that clobbered a rival), `mint_versions` runs under the held entry locks before `_replace_bodies`:
   - Read the pre-image body (reusing `staged.base_content` / `staged.base_data` when already in hand, otherwise fetching in `BLOB_PAGE_BYTES` / `membership_budget` slices).
   - Skip rows whose material did not change (identical `source` and identical body hash — comparing both `source` and `content_hash` so a text-to-bytes or bytes-to-text switch with identical bytes still mints a new version).
   - Locate each replaced entry's current live-body row (`WHERE entry_id IN (...) AND body_is_live = TRUE`). Update that row in place: set `body_is_live = False`, store the pre-image in `content` (for text) or `data` (for bytes), keep its original `version_number`, `actor`, `subjects`, `provenance`, `source_identity`, `grant_revision`, `created_at`, `lines_added` and `lines_removed` untouched, and refresh `content_hash`, `size_bytes` and `lines` from the pre-image metrics (so a null or stale hash on the live row is repaired to the real pre-image digest).
   - If a legacy/damaged live file has no `body_is_live=True` row (which cannot happen on a healthy format-33 mount), fall back to inserting the completed pre-image row at `staged.version - 1` so no history is lost.
   - Insert the new live-body row at `version_number = staged.version` with `body_is_live = True`, `is_snapshot = True`, null payloads, the new body's `source`, `content_hash`, `size_bytes`, `lines`, the replacing authority's attribution and `vfs_version_subjects`, `created_at = now`, and the computed diff size from decision 4.
   - A metadata-only update, `chmod`, `move`, `delete`, `restore`, aborted claim or unchanged write mints no version row and leaves the live-body row untouched at its original body-start label.

4. **Compute text diff sizes `(lines_added, lines_removed)` at write time with bounded cost.** Put one pure helper `line_diff_stats(old: str, new: str) -> tuple[int, int]` in `src/vfs/models/versioning.py` using `difflib.SequenceMatcher(None, old.splitlines(keepends=True), new.splitlines(keepends=True), autojunk=False)` and summing inserted/deleted line counts from `get_opcodes()` (`replace` counts both deleted old lines and inserted new lines; `insert` counts new lines; `delete` counts old lines).
   - **Create / copy of a text file:** `(lines, 0)`, zero diff work.
   - **Append to a text file:** computed in O(1) without diffing — if the existing text is empty, `(line_count(tail), 0)`; if the existing text ends with `\n`, `(line_count(tail), 0)`; if the existing text does not end with `\n` and `tail` is non-empty, the last line is modified so `lines_removed = 1` and `lines_added = line_count(tail)` (the joined line plus any additional lines in `tail`).
   - **Overwrite / edit of a text file onto a text pre-image:** call `line_diff_stats(old_text, new_text)` when `len(old_utf8) + len(new_utf8) <= DIFF_STATS_MAX_BYTES`, where `DIFF_STATS_MAX_BYTES: Final = 1_048_576` (1 MiB). When the combined size of a pair exceeds `DIFF_STATS_MAX_BYTES`, store `lines_added = None, lines_removed = None` so a single huge text file never stalls a write batch. When a batch's eligible diff pairs total at least `MEASURE_OFFLOAD_BYTES` (100,000 bytes), compute all eligible pairs in one `offloaded_per_call` worker hop per mint page (`src/vfs/offload.py`).
   - **Bytes files and text ↔ bytes source switches:** store `lines_added = None, lines_removed = None`.

5. **Keep `writes.py` within `MODULE_LINE_BASELINE`.** Place live-row creation, live-row completion, copy-version minting and diff-stat computation in `src/vfs/storage/backends/database/versions.py`, calling into it from `writes.py` and `topology.py` with minimal call-site lines.

## Cost

- **Per file write** (1,050,000 writes/day):
  - Create adds one narrow `vfs_versions` row (no body bytes) plus at most `MAX_SUBJECTS` rows in `vfs_version_subjects`, bulk-inserted in `rows_per_statement` chunks (one statement per ~1,800 rows at SQLAlchemy's 32,700 bind budget; ~6 statements for a 10,000-file batch). Zero duplicated live bytes across 10,000,000 files.
  - Replacement adds one chunked `SELECT` for current `body_is_live` row keys, one bulk/chunked completion `UPDATE` of the prior live rows (bounded by `BLOB_PAGE_BYTES` and `membership_budget`), and one narrow bulk `INSERT` for the new live rows + subjects.
  - Text diff stats on the 4 KB median (~80 lines) take under 0.1 ms per file; batches over 100 KB offload off the event loop in one hop per page; files whose combined old+new size exceeds 1 MiB skip diffing and store `None`.
- **Per lock:** Runs inside the existing write or copy transaction under the already-held entry locks; introduces no new table lock, no new serialization point and no reader stall.
- **Per verb call / per index visit:** Zero added cost on reads, listings, search or rebuild.

## Left as it is

- Public `versions()` and `read(version=N)` are not added here; they live in [02-versions-listing.md](02-versions-listing.md) and [03-prior-version-read.md](03-prior-version-read.md).
- Evidence preservation when overwriting a tampered/damaged body (warning on mismatch and keeping the recorded damaged hash) belongs to piece 2.
- History packing (`is_snapshot=False` forward diffs) remains out of 0.1.0.

## Tests

Write these tests before implementation, running the database contract on memory, SQLite file and Postgres legs:

- `tests/models/test_versioning.py::test_line_diff_stats_counts_added_and_removed_lines` — create, identical, pure insert, pure delete, in-place replace, trailing-newline changes, and append O(1) parity against `line_diff_stats`.
- `tests/models/test_models.py::test_version_live_body_shape_validation` — `Version` accepts `body_is_live=True` with null payloads and rejects `body_is_live=True` with `content`/`data`/`version_diff` or `is_snapshot=False`; `stored_payload()` raises on a live-body row.
- `tests/storage/database/test_versions.py::test_create_copy_and_replace_record_body_start_attribution_and_diff_stats` — write as Alice (v1 live row with Alice, `lines_added=N, lines_removed=0`, null payload), `move` (v2, no new version row), `chmod` (v3, no new version row), overwrite as Bob (v1 completed in place with v1 text and Alice's attribution; v4 live row opened with Bob and exact `lines_added`/`lines_removed`), append as Carol (v4 completed, v5 live row with Carol and exact append diff stats), copy as Dave (fresh entry gets v1 live row credited to Dave), bytes create/overwrite (`source="bytes"`, `lines_added=None, lines_removed=None`), text↔bytes switch with identical bytes mints a new version, and directories mint zero rows.
- `tests/storage/database/test_versions.py::test_null_entry_hash_recomputes_pre_image_hash_on_replace` — planting `content_hash = NULL` on a live file row and overwriting it archives a completed version row with the recomputed SHA-256 of the pre-image bytes.
- `tests/storage/database/test_versions.py::test_oversized_text_overwrite_skips_diff_stats` — overwriting a pair above `DIFF_STATS_MAX_BYTES` commits with `lines_added=None, lines_removed=None`.
- `tests/storage/database/test_versions.py::test_schema_v33_refuses_v32_mount` — opening a format-32 database fails on first touch with `vfs.unavailable.schema`.

## Scope

In: `src/vfs/models/{rows,version,versioning}.py`, `src/vfs/storage/backends/database/{versions,writes,topology}.py`, `tests/models/{test_models,test_versioning}.py`, `tests/storage/database/test_versions.py`, and existing version/schema tests that pin `SCHEMA_FORMAT_VERSION` or the old replacer-attributed behavior.

Out: `versions` verb ([02-versions-listing.md](02-versions-listing.md)), `read_versions` and `read(version=N)` ([03-prior-version-read.md](03-prior-version-read.md)), salvage read and non-laundering warnings (piece 2).

## Not checked

Postgres leg execution and full `scripts/ci.sh` await implementation and CI; current facts were read from `dev` at `c6a16bb41`.

## One line

Every file create, copy and body replacement records a body-start version row credited to its actual writer with its edit timestamp and text diff size, without duplicating the live body.
