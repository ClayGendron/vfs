# Code review of path-ordered chunk ordinals for search: no leak found, and it does not land yet

Written on 2026-12-17. It covers one change, `perf/arch-3-path-ordered-search` at `6f672981` (schema 43 to 44, about 2,900 lines added in 30 files), which sits on `perf/arch-2-recursive-cte-traverse` at `828dd075`. The change numbers every chunk in path order at each full rebuild, so a directory subtree is one contiguous range of numbers, and a ranked search reads a caller's corpus statistics from prefix sums and skips posting blocks outside the caller's ranges. The head was checked out and built beside its base, and every finding below was executed on SQLite and on PostgreSQL 16.16 with pgvector 0.8.1 unless it says READING.

## Verdict

- **Security.** No path was found by which a caller reads a row, a score or a statistic that its grants do not allow, on either engine. One of the writes that keeps that true is pinned by no test.
- **Correctness.** Two corpora that differ only in a file the caller cannot see gave bit-identical scores, order and statistics in twelve scenarios on both engines.
- **Scale.** With nothing changed since the last full rebuild, a search by a caller of one grant read 26 rows inside the server where the base read 128. With files changed since the rebuild, the same search reads about three rows for every changed file in the whole corpus, whatever the caller may see. The daily rebuild holds every covered path in memory.
- **Design.** The numbering is the right idea. The table that records which numbers went stale is what makes a search follow the day's writes, and it is kept correct from eight call sites.

It does not land yet.

## How it was checked

- One independent lens on a quiet machine, given the diff and the change's spec and never the summary written with the change. The published description and its benchmark table were treated as claims.
- The scale benchmark of this work directory was run on the head and on its base, both engines, scale `small`; the result files are `results/6f672981_*.json` and `results/fc2cb009_*.json`.
- The scripts are under [repro/rev140](repro/rev140). The main finding was run a second time, with the same figures.

## Major findings

1. **A search reads the whole stale-number table, and every overwritten file is in it.** EXECUTED, [repro/rev140/drift_scale.py](repro/rev140/drift_scale.py). A partial index pass records two rows in `vfs_lex_drift` for every file it re-splits, one unsealed and one under the live epoch; only a full rebuild clears them. Every search by a caller other than the system selects every row of that table (`lexical.py:941` to `949`), then reads one range row for each entry in it and every base chunk row of each entry, and judges each row in Python (`lexical.py:1122` to `1176`). On PostgreSQL, rows read inside the server by one search of a caller who sees 10 files, after 0, 100, 1,000 and 10,000 overwritten files and a partial pass: 26, 331, 3,042 and 30,116 on the head, against 128, 132, 143 and 217 on the base. The growth is linear, statements stay between 11 and 15, and a caller whose only grant is in an untouched folder pays the same. The system caller pays nothing. One rename of a hidden directory of 10,000 files made a caller who sees none of it reconcile 10,000 entries on every search. At the reference deployment that is about 150,000 rows a search by the end of a working day and about 3,000,000 after the nightly batch, on a verb whose cost must follow its answer. Direction: record a stale entry under its old and its new path, so a search seeks only the stale entries inside its own spans; and stop recording an overwrite at an unchanged path at all (finding 5).
2. **The rebuild holds every covered path in Python and reads chunks one page of 1,024 entries at a time.** EXECUTED for memory, READING for statements. The map from entry id to path with its sorted list measured 265 MB for 1,000,000 entries, so about 2.6 GB more at 10,000,000 files, beside the posting builder. The base streamed the chunks once in id order; the head issues one membership statement for every 1,024 entries, about 9,800 a rebuild, each a set of random seeks. The change's spec described a streamed join in path order. Direction: stream the chunks joined to their entries in path order with keyset paging.
3. **The stale-number write on a restore into another folder guards a leak, and no test pins it.** EXECUTED, [repro/rev140/restore_probe.py](repro/rev140/restore_probe.py) and [repro/rev140/all_mut.txt](repro/rev140/all_mut.txt). With the write at `trash.py:1206` to `1209` removed, the 282 tests of the four files that cover search, the lexical index, indexing and refresh pass, and the conformance file has no restore case. On that mutant a file trashed and then restored into a hidden folder shows its hidden term in another caller's exported statistics with a document frequency of 1; the head as written shows nothing. The mutants of move, copy with replace, accept, purge and the two publish steps were killed. The obligation lives at eight call sites in four modules with one test for each writer, so the next write path can forget it silently. Direction: one property test that runs every verb that changes a path, a tombstone or a body against two corpora differing only in a hidden file, on both engines; better, record staleness at one place every path change already passes.

## Minor findings

