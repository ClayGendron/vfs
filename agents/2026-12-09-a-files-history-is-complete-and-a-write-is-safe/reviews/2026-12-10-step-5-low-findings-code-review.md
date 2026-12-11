# Adversarial Code Review: Step 5 Low-Findings Consolidation (`c72276f3..1a6ecf28`)

## Verdict

**Lands (0 High, 0 Medium, 2 Low).**

Commit `1a6ecf28` is behavior-preserving across all 27 changed files. Static gates (`ruff check`, `ruff format --check`, `ty check`), targeted structural/contract checks (`tests/lint/test_code_shape.py`, `tests/scripts/test_docs_export.py`, `tests/test_params.py`, `tests/test_ops.py`), Rust `diff` unit tests (`cargo test -p vfs-core diff`), and targeted adversarial runtime probes found no behavioral regressions, error-ordering drift, duplicate-target bugs, layer-ladder violations, missed `TARGET_KEY` runtime sites, or coverage holes.

---

## Findings

### High

None.

### Medium

None.

### Low

1. **Inaccurate `Path._brand` call-site list in docstring (`src/vfs/paths.py:226-243`)**
   - The updated docstring adds `module path constants (``ROOT``, ``TRASH_ROOT``)` as callers of `Path._brand`, while omitting `local_after`.
   - `ROOT` (`src/vfs/paths.py:983`) is minted through the public gate `Path("/")`, not `Path._brand`.
   - `TRASH_ROOT` (`src/vfs/paths.py:48`) is a plain `str`; the constant that calls `Path._brand(TRASH_ROOT)` is `vfs.storage.backends.database.retention._TRASH_ROOT_PATH` (`src/vfs/storage/backends/database/retention.py:69`).
   - `local_after` (`src/vfs/paths.py:390`) directly calls `Path._brand(after[len(mount) :])` and is not enumerated in the docstring.

2. **Missing consistency pin between stored `Replay.shape` and `ReplayAnswer.applies_twice` (`src/vfs/ops.py:159-164`, `tests/test_ops.py:387-412`)**
   - All 17 entries currently in `REPLAY` agree with the prior derived `@property` logic, so there is no live discrepancy.
   - Because `shape` is now a stored field on `Replay` rather than derived from `answers`, `tests/test_ops.py:407-411` checks only that `row.shape` is a valid literal and that `IDEMPOTENT_OPS` matches `expected_idempotent`. Nothing asserts `(row.shape == "applies_twice") == any(ans.applies_twice for ans in row.answers)`, so a future edit could pair `shape="recognisable"` with an `applies_twice=True` answer (or `shape="applies_twice"` with none) without failing tests.

---

## Probes Run

- **Static and structural gates**:
  - `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`, and `uv run ty check src/ tests/` all passed with zero diagnostics.
  - `uv run pytest -o addopts="" tests/lint/test_code_shape.py tests/scripts/test_docs_export.py tests/test_params.py tests/test_ops.py` passed (292 passed), confirming layer-ladder compliance (`vfs.pairs` rung 13 importing `vfs.mounts` rung 12), docs-export integrity for newly exported `measure_body` and `TARGET_KEY`, and `_PARENTS_OPS` parity with `PARAMS`.
  - `cargo test -p vfs-core diff` passed (8 passed) after the Rust test renames in `crates/vfs-core/src/diff.rs`.
- **Adversarial probe 1 — `admit_live_files`, `history.py`, `version_reads.py`, `topology.py`**:
  - Exercised `DatabaseStorage.versions` and `DatabaseStorage._read_versions` under `posture="none"` with a mixed batch containing live readable files, duplicate paths, trashed-view paths for both live and deleted files (`/.vfs/trash/live.txt`, `/.vfs/trash/gone.txt`), the trash head itself (`/.vfs/trash`), live paths to deleted rows (`/gone.txt`), directories (`/dir`), hidden road directories (`/road`), list-only files (`/list_only.txt`), hidden files (`/hidden.txt`), missing paths, and bad/out-of-range version numbers (`0`, `99`). Verified exact row output, exact per-target error order, trashed-hint preservation on `/gone.txt`, and absence of `KeyError` on `/.vfs/trash`.
  - Counted SQL statements via SQLAlchemy `before_cursor_execute` to confirm zero `vfs_entry` / `vfs_versions` queries on all-bad-version `_read_versions` batches and all-trashed `versions` batches.
  - Verified the partition invariant (`set(admitted) | set(refusals) == set(targets)` and disjoint) directly on `admit_live_files`, including `Path("/")` and `Path("/.vfs/trash")`.
  - Verified `topology.py` replay move-miss enrichment sets `TARGET_KEY` and `dest` on direct source misses while skipping missing-parent errors that already carry `TARGET_KEY`.
- **Adversarial probe 2 — `measure_body`, `pairs.py`, `writes.py`**:
  - Verified `measure_body` parity with `measure_text` and `measure_bytes` across empty, ASCII, multi-line, CRLF, multi-byte UTF-8, and non-UTF-8 binary inputs.
  - Verified end-to-end `write`, `append`, and cross-mount `copy` for both text and binary payloads, checking stored bodies, `content_hash`, and `size_bytes`.
  - Called `plan_two_path` directly without the removed `invalid_path` callback for invalid `src` (`"bad\x00path"`) and invalid `dest` (`"/"`), verifying `ErrorKind.invalid` and `data["raw"]`.
- **Adversarial probe 3 — `TARGET_KEY`, `_is_missing_parent`, `listing.py`, `result_errors.py`**:
  - Verified `vfs.result_errors.TARGET_KEY == vfs.results.kinds.TARGET_KEY == "vfs.target"`.
  - Verified `classified(..., target=...)`, `ResultError.with_mount` / `without_mount`, overflow stripping of `TARGET_KEY` into `vfs.overflow["target"]`, `listing._target`, `listing._raised_for`, `_error_line`, `_error_hint` (`write` vs `move`), and `_is_missing_parent` across positive and negative cases (`dest`, `edge_type`, warning severity, non-descendant prefix `/ab/c.txt`).
  - Grepped `vfs.target` across `src/`: all runtime sites use `TARGET_KEY` except `src/vfs/ops.py` (rung 1, below `vfs.result_errors` at rung 2, where string literals are required by the layer ladder, matching `"vfs.trashed"` / `"vfs.trash_path"`).
- **Adversarial probe 4 — `Replay.shape` consistency**:
  - Verified every entry in `REPLAY` matches the prior derived `shape` rule and satisfies `(row.shape == "applies_twice") == any(a.applies_twice for a in row.answers)`, and verified `IDEMPOTENT_OPS` is unchanged.

---

## Residual Risks

- Full test-suite coverage (`scripts/ci.sh`, including branch coverage across all modified modules) and PostgreSQL engine legs were not executed locally per review scope; CI remains the gate for 100% coverage and multi-version matrix verification.
- The `docs-app` build (`scripts/docs.sh check`) was not run; `tests/scripts/test_docs_export.py` passed, leaving only Svelte rendering/link checks for CI's docs workflow.
