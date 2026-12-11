# Spec 13: Slice merge, slice rendering, and window accounting

Part of Item 7 ([overview](overview.md), Piece 5); amended after [Spec 13 design review](reviews/2026-12-09-spec-13-design-review.md). Completes the remaining pieces of ranged reads ([2026-12-04 slice merge and rendering](../../2026-12-04-a-slice-keeps-its-bounds-on-merge-and-the-renderer-marks-it/spec.md) and decisions 7–9 of [2026-11-25 ranged read](../../2026-11-25-read-takes-a-byte-range-and-the-row-says-which-slice-it-carries/spec.md)).

## Outcome wanted

1. Merging two equal-path `EntryRow` rows (`|`, `&`, or grouped router merge) when either operand is sliced keeps the first sliced operand's selected body (`content`, `data`) and range bounds (`range_start`, `range_length`) together as one atomic group, so a whole body and a slice's bounds can never mix on one row.
2. Rendering a `read` answer marks each sliced row with `[slice: bytes A–B...]` using only facts present on the row, leaving whole-read output byte-for-byte unchanged.
3. Both the native database path and the derived fallback report the pre-cut / pre-snap body bytes moved through one shared `served_window` accounting seam in `src/vfs/storage/slicing.py`, and a 10,000-path ranged batch is pinned by a slow test.
4. `README.md`'s read family mentions `range`, and K6 criteria 1 and 4 in `context/standards/roadmap.md` reflect the `n + 6` UTF-8 text window bound.

## Decisions

### 1. Slice body group in `EntryRow.fused_with`

In `src/vfs/models/entry.py`:

- Define `_SLICE_BODY_FIELDS: Final[frozenset[str]] = frozenset({"content", "data", "range_start", "range_length"})` (Spec 14 extends this group with `"range_verified"`).
- Define `_RANGE_BOUND_FIELDS: Final[frozenset[str]] = frozenset({"range_start", "range_length"})`.
- A row is **sliced** when `bool(row.populated & _RANGE_BOUND_FIELDS)`.
- In `EntryRow.fused_with(self, other)`:
  - When **neither** `self` nor `other` is sliced, keep the exact existing mask-driven fill and agree-or-null `version`/`vid` behavior.
  - When **at least one** operand is sliced, let `keeper = self if (self.populated & _RANGE_BOUND_FIELDS) else other` (the first sliced operand):
    - Every field in `_SLICE_BODY_FIELDS` takes both its value and its mask membership from `keeper` (fields in `_SLICE_BODY_FIELDS - keeper.populated` are set to `None` and excluded from the merged `populated` mask).
    - Every field outside `_SLICE_BODY_FIELDS` fills by the existing left-wins mask-driven rule.
    - The existing agree-or-null rule for `{"version", "vid"}` still applies unchanged.
- Update `EntryRow.fused_with`'s docstring to document the atomic `_SLICE_BODY_FIELDS` group.
- Algebra properties preserved: idempotent, associative across all whole/sliced triples, and round-trips through `to_payload()` (text slices) and `to_payload(include_bytes=True)` (`data` slices).

### 2. Slice marker in `_render_read`

`src/vfs/results/render.py` sits at its exact `MODULE_LINE_BASELINE` of 1,119 lines. Place the pure slice-marker and verbatim read-body formatting helpers (`slice_marker`, `with_slice_marker`, `read_body`) in `src/vfs/results/slice_marker.py` (inside unit `vfs.results`, no import-ladder change), and ratchet `MODULE_LINE_BASELINE["src/vfs/results/render.py"]` in `tests/lint/allowlist.py` to match the exact new line count (`<= 1,119`).

Formatting rules for `slice_marker(row: EntryRow) -> str | None`:

- Returns `None` unless `row.range_start is not None and row.range_length is not None`.
- Let `start = row.range_start` and `end = row.range_start + row.range_length`.
- Start with `f"bytes {start}\u2013{end}"` (en-dash `–`, U+2013).
- **Known whole-source total (` of N`):** include `f" of {total}"` only when `size_bytes` is populated (`"size_bytes" in row.populated and row.size_bytes is not None`), `version` is not conflicted (`not ("version" in row.populated and row.version is None)`), and `size_bytes` demonstrably measures the served body:
  - Raw bytes body: `row.data is not None and row.content is None`, OR
  - Text source body: `row.content is not None and row.data is None and row.source == "text" and row.version is not None`.
  - Never include ` of N` for a bytes file's rendered `content`, for a row with unknown `source` on `content`, or for a row whose `version` is missing/nulled on text.
- **Continuation / EOF suffix:**
  - When `total` is known and `end >= total`: append `"; end"`.
  - Otherwise, when `row.range_length > 0`: append `f"; next offset={end}"`.
  - Otherwise: bare interval.
- Wrap as `f"[slice: {body}]"`.

Placement in `_render_read` and `_render_block`:

- For default projection `("content",)` (verbatim mode):
  - For each row, format `with_slice_marker(read_body(row), row)`: when `marker` is present, emit `marker` alone for empty body `""`, `f"{body}{marker}"` when `body.endswith("\n")`, and `f"{body}\n{marker}"` otherwise.
