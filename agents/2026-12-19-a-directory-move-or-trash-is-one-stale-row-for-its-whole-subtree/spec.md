# A directory move or trash is one stale row for its whole subtree

A draft, written on 2026-12-19 on the branch `perf/arch-3-path-ordered-search` from the final code review of that branch at `2aebf095` (major 1 and minor 5). It is not reviewed and not built. It keeps every answer as it is and changes what a search and a directory move cost; it waits for a ruling.

## The outcome wanted

The blocks a search reads do not grow with the number of files a directory move or trash took out of or into the caller's spans since the last full rebuild. After 0, 1,000 and 10,000 files are renamed inside a caller's folder by one directory move, its search reads, on PostgreSQL 16, at most the blocks the base `fced7269` reads for the same search, and the three figures are within 1.5 of each other. A counted test pins the stale rows a directory move writes: one for the subtree, whatever its files.

## Terms

- **Stale row.** A row of `vfs_lex_drift` keyed `(epoch, path, entry_id)`, one a file and path, saying the file's base numbers no longer say where or what it is there. A search seeks the rows inside each hull of its spans, cuts each row's base numbers, and adds the live numbers of each file it may read where the row says (`_span_arms` in `src/vfs/storage/backends/database/lexical.py`).
- **Base numbers.** The `lex_ordinal` numbers the last full rebuild gave each chunk in bytewise path order. A subtree's files hold one contiguous interval of them, from its first file's first number to its last file's last.
- **Prefix row.** The proposed form: one row that names a directory path and stands for every file the base numbered beneath it.

## What the code does today

- READ: a move records each moved file under the path it left and the path it took (`record_stale` from `segments.py`), and a trash records each file it stamped beneath each root (`record_trashed_beneath` from `trash.py`). A directory of `n` files moved writes `2n` stale rows; trashed, `n`.
- READ: a search reads every stale row inside each hull and issues a cut lookup and an added-number lookup for each (`_span_arms`, `_added_arm`), so its rows read follow the stale files inside its spans until the next rebuild seals them. The rows received follow the merged runs, which the previous review asked for and which holds.
- EXECUTED by `blockcost.py` of the review on PostgreSQL 16 after `ANALYZE` and one warm search, bob holding `/team`, 17 statements in every case: at rest with 10,000 files the head read 106 blocks. After 0, 1,000 and 10,000 files renamed inside `/team` the head read 67, 11,147 and 124,731 blocks, against the base's 348, 981 and 4,994. After 1,000 and 10,000 overwrites and a partial pass the head read 10,641 and 149,507, against 6,227 and 40,845.
- EXECUTED by `renamewal.py 20000` on PostgreSQL 16 (minor 5 of the review): a directory rename of 20,000 files read 1,644,668 blocks, wrote 59.2 MB of WAL and 40,002 stale rows on the head; the base read 1,389,958 blocks and wrote 47.0 MB. Statements were 20,025 against 20,020; the one statement a file is older than this change.
- READ: the benchmark cannot see the search cost. Its `aftersearch_move` and `aftersearch_overwrite` fronts change 1,000 hidden team files that lie outside every ladder caller's spans, so no ladder caller's hull holds a stale row.

## The problem

At the reference deployment a rename of a folder of 100,000 files writes 200,000 stale rows, and every search by every caller whose hull holds them reads about 1.2 million blocks, all day, until the nightly rebuild. A search costs in proportion to the day's moves inside its spans, not to what it returns. The base, which had no stale table, read 4,994 blocks after 10,000 renames.

## Decisions

1. **A directory move or trash writes one prefix row for the subtree it took.** In path order a subtree's base numbers are one interval, so one row names the old directory path, and a search that finds it cuts the subtree's whole interval with two seeks of `vfs_lex_entry_ranges`, the first file at or after `P/` and the last before `rtrim(P, '/') || '0'`, as the spanned arm already seeks a grant. Reason: the cut then costs two seeks a moved directory, not one lookup a file.
2. **The files a directory move brought in are found by their live rows, not by a row a file.** A prefix row at the new path says the subtree beneath it was moved in; the search adds the live numbers of the files beneath it that it may read, sought through the entry table's path key. Reason: the added side is bounded by what the caller may read beneath the new path, which the answer's own judge already pays.
3. **Per-file overwrites stay per file.** A delta's publish records each file it posted, as today. Reason: an overwrite's numbers are scattered through the base and a row a file is what the delta itself writes.

## Cost

Per directory move or trash: one or two stale rows, where it now writes one or two a file; the statements a move sends no longer grow with its files for the stale record. Per verb call: two seeks a prefix row inside the caller's hulls for the cut, and the added side's seeks follow the files the caller may read beneath a moved-in directory. Per index visit: none; the rebuild seals and reclaims the rows as today.

## Tests

Written first, each seen failing on the branch:

