# Spec 14: Ranged-read integrity and `range_verified`

Part of Item 7 ([overview](overview.md), Piece 5); amended after [Spec 14 design review](reviews/2026-12-09-spec-14-design-review.md). Implements [2026-11-25 a ranged read reports whether the stored body passed its hash check](../../2026-11-25-a-ranged-read-meets-the-integrity-check/spec.md) on top of Spec 13.

## Outcome wanted

A caller reading any byte range of a file gets:
1. The exact whole-read integrity verdict whenever the fetched raw window proves it contains the complete stored source (matching hash → `range_verified=True`; mismatch → confirmed `vfs.unavailable.integrity` refusal, or salvage slice with warning and `range_verified=False`).
2. Structural source faults (`missing` body row, `unhashed` entry) reported at any offset or length—even a 1-byte or 0-byte request—with `missing` winning when both faults exist.
3. A readable proper partial native source served without hashing the whole file, carrying `range_verified=False` and rendering `, source hash unverified` inside the slice marker.
4. Derived ranged reads (mounts without `read_range`, generic database floor) preserving the verification evidence of their underlying ordinary read, without a second read or digest.
5. Explicit salvage (`verify=False`) of an undecodable partial UTF-8 source (hashed or `unhashed`) fetching the full stored source in bounded membership chunks via `content_for_entries` for only those admitted rows, checking it through `BodyCheck`, and slicing the U+FFFD replacement text in UTF-8 coordinates.

## Decisions

### 1. `range_verified` field on `EntryRow` and slice rendering

- `src/vfs/models/entry.py`:
  - Add `range_verified: bool | None = None` beside `range_start` and `range_length` on `EntryRow`.
  - Add `"range_verified"` to `ENTRY_ROW_QUERY_FIELDS` and `_SLICE_BODY_FIELDS` (so `fused_with` carries `range_verified` atomically with the selected body and bounds).
- Update schema pins in `tests/results/test_rows.py` (`_ENTRY_FACTS`) and `tests/storage/database/test_replays.py` (`_ENTRY_ROW_RULES`, `"range_verified": "boolean"`).
- `src/vfs/storage/slicing.py`:
  - Expand `RANGE_FIELDS = frozenset({"range_start", "range_length", "range_verified"})`.
  - Every delivered ranged body (including empty slices and empty renderings) populates `range_verified` in both value and `populated` mask:
    - `True`: a whole-source hash comparison matched for the version supplying this row.
    - `False`: no whole-source hash match backs the slice (partial native source, bytes rendering, storage without `read_check`, or salvaged fault).
  - No delivered body → none of `RANGE_FIELDS` in `populated`.
- `src/vfs/results/slice_marker.py`:
  - When `row.range_verified is False`, append `", source hash unverified"` inside the closing bracket, e.g. `[slice: bytes 0–4 of 32; next offset=4, source hash unverified]` or `[slice: bytes 0–0, source hash unverified]`.
  - When `row.range_verified is True` or `None`, omit the note.

### 2. Completeness probe in SQL (`source_ends_in_window`)

In `src/vfs/storage/backends/database/slices.py`:

- Add `SOURCE_ENDS: Final = "source_ends_in_window"`.
- Add `source_ends_in_window(column: ColumnElement[Any], *, start: int, end: int, is_text: bool, form: BodySlice, stored_length: str) -> ColumnElement[bool]`:
  - Consider the raw fetched window `[w, e)` before UTF-8 snapping (`w = span.offset, e = min(span.offset + span.length, SQL_INT_MAX)` for raw `data`; `w = window.offset, e = min(window.offset + window.length, SQL_INT_MAX)` for `content` where `window = text_window(*span, SQL_INT_MAX)`).
  - If `w > 0`: return `false()` (0 binds; no engine probe needed).
  - If `e >= SQL_INT_MAX`: return `true()` (0 binds; avoids 32-bit `start = e + 1` overflow).
  - Otherwise (`w == 0` and `e < SQL_INT_MAX`):
    - Ask `content_slice(column, offset=e, length=1, form=form)` (for text) or `data_slice(column, offset=e, length=1, form=form)` (for raw data) for 1 byte at offset `e`.
    - Apply `getattr(func, stored_length)(probe)` (`"length"` on SQLite, `"octet_length"` on Postgres — both verified on `DialectProfile.stored_length`).
    - Return `func.coalesce(length_expr, literal_column("0")) == literal_column("0")` (evaluates to `True` iff no byte exists at offset `e`; worst-case total fixed binds = `3 + 3 = 6`, inside `_FILTER_BIND_RESERVE = 32`).