4. **One row for every file the caller owns outside its grants goes to the client on every search.** EXECUTED, [repro/rev140/owner_scale.py](repro/rev140/owner_scale.py): a caller who owns 10,000 such files pulls 10,000 rows a search on both engines, where the base aggregated inside the engine.
5. **The unsealed row written for an overwrite at an unchanged path changes no answer.** EXECUTED: with the write at `indexing.py:383` to `385` removed all 282 tests pass, since reconciliation cuts the entry's range and re-admits the same rows. Sealing those rows before a rebuild reads every unsealed id under a row lock, holds them all in memory, and inserts and deletes them in one transaction, about 1,000,000 by night; how long a writer waits behind it was not timed.
6. **The new fast paths run only between a full rebuild and the first partial pass.** READING, `search.py:901` to `930`: the exact cosine path needs one live epoch, an empty overlay and no stale entry. The benchmark never writes before it searches, so its gains are evidence for that window and not for a working day.
7. **Bytes received by a ranked search now grow with the caller's grants.** EXECUTED by the benchmark: at 10,000 grants, warm, a lexical search receives 773,268 bytes on PostgreSQL where the base received 142,775, with three more slow-start round trips, and every ranked search issues one more statement. Blocks read fell from 1,294 to 359 at 1 grant and from 6,794 to 396 at 10, and from 8,498 to 7,540 at 1,000.
8. **Two things left open.** The vector leg of the unscoped hybrid search by the system reports 85 hits on the head and 86 on the base on PostgreSQL, with the same 10 rows returned; which count is right was not settled. On a fresh PostgreSQL rebuild before statistics were gathered, a search that returns 10 rows read about 37,000 blocks, and about 1,000 after `ANALYZE`; no plan was read.

## The design choice the change rests on

The stale-number table, the prefix sums and most of the 1,070 lines added to `lexical.py` exist to keep one rule: a caller's scores are computed as if the files it cannot see did not exist. The rule predates the change. The alternative is statistics over the whole corpus.

| | Statistics over what the caller sees (this change) | Statistics over the whole corpus |
|---|---|---|
| Statements a search adds | 1 | 0 |
| Rows a search reads for each grant span | 1 | 0 |
| Rows a search reads for each stale entry | about 3 | none for an overwrite |
| Rows a search reads for each owned file outside the grants | 1 | 0 |
| Staleness still tracked for | overwrite, move, restore, purge | move, restore, purge, since a file moved into view keeps a number outside the caller's ranges |
| Rebuild in path order | needed | needed, the block skipping depends on it |
| What a score reveals | nothing about a hidden file, in twelve executed scenarios | whether any hidden document holds a rare term, one yes or no for each probe, repeatable; the exported statistics would have to be withheld from every caller but the system |

The smallest change that keeps the rule: an overwrite at an unchanged path is not stale; a move, restore or purge is recorded under its old and new path so that a search seeks only what lies inside its own spans; the rebuild streams path order from the database. Which statistics a caller is scored under is a decision about the security posture, and it is not taken here.

## Clean

EXECUTED: the twelve two-corpus scenarios (no change, a hidden move, a move out of view, a hidden directory move, trash, overwrite and refresh, a posture round trip, grant and revoke, copy and refresh, trash and restore elsewhere, a move out and refresh, a hidden file moved under a folder of no access inside the visible span). READING: every hit is judged again against the live row before it is returned, so a stale number cannot return a hidden row; staleness is written in the same transaction as the path change for move, restore, purge, accept and copy with replace; a search on PostgreSQL reads under one snapshot; the interval code in the Rust kernel returns nothing for an empty or out-of-range interval and indexes nothing unchecked; the index format and schema versions are bumped; the vector settings are set for the transaction only; the new tests assert counts and no clock.

Older than the change: a trashed file counts in a caller's visible statistics on the base and on the head ([repro/rev140/trash_stats.py](repro/rev140/trash_stats.py)).

## Not checked

Bytes on the wire at high staleness, only rows. The length of the wait behind the seal. A move racing a rebuild, executed. A relabel in flight beyond the change's own test. Vector recall for a thin slice above the exact-path threshold. PostgreSQL 15, 17, 18 and 19. The generic floor beyond the change's parity test. The benchmark of this work directory has no workload that writes and then searches, so it cannot see finding 1; a front that overwrites 0 and 1,000 files, runs a partial pass and searches, with a shape check that a search's work does not follow the files changed since the rebuild, would.

## One line

The numbering makes a search cheap on a corpus nobody has written to, and the table that tracks stale numbers makes the same search follow every write of the day, so the change waits on that table being keyed by path and on a test that no write path can skip it.
