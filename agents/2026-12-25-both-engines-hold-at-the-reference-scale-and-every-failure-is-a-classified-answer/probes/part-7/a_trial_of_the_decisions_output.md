# A trial of the decisions of part 7, on a scratch copy of `0b0dbfda`

`probes/part-6/the_amended_trial.patch` was applied to a copy of `src/` first, `probes/part-6/the_fix_after_the_second_review.patch` after it, and `a_trial_of_the_decisions.patch` of this directory last. The patch is evidence and not code to land: it has few docstrings, no new tests and long lines. It was amended twice on 2026-12-25: after the first review with the check of a mount's root, and after the second with the rule on a slow failure, the table read at the moment of a mark, and the pairs of `Cursor.failed`. The six probes of this directory were then run on the copy, each with its output beside it.

The second review probe was also run on the trial as it stood before the second amendment, on the amended trial of part 6 alone. There no failure of any kind set a mark, however slow. All five `grep` calls over the silent peer waited and were cut, on both drivers. After the mount was replaced the old storage was asked once more, and one check was out.

Fifteen existing tests were run against the amended copy with `-n 0` and `PYTHONPATH` set to the copy.

| Test | Result |
|---|---|
| `tests/base/test_mount_admin.py::test_every_payload_is_a_json_fixed_point` | failed: the payload holds one key more, `timeout` |
| `tests/base/test_mounts.py::test_close_disposes_owned_backends_and_clears_the_table` | passed |
| `tests/base/test_mounts.py::test_close_cancellation_parks_disposal_for_a_retry` | passed |
| `tests/base/test_mounts.py::test_close_disposes_concurrently_not_sequentially` | passed |
| `tests/base/test_mounts.py::test_a_close_whose_timeout_a_transaction_outlasts_raises_and_leaves_nothing_open` | passed |
| `tests/base/test_listing_cursor.py::test_a_mount_that_fails_mid_listing_is_a_warning_and_the_listing_ends` | passed |
| `tests/base/test_listing_cursor.py::test_a_tree_over_two_mounts_drains_whole` | passed |
| `tests/base/test_listing_cursor.py::test_shadowed_cursor_skip_guards_failures_wall_cuts_deadlines_and_stuck_keys` | passed |
| `tests/base/test_listing_cursor.py::test_mixed_live_and_trash_paged_glob_keeps_submount_trash_and_hides_shadowed_parent_trash` | passed |
| `tests/base/test_mount_listing.py::test_tree_reports_a_mount_that_fails_once` | passed |
| `tests/base/test_mount_listing.py::test_glob_reports_a_mount_that_fails_once` | passed |
| `tests/base/test_mount_listing.py::test_a_mount_that_cannot_answer_shows_bare_with_one_warning_that_names_it` | passed |
| `tests/shell/test_listing_pages.py::test_a_while_read_loop_gets_every_name_once_in_order` | passed |
| `tests/test_sync.py::test_the_constructors_and_the_context_managers_are_twins` | passed |
| `tests/test_sync.py::test_the_management_twins_drive_the_mount_tree` | passed |