- Delegate cut-column + `SOURCE_ENDS` expression assembly from `src/vfs/storage/backends/database/reads.py::_cut_projection` to a helper in `slices.py` so `reads.py` stays at or below its exact `MODULE_LINE_BASELINE` of 1,047 lines (updating `tests/lint/allowlist.py` if it shrinks).
- `mapping[BODY_PRESENT]` (`tables.content.c.entry_id` / `tables.blobs.c.entry_id`, typed `ULIDKey()`) is already the decoded 26-char `EntryId` string for every present body row, requiring zero extra columns and zero ULID decoding.

### 3. Native ranged integrity screening (`integrity.py::BodyCheck.screen_ranged` & `point_reads.py`)

Add a dedicated `BodyCheck.screen_ranged(...)` in `src/vfs/storage/backends/database/integrity.py` (so `tests/support/integrity_contract.py`'s `counts` fixture observes all ranged digests and offload hops) called from `_point_rows` when `span is not None` and `profile.body_slice is not None`:

- Pass `checked=checked` (i.e. `check is not None`) to `mappings_by_path` so `_cut_projection` includes `SOURCE_ENDS`.
- Update `point_reads.py`'s module docstring (lines 5–6) to reflect ranged integrity checking.
- Pipeline order in `BodyCheck.screen_ranged` (at most **one `offloaded_per_call` hop** and **one `check.confirm` batch** per attempt):
  1. Deduplicate admitted targets via `rows = dict(passed)` (preserving target multiplicity when emitting rows).
  2. Skip non-source rows (bytes file's `content` rendering, or `data` on a text file) — never hash or decode renderings inside `BodyCheck`; leave renderings to `_cut_rows`'s `snap_text` + decode with `range_verified=False`.
  3. For each source target (`("content" in fetched and mapping["source"] == "text")` or `("data" in fetched and mapping["source"] == "bytes")`):
     - Determine body presence strictly from `mapping[BODY_PRESENT] is not None` (never `mapping[field] is None`, because SQLite returns `NULL` for slices of a present empty body!). Normalize present `None` slice values to `b""`.
     - **Structural faults first (any range, zero hashes):**
       - `mapping[BODY_PRESENT] is None` → finding `"missing"` (wins over `"unhashed"` when both exist; never salvageable).
       - Else `mapping["content_hash"] is None` → finding `"unhashed"`.
     - **Complete source (`bool(mapping[SOURCE_ENDS])` is `True`):**
       - Queue the full raw window (`mapping[field] or b""`) for whole-source digest (and strict/replacement decode for text **before** snapping, even if the requested sub-range is ASCII).
     - **Proper partial source (`bool(mapping[SOURCE_ENDS])` is `False`, present):**
       - Hashed: no hash comparison; for text, test `snap_text(...)` + `.decode()` now. If valid, serve with `range_verified=False`. If `UnicodeDecodeError`:
         - Under `verify=True`: omit row with nonretryable `ErrorKind.unavailable`, `Severity.error`, detail `"the stored text is not UTF-8"`, zero hashes and no confirmation redrive.
         - Under `verify=False`: record `mapping[BODY_PRESENT]` for the bounded `content_for_entries` fetch below.
       - `unhashed`: under `verify=True`, already refused by the `"unhashed"` finding above (zero decode error, zero full fetch). Under `verify=False`, test `snap_text(...)` + `.decode()`; if `UnicodeDecodeError`, also record `mapping[BODY_PRESENT]` for the bounded `content_for_entries` fetch below.
  4. **Targeted full-body fetch (only when `verify=False` and undecodable partial text IDs are non-empty):**
     - Call `reads.content_for_entries(session, tables, profile, membership_budget, entry_ids)` once in the same session/attempt (chunked by `membership_budget`; if an ID is absent from the returned dict, record a `"missing"` finding).
     - Queue hashed full bodies for whole-source digest + replacement decode, and `unhashed` full bodies for replacement decode only (no duplicate `"unhashed"` finding).
  5. **One `offloaded_per_call` hop** across all queued complete sources, fetched malformed-partial sources, and complete/fetched `unhashed` salvage text bodies.
  6. **One `await self.confirm(findings)` batch** across all structural, complete-mismatch, and malformed-salvage-mismatch findings (raising `StaleSnapshot` on any unseen finding so the retry loop re-runs admission and version in a fresh transaction).
  7. **Outcomes:**
     - Complete source, hash matched & decodes: `range_verified=True`.
     - Complete source, hash matched & undecodable UTF-8: `verify=True` refuses `ErrorKind.unavailable` (`retryable=False`, `"the stored text is not UTF-8"`); `verify=False` slices replacement text in replacement UTF-8 coordinates with `ErrorKind.unavailable` warning and `range_verified=False`.
     - Confirmed `mismatch` or `unhashed`: `verify=True` omits with `ErrorKind.integrity` error; `verify=False` serves the requested slice (replacement UTF-8 coordinates if undecodable text) with the single `ErrorKind.integrity` warning (no duplicate decode warning) and `range_verified=False`.
     - Confirmed `missing`: always omitted with `ErrorKind.integrity` error.
     - Unchecked call (`check is None`): every delivered slice stamps `range_verified=False`.

### 4. Derived ranged reads (`read_through` and generic database floor)

- **`src/vfs/storage/slicing.py`:**
  - Give `cut_row(..., *, account: bool = True, verified: bool = False)` and `slice_rows(..., *, checked: bool = False, strip_source: bool = False)` keyword defaults so `point_reads.py:114` (empty rendering) stamps `range_verified=False` and existing unit tests stay valid.
  - When `span is not None` and storage declares `read_range == "engine"`:
    - Check `checked = isinstance(storage, SupportsTraits) and "read_check" in storage.traits()`.
    - If `not checked`: enforce `range_verified=False` (and `"range_verified"` in `populated`) on every delivered ranged row (`"range_start" in row.populated`), never on bodyless rows.
    - If `checked` and a delivered ranged row arrives missing `"range_verified"` in `populated`: stamp `range_verified=False`.
  - When `span is not None` and storage does NOT declare `read_range == "engine"`:
    - Check `checked = isinstance(storage, SupportsTraits) and "read_check" in storage.traits()`.
    - If `checked` and caller `columns is not None` and `"source" not in columns`: privately pass `columns | {"source"}` on the single ordinary `storage.read(...)` call, and set `strip_source=True` so `"source"` (`source=None`, `populated - {"source"}`) is stripped back off **every** returned row (including bodyless rows such as pending renderings or `data` on a text file).
    - Compute `unverified_paths = {str(e.path) for e in result.errors if e.path is not None and (e.kind == ErrorKind.integrity or (e.kind == ErrorKind.unavailable and not e.retryable))}` **before** mount rebasing.
    - For each row with a delivered body in `slice_rows`:
      - Is it a checked source? `checked and (row.data is not None or (row.content is not None and row.source == "text"))`.
      - `verified = is_checked_source and str(row.path) not in unverified_paths`.
      - Stamp `range_verified=verified` and add `RANGE_FIELDS` to `populated`.
- **Direct generic database floor (`point_reads.py::read_rows` when `span is not None and profile.body_slice is None`):**
  - Privately add `"source"` when `check is not None and columns is not None and "source" not in columns`, run the single ordinary checked `read_rows`, and return `slice_rows(whole, span, checked=check is not None, strip_source=added_source)`.

### 5. Accounting note & documentation

- `served_window` (Spec 13) counts the point select's window bytes (and derived whole body in `cut_row`); the exceptional `content_for_entries` full-body fetch for malformed partial text salvage under `verify=False` is pinned by SQL statement counts.
- Update `AsyncVirtualFileSystem.read` docstring in `src/vfs/base.py` (keep exact baseline 3,201 lines), `EntryRow` docstring in `src/vfs/models/entry.py`, and `SupportsRead` / `SupportsTraits` docstrings in `src/vfs/storage/protocol.py` (replace stale sentences in place at `:288-289`, staying `< 1,000` lines):
  - Define `range_verified` (`True`, `False`, absent).
  - Give the 4-byte prefix example and explain why a derived checked fallback can refuse the same prefix.
  - Distinguish the unverified slice marker from a salvage integrity warning.
  - Document replacement-text coordinates and the targeted full-body fetch on malformed partial text salvage.
  - State that verifying a caller-assembled object requires pieces from the same version hashed whole in order, and that a rendering has no source digest of its own.

## Tests (write first, confirm failure)

1. `tests/support/integrity_contract.py` (shared across all conformance legs):
   - `test_ranged_source_faults_match_the_whole_read` — missing content/blob row, cleared hash, both faults (missing wins), rewritten complete text/bytes source, exact/oversized/tiny/zero/past-end ranges, empty source vs missing empty source, bytes rendering, trash-view path, salvage warnings, zero hashes for structural faults, one confirmation redrive, good siblings kept.
   - `test_a_ranged_read_proves_the_actual_end_before_hashing` — equal-size digest mismatch, appended suffix behind unchanged `size_bytes`, shortened source, single-char `😀` at `(2, 1)`, text lookaround containing whole file while serving subset, `(0, 0)` on empty vs nonempty, `SQL_INT_MAX` edge, mutating byte outside proper prefix yields identical unverified slice on both `verify=True` and `verify=False`.
   - `test_ranged_confirmation_rechecks_admission_and_version` — repair, replace, and revoke at `read:before-confirm` (guarded with `if not isinstance(storage, InMemoryStorage):` to avoid single-connection lock deadlock); list-only and hidden targets leak zero hashes, confirmations, range facts, or integrity data on all legs.
   - `test_native_range_integrity_uses_the_declared_budgets` (`@pytest.mark.slow`) — 10,000 raw siblings, duplicate input paths, reduced `M`, SQL/bind/window-byte counts, zero digests/offloads for proper prefixes, and single offload straddling `MEASURE_OFFLOAD_BYTES` for complete bodies.
2. `tests/storage/database/test_ranged_reads.py`:
   - `test_malformed_ranged_salvage_uses_the_whole_text_representation` — invalid SQLite UTF-8 bytes (proper partial hashed, proper partial `unhashed`, complete-source invalid UTF-8 even with ASCII sub-range, and restamped hash-matched invalid UTF-8), default refusal without bogus digest, targeted bounded `content_for_entries` salvage fetch, replacement-text offsets, zero extra source fetches for renderings and valid intervals.
   - Update existing `test_a_window_that_is_not_utf8_is_refused_for_text_and_warned_for_a_rendering` (pad `/t.txt` past 7 bytes so `(0, 4)` is a proper partial window) and `test_an_engine_slice_skips_the_hash_and_a_derived_one_keeps_it`.
3. `tests/base/test_dispatch.py`:
   - `test_ranged_verification_follows_the_mount_that_supplied_the_bytes` — native, checked derived, unchecked derived, unchecked engine-range, and direct generic database fallback; damaged suffix, salvage, rendering, pending rendering, narrow projection (verifying private `source` never leaks on bodyless or bodied rows), single ordinary read per derived mount.
4. `tests/results/test_result_laws.py`:
   - `test_a_slice_keeps_its_verification_on_merge_and_wire` — equal-path slices with different `range_verified`, explicit `False` through payload round-trip, mount rebase.
5. `tests/results/test_render.py`:
   - `test_only_an_unverified_slice_has_the_hash_note` — exact `, source hash unverified` note on `range_verified=False`, absent on `True`/`None`, body unmodified.

## Scope & line budgets

- `src/vfs/models/entry.py` (< 1,000)
- `src/vfs/results/slice_marker.py`
- `src/vfs/storage/slicing.py` (< 1,000)
- `src/vfs/storage/protocol.py` (980 lines — keep < 1,000)
- `src/vfs/storage/backends/database/slices.py` (130 lines)
- `src/vfs/storage/backends/database/reads.py` (baseline 1,047 — keep `<= 1,047`, ratchet `allowlist.py` if shorter)
- `src/vfs/storage/backends/database/point_reads.py` (303 lines)
- `src/vfs/storage/backends/database/integrity.py` (346 lines)
- `src/vfs/base.py` (exact baseline 3,201)
- `tests/results/test_rows.py`, `tests/storage/database/test_replays.py`, plus the tests above.
