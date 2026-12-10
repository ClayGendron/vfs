# Adversarial Code Review: Spec 14 (commit `576eab67`)

## Verdict: **Needs fixes**

Core native ranged integrity (`source_ends_in_window`, `BodyCheck.screen_ranged`, UTF-8 salvage, SQL compilation, confirmation redrives, merge/wire laws, and `slice_marker`) passed all live SQLite and Postgres compilation probes. One **High** defect, two **Medium** defects, and two **Low** items require fixes before landing.

---

## Findings

### High

#### 1. Privately adding `"source"` to `columns` on the generic floor and checked derived reads alters `render_notes` behavior (body, range bounds, and warnings/errors)
- **Files:**
  - `src/vfs/storage/backends/database/point_reads.py:93-99` (generic floor `read_rows`)
  - `src/vfs/storage/slicing.py:115-120` (`read_through` derived checked path)
  - Interaction with `src/vfs/storage/backends/database/point_reads.py:227-262` (`render_notes`)
- **Problem:** When a caller passes a narrow projection containing `{"content", "render_status"}` without `"source"`, an ordinary whole read and a native engine-range read leave `row.source is None`, so `render_notes` skips the row (`if row.source != "bytes": continue`). On the generic database floor (`profile.body_slice is None`) or a checked derived mount wrapping `DatabaseStorage`, Spec 14 privately injects `"source"` into `asked_columns` before calling `read_rows(..., span=None)`. Inside that inner call, `render_notes` now observes `row.source == "bytes"` and alters both rows and errors before `strip_source` runs:
  - `render_status="empty"`: synthesizes `content=""` and stamps `range_start=0, range_length=0, range_verified=False` (`RANGE_FIELDS` in `populated`), whereas whole read and native engine-range return `content=None` and no `RANGE_FIELDS`.
  - `render_status="pending"` / `"truncated"` / `"unsupported"`: emits warning/info notes on generic and derived paths whereas whole and native emit `errors=[]`.
- **Suggested fix:** Make `render_notes` treat `render_status` consistently when `"source"` is not projected (`if row.source == "text" or status in (None, "ok"):`), and match `synthesized_empty` in `slicing.py` (`row.source != "text"`), so whole, native ranged, generic floor, and derived ranged reads agree on every projection.

---

### Medium

#### 2. `_normalize_engine_range` misses `range_verified=None` when `"range_verified"` is in `populated`, and ignores stray `range_verified` on bodiless rows
- **File:** `src/vfs/storage/slicing.py:183-197`
- **Problem:**
  1. Checked engine-range normalization checks `checked and "range_verified" not in row.populated`, missing a delivered slice with `range_verified=None` and `"range_verified" in row.populated`.
  2. Bodiless rows (`"range_start" not in row.populated or row.range_start is None`) with a stray `range_verified` value or mask entry pass through untouched.
- **Suggested fix:** Treat `row.range_verified is None` on delivered ranged rows as missing verification (stamping `False`), and strip any stray `range_verified` from bodiless rows.

#### 3. Missing Spec 14 test assertions across conformance and dispatch tests
- **Files:**
  - `tests/support/integrity_contract.py:1231-1259` (`test_ranged_confirmation_rechecks_admission_and_version`)
  - `tests/support/integrity_contract.py:1261-1285` (`test_native_range_integrity_uses_the_declared_budgets`)
  - `tests/base/test_dispatch.py:2622-2719` (`test_ranged_verification_follows_the_mount_that_supplied_the_bytes`)
- **Problem:**
  1. `test_ranged_confirmation_rechecks_admission_and_version` covers repair only; add replace and revoke races at `read:before-confirm` plus zero-hash/zero-leak comparisons on hidden and list-only targets.
  2. `test_native_range_integrity_uses_the_declared_budgets` omits reduced `M`, SQL statement counts, bind counts, and `served_window` byte counts.
  3. `test_ranged_verification_follows_the_mount_that_supplied_the_bytes` omits direct generic database fallback and uses `{"read_check": True}` instead of `{"read_check": "content_hash"}`.

---

### Low

#### 4. `SupportsTraits` docstring not updated
- **File:** `src/vfs/storage/protocol.py:785-790`
- **Problem:** `SupportsTraits` still describes `read_check` for whole reads only without documenting `read_range` and `range_verified`.

#### 5. Minor inconsistency in `BodyCheck.screen_ranged` full-body handling (`malformed_hashed` vs `malformed_unhashed`)
- **File:** `src/vfs/storage/backends/database/integrity.py:282-331`
- **Problem:** Normalize `str` to `bytes` for `malformed_hashed` as done for `malformed_unhashed`, and populate `salvaged_text[target]` if a `malformed_hashed` target's fetched full body decodes cleanly and matches the hash.
