# Design review: Spec 14 (ranged-read integrity and `range_verified`)

Reviewed on 2026-12-09 against branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Amend before build. Five High, four Medium, and two Low findings were identified against live code.

## Findings

### High

1. **Nonexistent `reads.py::load_contents` and unnecessary `ENTRY_KEY` decoding.**
   - The bounded helper in `reads.py` is `content_for_entries(session, tables, profile, membership_budget, entry_ids)` (`reads.py:788-807`), which already casts `content.c.content` to `LargeBinary` when `profile.content_bytes` is `True`.
   - `mapping[BODY_PRESENT]` (`reads.py:1043`, `ULIDKey()`) is already the decoded 26-char `EntryId` string for every present body row, requiring zero extra columns and zero ULID decoding.

2. **Undecodable proper partial source that is also `unhashed` under `verify=False`.**
   - When a proper partial text source is both `unhashed` and undecodable UTF-8, `verify=True` must refuse with confirmed `ErrorKind.integrity` (`reason="unhashed"`) and zero decode error / zero full-body fetch, while `verify=False` must join the bounded `content_for_entries` fetch, slice replacement text with `range_verified=False`, and emit only the single `ErrorKind.integrity` (`reason="unhashed"`) warning.

3. **SQLite present-empty-body `NULL` trap and unsnapped renderings in `BodyCheck`.**
   - On SQLite, `substr(x'', ...)` returns SQL `NULL` even when `BODY_PRESENT is not None`. `BodyCheck.screen` treats `body is None` as `"missing"`, and automatically decodes bytes renderings without snapping.
   - Add a dedicated `BodyCheck.screen_ranged(...)` in `integrity.py` (so `tests/support/integrity_contract.py`'s `counts` fixture observes all ranged hashes and offloads) that determines body presence strictly from `BODY_PRESENT is not None`, normalizes present `None` slices to `b""`, and leaves non-source renderings to `_cut_rows`'s `snap_text` + decode.

4. **Three existing tests must be updated for `range_verified` and complete-window integrity.**
   - `tests/storage/database/test_ranged_reads.py:197-215` (`test_a_window_that_is_not_utf8_is_refused_for_text_and_warned_for_a_rendering`): 4-byte `b"caf\xff"` read at `(0, 4)` has `text_window(0, 4) = [0, 7)` (complete source!), so hash mismatch now wins over decode refusal unless padded past 7 bytes or restamped.
   - `tests/results/test_rows.py:28-49` (`_ENTRY_FACTS`): add `"range_verified"`.
   - `tests/storage/database/test_replays.py:796-815` (`_ENTRY_ROW_RULES`): add `"range_verified": "boolean"`.

5. **`read_through` and generic floor edge cases.**
   - An unchecked storage declaring `read_range == "engine"` without `read_check` must have `range_verified=False` stamped on every delivered ranged row (`"range_start" in row.populated`), never on bodyless rows.
   - Privately added `"source"` must be stripped back off every returned row (including bodyless rows such as pending renderings or `data` on text).
   - `row.data is not None` is always a bytes source; `row.content is not None` is a checked text source iff `row.source == "text"`.
   - Match unverified paths before mount rebasing using `{str(e.path) for e in result.errors if e.path is not None and (e.kind == ErrorKind.integrity or (e.kind == ErrorKind.unavailable and not e.retryable))}` so retryable `render_status="pending"` warnings never mark a source unverified.

### Medium

6. **Single-hop offload and single-batch confirmation across complete sources + malformed partial salvage.** Pin exact pipeline order in `BodyCheck.screen_ranged` (dedup by target → classify structural/complete/partial → pre-check partial text decode and run one `content_for_entries` fetch under `verify=False` → one `offloaded_per_call` hop → one `check.confirm` batch). Give `cut_row` / `slice_rows` keyword defaults (`verified: bool = False` / `checked: bool = False`).
7. **Use `sqlalchemy.false()` / `sqlalchemy.true()` (0 binds) instead of `literal(False)` / `literal(True)`.** Verified `POSTGRESQL.stored_length == "octet_length"` (`dialects.py:574`), `SQLITE.stored_length == "length"` (`dialects.py:444`), worst-case 6 fixed binds inside `_FILTER_BIND_RESERVE = 32`.
8. **`InMemoryStorage` deadlocks on rival writes inside `read:before-confirm`.** Guard the rival-mutation race block in `test_ranged_confirmation_rechecks_admission_and_version` with `if not isinstance(storage, InMemoryStorage):`, keeping list-only/hidden non-disclosure checks on all legs.
9. **Line budgets and stale docstrings.** Keep `reads.py <= 1,047` (delegate cut+probe assembly to `slices.py`, ratcheting `allowlist.py` if shorter), `base.py == 3,201`, `protocol.py < 1,000`, and update `point_reads.py:5-6` module docstring.

### Low

10. Clarify that complete-source invalid UTF-8 decodes whole before snapping (even when the requested sub-range is ASCII).
11. Clarify that `served_window` counts point-select windows / derived whole bodies, while the exceptional `content_for_entries` malformed-salvage fetch is pinned by SQL statement counts.
