# The statistics a caller's search is scored under are ruled before the chunk numbering is repaired

Written on 2026-12-17 against `dev` at `29591618`, and ruled on 2026-12-18: a caller is scored under whole-corpus statistics. It is not reviewed, and nothing is built. It is a design question found by the code review of the change on the open branch `perf/arch-3-path-ordered-search` at `6f672981`. Its evidence is the review record `reviews/2026-12-17-code-review-path-ordered-search.md` in the work directory `agents/2026-12-16-google-drive-scale-performance/`, which is on the open branch `perf/google-drive-scale-performance` and the branches stacked on it, and not yet on `dev`.

## The outcome wanted

A ranked search by a caller who sees part of the store costs what it returns on a working day, after files have been written, and not only on a corpus nobody has touched since the last full rebuild. What a score may reveal about files the caller cannot see is a stated rule, and the code that keeps the rule is as small as the rule allows.

## Terms

- **Corpus statistics.** The numbers a lexical score is computed from: how many documents hold a term, how many documents there are, and their mean length.
- **Per-caller statistics.** Corpus statistics counted over the documents the caller may see. A score then reveals nothing about a hidden document.
- **Whole-corpus statistics.** Corpus statistics counted over every document. A score then depends, slightly, on hidden documents.
- **Stale number.** The change numbers every chunk in path order at each full rebuild, so a directory subtree is one range of numbers. A file written, moved, restored or purged since the rebuild holds a number that no longer says where it is; the change records each one in a table, `vfs_lex_drift`.
- **Exported statistics.** The corpus statistics a storage's `search` answer carries in `Ranking.lexical_stats` (`n_docs`, `avg_dl`, and each query term's `df` and `idf`), which the kernel sums when several mounts answer one search.

## What the code does today

Each figure is from the review record, executed on SQLite and on PostgreSQL 16 at `6f672981` against its base `828dd075`.

- The rule that a caller is scored under per-caller statistics predates the change. The change keeps it with prefix sums over the path-ordered numbers and with the stale-number table; most of the 1,070 lines it adds to `lexical.py` exist for that rule.
- With nothing written since the rebuild, a search by a caller of one grant read 26 rows inside the server where the base read 128.
- With files written since the rebuild, every search by a caller other than the system reads the whole stale-number table, then about three rows for each entry in it, whatever the caller may see: 26, 331, 3,042 and 30,116 rows after 0, 100, 1,000 and 10,000 overwritten files, against 128, 132, 143 and 217 on the base.
- The table is kept correct from eight call sites in four modules. With the write at one of them removed (a restore into another folder), 282 tests pass and a hidden term appears in another caller's exported statistics.
- Two corpora that differ only in a file the caller cannot see gave bit-identical scores, order and statistics in twelve scenarios on both engines. The rule holds on the change as written.
- READ at `6f672981`: a file system's answer never holds `lexical_stats` (`src/vfs/results/ranking.py`, the docstring of `Ranking`); the kernel reads them from each mount's answer to merge several mounts (`src/vfs/rerank.py`, `_statistics`); the MCP reply has a branch for them (`src/vfs/mcp/reply.py:477`). Where a storage's own answer reaches a caller outside the process was not traced.

## The problem

At the reference deployment 50,000 files change on a working day and 1,000,000 in the nightly batch. A search that reads three rows per stale file reads about 150,000 rows by the end of the day and about 3,000,000 after the batch, on a verb whose cost must follow its answer.

## The ruling

On 2026-12-18 the person directing the work ruled whole-corpus statistics for the first release, v0.1.0, and holds that it is not a security issue; the ruling is revisited if a reason to disagree is found. What it accepts, stated plainly: a caller's score for a visible document depends on hidden documents, so a caller who can read one document holding a term learns, from one search and with no write, a graded estimate of how many hidden documents hold that term. The review of 2026-12-19 measured it on SQLite: the relative score of a visible file read 0.172, 0.194, 0.212 and 0.315 with 0, 1, 2 and 10 hidden files holding the term, and the order of the answer flipped at 100. It reveals no hidden row, path or text, and not the exact count, which the withheld `lexical_stats` would give. The ruling was confirmed again on 2026-12-19 on this premise. A store whose callers must learn nothing of each other, such as two organizations, is two storages, since statistics are counted a storage at a time.

