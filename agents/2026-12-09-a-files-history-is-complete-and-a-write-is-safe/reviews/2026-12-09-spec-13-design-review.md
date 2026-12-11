# Design review: Spec 13 (slice merge, slice rendering, and window accounting)

Reviewed on 2026-12-09 against branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Amend before build. The slice-group algebra and module structure fit the live tree cleanly, with three High, three Medium, and two Low adjustments required before implementation.

## Findings

### High

1. **`from vfs.storage.slicing import served_window` in `point_reads.py` breaks monkeypatching.**
   - Tests patch `vfs.storage.slicing.served_window`; a direct `from`-import in `point_reads.py` retains a stale binding and records 0 bytes for native reads.
   - Fix: Import `from vfs.storage import slicing` in `point_reads.py` and call `slicing.served_window(...)`.

2. **Native empty renderings call `cut_row` (spurious `served_window` call) and duplicate targets diverge.**
   - `point_reads.py:114` calls `cut_row` for `render_status == "empty"` rows (`BODY_PRESENT is None`), which would fire spurious `served_window(b"")` calls.
   - Live + trash targets at the same stored path (`"/a.txt"` and `"/.vfs/trash/a.txt"`) share `mapping["path"]` while being distinct fetched mappings; deduplicate native accounting by `id(mapping)`.
   - `slice_rows` iterates `result.rows` and would double-count duplicate target paths on derived mounts; deduplicate by `row.path`.
   - Fix: Give `cut_row` an `account: bool = True` keyword; pass `account=False` at `point_reads.py:114`, deduplicate by `id(mapping)` in `_cut_rows`, and deduplicate by `row.path` in `slice_rows`.

3. **`_render_read` block-mode marker attachment can misalign rows or crash on bare `Row` / empty `("all",)` projections.**
   - `_render_block` sorts rows by `path`, handles non-`EntryRow` rows (`TestRowsOfAnotherType`), and returns `Body([], "\n\n")` when `projection=("all",)` resolves empty.
   - Fix: Pass `mark_slices: bool = False` into `_render_block` (only `_render_read` passes `True`), appending `slice_marker(o)` inside `_render_block`'s sorted row loop only when `mark_slices and isinstance(o, EntryRow)`. Also require `row.data is not None and row.content is None` (or mutually exclusive check) when attributing `size_bytes` in `slice_marker`.

### Medium

4. **Driver-row cross-check and whole-read distinction in `test_ranged_reads.py`.**
   - `test_an_engine_range_moves_only_its_window_in_the_same_statements` includes an initial whole read (`range=None`) which does not invoke `served_window`. Separate `served_window` assertions (for ranged calls) from SQLite cursor/driver-row cross-checks verifying no unbudgeted body fetch runs.
5. **10,000-path ranged test key-count arithmetic and setup speed.**
   - Parametrize over `EITHER_ENGINE`, seed via a single batched `write(entries=..., parents=True)` under `/m/d/...` (`K = len(targets_with_ancestors(...)) = 10_002`), and assert `len(sliced) == math.ceil(K / M)`, `max_params <= storage._host.parameter_budget`, and `served_window` byte bounds (`D * n` raw, `T * (n + 6)` text).
6. **`render.py` exact line-baseline ratchet (`1,119` lines).**
   - `tests/lint/allowlist.py:36` enforces exact equality on `render.py`. Move read-body + slice-marker formatting (`with_slice_marker` / `format_read_body`) into `src/vfs/results/slice_marker.py` and update `tests/lint/allowlist.py` to match the new exact line count (`<= 1,119`).

### Low

7. Update `EntryRow.fused_with` docstring, test `to_payload(include_bytes=True)` for `data` slices, and test `to_str(budget=...)` with slice markers.
8. Align `context/standards/roadmap.md:189,192` and `README.md:70`.