- For non-default projections on `read` (block format):
  - Pass `mark_slices: bool = False` into `_render_block`; `_render_read` calls `_render_block(result, projection, mark_slices=True)` (all other callers keep `False`).
  - Inside `_render_block`'s sorted row loop, when `mark_slices and isinstance(o, EntryRow) and (marker := slice_marker(o)) is not None`, append `marker` as the final line of that row's block (safely handling bare `Row`, multi-row sorting, and empty `projection=("all",)`).
- Non-`read` verbs and whole (unsliced) `read` results are byte-for-byte unchanged.

### 3. Common window accounting seam `served_window`

In `src/vfs/storage/slicing.py`:

- Add:
  ```python
  def served_window(body: bytes) -> bytes:
      """Accounting seam for the pre-cut body bytes moved by a ranged read; returns *body* unchanged."""
      return body
  ```
- Give `cut_row` an `account: bool = True` keyword: when `account` is `True`, pass the whole selected body (`row.data` for bytes, `row.content.encode()` for text) through `served_window(...)` before slicing/snapping.
- In `slice_rows`, deduplicate accounting by `row.path` (pass `account=row.path not in seen`) so duplicate target paths on derived mounts count once per distinct path.
- In `src/vfs/storage/backends/database/point_reads.py`:
  - Import the module (`from vfs.storage import slicing`) rather than `from`-importing `served_window`, so `monkeypatch.setattr(slicing, "served_window", ...)` intercepts both native and derived paths uniformly.
  - In `_cut_rows`, deduplicate `slicing.served_window(...)` calls by `id(mapping)` (so duplicate target paths count once while distinct live + trash rows at the same stored path both count). When `BODY_PRESENT is not None`, pass `mapping[field] or b""` through `slicing.served_window(...)`; skip when `BODY_PRESENT is None`.
  - At `point_reads.py:114` (supplied empty rendering from `render_notes`), call `cut_row(row, span, account=False)` so no spurious `served_window(b"")` is recorded on native empty renderings.

### 4. Scale test, README, and roadmap criteria

- Add `@pytest.mark.slow` test `test_ten_thousand_ranged_paths_keep_the_membership_budget` in `tests/storage/database/test_ranged_reads.py`, parametrized over `EITHER_ENGINE`:
  - Seed 10,000 sibling files in `/m/d/f{i:05d}.txt` (and binary set) via a single batched `write(entries=..., parents=True)` (`K = len(targets_with_ancestors(...)) == 10_002`).
  - Run ranged batches with default and deliberately reduced `in_list_budget`, pinning point-select count `ceil(K / M)`, parameter count `<= storage._host.parameter_budget`, and `served_window` bytes (`<= D * n` raw, `<= T * (n + 6)` text).
- Update `README.md:70` to mention byte `range` in the Read family.
- Update `context/standards/roadmap.md:189` (K6 criterion 1) and `:192` (K6 criterion 4) to state `n` bytes for raw `data` and `n + 6` bytes for UTF-8 `content`, with point-select chunks counted over `K` distinct targets and ancestors (transaction control separate).

## Tests (write first, confirm failure)

1. `tests/results/test_result_laws.py::test_merged_slice_bounds_stay_with_the_selected_body` — whole + sliced in both orders, two differently cut slices (`content` vs `data`), three-row merge associativity `(a | b) | c == a | (b | c)`, version mismatch nulling `version`/`vid` while preserving the slice group, default `to_payload()` round-trip for text slices (including `0, 0`), and `to_payload(include_bytes=True)` round-trip for `data` slices.
2. `tests/results/test_render.py::test_read_marks_each_slice_with_only_known_bounds` — single and multi-row verbatim reads, trailing-newline and empty slices, custom projections (`("path", "content", "size_bytes")`, `("data",)`, `("all",)` empty), bare `Row` under `read`, raw data vs text source vs bytes rendering, omitted `size_bytes`, version-conflicted row omitting ` of N`, proven EOF (`; end`), positive partial (`; next offset=B`), zero-length unknown total, `to_str(budget=...)` truncation with slice markers, and byte-for-byte unchanged whole reads.
3. `tests/storage/database/test_ranged_reads.py` — assert ranged window bytes via `slicing.served_window` (including duplicate-path dedup, live+trash distinct counting, and native empty rendering non-accounting) plus SQLite cursor/driver-row cross-check; add `test_ten_thousand_ranged_paths_keep_the_membership_budget` (`@pytest.mark.slow`).
4. `tests/base/test_dispatch.py` — assert `slicing.served_window` counts pre-cut bytes on both native and derived mounts in a mixed-mount ranged read.

## Scope & line budgets

- `src/vfs/models/entry.py` (818 lines, ceiling 1,000)
- `src/vfs/results/slice_marker.py` (new, ~60 lines)
- `src/vfs/results/render.py` (baseline 1,119 — stay `<= 1,119`, ratchet `tests/lint/allowlist.py` to exact new count)
- `src/vfs/storage/slicing.py` (145 lines)
- `src/vfs/storage/backends/database/point_reads.py` (303 lines)
- `tests/lint/allowlist.py`, `README.md`, `context/standards/roadmap.md`
- Tests in `tests/results/test_result_laws.py`, `tests/results/test_render.py`, `tests/storage/database/test_ranged_reads.py`, `tests/base/test_dispatch.py`.