## Decisions

1. **Every caller is scored under the statistics of the whole live index.** A caller's `n_docs`, `avg_dl` and each term's `df` are the system caller's for the same search. The per-caller statistics, their prefix sums and the statements that read them are removed. Reason: the ruling, and the rows a search reads for statistics then follow the query's terms, not the caller's grants or the day's writes.
2. **Exported statistics never reach a caller other than the system in an answer that leaves the process.** The kernel may still read them inside the process to merge several mounts. The build traces each way a storage's `search` answer reaches a caller (the file system's answer, the MCP reply, the wire to a remote kernel) and withholds `lexical_stats` on each for every caller but the system, with a test for each. Reason: an exported `df` is an exact count over hidden documents, which is more than the ruling accepts.
3. **The numbering stays, for block skipping.** Each full rebuild numbers every chunk in path order; a search turns the caller's spans into ranges of numbers and skips posting blocks outside them. Reason: it is what made a narrow caller's search read 26 rows where the base read 128, and the review found it right.
4. **The stale-number table is the one path-keyed record of every file whose base numbers are stale.** Rewritten on 2026-12-19; it reverses the decision of 2026-12-18 that a stale number is recorded only under its new path and that an overwrite records nothing. A row is recorded for each path where the base's numbers no longer describe the live file: a file moved or renamed, under its old path and its new one; a file trashed, under its path, the files under a trashed folder included; and a file a partial pass posted under a new body, under its path, at the pass's publish. A search seeks, once a span, the stale rows inside it; it cuts each one's base numbers out of the span's interval, and adds back the newest numbers of a file live at that path that the caller holds. Reason: recorded under its new path alone, a file that left a span kept its numbers inside it; a search ranked them, filled its window with rows its caller may not read, and truncated its answer, which the review of 2026-12-19 measured as its critical finding. And a search that sought each delta epoch's range rows a span read more blocks with every partial pass since the rebuild: 12,004 blocks at 4 epochs and 96,004 at 32 in the direction study. With every stale file in one path-keyed table, a span's reach is two base seeks and one stale seek, however many epochs stand.
5. **The record is written by one module, at the one place each kind of change passes.** Rewritten on 2026-12-19. `lexical.py` holds the three writers (`record_stale`, `record_trashed_beneath`, `record_indexed`); `segments.move_postings`, which every path change passes, records moves; `trash.tombstone_roots`, which a delete and a replacing move pass, and `trash._tombstone_descendants` record trashes; `indexing.publish_delta` records the files a pass posted. Reason: the next write path that changes a path, trashes or posts passes one of the three; the oracle property test fails when any of them is removed. An overwrite is recorded at the pass's publish rather than at the write: until the pass, the file is marked unindexed in the write's own transaction and every base hit of it is refused, and the published set is exactly the files whose base numbers the new epoch supersedes, written by one insert-select a membership chunk. Recording at the delta's build instead ran inside the build's repeatable-read snapshot and failed with a serialization error against a row a writer committed after it (`test_a_write_between_a_refreshs_two_reads_never_splits_an_entry`, PostgreSQL).
6. **The rebuild streams path order from the database.** The chunks are read joined to their entries in path order with keyset paging, in bounded memory. Reason: the change holds every covered path in memory, 265 MB at 1,000,000 entries, and issues one membership statement per 1,024 entries.
7. **The review's other findings are measured again on the repaired change and fixed where the fix keeps behaviour.** One row for each file the caller owns outside its grants reaches the client on every search (finding 4); the fast paths run only between a full rebuild and the first partial pass (finding 6); the bytes a ranked search receives grow with the caller's grants (finding 7); the vector leg's count of 85 against 86 and the reads of a fresh PostgreSQL store before `ANALYZE` (finding 8). Each is fixed or written as its own spec with its figures.

## Cost

