# The contracts no test held are each held by a test

Built on 2026-12-26 on a branch off `dev`, and not reviewed. It serves no roadmap story. It follows [the test review](../2026-12-25-which-tests-earn-their-place/), whose studies listed contracts the code keeps and no test holds. Only tests and documents change.

## The outcome wanted

A fault planted in each contract below turns a test red. Before this work each fault left the relevant tests green, or was held only by the shape of a statement.

## Builds on

- The test review's lists of gaps, in `agents/2026-12-25-which-tests-earn-their-place/`. It waits for nothing.

## The gaps, each with its fault and its test

The patch of each fault is in [spikes/01/](spikes/01/), and each surviving fault has a row in [the mutant ledger](../../context/standards/mutant-ledger.md), T64 to T78.

1. **A shell write under `set -C` that must create its file.** The shell looks for the file first, so the host's `if_absent` matters only for a file that arrives between the look and the write. Fault: `if_absent=False`. All 1,556 other shell tests stayed green. Test: `tests/shell/test_engines.py::test_noclobber_keeps_a_file_that_arrives_after_the_line_looked`, on both engines.
2. **The scope of the visible set's branches beside a relabel in flight.** Fault: the arm for the labels inside the holes loses its scope. Test: `tests/storage/database/test_ranges.py::test_a_scope_narrows_every_branch_beside_a_hole`, which reads the SQL of all nine branches in each dialect. READ: the outer statement carries the subtree's range and each row is judged again by `view.holds`, so this fault alone costs rows read and shows no caller a row it may not see.
3. **Traversal by a caller with partial rights.** Fault: a hidden directory given as a seed is answered though the caller is not on its road, which tells a caller that a hidden directory exists. The traverse, rights, roads and caller-rights tests stayed green. Test: `tests/storage/database/test_traverse.py::test_a_partial_callers_walk_and_meeting_agree_with_the_oracles`, four random worlds of rights over random graphs, four methods, on both engines. Three other faults (the same check dropped in a hop, partial owner arms dropped, spans dropped beside owners) turn it red too, and tests of the statement's shape held each already.
4. **`tools="verbs"` over HTTP.** Faults: the closed `cli` is still called, and is still listed. Test: `tests/mcp/test_serve.py::test_tools_verbs_selection_closes_the_cli_endpoint`.
5. **The wait of the first listing after a start.** Fault: the bound of one second becomes ten minutes. Test: `tests/base/test_bin_entries.py::test_beside_a_held_writer_the_first_listing_waits_the_shipped_bound_and_no_other_read_waits`, for `ls` and `grep`. A second connection holds SQLite's writer; the test reads the timeout given to the wait and reads no clock. That a plain `read` waits for nothing was held already by `test_a_call_that_cannot_see_bin_starts_nothing`.
6. **The isolation level of first touch.** Fault: the transaction opens with the writer marker and no level. Test: `tests/storage/database/test_engine.py::TestFirstTouch::test_first_touch_runs_at_the_level_the_profile_declares`, which declares a level neither engine defaults to and reads the level back inside the transaction, on both engines.
7. **Two rights tests that asserted less than their titles.** Both were edited in place in `tests/storage/database/test_rights.py`. `test_a_budget_too_tight_for_the_folded_statements_resolves_by_the_separate_ones` now asserts the rights at every rung and which statements were sent; its fault, a tight budget that drops the caller's groups, left the old test green. `test_a_deleted_share_stops_being_a_road_and_a_sealed_tmp_stays_out_of_every_listing` now asserts the exact paths of each listing; its fault, a session's folder that hides the shares after it, left the old test green.
8. **Every argument of every synchronous verb.** Fault: a face drops a keyword, on the facade, on the synchronous session, and on the async session beneath it. Tests: `tests/test_sync.py::test_the_facade_hands_the_router_every_argument_of_every_method` and `::test_a_sync_session_hands_the_router_every_argument_and_its_own_authority`. A new verb is covered as it is added to the sets of verbs.
9. **Paging through the synchronous faces.** Fault: the synchronous session's `ls` drops `after`. Test: `tests/base/test_listing_cursor.py::test_the_synchronous_faces_page_a_listing_by_its_key`.
10. **A real psycopg connection ended.** Two tests in `tests/storage/database/test_commits.py` gain the psycopg leg: `test_a_connection_ended_before_the_commit_is_in_doubt_and_the_mount_still_serves` and `test_a_backend_ended_inside_a_statement_is_backend_unavailable`. No fault was planted, since no Postgres server ran beside this work.
11. **The parent bump Postgres runs.** Fault: it matches a parent a rival deleted. Test: `tests/storage/database/test_coherence.py::TestWriteVsTopologyCoherence::test_the_values_arm_bumps_no_parent_deleted_mid_batch`, on the rendered statement. The other arm was held already.
12. **The directory names of a row restored to a new path.** Fault: the names stay those of the old path. Test: `tests/storage/database/test_trash.py::TestSelectiveRestore::test_a_restore_to_a_new_path_moves_the_directory_names_its_rows_are_found_by`.

## Left as it is

- `tests/shell/test_host.py::test_a_closed_storage_reads_as_permission_denied` accepts either of two refusals. A probe ran 26 command lines on a hidden file, a hidden directory and a missing name, under a closed root; the answers did not differ (EXECUTED). No fault of the shell alone was found that would tell them apart, so no test was added.
- A newline in a fixed string, refused by the shipped matcher: its fault is in the Rust crate and was not planted.
- A stored `/.vfs` row under a pattern with an exclusion, the vacuous `all(...)` in `tests/base/test_trash_view.py`, `cp` and `mv` onto an occupied target on a server engine, and the in-memory storage sending the file storage's SQL: not reached.
- The test in `tests/base/test_listing_cursor.py` that is named for the synchronous face and never calls it stands unchanged, beside the new one.

## Scope

In: the test files named above and the mutant ledger. Out: `src/`, `crates/`, `tests/conftest.py` and the seeding helpers.

## Not checked

- No Postgres leg ran. The new legs of items 1, 3, 6 and 10 run first on the pull request.
- The whole suite was not run; the twelve touched files were.

## As built

The twelve touched test files pass on SQLite: 1,329 tests in 215 s with two workers. No product fault was found.

## One line

Fifteen faults that no test caught now each turn a test red.
