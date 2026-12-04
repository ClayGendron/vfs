# Search and grep agree over rows in hand

A draft, written on 2026-11-21 and amended on 2026-12-04 after its review, [reviews/2026-12-04-spec-review.md](reviews/2026-12-04-spec-review.md), whose standing verdict is "Not yet". Nothing is built. Every fact about the code was read or run on `dev` at `bd9bc4d1`; the probes named below were run on the in-memory storage, which is the database storage on SQLite. It rests on pull requests 15 and 25, and its trash-view part rests on the deletes spec's second landing.

## The outcome wanted

`search` and `grep` given the same rows and the same patterns treat each row the same way: an unparsable pattern is refused once, a batch of nothing but head rows answers the same way from both, a row of the trash view is matched or reported, and a search over 10,000 rows in hand answers whole, at a cost in proportion to the rows handed.

## Builds on

- [The filters over rows in hand](../2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md), pull request 15, merged on `dev` (`c4893d19`): `search` judges rows in hand against the four file filters in the kernel, through `admit_rows_in_hand` (`src/vfs/chain.py:184-205`).
- Pull request 25, merged on `dev` (`0092d641`): a storage leaves out a head row it is handed (`src/vfs/storage/backends/database/search.py:169-170`, `:291-294`).
- [The deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), decisions 16 and 17: fit to build on `dev`, and built on the open branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings`. Its decision 17 makes a row of the trash view report `/.vfs/trash/<its own path>`, and says "Handed to `read`, `stat` or `grep`, a trash-view row is read through the trash view"; its decision 16 puts that in its second landing. Build order: that landing first, for the trash-view rows of this spec's parity test; decisions 1, 3 and 4 do not wait for it.

## Terms

- **Rows in hand.** The rows a caller passes as `observations`, the rows of an earlier result.
- **Head row.** The row of a mount point, of `/`, or of `/.vfs/trash`. It names no file.
- **Trash-view row.** A row that a verb returned from beneath `/.vfs/trash`.
- **Arm.** One pattern of a glob channel after brace expansion.

## What the code does today

| Fact | How it was found |
|---|---|
| `grep` expands both glob channels in the kernel before any route (`src/vfs/base.py:1579-1583`). `search` does so only with `observations` (`base.py:1684-1689`), and passes the raw channels to each mount otherwise (`base.py:1706-1715`). | Read. |
| `search("alpha", globs=("*.{md,rst}",))` with no `observations`, over the root and a mount at `/m`, returns the same 3 rows as `grep`. | Run, `p1`. |
| `search("alpha", globs=("{a",))` over two mounts answers 2 `invalid` records, one from each mount; `grep` answers 1. The same holds for `globs_not`. | Run, `p1`. |
| A lone head row without a kind fails `grep` with `wrong_kind`; `search` answers no row and no record. A head row that carries its kind is skipped by `grep` (`src/vfs/chain.py:146`). | Run, `p1`. |
| An ordinary directory row without a kind fails `grep` with `wrong_kind`, and a missing row fails it with `not_found`, beside the rows that match. `search` leaves each out with no record, as its docstring says (`base.py:1655-1661`). | Run, `p4`. |
| A row of `glob("/.vfs/trash/**")` reports its own path with `deleted_at` set. Handed back, `read`, `stat` and `grep` each answer `not_found`, and `search` answers no row and no record. `read` and `grep` of the path `/.vfs/trash/<path>` find the body. | Run, `p2`, for the root and for a mount at `/m`. |
| A storage turns each row in hand into one escaped glob arm and adds it to `globs` (`search.py:291-295`). The channel's fan is 200 arms; past it the allow-list is void, and the scan issues one statement for each 200 arms, each with 400 `GLOB` terms and 1,206 binds, over every row of the entries table. | Read; run, `p3`. |
| A `search` over N rows in hand issues 17, 22, 32 and 59 statements for N of 1,000, 2,000, 4,000 and 10,000. Profiled from 2,000 to 8,000 rows, the one call of `GlobSet.judge` and the statements' execution each grew about twelve times. A `grep` over the same rows issues 8 statements at every size. | Run, `p3`, with the corpus equal to the rows handed. |

## The problem

- **An unparsable pattern in `search` is refused once by each mount.** One bad pattern gives as many `invalid` records as there are mounts. A brace pattern itself already matches the same rows in both verbs.
- **A batch of nothing but head rows makes `grep` fail `wrong_kind`, where `search` answers empty.** Pull request 25 noted the difference, which predates it.
- **A trash-view row handed back reaches nothing.** `grep` answers `not_found` and `search` answers nothing at all, so a caller cannot tell an empty match from a row that was never searched.
- **A search over 10,000 rows in hand answers nothing.** Over 10,000 rows that all hold the query's term, `search` answered 0 rows and one `truncated` warning, once, on a shared four-core machine; the earlier reading on 2026-11-21 was 8 to 9 seconds against a budget of 10. Both are clock readings. The counts say why: the work is the rows handed times the corpus. At the reference deployment, 10,000 rows is a supported batch, and the corpus is 10,000,000 files.

## Decisions

1. **The kernel expands `search`'s glob channels before any route, as it does for `grep`, and refuses an unparsable pattern once, before any mount is called.** Reason: one pattern is one mistake, and the kernel already holds the expansion `grep` uses (`base.py:1579-1583`). The expansion moves from the `observations` branch to the top of `search`, beside `grep`'s. A storage then receives arms with no brace, which it reads as it reads them today.
2. **Withdrawn: `grep` over a trash-view row is built by the deletes spec's decision 17, in its second landing.** Decided 2026-12-04: `grep` searches a deleted row handed back to it, as that decision says. The option not taken is to refuse a trash-view row with a record; its cost is that a caller who pipes the trash view into `grep` must filter first. Reason for the withdrawal: on `dev` a trash-view row carries its live path, so recognizing it here would need a second address, by `deleted_at`, that the deletes spec's landing replaces. This spec adds only the trash-view rows of its parity test, once that landing is on `dev`.
3. **`grep` leaves out a head row, as `search` does, so a batch of nothing but head rows answers with no row and no record from both.** Decided 2026-12-04. The option not taken is that `search` goes back to refusing head rows; its cost is that pull request 25's answer is reversed and a listing of `/` handed to `search` fails again. Reason: a head row is a directory by its path alone, and `grep` already skips a row whose kind holds no content (`chain.py:146`), so the kernel judges it without a read. The set of head rows is the kernel's: each mount point, `/`, and `/.vfs/trash` at the root and beneath each mount point.
4. **A storage admits rows in hand by their paths, as a membership chunked by the membership budget, and never as glob arms.** The gates judge a held row by the presence of its path in that set. A search over N rows in hand then reads at most the rows at those paths, in one statement for each membership chunk, whatever the corpus holds. Reason: today each row is an arm, and past the fan of 200 arms every 200 rows scan the whole entries table (`p3`), which rides the per-verb-call multiplier against 10,000,000 files. The precedent is pull request 58, which resolves a literal arm by path equality in one statement for every such path of a call. The caller's own globs keep their meaning: rows in hand and globs remain a union on a direct storage call, as pull request 25's test pins (`tests/base/test_search_merge.py:144-150`).

## Cost

- Decision 1 adds no statement. It moves one call of `expand_channel` per channel per `search`.
- Decision 3 adds a set lookup per row in hand, in the kernel, before any read.
- Decision 4 replaces `ceil(N / 200)` scans of the entries table with `ceil(N / membership_budget)` lookups by path, 1 for 10,000 rows on SQLite and Postgres at a budget of 32,668, and 10 on the generic floor at 1,000. The rows read are those at the paths handed. It rides the per-verb-call multiplier and is bounded by the batch, never by the corpus. No lock is taken and no write is issued.

## Tests

- `tests/base/test_search_merge.py::test_an_unparsable_glob_is_refused_once_before_any_mount`: over two mounts, `search` with `globs=("{a",)` and with `globs_not=("{a",)` each answer 1 `invalid` record and 0 calls to either storage.
- `tests/base/test_grep_namespace.py::test_grep_leaves_out_head_rows_as_search_does`: the rows `/`, `/m`, `/.vfs/trash` and `/m/.vfs/trash`, each alone and all together beside one file, without a kind: `grep` and `search` each answer success, the file alone, and 0 records.
- `tests/base/test_grep_namespace.py::test_grep_and_search_agree_over_the_same_rows`: one table of rows and patterns, run through both verbs, comparing the paths left out and the records of each. Its rows are head rows, files and globbed files. Its trash-view rows are added once the deletes spec's second landing is on `dev`. Its directory and missing rows follow the ruling on the two choices below.
- `tests/storage/database/test_search.py::test_rows_in_hand_are_read_by_path_in_one_statement_per_chunk`: over a corpus of 2,000 files and 300 rows in hand, then 600, the scan of the entries table issues 0 statements and the lookup by path 1; with the membership budget set to 128, it issues 3 and then 5.
- `tests/storage/database/test_search.py::test_a_search_over_10000_rows_in_hand_answers_them`: marked `slow`; 10,000 rows in hand, each holding the term, answer `limit` rows and 0 `truncated` records, and the statements of the call do not grow when the corpus beside them doubles.
- `tests/storage/database/test_search.py::test_rows_in_hand_never_disclose_an_unreadable_row`: rows in hand that include a row the caller may not read: for the system actor, a named caller and anonymous, the unreadable row is never returned and changes no count, record or refusal against the same call without it.
- The two storage tests run on the Postgres leg with `VFS_TEST_POSTGRES_URL` set.

## Scope

In: `src/vfs/base.py` (`search`'s expansion; it is at its size entry, so the head-row judgement goes in `src/vfs/chain.py`), `src/vfs/chain.py` (`grep_rows_in_hand`), `src/vfs/storage/backends/database/search.py` and the module of the allow-list (`pathterms.py`) for decision 4, and the tests above. Out: ranking; the trash-view rows, which are the deletes spec's; and the two rows under Choices to confirm until they are ruled.

## What the docs must say

The docstrings of `grep` and `search` on `AsyncVirtualFileSystem` say that a head row is left out by both. No page under `documentation/` describes rows in hand, head rows or deleted rows; none changes.

## Not checked

- Postgres: no probe was run there.
- A corpus larger than the rows handed: each count was taken with the corpus equal to the rows handed.
- Whether a deleted row's body is still held for every row the trash view lists.

## Choices to confirm

1. **An ordinary directory row without a kind: does `grep` leave it out as `search` does, or keep refusing it with `wrong_kind`?** Side taken: `grep` leaves it out, because `grep` already skips a directory row that carries its kind, and its own rule is that a row whose kind holds no content never matches. The kind is fetched by the `read` `grep` already makes, so no statement is added. Cost: a caller who hands `grep` a directory by mistake is no longer told. Reversible. The build of this row waits for the ruling, since it changes what a caller sees.
2. **A missing row: does `grep` keep its `not_found` while `search` stays silent?** Side taken: each keeps its answer, and the parity test leaves missing rows out and says so. `grep`'s docstring promises that a failure to fetch is an error; `search`'s says a path that is not there is left out without an error. Making them agree changes one of two written promises. Reversible. The build of this row waits for the ruling.

## One line

`search` and `grep` refuse a bad pattern once and treat head rows alike, a trash-view row is searched once the deletes spec lands, and a search over 10,000 rows in hand reads those rows by path and answers them.