Per verb call: statistics are read per query term, as for the system caller today; stale rows read are bounded by the stale files inside the caller's spans. Per file write: one stale row for each file whose path changed, written in the transaction of the change, chunked by the membership budget; nothing for an overwrite. Per index visit: decision 6 removes about 2.6 GB of Python memory at 10,000,000 files from the daily rebuild and about 9,800 membership statements. None of it was measured; the build measures it.

## Tests

Written first, each seen failing on the merged head before the repair:

- A counted test on both engines: a search by a caller whose only grant is in an untouched folder reads the same number of rows after 0 and after 1,000 overwritten files elsewhere and a partial index pass, and the same after 1,000 files moved elsewhere.
- The oracle property test of decision 5, on both engines: for every verb that changes a path, a tombstone or a body (move, directory rename, trash, restore into another folder, purge, copy with replace, accept, overwrite, a grant and a revoke, a posture change), run with and without a partial pass after it, a partial caller's answer equals the system caller's answer to the same search kept to the rows that caller may read, with the same scores, at a depth where the system's answer holds every visible hit. It finds a file moved or restored into the caller's view, which the restore mutant of the review drops.
- A test for each way of decision 2: a caller other than the system receives no `lexical_stats`; the system does.
- The benchmark front that overwrites 0 and 1,000 files, runs a partial pass and searches, with a shape check that a search's work does not follow the files changed since the rebuild. It is specified in [the benchmark's spec](../2026-12-17-the-scale-benchmark-measures-a-search-after-writes-and-the-default-traversal/spec.md).

## Scope

In: the lexical leg of ranked search, the exported statistics, the stale-number table and its writers, the full rebuild's read of chunks. Out: the vector leg's statements, which are [their own spec](../2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants/spec.md).

## Not checked

- Bytes on the wire at high staleness; only rows were counted.
- How long a writer waits behind the seal of stale rows before a rebuild.
- A move racing a rebuild.
- What other products do. Elasticsearch's documentation of document-level security is recalled as saying that scores are computed without the role query, which is whole-corpus statistics; it was not read in this work.
- Postgres 15, 17, 18 and 19.

## What was built

Built on 2026-12-18 on `perf/arch-3-path-ordered-search`, from the merge head `47f3ce97` to `a0d530cd`, schema 43. Figures are from the benchmark's small snapshot on PostgreSQL 16.16 with pgvector 0.8.1 and on SQLite, rebuilt at the final schema; the base `fced7269` was re-run on the same machine.

