# Spec Design Review: Spec 18 (`18-floor-seek-version-reads.md`)

Reviewed `18-floor-seek-version-reads.md` against the live codebase. All file paths, symbols, exports, docs export rules, SQL compilation/execution paths, and test contracts were verified directly.

## High Findings

### H-1. Keeping `DatabaseStorage.read_versions` public with internal `VersionReadTarget` breaks `scripts/docs_export.py`
- `DatabaseStorage` is exported in `vfs.__all__`, so `_check_signatures` refuses any public method on `DatabaseStorage` naming an unexported package type (`VersionReadTarget`).
- **Resolution:** Rename `DatabaseStorage.read_versions` to `DatabaseStorage._read_versions` (matching its sole production caller inside `DatabaseStorage.read` and internal database test suites).

## Medium Findings

### M-1. Ten `item.target.version` / `target.version` sites in `version_reads.py` must switch to floor version `V`, including `synthetic["version"]` and `page_finding_keys`
- `vnum = int(vrow["version_number"])` must drive `vid`, all `Finding` instances, `synthetic["version"]`, `page_finding_keys` lookup, `live_disagree` `Finding`, and `_build_row`.
- `item.target.version` remains only for `no version {N}` errors, `_bad_version`, `target.version > mapping["version"]`, and the floor-seek request pair key.

### M-2. Single-target fast path (`len(pairs) == 1`) must still fan out to duplicate `admitted` targets
- Populate `floor_by_pair[(eid, target_v)] = row` and run the shared `for item in admitted:` mapping loop so duplicate targets deduplicating to one pair all resolve.
- Pin mixed duplicate gap targets (`N1 != N2` resolving to the same floor `V`, with mixed `verify=True`/`verify=False`).

### M-3. `src/vfs/params.py:231` still describes `read.version` as body-start-only
- Update `ParamSpec("version", ...)` doc text in `src/vfs/params.py` to describe floor-seek resolution.

## Low Findings

### L-1. Dead code and 100%-coverage cleanups
- Drop `include_body` from `_build_row` and `mint` from `_admit_targets` in `version_reads.py`.
- Import `SQL_INT_MAX` from `slices.py` instead of local `_INT_CEILING`.
- Drop unused `_Candidate.vid` from `acceptance.py` (and `test_integrity.py` direct constructor).
- Drop unused `Vid` import from `src/vfs/storage/protocol.py`.

### L-2. Verification and test-migration details
- Add tests for `entry.body_version=None` with `payload_kind="live"` (refuses `integrity:missing`), `accept_body` after `chmod` with both populated and NULL `body_version`, gap-version `columns` projection, and post-move/chmod `verify=False` live-head hash disagreement (single warning carrying `V`).
- Preserve `tuple_in=False` historical snapshot fetch coverage and strict unhashed zero-body-select pin in `test_version_reads.py`.
