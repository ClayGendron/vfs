# Spec 13 Code Review

Reviewed commit `1dc639ca` on branch `a-files-history-is-complete-and-a-write-is-safe` against `13-slice-merge-rendering-and-window-accounting.md`.

## Verdict

Needs fixes.

Core slice-merge algebra, `slice_marker` rendering, `served_window` accounting, 10k slow test, and docs updates are clean and at 100% coverage on touched lines. Adversarial probing caught 1 High, 2 Medium, and 2 Low findings.

## Findings

1. **[High] `EntryRow.without_bytes()` leaves orphaned `range_start`/`range_length` on sliced `data` rows**
   - **Location:** `src/vfs/models/entry.py:654-658` (`EntryRow.without_bytes`)
   - **Details:** `to_payload(include_bytes=False)` calls `without_bytes()`, which strips `data` but leaves `range_start`/`range_length` set and masked. The resulting bodiless ghost slice clobbers whole rows on `|`/`&`/`merge` and renders a bodiless `[slice: ...]` line.
   - **Fix:** When dropping `data` from a row that carries no `content` (`self.content is None`), also clear `range_start=None`, `range_length=None`, and drop `_RANGE_BOUND_FIELDS` from `populated`.

2. **[Medium] `EntryRow.fused_with` treats fetched-and-null range bounds as sliced, wiping out real bodies**
   - **Location:** `src/vfs/models/entry.py:621-622`
   - **Details:** `bool(row.populated & _RANGE_BOUND_FIELDS)` treats `range_start=None` explicitly present in `populated` as sliced, even though `slice_marker` returns `None`, causing such a row to wipe real `content`/`data` on merge.
   - **Fix:** Gate slice detection on an actual non-None range bound (`any(name in row.populated and getattr(row, name) is not None for name in _RANGE_BOUND_FIELDS)`).

3. **[Medium] Missing `parameter_budget` assertion in 10k ranged batch test and driver-row cross-check in `test_ranged_reads.py`**
   - **Location:** `tests/storage/database/test_ranged_reads.py:378-476`
   - **Details:** The 10k test checked statement count and `served_window` bytes but did not assert `max_params <= storage._host.parameter_budget` via `before_cursor_execute`, and the window accounting test did not cross-check `served_window` against `moved` (driver-returned bytes).
   - **Fix:** Add both assertions in `tests/storage/database/test_ranged_reads.py`.

4. **[Low] Generic floor `render_status == "empty"` emits `served_window(b"")` whereas native emits 0 calls**
   - **Location:** `src/vfs/storage/slicing.py:133-149`
   - **Fix:** Skip accounting in `cut_row` when `row.source == "bytes" and row.render_status == "empty" and row.content == ""`.

5. **[Low] Redundant disjunct in `tests/base/test_dispatch.py:2618-2622`**
   - **Fix:** Simplify to `assert sorted(len(w) for w in recorded_windows) == [9, 16]`.
