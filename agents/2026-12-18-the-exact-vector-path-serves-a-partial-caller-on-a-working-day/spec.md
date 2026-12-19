# The exact vector path serves a partial caller on a working day

A draft, written on 2026-12-18 on the branch `perf/arch-3-path-ordered-search` after its repair under the whole-corpus ruling, and rewritten on 2026-12-19: the path was removed from that change. It is not reviewed, and nothing is built. It is finding 6 of the review record `reviews/2026-12-17-code-review-path-ordered-search.md` and major 4 of `reviews/2026-12-19-code-review-repaired-path-ordered-search.md`, in the work directory `agents/2026-12-16-google-drive-scale-performance/`.

## The outcome wanted

A partial caller whose grants reach few chunks has its vector leg ranked by exact cosine over those chunks on a working day, after files have been written and a partial index pass has run, where that costs less than the in-engine statement; or no exact path exists, as now.

## What was removed, and why

- The change once ranked a partial caller's vector leg in the Rust kernel (`cosine_topk`) when the caller's reach held at most `exact_vector_threshold` base numbers (4,000 on both engines) within a wire cap of 512 KiB. The path read the reached chunks' vectors through `ix_vfs_lex_docs_ord` and deepened its window until the answer filled.
- It ran only with an empty overlay and one live epoch: between a full rebuild and the first write or partial pass. At the reference deployment a partial pass runs every 15 minutes in working hours and files are written all day, so the window is minutes a day.
- READ on 2026-12-18: the benchmark's snapshot holds 60 files written after its rebuild, so no benchmark search took the path, at rest or after a day's change.
- It cost about 180 lines in `search.py`, a `DialectProfile` field and tests that patched the host's private profile.
- Ruled on 2026-12-19: removed from the change. The vector leg is the base's one in-engine statement for every caller, and the field and its tests are gone.

## What bringing it back for a working day would need

1. **Rank what the live set holds, not the base alone.** The path read base chunks by their numbers. A delta chunk and an overlay file are not in the base, so they must be ranked beside it: the delta chunks the reach's delta intervals hold, read by chunk id, and the overlay files the caller may read, which the overlay tier already nominates. The conditions that turn the path off then follow what the ranking reads, not the store's state.
2. **Cut the numbers the reach cuts.** The reach now subtracts the base numbers of files moved out of a caller's folders, trashed, purged or re-posted (`visible_reach` in `lexical.py`). A vector read of the reach must read the same intervals, or it ranks chunks the judge then refuses.
3. **Measure before building.** The benchmark's `aftersearch_*_vector_g00001` searches are the 1-grant rung after a day's change. The path is worth its code only if it reads fewer blocks than the in-engine statement there, on both engines, with its wire bytes counted.
4. **Name its threshold where SQLAlchemy takes no position.** If a ceiling of reached chunks is kept, it is a `DialectProfile` field justified per engine by a measurement, and tests reach it through a public seam, never by patching the host.

## Tests, if it is built

- A counted test on both engines: a caller of one folder, after one file elsewhere is written and a partial pass runs, has its vector leg answered by the exact path, and the answer equals the system's answer kept to the caller's rows.
- The same after files move out of the caller's folder: no chunk of a moved file is ranked.

## Scope

In: an exact vector path of the database storage. Out: the vector statement's shape for wide callers, which is [its own spec](../2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants/spec.md).

## Not checked

- How many callers of the reference deployment reach fewer than 4,000 chunks.
- What the in-engine statement costs a 1-grant caller after the removal, beyond the benchmark's figures in the change's report.

## One line

The exact vector path ran only between a rebuild and the first write, so it was removed; bringing it back means ranking the deltas and the overlay beside the base, reading the reach as cut, and a measurement that it pays.
