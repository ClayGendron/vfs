# Faults the merge makes that git does not flag

Order assumed: #136, #141, #137, #138, #139, #142 (holding #146), #143, #144, #147, then #140 last, each squashed. Five faults must be fixed by hand, and one test's count must be changed. Two merges need care: #142 (four entries) and #140 (two entries). #143, #144 and #147 bring none.

Each patch is `git diff` from the merge without the fix to the merge with it, for the files of that fault alone. The patches of #142 apply to #142's resolved tree, and those of #140 to #140's. `git apply --check --reverse` passes for each on its tree. The whole text of every file resolved by hand is under `resolved/<pull request>/`; it holds the fixes already.

| Fault | Fix at | Shows as | Patch |
|---|---|---|---|
| H1, a home the statements miss | #142 | rows missing on Postgres | `fault-home-grant.patch` |
| L1, the trash road's index | #142 | `test_trash.py` fails | `fault-trash-road-index.patch` |
| L2, an alias with no cache | #142 | `AttributeError` | `fault-newest-alias.patch` |
| T1, a statement count | #142 | `test_exec_scripts.py` fails | `fault-exec-statement-count.patch` |
| M1, a settling past a close | #140 | a connection left open on Postgres | `fault-settling-gate.patch` |
| H2, the version numbers | #140 | see below | `fault-version-numbers.patch` |

## H1. The caller's home is missing from statements that read the grants (High, Postgres only)

**What goes wrong.** #142 gives each caller its home in memory. No row of `vfs_grants` holds it. Since #138 a Postgres statement reads `vfs_grants` itself when one named caller holds more than eight open ranges. Such a statement never hears of the home. Listings, globs, greps, searches and walks then leave out every file in the home that the caller does not own, such as one an administrator put there. The listing of `/home` has the same fault at any number of grants. Nothing leaks; rows are missing.

**Fix at.** The merge of #142, which is the first to hold both #138 and #142.

**Files and functions.**
- `src/vfs/storage/grants.py`: new `Rights.unstored_at`; the docstring of `Rights` says what `widened` now holds.
- `src/vfs/storage/backends/database/rights.py`: new `Resolution.unstored_at`; `_sealed_resolution` calls it after the compile and before the seals.

One call site is enough. Every read of the grants takes its differences from the compiled rights, and `_sealed_resolution` is the only place that compiles them. The fixes of #137 and #138 (`_climb`, `_connected`, `_recompute_closure_pairs`, the renamed thresholds) add no other.

**Tests.** In `tests/storage/database/test_grants_read.py`:
- `test_a_statement_that_reads_the_grants_is_told_of_the_callers_home`, on SQLite's resolver with the Postgres profile;
- `test_a_caller_of_many_grants_keeps_its_home_in_every_read_as_it_leaves_and_joins_a_group`, on SQLite and on Postgres.

Without the fix the first fails, and the second fails on its Postgres leg, on a real Postgres 16.

## H2. Two stacks claim the same version numbers (High if missed)

**What goes wrong.** #140 and #142 both say schema 43 and protocol 24, for different contents. Merged side by side, the files that hold only a number agree and git reports nothing. A database made by one build is then opened by the other.

**Fix at.** The merge of #140, last. In the recommended order the numbers do conflict there, since `dev` then holds 44 and 25 and the branch 43 and 24. The trap is taking either side. The right numbers are neither: **schema 45, protocol 26, index format 5**.

| After | Schema | Protocol | Index format |
|---|---|---|---|
| #137 | 41 | 23 | 4 |
| #138, #139 | 42 | 23 | 4 |
| #142 | 43 | 24 | 4 |
| #143, #144, #147 | 44 | 25 | 4 |
| #140 | 45 | 26 | 5 |