- **Decision 1.** A partial caller's `n_docs`, `avg_dl` and every `df` are the system caller's (`lexical_stats`); the per-caller statistics, prefix sums, chunk counts and lengths in `vfs_lex_entry_ranges` and the Rust interval counter are removed. A test that a partial caller's scores equal the system's for the same rows was seen failing first. `lexical.py` adds 481 lines net over the base, where the change before the repair added 843.
- **Decision 2.** The answer holds `lexical_stats` only for the system caller and inside a file system that merges several mounts (`sends_statistics` in `storage/ranking.py`). The file system's answer never held them, and the MCP reply reads the file system's answer, so neither carries them for any caller. Nothing else changed in a public answer. Traced and not withheld: `legs["lexical"]["terms"]` names a query term only a hidden file holds; that is [its own spec](../2026-12-18-a-search-answer-names-no-query-term-that-only-a-hidden-file-holds/spec.md), not built because it changes a public field beyond `lexical_stats`. No wire that carries a storage's answer to a remote kernel was found to trace.
- **Decision 3.** The path-ordered numbering stays.
- **Decisions 4 and 5.** `vfs_lex_drift` holds `(path, epoch, entry_id)`, the new path of each file whose path changed since the base was built, written at one place, `segments.move_postings`, which every path change passes; an overwrite, trash or purge writes nothing, and copy with replace and accept change no path, so they write nothing. Rows are written at epoch 0, sealed to the base when a rebuild's cursor is done (one upsert, no ids held in memory, no lock but the statement's), relabelled at publish and reclaimed with their epoch. A search reads the moved rows whose path lies in its own spans and each one's numbers by entry id. The oracle property test over move, directory rename, trash, restore elsewhere, purge, copy with replace, accept, overwrite, grant, revoke and posture change, each with and without a partial pass, passes on both engines; the restore-only mutant fails it (`restore_elsewhere-refreshed`), the no-record mutant fails five cases.
- **The search after writes.** The counted test that a one-folder caller reads the same rows after 0 and 1,000 overwrites and after 1,000 moves passes on both engines. On PostgreSQL a plan test pins it under statistics taken before the delta or the moves existed, as a day's writes outrun the engine's: the range table's file index leads by `entry_id`, the moved table's key by `path`, and each span seeks its delta and moved rows in an ordered lateral subquery. It failed first (303 range rows read after overwrites, 603 after moves, 3 at rest).
- **Decision 6.** The rebuild reads entries in path order by keyset pages of 1,024 on `uq_vfs_entries_path_generation`, each joined to its chunks (a lateral seek ordered by `chunk_index` on PostgreSQL), and holds no map of paths. A counted test shows the same number of page statements per row at 1× and 4× the files. EXPLAIN (ANALYZE, BUFFERS) of a page at the median key of the PostgreSQL snapshot: an index scan of `uq_vfs_entries_path_generation` for 1,024 entries, one index seek of `uq_vfs_chunks_entry_index` per entry, an incremental sort presorted on `(path, generation)`, 2,331 rows, 4,699 buffers; no sequential scan and no whole-table sort.
- **Decision 7.** Finding 4: an owner's files are summed a folder at a time in the engine; the test of 10 and 100 owned files receives the same rows, where it received 10 and 100 before. Findings 6, 7 and 8 are specs: [the exact vector path](../2026-12-18-the-exact-vector-path-serves-a-partial-caller-on-a-working-day/spec.md), [the reach's cost per grant](../2026-12-18-a-callers-reach-costs-no-more-than-the-blocks-it-skips/spec.md) and [a fresh PostgreSQL store](../2026-12-18-a-fresh-postgres-store-is-searched-under-statistics/spec.md).

Blocks read by a lexical search on PostgreSQL, base, merge head `6416a3fe` and repaired head:

| Search | Base | Merge head | Repaired |
|---|---|---|---|
| 1 grant, at rest after a partial pass | 2,744 | 646 | 284 |
| 1 grant, after 1,000 overwrites | 2,996 | 1,931 | 290 |
| 1 grant, after 1,000 moves | 2,747 | 7,083 | 312 |
| 1,000 grants, at rest after a partial pass | 8,748 | 2,863,051 | 17,290 |
| 1,000 grants, after 1,000 overwrites | 8,890 | 50,132,745 | 17,296 |
| 1,000 grants, after 1,000 moves | 8,751 | 2,870,643 | 21,314 |
| Ladder, 10,000 grants, warm | 71,942 | 110,672 | 110,672 |

Every `aftersearch` shape check passes on both engines. The full rebuild issues 152 statements on PostgreSQL where the base issued 121 and the merge head 138. The strict gate against the base and the merge head fails; each line and its cause is in the change's report, and no entry of `bench/accepted.py` was added.

Not checked: PostgreSQL 15, 17, 18 and 19, which are not on the machine; bytes on the wire at high staleness beyond the benchmark's 1,000 files; how long a writer waits behind the seal; a move racing a rebuild.

## What was built on 2026-12-19

Built on `perf/arch-3-path-ordered-search` from `ec80d70c` to `33742422`, under the rulings of 2026-12-19: whole-corpus statistics kept; a partial caller is named only the query terms a row it was sent holds; the exact vector path removed; the reach read for every caller, one hull a grant, merged in the engine; and decisions 4 and 5 as rewritten above. Schema 43 is unchanged in number; the range table's PostgreSQL keys now cover `ord_lo` and `ord_hi`. Each test below was seen failing on `ec80d70c` first.

