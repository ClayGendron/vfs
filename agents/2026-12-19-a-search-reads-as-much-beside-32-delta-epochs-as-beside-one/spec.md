# A search reads as much beside 32 delta epochs as beside one

A draft, written on 2026-12-19 on the branch `perf/arch-3-path-ordered-search` during its repair under the rulings of 2026-12-19. It is not reviewed, and nothing is built.

## The outcome wanted

A ranked search costs the same whether one or thirty-two partial passes have run since the last full rebuild. The benchmark's shape check `aftersearch_passes_32_*_vs_passes_1`, at most 1.5, passes for every search and rung on both engines.

## Terms

- **Delta epoch.** The postings one partial pass writes, live beside the base until the next full rebuild folds them in. A pass every 15 minutes gives about 32 by evening.
- **Live set.** The base epoch and its published deltas (`live_set` in `src/vfs/storage/backends/database/indexing.py`).

## What the code does today

- EXECUTED by the benchmark at `33742422`, the small snapshot, after 1 and 32 partial passes each over 4 hidden team files. The 1-grant lexical search read 368 and 663 blocks on PostgreSQL 16, a ratio of 1.80, and took 7,200 and 11,600 steps on SQLite, 1.61; both fail the check. The 1,000-grant lexical search read 7,384 and 9,677 blocks, 1.31, and took 260,900 and 265,200 steps, 1.02; the vector and hybrid searches are at most 1.07 on both engines.
- EXECUTED on SQLite, the 1-grant search's steps a statement after 1 and 32 passes: the live set read 20 and 300; the terms' statistics (`vfs_lex_df`) 110 and 1,090; the epochs' statistics (`vfs_lex_stats`) 40 and 570; the reach of the caller's spans 690 and 690; the reach of the regions everyone reads beside them 5,060 and 7,510; the other statements the same.
- READ, `lexical.py`: the statistics are read one row a term and epoch, and one row an epoch. The reach's added arm finds a stale file's newest range row with the epoch tested against the live set; on SQLite that is a correlated `max(epoch)` with `epoch IN` the live set, which seeks once for each live epoch, for each stale row inside the regions sought.
- The reach of the caller's own spans no longer grows with the epochs, which is what the rulings of 2026-12-19 asked.

## The problem

By evening about 32 delta epochs stand. A narrow caller's search then reads about 80% more blocks for statistics and stale files than in the morning, though its answer is the same; a stale file in a region the caller reads costs one seek an epoch.

## Decisions

1. **The statistics of the live set are read as one row a term.** A partial pass publishes the cumulative `df` of each term it touches and the cumulative corpus size and length beside its epoch, so a search reads the newest row of each term and of the corpus. Reason: the reads then follow the query's terms, not the passes.
2. **The added arm seeks a stale file's newest range row once.** It reads the newest row of the entry and tests that one row's epoch against the live set, on both engines, as the PostgreSQL arm already orders its seek. Reason: one seek a stale row, whatever the epochs.

## Cost

Per verb call: one row a term for statistics and one seek a stale row inside the caller's regions. Per index visit: one more row a term a pass touches, written by the pass. Nothing per write.

## Tests

Written first, each seen failing on the branch:

- A counted test on both engines: a search by a caller of one grant reads the same rows and statements after 32 partial passes as after one.
- The benchmark's `aftersearch_passes_32` shape checks pass on both engines.

## Scope

In: the statistics reads of the lexical leg and the reach's added arm. Out: the vector leg.

## Not checked

- The PostgreSQL blocks a statement; the breakdown above is SQLite's.
- That the added arm is the cause of the everyone-regions statement's growth; it is read from the plan and the code, and was not isolated.
- Whether a live set can hold an epoch number that is not live between the base and the newest delta, which a range test on the epoch would need.
