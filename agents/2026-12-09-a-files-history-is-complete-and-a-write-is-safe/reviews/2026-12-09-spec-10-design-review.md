# Design review: Spec 10 (keyless replay table and occupant records)

Reviewed on 2026-12-09 against branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Amend before build. Two blockers, two high findings, and four medium findings were identified against live code.

## Findings

### Blockers

1. **`gate_transfer` short-circuits replayed `move` for every non-system caller.**
   - `Resolution.compile` ignores `EVERYONE_NAME` rows when building `spans` (`grants.py:626`), so `checks.whole` is `False` for every caller except `Authority.system()` and principals with an explicit root `read_write` grant.
   - `transfer_rows` runs `gate(session)` (`topology.py:177`) before `fetch_snapshot`, and `gate_transfer` (`authorized.py:487`) calls `checks.targets(session, sources, "modify")`, which returns bare `not_found(src)` on absent sources and immediately returns before destination probing.
   - **Security constraint:** If `/dir/secret.txt` is hidden (`everyone_level=0`) under a visible `/dir`, `WriteGate` returns `not_found("/dir/secret.txt")`. Destination probing must run on any `move` source miss whose `miss.kind == ErrorKind.not_found and miss.path == src` and `dest != ROOT` (and where `dest` was not itself refused by `gate_transfer`, `dest_row` is live in the committed snapshot, and `read_rights.admits(dest_row)` holds), so hidden and absent sources answer identically with zero existence oracle.

2. **`src/vfs/storage/backends/database/writes.py` is at its exact `MODULE_LINE_BASELINE` (1,290 lines).**
   - Adding imports and `rights=judging(session, "read")` directly to `writes.py` exceeds the baseline and fails `tests/lint/test_code_shape.py`.
   - Keep `writes.py <= 1290` by moving helper construction (e.g., `WritePlan` / `occupant_exists` helpers) into `staging.py` (562 lines), removing unused `already_exists` from `writes.py:75`, and passing `occupant._mapping` (or `.mappings().one_or_none()`) from `_occupant_query`.

### High

3. **Four incorrect file/symbol/signature citations in the draft.**
   - `ErrorKind` is defined in `src/vfs/result_errors.py:42-96`, not `src/vfs/results/kinds.py` (and `scripts/docs.sh check` is required after editing it).
   - The rival classification helper in `writes.py` is `_classify_arbitration_loss` (`writes.py:662-686`), not `_resolve_rival`.
   - `rows_by_path` (`descent.py:213-223`) has signature `rows_by_path(session, entry, paths, columns, profile, membership_budget, *, side: Side, source=None)` with `columns: Sequence[ColumnElement[Any]]` (`snapshot_columns(entry, OCCUPANT_COLUMNS)`).
   - `replace.py` already calls `normalize_line_endings` on both `content` and `new_string` at lines `218-220` (converting `\r\n` → `\n`), so line `282` sets `new_present=bool(new_string) and new_string in content`.

4. **Three concrete traps in `topology.py` occupant handling.**
   - Preserve `_OCCUPANT_COLUMNS` when `replace=True` (`topology.py:221`: `_OCCUPANT_COLUMNS if replace else OCCUPANT_COLUMNS`), because `_execute_replace_copy` requires `"source"`, `"mime_type"`, and `"lines"`.
   - Check `if occupant["entry_id"] in own:` before calling `occupant_exists` on the `not replace` / directory branch (`topology.py:224-234`) so intra-batch duplicates stay bare `already_exists(dest, target=src)`, while keeping `ErrorKind.invalid` for `replace=True` file-over-own-file (`test_topology.py:919`).
   - Update `tests/support/vid_contract.py:711` (which currently asserts `"vid" not in data` when `copy(replace=True)` hits a directory), and keep `target=None` for `topology.py:240` (`dest_req == ABSENT`, pinned by `vid_contract.py:576-590`) while passing `target=src` for lines `225`/`229`.

### Medium

5. **`destroy(path)` with multiple tombstones at one path.** Document in `REPLAY["destroy"]` that `path` answers `vfs.not_found` when one tombstone stands at that path and destroys the next-oldest tombstone when multiple exist.
6. **Chained `move` batches and `move("/missing", "/")`.** Track earlier pairs' destinations (`prior_dests`) so landed chained moves `[("/a", "/b"), ("/b", "/c")]` do not issue an extra probe, and exclude `dest == ROOT` from destination probing and enrichment.
7. **`restore` over a live occupant fixes a pre-existing `list`-only leak.** Under `judging(session, "read")`, `list`-only callers receive bare `exists` and `read`-only callers receive `exists` with the occupant record. `trash.py:410-412` (`live_beneath`) stays bare and out of occupant-record scope.
8. **Secondary `if_vid` combinations.** Document in `REPLAY`'s docstring that secondary flag combinations (`copy(replace=True, if_vids=...)` and `write(append=True, if_vids=...)`) answer `vfs.conflict` rather than `unchanged`/`updated`.

### Low / Verified

- All 17 `WRITE_GATED_OPS`, 10 `IDEMPOTENT_OPS`, and 7 remaining ops in `KEYED_OPS` match live behavior.
- `ReplayContract` runs across all 4 conformance classes (`TestMemoryConformance`, `TestSqliteConformance`, `TestPostgresConformance`, `TestPostgresPsycopgConformance`).
- Complete inventory of existing `exists` assertions to update: `storage_contract.py:480`, `vid_contract.py:222,298,321,588,711`, `test_writes.py:782`, `test_ladder.py:221,239`.