- A counted test on both engines: a directory move of 1,000 and of 10,000 files writes the same number of stale rows, at most two.
- A counted test on PostgreSQL 16: bob holds `/team`; after 0, 1,000 and 10,000 files are renamed inside it by one directory move, the statements that find his numbers read, from the range, stale and entry tables, the same rows within a constant.
- The crowd and differential tests of the branch pass unchanged: a moved-out subtree's numbers never crowd an answer, and a moved-in file is found.
- The benchmark gains a front whose directory move and overwrites lie inside a ladder caller's spans: `aftersearch_move_inside` and `aftersearch_overwrite_inside`, the 1- and 1,000-grant rungs, with a shape check of at most 1.5 against `aftersearch_0` on both engines.

## Scope

In: the stale record of a directory move and a directory trash, and the search's cut and added arms over prefix rows. Out: per-file overwrites, file moves, and the rebuild's seal and reclaim.

## Not checked

- How a prefix row composes with a later move of a file out of the moved subtree, or a second move of the same directory, before the rebuild; the per-file rows handle both today.
- Whether a restore from the trash into another folder needs a prefix row of its own.
- The SQLite step counts of `blockcost.py`; the review measured PostgreSQL alone.

## Choices to confirm

- A prefix row in `vfs_lex_drift` beside the per-file rows, told apart by a column, or a table of its own.
- Whether the added side of a moved-in directory reads the entry table's live rows (decision 2) or keeps one row a file on that side alone, halving the rows a move writes today.

## Remainder: a stale row a file that this spec leaves in place

Added on 2026-12-23 from measurements of the branch at `a3123d26`. Decision 3 keeps one stale row for each file a partial pass posts, and the search's cost for those rows has no planned remedy. Nothing here is built; it waits for a ruling.

- **The cost follows the files changed, not the answer.** EXECUTED on SQLite by [probes/overwritecost.py](probes/overwritecost.py): 10,001 readable files, some overwritten and posted by one partial pass, then a lexical search whose term one file holds. The figures are the engine's steps for that search, on the head and on `dev` at `29591618`.

| Files overwritten | Head, by a grant | `dev`, by a grant | Head, everyone reads | `dev`, everyone reads |
|---|---|---|---|---|
| 0 | 31,500 | 311,300 | 31,200 | 261,400 |
| 1,000 | 233,700 | 362,000 | 233,400 | 382,000 |
| 10,000 | 2,051,600 | 311,300 | 2,051,400 | 382,000 |

- An earlier run of the same measurement read 241,300, 361,900 and 361,900 steps on `dev` by a grant, and the head's figures within 100 steps. The head costs about 200 steps a stale file and grows with them; `dev` does not. The head is about ten times cheaper at rest and dearer from about 1,700 stale files on. `dev` grows with the files that hold the query's term, which this measurement keeps at one.
- **It reaches every caller of an ordinary store.** READ: a search seeks the stale rows inside the regions everyone reads as well as inside the caller's grants. In a store with no posture set, every search but the system caller's reads every stale row.
- **At the reference deployment**, by linear extrapolation of the roughly 15 PostgreSQL blocks a row measured above, for a caller who reads the whole store: 50,000 single-file writes by evening are about 750,000 blocks a search. The nightly batch posts up to 1,000,000 files, one row each, which are about 15,000,000 blocks a search until a rebuild that starts after the batch folds them.
- **A rebuild after moves alone folds nothing.** EXECUTED on SQLite by [probes/movesrebuild.py](probes/movesrebuild.py): moving a folder of 3,000 files wrote 6,002 stale rows, and 6,002 stood after a rebuild and after a second one. A moved file stays indexed, so a rebuild with nothing else to do builds no epoch and only seals the rows onto the live base. Answers stay right. At the reference deployment a rebuild always has other work.
- The benchmark does not show any of this, since its writes lie outside every ladder caller's spans; the two fronts under Tests above would.

### The choice to rule

A reach only narrows what is scored, and every hit is judged against its live row. So leaving out a cut never leaks and can only crowd an answer, while leaving out an added file loses its rows.

1. **Send no reach where the caller's pieces cover the store except for regions the index does not hold**, which is a store with no posture set, and judge each hit instead, as for the system caller. Gain: the common case reads no stale row. Cost: such a caller takes on the system caller's crowding, where the old postings of overwritten files fill the window until a rebuild; 4,000 strong ones, about 400 files of ten chunks, are enough to return nothing. A caller who reads through a grant gains nothing.
2. **Above a declared budget of stale rows, admit the deltas' numbers whole and skip the lookups a file for overwrites**, keeping the exact work for moves. Gain: the cost of a search is bounded for every caller. Cost: past the budget, hidden files in the deltas and the old numbers of overwritten files can crowd an answer; a stale row has to say whether a move or a pass wrote it, which is a column and so a new schema number; and the budget is one more number to choose and to test.
3. **Accept the cost**, say in the docstring of `visible_reach` that the rows read follow the stale files inside the caller's regions, and require the daily rebuild to start after the nightly batch. Gain: no code changes, and every answer stays as exact as it is. Cost: the evening's searches pay the 750,000 blocks above, and searches made between the batch and the end of the rebuild pay up to 15,000,000.

Whichever is ruled, the benchmark's front with overwrites inside a caller's spans is added with it.
