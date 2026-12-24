# Code review of the third fix pass of the path-ordered search: it lands, with the owner arm's trashed files to exclude

Written on 2026-12-19. It covers `perf/arch-3-path-ordered-search` from `2aebf095` to `2f698c0a`, the third fix pass that answers the [final review](2026-12-19-code-review-final-path-ordered-search.md), against the base `fced7269`. One independent lens on a quiet machine was given the diff and the specs, never the summary written with the change. Each finding was executed on SQLite and PostgreSQL 16 unless it says READING; the owner probes also ran on PostgreSQL 19. The scripts and their outputs are under [repro/rev140d](repro/rev140d); they name the scratch paths of the machine they ran on. `ownercost.py` and `ownerplan.py` there are the fix pass's own probes, kept so the figures its specs cite can be rerun.

## Verdict

Lands. The pass fixes the final review's critical 1, minors 2 and 3 and its nit, and a test in the diff kills a mutant that reverts each fix. No hidden row leaked in any probe and nothing regressed against the base. One gap the base shares remains: a caller's own trashed files outside its spans still crowd its answer (major 1), which contradicts the ruled spec's heading "A caller's own files never crowd its answer".

## Major

1. **A caller's own files trashed after a rebuild crowd its answer on both engines.** EXECUTED by `ownerstale.py <engine> 4500`: bob owns 12 weak `alpha` files in `/drop` and 4,500 strong ones, his grant is revoked, the store is rebuilt, then the system trashes the 4,500 strong files. Bob receives 1 row with `{'window': 4000, 'found': 1}` on SQLite and PostgreSQL 16, after the change and after a partial pass, where 10 rows are due. The base answers the same, 1 row with `{'window': 1000, 'found': 1}`. The cause, READING: the owner arm of `_beside_spans_stmt` adds the numbers of every entry the caller owns and excludes no trashed entry, while stale numbers are cut only inside span hulls. Adding `entry.c.deleted_at.is_(None)` to the owner arm's conditions, probed and restored, answers 10 rows with no truncation. A counted test on both engines and a corrected spec heading remain.

## Minor

1. **The owner seek's cost per search grows with the caller's scattered owned files, not with what a search returns.** EXECUTED by `ownerscale.py` on PostgreSQL 16, one warm search, each owned file followed in path order by a strong hidden file, 2,000 to a folder. At 1,000, 10,000 and 100,000 owned files the head sends 13 statements and receives 2,038, 11,179 and 102,585 rows (153 KB, 579 KB, 5.0 MB) over 866, 6,936 and 35,455 blocks; the base sends 12, 12 and 18 statements and receives 3,034, 21,175 and 202,581 rows (476 KB, 1.4 MB, 10.9 MB) over 4,073, 25,132 and 442,497 blocks. The owner statement alone returns 1,004, 10,004 and 100,004 rows. SQLite's rows grow alike. With the fix reverted as a mutant, 10,000 owned files receive 5,331 rows and answer nothing, truncated. No statement binds more than about 4,665 placeholders; the reach's intervals are applied in the client and never bound. The multiplier is per verb call, and the case needs owned files outside the caller's grants. The head is cheaper than the base at every size. Direction: the docstring states the linear cost and names the way forward, a table of each owner's number runs written by the rebuild and kept by the partial passes, or the owner carried beside each number in the postings.
2. **The plan test does not pin that the reach seeks the range table.** EXECUTED: a mutant that makes the path comparisons of `_spanned_arm` non-sargable while the epoch stays sargable reads the whole base epoch through its index and survives `test_search.py` on both engines (225 passed). The test's 20,000 filler rows lie in an epoch no search reads; the earlier assertion had the same gap. Direction: filler rows in the base epoch outside the caller's spans, or an assertion on the rows each range scan reads.
3. **Evidence that could not be rerun.** READING: the hidden-sibling spec cited `ownercost.py`, which was committed nowhere; it is now under [repro/rev140d](repro/rev140d). The review's own figures confirm its 1,004 and 10,004 rows.

## Nit

- The hidden-road test now settles the statistics pass before counting; both arms are settled, so the comparison stays like for like. Without the line it passed 3 of 3 runs here, and no mutant was found for the exact fault it guards, so whether it still catches that fault is not verified.

## Clean

- Critical 1 is fixed: `ownercrowd.py <engine> 4500` returns 10 rows with no truncation on SQLite, PostgreSQL 16 and 19. A randomized differential, `ownerdiff.py`, over 96 owned files in 12 folders among 2,000 strong hidden ones, with moves, hidden subtrees moved in, directory moves, trashes, restored grants, owned files landing in deltas and overwrites, with partial passes and rebuilds between, found 0 problems over seeds 1 to 3 on SQLite, 1 and 2 on PostgreSQL 16 and 3 on PostgreSQL 19. The mutant that restores the per-folder grouping is killed by `test_hidden_files_between_a_callers_own_files_never_crowd_its_answer`.
- Minor 2's reasoning holds: beside a delta the order is unchanged; where the base stands alone the summed and per-epoch forms return the same row, and a search with no held term has no lexical work. The mutant that always reads the reach first is killed.
- Minor 3: a mutant that reads the range table without its index is killed on PostgreSQL 16 and 19 by two sequential scans (but see minor 2 above).
- The nit: the mutant that multiplies the depth after the loop is killed by `test_a_truncation_records_the_window_its_last_probe_ranked`.
- The directory-move spec has facts, choices left and a counted outcome; the delta spec's addition records the figures as a decision to rule; the ruled and hidden-sibling sections are objective and impersonal. No new test reads a clock or is skipped by hand.

## Not checked

PostgreSQL 15, 17 and 18 beyond the earlier runs; the base at 100,000 owned files on SQLite; `2aebf095` at 1,000 and 100,000 owned files; the benchmark and the strict gate; `scripts/ci.sh`; the whole of `test_rights.py`.