- **Crowding.** `test_numbers_that_left_a_callers_span_never_crowd_its_answer`, both engines, before and after a partial pass: sixty strong matches numbered inside bob's span are moved out, trashed as a folder, trashed file by file, or overwritten and posted, or moved into or trashed in the hidden sibling `/team.bak` the hull covers; bob is answered five rows and no truncation, at a window of 10. On `ec80d70c` the moved-out, trashed and overwritten cases truncated (`{window: 160, found: 0}`). Each of the four record writes, removed alone, fails at least one case. Strong matches that sit in `/team.bak` from the rebuild on, never stale, still truncate the answer at a window of 10 on both engines, where the base answers fully; that is [its own spec](../2026-12-19-a-hidden-sibling-under-a-grants-hull-never-crowds-its-callers-answer/spec.md).
- **Cost that follows moves.** A rename of 1,000 and of 10,000 files inside bob's folder sends his reach the same number of rows, at most two more than with none, on both engines; it sent 2, 1,002 and 10,002 on `ec80d70c`. After 200 and 400 matching files move out of his folder and a pass runs, his search ranks the twelve matches he may read once, at a window of 50; on `ec80d70c` it judged 50 and 200 rows and truncated.
- **Delta epochs.** `test_a_callers_reach_reads_as_many_blocks_after_eight_partial_passes_as_after_one`, PostgreSQL: the reach read 10 and 17 blocks on `ec80d70c`, and reads the same after eight passes as after one.
- **A search during a rebuild.** `test_a_search_during_a_rebuild_reaches_a_file_moved_in_before_it_began`, both engines, asserts the lexical hits, so the mutant `drift.c.epoch.in_([0])` fails it on both; the earlier form passed on SQLite under the mutant through the vector leg.
- **The rebuild's page on every SQLite.** The page statement is planned with no sort on SQLite 3.53.1 and on 3.45.1, the SQLite of the CI's Python 3.14; checked with the system Python 3.13, linked to 3.45.1, since a Python 3.14 environment would rebuild the extension. The conformance pin passed there; the statistics pin's fixture errored there for want of `sqlite_stat1`, before the plan was read.

EXECUTED by the benchmark at `33742422` on the rebuilt schema-43 snapshot, PostgreSQL 16.16 and SQLite 3.53.1, warm lexical search: blocks on PostgreSQL, steps on SQLite.

| Search | Base `fced7269` | `bf4e125a` | Head |
|---|---|---|---|
| Ladder, 1 grant, PostgreSQL | 4,552 | 333 | 328 |
| Ladder, 1,000 grants, PostgreSQL | 8,638 | 11,368 | 6,342 |
| Ladder, 10,000 grants, PostgreSQL | 71,942 | 110,672 | 60,646 |
| Ladder, 1,000 grants, SQLite | 134,100 | 113,100 | 268,900 |
| Ladder, 10,000 grants, SQLite | 872,500 | 1,049,200 | 2,420,100 |
| 1,000 grants after the day's pass, PostgreSQL | 8,748 | 17,290 | 7,384 |
| 1,000 grants after 1,000 moves, PostgreSQL | 8,751 | 21,314 | 8,391 |
| 1 grant after 32 passes, PostgreSQL | 4,008, against 2,744 after 1 | 1,859, against 276 | 663, against 368 |
| 1,000 grants after 32 passes, PostgreSQL | 9,998, against 8,748 after 1 | 202,681, against 15,284 | 9,677, against 7,384 |

The base ran the passes fronts on its own schema-42 snapshot; `bf4e125a` ran the new rungs on the rebuilt schema-43 snapshot, whose PostgreSQL keys cover the range table's numbers, so its blocks there are not those of its own schema.

On PostgreSQL the ladder's lexical search is under the base at 1,000 and 10,000 grants, and every search after the day's writes is within the bound. On SQLite the engine's merge costs more steps than it saves, [its own spec](../2026-12-19-sqlite-merges-a-callers-reach-in-no-more-steps-than-it-seeks/spec.md). The 1-grant lexical search after 32 passes fails its shape check on both engines (1.80 and 1.61 against 1.5), from statistics read one row an epoch and an arm that seeks once an epoch, [its own spec](../2026-12-19-a-search-reads-as-much-beside-32-delta-epochs-as-beside-one/spec.md). The full rebuild issues 155 statements on PostgreSQL, where the base issued 121, and 508 on SQLite, where the base issued 540. No entry of `bench/accepted.py` was added.

