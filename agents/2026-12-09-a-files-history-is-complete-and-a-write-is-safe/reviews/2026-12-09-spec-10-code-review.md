# Code review: Spec 10 (`2af50436`, keyless replay table and occupant records)

Reviewed on 2026-12-09 against commit `2af50436` on branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Fix before landing. Security boundaries, `read`-rung occupant gating, hidden-vs-absent move oracle isolation, sub-mount `/m` rebasing, `REPLAY` accuracy, `edit` `new_present`, static gates, and line coverage of new code are clean. Two correctness bugs in `_enrich_move_misses` on the post-snapshot path of `transfer_rows` and three low-severity notes were found.

## Findings

### High

1. **`_enrich_move_misses` corrupts destination `if_vids` misses into another pair's `vfs.target` and `dest`** (`src/vfs/storage/backends/database/topology.py:284-291`, `364-375`, `387-443`).
   - Matching every `vfs.target`-less `not_found` against `dest_by_src[error.path]` on the post-snapshot path matches destination concrete-vid misses (`classified(ErrorKind.not_found, dest)` at line 285).
   - Repro: `move([("/b.txt", "/live.txt"), ("/a.txt", "/b.txt")], replace=True, if_vids={Path("/b.txt"): "0"*20})` rewrites pair 2's destination miss to carry pair 1's `vfs.target="/live.txt"` and `dest` occupant.
   - Disposition: **Fixed** by tracking eligible post-snapshot source misses explicitly by error index (`source_misses: dict[int, Path]`) at the source-miss site.

### Medium

2. **Batch-wide `prior_dests` retroactively suppresses enrichment of earlier genuine source misses** (`src/vfs/storage/backends/database/topology.py:221, 277, 334, 359, 373, 409, 414`).
   - In `move([("/b.txt", "/live.txt"), ("/a.txt", "/b.txt")])`, pair 2's destination `/b.txt` enters `prior_dests` after pair 1 already missed `/b.txt`, suppressing pair 1's `/live.txt` probe.
   - Disposition: **Fixed** together with finding 1 by checking `src not in prior_dests` at the source-miss site before later pairs run.

### Low

3. **`refused_paths` includes `vfs.target` of unrelated `exists` refusals (which name a source, not a refused destination)** (`src/vfs/storage/backends/database/topology.py:406-408`).
   - In `move([("/b.txt", "/live.txt"), ("/live.txt", "/a.txt")])`, pair 2's `exists("/a.txt", target="/live.txt")` puts `"/live.txt"` in `refused_paths`, suppressing pair 1's `/live.txt` probe.
   - Disposition: **Fixed** by excluding `ErrorKind.exists` `vfs.target` entries from `refused_paths` (since `exists` puts the source in `vfs.target`).

4. **`writes.py` line count (1,301 lines) exceeds Spec 10's pre-`#128` 1,290-line note.**
   - Disposition: **Acknowledged (no change needed)** — `#128` on `dev` removed the 1,000-line module size baseline from `tests/lint/test_code_shape.py`.

5. **Docstring precision in `src/vfs/ops.py:254` and `src/vfs/result_errors.py:82`.**
   - `destroy(path)` purges LIFO (next-most-recent tombstone, not next-oldest); multi-edit `new_present` checks the text that edit saw.
   - Disposition: **Fixed** in both docstrings.
