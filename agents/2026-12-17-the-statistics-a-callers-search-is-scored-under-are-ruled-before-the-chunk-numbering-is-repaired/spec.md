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
4. **A stale number is recorded only where a file's number no longer lies where the file is, and under its new path.** A move, a rename of a directory, a restore into another folder, a copy with replace and an accept are recorded, one row for each file whose path changed, keyed by the live epoch and the new path. An overwrite at the same path records nothing: the review removed that write and every test passed, because the entry's range admits the same rows. A purge or a trash records nothing: a number whose file is gone or hidden can only offer a hit that the live row then refuses. A search reads only the stale rows whose new path lies inside its own spans, by an index seek on (epoch, path). Reason: the rows a search reads then follow the stale files inside the caller's view, not the day's writes.
5. **The record is written at one place.** Every path change passes one place in the write path; the stale row is written there and not at eight call sites. Reason: the next write path cannot forget it silently.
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

## One line

Every caller is scored under the whole index's statistics, which are never exported to a caller but the system; the path-ordered numbers stay for skipping blocks, and a stale number is recorded only for a file whose path changed, under its new path, at one place, so a search reads only what lies inside its own spans.