## What was built on 2026-12-19, second pass

Built on `perf/arch-3-path-ordered-search` from `73ee7cef` to `7c31e857`, schema 43 in number; `vfs_lex_df` gained the index `ix_vfs_lex_df_term (term, epoch, df)`, and the benchmark's snapshots were rebuilt. Each item is its own spec, with its figures and the test seen failing first.

- **A hidden sibling never crowds.** A grant's base numbers are sought over exactly what it covers, the path and its subtree, never the hull that holds `P.bak` and `P-x`; a resident sibling of sixty strong matches no longer truncates bob's answer on either engine. [Its spec](../2026-12-19-a-hidden-sibling-under-a-grants-hull-never-crowds-its-callers-answer/spec.md).
- **Delta epochs.** The statistics are summed over the live set in the engine on a term-led key, and a stale file's newest numbers are one seek; a search reads the same rows and statements after 32 passes as after one, on both engines, and every `aftersearch_passes_32` shape check passes. The index costs the full rebuild 1.29 times the blocks on PostgreSQL and a partial pass of large files up to 1.95 times, a choice to confirm. [Its spec](../2026-12-19-a-search-reads-as-much-beside-32-delta-epochs-as-beside-one/spec.md).
- **SQLite's merge.** One window and one sort, in the same SQL on both engines: the 10,000-grant lexical search takes 1,210,300 steps where `73ee7cef` took 2,420,100 and the base 872,500, and the 1,000-grant search 138,200 against 268,900 and 134,100. A client merge on SQLite alone was measured and not built. [Its spec](../2026-12-19-sqlite-merges-a-callers-reach-in-no-more-steps-than-it-seeks/spec.md).

On PostgreSQL 16 the warm lexical search reads 359, 6,397 and 60,853 blocks at 1, 1,000 and 10,000 grants, against the base's 4,552, 8,638 and 71,942. No entry of `bench/accepted.py` was added.

## What was built on 2026-12-19, third pass

Built on `perf/arch-3-path-ordered-search` from `36922886` to `fec15a6b`, after the final review of `2aebf095`; schema 43 unchanged, and no snapshot rebuilt. Each test below was seen failing on `36922886` first.

