# A search reads as much beside 32 delta epochs as beside one

A draft, written on 2026-12-19 on the branch `perf/arch-3-path-ordered-search` during its repair under the rulings of 2026-12-19. It is not reviewed. It was built the same day, in another form than decision 1; see the last section.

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

## What was built on 2026-12-19

Built on `perf/arch-3-path-ordered-search` in `ba3831d1`, from `159e5102`. Decision 1 was built in another form: no cumulative row is published, and the statistics are summed in the engine. Decision 2 was built as written.

- **Statistics.** One statement a chunk of terms reads each term's rows over the live set on a new index `ix_vfs_lex_df_term (term, epoch, df)`, led by the term, so one range of it serves a term whatever the epochs. The corpus is one statement: the base's row, with the live set's `n_docs` summed in a scalar subquery. A caller whose reach holds no delta number reads, for each term, the sum and the base's row alone. The live set is tested as a range from the base to the newest delta plus a membership in one bound value, on the epoch as an expression, so no engine seeks once an epoch; a residue epoch inside the range fails the membership.
- **The added arm.** A stale file's newest range row is one ordered seek, newest epoch first with a limit of one, under the same live-set test, on both engines.
- **Test seen failing on `159e5102` first.** `test_a_callers_search_reads_as_much_beside_32_delta_epochs_as_beside_one`, both engines: the statements and rows read after 1 and 32 passes are equal, but the live-set read, which returns one row a live epoch. It read 4 and 66 summary rows, and 2 and 33 corpus rows, before.

Lexical search by a 1-grant and a 1,000-grant caller after 1 and 32 partial passes, from the benchmark at `5eb2c775`; the shape check bound is 1.5.

| Search | `73ee7cef` on its own snapshot | `73ee7cef` on the rebuilt snapshot | Head `5eb2c775` |
|---|---|---|---|
| 1 grant, PostgreSQL blocks | 368, 663 (1.80) | 358, 374 (1.04) | 380, 396 (1.04) |
| 1,000 grants, PostgreSQL blocks | 7,384, 9,677 (1.31) | 7,374, 8,388 (1.14) | 7,420, 8,434 (1.14) |
| 1 grant, SQLite steps | 7,200, 11,600 (1.61) | 7,200, 11,600 (1.61) | 6,200, 7,500 (1.21) |
| 1,000 grants, SQLite steps | 260,900, 265,200 (1.02) | 260,900, 265,200 (1.02) | 128,900, 130,100 (1.01) |

Every `aftersearch_passes_32` shape check passes on both engines. On PostgreSQL the new index alone brings the old code's blocks under the bound; on SQLite it does not, and the counted test, which counts rows, fails on the old code on both engines.

- **Write cost found.** The index is written by every pass and by the rebuild. On PostgreSQL 16 the full rebuild read 6,880,835 blocks where `33742422` read 5,319,571 (1.29), and its WAL grew from about 567 MB to 653 MB. A partial pass of 2 large control files read 4,788,090 blocks against 2,450,084 (1.95), and of 4 files 9,565,744 against 4,880,251; the hostile passes rose 1.58 to 1.72 times, and their WAL 1.42 to 1.60 times. On SQLite the rebuild took 74,348,000 steps against 62,122,000, and the 2-file pass 34,053,600 against 31,262,200. `73ee7cef` on the rebuilt snapshot reads the same (6,881,144 and 4,788,161 blocks), so the cost is the index, not the code. Each statement that tests the live set also sends it: the 1-grant search after 32 passes sends 6,707 bytes on PostgreSQL where it sent 5,665.

## Choices to confirm

- Keep the term-led index on `vfs_lex_df` and its write cost, or keep the deltas' summary rows in a table of their own keyed `(term, epoch)`, written by a partial pass and emptied by the rebuild, so the rebuild writes no term-led tree; a pass would still write one row a term it touches into that table. The second is not measured.


## Remainder from the final review of 2026-12-19

The final code review of the branch at `2aebf095` measured the choice above (its major 2). This section adds its figures to the choice rather than a spec of its own, since the choice already names the alternative. Nothing here was built; it waits for a ruling.

- EXECUTED by the benchmark on PostgreSQL 16 at the base `fced7269`, at `33742422` before the index, and at the head. Full rebuild: 4,756,137, 5,319,571 and 6,881,648 blocks; 538, 567 and 655 MB of WAL. A partial pass of 2 large files: 2,441,439, 2,450,084 and 4,322,285 blocks; 130, 135 and 200 MB. A partial pass of 200 files: 1,881,046, 1,890,841 and 1,994,447 blocks; 18.1, 18.4 and 22.4 MB. The index is 2,683 pages over 497,822 rows.
- What the index saves: beside 32 deltas the 1-grant search reads 663 → 396 blocks and the 1,000-grant search 9,677 → 8,434; beside one delta it saves nothing.
- At the reference deployment, about 15,000 searches a day save at most about 19 million blocks; the 96 daily partial passes and the rebuild at 10 million files add, by linear extrapolation, about 60 to 120 million and up to about 390 million blocks, and gigabytes of WAL. The index costs more on the index path than it saves on the search path, and the index path is the multiplier the reference deployment warns of.
- **The direction the review gives, as a decision to rule.** Remove `ix_vfs_lex_df_term` and read the deltas' statistics from a term-led table of delta summary rows only, keyed `(term, epoch)`, written by a partial pass and emptied by the rebuild, so the rebuild writes no term-led tree. The base's rows are read by the existing `(epoch, term)` key, one seek a term.
- **Outcome to count.** On PostgreSQL 16 the full rebuild and the 2-file partial pass read within 1.05 of `33742422`'s blocks and WAL (5,319,571 blocks and 567 MB; 2,450,084 blocks and 135 MB), and every `aftersearch_passes_32` shape check still passes on both engines. A counted test: a search after 32 passes reads as many statistics rows as after one, on both engines, as today.
- **A second effect to weigh.** Where the reach holds no delta number a search reads each term's summed row through the term-led index, so it never fetches the deltas' summary rows. That is why a partial search beside a delta reads its reach before its statistics; with a cheap term-led delta table the statistics could be read first and the reach skipped when no query term is held, beside a delta as alone. Since `7e7c67c4` the reach is skipped only where the base stands alone.

Two further costs of the change as a whole, from the same review, belong beside the index's:

- **The full rebuild (minor 6).** EXECUTED: statements 121 → 155, round trips 563 → 606, blocks 1.45 times the base's on PostgreSQL 16; 65.5 → 68.7 million steps on SQLite. Of the 1.45, the index explains 1.29 (above); the rest, the path-ordered pages and the stale table's seal and reclaim, is not isolated.
- **The system caller's search (minor 4).** EXECUTED: `search_hybrid_unscoped_system` reads 5,441 → 7,263 blocks on PostgreSQL 16 against the base. Its cause is not isolated: the system caller reads no reach, so the candidates are the statistics read and the path-ordered posting blocks.
