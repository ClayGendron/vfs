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