- **Hidden files between a caller's own files never crowd its answer** (the review's critical 1). Its own trashed files still crowded it until the fourth pass, below. Each file a caller owns beside its spans lends its own interval, no longer one interval a folder; [the hidden-sibling spec](../2026-12-19-a-hidden-sibling-under-a-grants-hull-never-crowds-its-callers-answer/spec.md) holds the test, the review's case at 4,500 hidden files, now 10 rows on SQLite and PostgreSQL 16, and the cost: the same blocks, and rows received that follow the runs of the caller's own numbers.
- **No reach where it narrows nothing** (minor 2). Where the base stands alone, a partial search reads its statistics first and its reach only once a query term is held; `test_a_partial_search_whose_words_no_file_holds_reads_no_reach`, both engines, sends none of the reach's statements for a hybrid search whose words no file holds, and the same answer. Beside a delta the reach is still read first, since it decides whether the deltas' summary rows are read: reading them always would cost a 32-delta search the blocks the term-led index saved, and reading them after the reach a statement on every search whose reach holds a delta number. Every `aftersearch` front stands beside a delta, so `aftersearch_*_vector_g00001` still sends 14 statements on PostgreSQL and 13 on SQLite, one more than the base; [the delta spec's remainder](../2026-12-19-a-search-reads-as-much-beside-32-delta-epochs-as-beside-one/spec.md) names what would remove it.
- **The plan test no longer pins what concurrency decides** (minor 3). `test_a_rebuild_leaves_a_callers_reach_reading_its_indexes_alone` pins that each scan of the range table reads it through an index, an index-only, plain index or bitmap heap scan, and never a sequential scan; heap fetches are no longer pinned. Beside a load of overlapping open snapshots and a write churn in its database, the old assertion failed 4 runs of 4 on PostgreSQL 18; on PostgreSQL 16 the planner chose a bitmap heap scan once files were moved in, 8 runs of 8. The new assertion passed 10 runs in a row beside the load on each.
- **The truncation record names the window probed** (the nit). It said four times the last probe's window; `test_a_truncation_records_the_window_its_last_probe_ranked` pins it. No test pinned the old value: the record test sets the deepening to one.

EXECUTED by the benchmark at `fec15a6b` on the schema-43 snapshots, PostgreSQL 16.16 and SQLite 3.53.1, warm lexical search by the ladder's callers: statements, then blocks on PostgreSQL or steps on SQLite, then bytes received.

| Grants | Base `fced7269` | `2aebf095` | Head |
|---|---|---|---|
| 1, PostgreSQL | 17, 4,552, 150,159 | 17, 359, 144,034 | 17, 349, 144,022 |
| 1,000, PostgreSQL | 17, 8,638, 150,159 | 17, 6,397, 187,060 | 17, 6,387, 187,048 |
| 10,000, PostgreSQL | 17, 71,942, 150,159 | 17, 60,853, 144,034 | 17, 60,843, 144,022 |
| 5,000 scattered, PostgreSQL | not measured | 17, 30,598, 359,565 | 17, 30,588, 359,553 |
| 1, SQLite | 17, 48,600, 145,950 | 17, 6,700, 141,074 | 17, 6,500, 141,074 |
| 1,000, SQLite | 17, 134,100, 145,950 | 17, 138,200, 165,026 | 17, 138,100, 165,026 |
| 10,000, SQLite | 17, 872,500, 145,950 | 17, 1,210,300, 141,074 | 17, 1,210,100, 141,074 |
| 5,000 scattered, SQLite | not measured | 17, 650,100, 261,050 | 17, 650,000, 261,050 |

The ten blocks and hundred steps saved are the statistics read: where the base stands alone a partial caller now reads each term's row by the summary table's key, no longer summed over the term-led index. Against `2aebf095` the strict gate passes on SQLite and fails on PostgreSQL on two lines this pass does not touch: the full rebuild's round trips, 607 → 610, and the vector page write's largest flight sent, 1.21 times. Both move between runs of the same code: a run at `2f9c25dc`, the same `src/`, differed from this one by 11 round trips and 0.89 times that flight on the page write, and by up to 3 round trips on writes and refreshes. Against the base both engines fail for the causes the review gave. No entry of `bench/accepted.py` was added.

## What was built on 2026-12-19, fourth pass

Built on `perf/arch-3-path-ordered-search` from `f96fef58`, after the review of the third pass; schema 43 unchanged, and no snapshot rebuilt. Each test below was seen failing on `f96fef58` first.

- **A caller's own trashed files never crowd its answer** (the review's major 1). The reach no longer adds the numbers of a file the caller owns outside its spans once that file is trashed, whether the rebuild or a partial pass numbered it; [the hidden-sibling spec](../2026-12-19-a-hidden-sibling-under-a-grants-hull-never-crowds-its-callers-answer/spec.md) holds the test and the figures.
- **The plan test pins the seek** (the review's minor 2). `test_a_rebuild_leaves_a_callers_reach_reading_its_indexes_alone` adds, after the rebuild, 20,000 range rows of the base epoch that sort after bob's folder, and pins that the scans of the range table in the statements that find his numbers read at most 1,000 rows a search, counted from each plan node's rows returned and removed by a filter or a recheck, times its loops. They read 2, 2 and 52 rows at its three stages on PostgreSQL 16, and 2, 2 and 58 on 18 and 19. A mutant that makes the span seeks' path comparisons non-sargable, the epoch still sargable, reads 20,302, 20,302 and 20,352 rows and fails on PostgreSQL 16, 18 and 19; the test as it stood at `f96fef58` passed beside it on 16. Heap fetches and which index scan is planned stay unpinned: the test passed 10 runs in a row on PostgreSQL 18 beside a load of overlapping open snapshots and a write churn in its database.

## One line

Every caller is scored under the whole index's statistics, which are never exported to a caller but the system; the path-ordered numbers stay for skipping blocks, and every file whose base numbers are stale is recorded under its path, so a search cuts them from its own spans with one seek a span.