**Files.** `PROTOCOL_VERSION` in `crates/vfs-core/src/python.rs`; `EXPECTED_PROTOCOL` in `src/vfs/native.py`; `SCHEMA_FORMAT_VERSION` in `src/vfs/models/rows.py`; the pins in `tests/models/test_rows.py` (the test's name, comment and value), `tests/storage/database/test_versions.py`, `tests/support/cursor_contract.py` and `tests/test_native.py`. `INDEX_FORMAT_VERSION` in `indexing.py` is 5 on #140's branch already and needs no edit.

**Tests.** The pins named. A mismatch of the Python and Rust numbers fails at import, so the extension is rebuilt after the edit. The benchmark keys its snapshots by schema number; a snapshot made under #140's old 43 must not be reused.

## M1. A rebuild opens a closed storage again (Medium, Postgres only in practice)

**What goes wrong.** #142 promises that a closed storage stays closed, by a gate around its sessions. #140's `settle_rebuilt` sends a `VACUUM` on a connection of its own, outside any session, so the gate does not see it. A close that lands after the rebuild's last session does not stop it. The engine opens again, and nothing closes the connection. A close that lands during the statement does not wait for it.

**Fix at.** The merge of #140. Git merges `engine.py` with no conflict.

**File and function.** `src/vfs/storage/backends/database/engine.py`, `EngineHost.settle_rebuilt`: it enters the gate before it connects and leaves it in a `finally`. The entry stands inside the `try`, so a shut gate becomes the warning a failed settling already is.

**Tests.** `tests/storage/database/test_closing.py`, class `TestACloseBesideARebuildsSettling`: `test_a_settling_after_the_close_opens_nothing_and_is_a_warning` and `test_a_close_waits_for_a_settling_in_hand`. Both fail without the fix.

## L1. The trash road's index is dropped (Low)

**What goes wrong.** #142 holds the read of the deleted rows beneath a path to one index, in the one form of statement it knew. #137 adds a second form, for engines with a range source, and SQLite uses that one. A resolution that keeps both forms as written ignores `index=` in the new one.

**Fix at.** The merge of #142.

**File and function.** `src/vfs/storage/backends/database/rights.py`, `_beneath`: the range-source branch passes its seek through `pinned` when `index` is given.

**Test.** `tests/storage/database/test_trash.py`, `test_a_trash_directory_seeks_the_deleted_rows_beneath_it`. It asserts `INDEXED BY` in the text. It found its statement by the words `WITH doors`, which the new form does not start with, so the selector changes too: it takes the statement that reads `vfs_entries` by a path range. The test fails until both are done.

## L2. The newest deleted row, asked through an alias (Low)

**What goes wrong.** #137 keeps one alias in `entry.info`. #142 calls `_newest_id` with aliases as well as with the table. An alias has no `info`, so each such call raises `AttributeError`. The fault is loud.

**Fix at.** The merge of #142.

**File and function.** `src/vfs/storage/backends/database/descent.py`, `_newest_id`: the cache is used for a `Table` alone. The parameter is a `FromClause`.

**Test.** None of its own.

## T1. A count of statements that the merge lowers (test only)

**What goes wrong.** Nothing in the code. Before the merge a warm read by a named caller sent three statements: the stamps, the relabels in flight, the rows. #137 reads the first two in one. A script's `exec` therefore sends four statements and not six.

**Fix at.** The merge of #142.

**File.** `tests/base/test_exec_scripts.py`, `test_a_script_run_counts_the_statements_of_one_read`: 4, and the docstring says two and two.

## Seen once, not a fault of the merge: a planner tie between #142 and #143 (Postgres)

At #142's merge, before #143, one Postgres run in four failed `tests/storage/database/test_grants_read.py::test_postgres_settles_a_listings_roads_in_work_that_follows_the_hidden_directories`: the planner read `ix_vfs_entries_live_name` in a listing. The other three runs, of that test alone, passed. #143 gives that index `varchar_pattern_ops`, for a cost tie between the same two indexes, so it is the likely cure; the cause was not proved. With #143's index the test passed alone three times, and once more in the whole Postgres database slice. A red Postgres leg on #142 with this one test is run again, or #143's index is brought forward together with its schema number.
