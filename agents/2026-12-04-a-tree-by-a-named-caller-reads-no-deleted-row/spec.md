# A tree by a named caller reads no deleted row

A draft, written on 2026-12-04 from what [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md) left, after finding L2 of [its third landing's code review](../../context/reviews/2026-12-04-a-deleted-row-gives-up-its-path-landing-3-code-review.md), which carried an item from the ledger of [its second landing's code review](../../context/reviews/2026-12-03-a-deleted-row-gives-up-its-path-landing-2-code-review.md). The code was read on the branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings` at `d81fab50`. No probe was run for this draft; the one figure is that review's, from its probe `beneath.py`. It is not reviewed, and nothing is built.

## The outcome wanted

A `tree` by a named caller costs in proportion to the rows it returns. The deleted rows stored at a path the caller may see add nothing to a live `tree`, however many a name has gathered, on SQLite and on Postgres.

## Builds on

- The deletes spec, built in three landings: a deleted row stays at its path with a tombstone, and a path holds one live row and any number of deleted ones.
- `_beneath` in `src/vfs/storage/backends/database/rights.py`, which since that spec's second landing drives its select from a VALUES list of the candidate paths, so each candidate is one row however many share its path, and `TestHiddenRoadCost` in `tests/storage/database/test_rights.py`, which counts statements, rows returned and SQLite steps for `ls`, `glob` and `tree` beside a hidden directory at 0 and 2,000 deleted rows.
- `tombstone_side` in `src/vfs/storage/backends/database/descent.py`, the bind-free live or tombstoned term every lookup by path names, and the partial indexes of each side on `path` in `src/vfs/models/rows.py` (`LIVE_PATH_INDEX` and `ix_vfs_entries_trashed_path`).

## The problem

- **The measured growth.** The second landing's review replayed each select of a verb call at 1 and at 2,000 deleted rows at one path. Every select stayed flat once its H1 was fixed but one: `tree /` by a named caller grew to 40,449 SQLite VM steps at 2,000 deleted rows, from `visible_entries`; recorded in that review's scale ledger and not fixed since (EXECUTED by that review, `beneath.py`).
- **Where it comes from.** `visible_entries` in `src/vfs/storage/backends/database/ranges.py` builds the `entry_id` of every row the caller may see as a `UNION ALL` of one everyone branch and one branch per piece of the caller's rights, each narrowed by *scope* to a path range. No branch names a side. The module docstring says so: a deleted row "is judged exactly as a live one", and "the statement that joins the visible set carries the liveness term itself" (READ). Where the profile declares a range fence the union is a common table expression under that prefix, computed once, so the outer statement's liveness term cannot be pushed into it; every deleted row in range is produced and then dropped by the join (READ, INFERRED for the plan).
- **Which calls pay it.** `RightsView.entries` and `RightsView.narrow` in `rights.py` hand the set to the listings in `listings.py` (`tree`, and the scoped listings that call `narrow`), to `traverse.py` and to `lexical.py` (READ). Only `tree /` was measured. A path the caller may not see is not paid for: its rows enter no branch, which is why `TestHiddenRoadCost`'s `tree` case is flat (READ).
- **A failure seen once in CI.** On 2026-12-09 the `tree-sqlite` case of `TestHiddenRoadCost.test_a_listing_beside_a_hidden_directory_reads_none_of_its_deleted_rows` failed on the Python 3.11 leg of pull request 127 at `5eb7d38f`: 765 steps at 2,000 deleted rows against 88 at none, 677 more where the bound is 200. That commit changed one Rust file of the shell's builtins and one Rust test, and nothing in storage. The same commit passed on Python 3.12 and 3.14, the twenty heads before it passed on every leg, and 18 of 18 runs of the three SQLite cases passed on Python 3.13 on one machine. The cause was not found; about a third of a step a deleted row is far under this spec's 20 a row, so it reads as a second plan SQLite sometimes takes for one select of the call, and not as the growth above (EXECUTED for the runs, INFERRED for the cause).
- **The rule it breaks.** The reference deployment in `AGENTS.md` says a read must cost in proportion to what it returns, never to the corpus, and sets one name deleted 1,000 times a day, kept 90 days, as the design ceiling for a single path. At that ceiling a path holds about 90,000 deleted rows, and a `tree` that passes it reads each one; at the measured 20 steps a row that is about 1.8 million SQLite steps for one call that returns one name there (INFERRED from the measured figure). Reads, lists and globs are about three agent calls in four.

## Decisions to make

1. **Where the side is named.** Two choices.
   - **A side term inside `visible_entries` (recommended).** `visible_entries`, `RightsView.entries` and `RightsView.narrow` take the side as a required keyword, and every branch carries `tombstone_side(entry, trashed=...)`; a live verb passes live and the trash view passes tombstoned. It is the rule every other lookup by path already follows since the deletes spec, it keeps one statement for any rights, and the lint of that spec's decision 7 can list the site with its side. What it leaves to measure: whether the everyone branch, which seeks `ix_vfs_entries_everyone_path` (`everyone_level`, `path`) and that index holds both sides, still visits the deleted rows in the index before the side term drops them; if it does, the decision adds a live-side partial twin of that index, or reorders the branch onto `LIVE_PATH_INDEX`.
   - **A VALUES-driven candidate list, as `_beneath` uses.** The live rows of the range are listed first, and the visible set is judged over that list only. Each candidate is one row whatever is deleted at its path. It costs a second statement or a second pass per call, and the candidate list of a `tree /` is the whole live range, so it moves the cost rather than bounding it.
2. **The other callers.** Whether `traverse.py` and `lexical.py` take the same side argument in the same change, or are measured first; what side each of their outer statements names was not read.

## Tests

A counted test in `tests/storage/database/test_rights.py`, beside `TestHiddenRoadCost`, on SQLite and on the Postgres leg: a named caller who may see `/p`, holding a grant that puts at least one piece branch in the union, `tree /` at 0 and at 2,000 deleted rows at `/p/f.txt`. The answer, the statement count and the rows returned are equal at both, and the SQLite steps differ by less than a tenth of the deleted rows, the bound `TestHiddenRoadCost` uses. The test is seen failing at the tip before the change. A second case runs the same at a trash path, `tree /.vfs/trash`, and returns every deleted row the caller may see, so the side is pinned in both directions. Every count is of work done; none is of time.

## Scope

In: `src/vfs/storage/backends/database/ranges.py` (`visible_entries`), `rights.py` (`entries`, `narrow`), `listings.py` and, by decision 2, `traverse.py` and `lexical.py`; `src/vfs/models/rows.py` if decision 1 adds an index, with the format bumped; `tests/lint/test_code_shape.py` for the site's side; the test above. Out: `_beneath`, which is flat; the generic floor's clause path (`visibility_clauses`), which takes no range source and was not measured; `crates/`.

## Not checked

- The cost at 1 deleted row, and on Postgres; the review gave only the SQLite figure at 2,000.
- Which index each branch seeks on either engine after a side term is added.
- `ls`, `glob`, `grep`, `search` and `traverse` by a named caller over a visible path with deleted rows.

## One line

The set of rows a named caller may see names the live side in every branch, so a `tree` reads no deleted row however many a name has gathered.
