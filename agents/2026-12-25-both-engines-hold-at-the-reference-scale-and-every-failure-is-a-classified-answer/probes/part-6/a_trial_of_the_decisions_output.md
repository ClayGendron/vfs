# A trial of the decisions of part 6, on a scratch copy of `0b0dbfda`

The patch beside this file was applied to a copy of `src/` and `tests/`. The two probes of this directory and 53 existing tests, one at a time, were then run on the copy. The patch is evidence and not code to land: it has no docstrings and no new tests. A change to it can be tried again with `git apply` in a copy of the tree.

### What each verb answers at a mount point, on the trial

The rows leave out `/bin`, `/dev`, `/mcp`, `/trash` and `/home`.

#### 1. records that name a mount beneath a refused root (anonymous caller, closed root)
- ls /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- tree /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- glob **: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- grep x: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- search x: success=True rows=[] errors=['vfs.unauthenticated/warning path=/ target=None']

#### 2. a named root of glob that is a mount point
- root is a file, ls /a: success=True rows=['/a/m:directory'] errors=[]
- root is a file, glob m beneath /a: success=True rows=['/a/m:directory'] errors=[]
- root is a file, glob m at /a/m: success=True rows=['/a/m:directory'] errors=[]
- root is a file, stat /a/m: success=True rows=['/a/m:directory'] errors=[]
- root is a file, locate: Location(path='/a/m', mount='/a/m', storage_name='recorder', storage_type='Double', storage_path='/', exists=True, kind='directory', note=None)
- row beside a failure, ls /a: success=True rows=['/a/m:directory'] errors=['vfs.unavailable.backend/warning path=/a/m target=None']
- row beside a failure, glob m at /a/m: success=True rows=['/a/m:directory'] errors=['vfs.unavailable.backend/warning path=/a/m target=None']
- stat fails, glob m at /a/m: success=True rows=['/a/m:directory'] errors=['vfs.unavailable.backend/warning path=/a/m target=None']
- stat denied, ls /a: success=True rows=['/a/m:directory'] errors=[]
- stat denied, stat /a/m: success=False rows=[] errors=['vfs.permission_denied/error path=None target=None']
- stat denied, glob m at /a/m: success=True rows=['/a/m:directory'] errors=[]
- both /a/m and /a named: stats of the root 1 version [('/a/m', 0)]

#### 3. a row in a region that failed
- glob ** at /a, the storage fails at /a and gives /a/r: success=False rows=['/:directory', '/a:directory'] errors=['vfs.unavailable.backend/error path=/a target=None']
- glob ** the storage fails at /a and gives /a/r: success=True rows=[] errors=['vfs.unavailable.backend/warning path=/a target=None']

#### 4. max_count and rows hidden beneath a mount
- glob **/*.md max_count=1: success=True rows=[] errors=['vfs.budget_exhausted.truncated/warning path=/ target=None']
- glob **/*.md max_count=2: success=True rows=['/z/v1.md:file'] errors=['vfs.budget_exhausted.truncated/warning path=/ target=None']
- glob **/*.md max_count=3: success=True rows=['/z/v1.md:file', '/z/v2.md:file'] errors=['vfs.budget_exhausted.truncated/warning path=/ target=None']
- glob **/*.md max_count=4: success=True rows=['/z/v1.md:file', '/z/v2.md:file'] errors=[]

#### 5. tree: a mount whose holder failed, and a storage that lists its own root
- tree /, /box unavailable: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory', '/box/road/m/f.md:file'] errors=['vfs.unavailable.backend/warning path=/box target=None']
- glob **, /box unavailable: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory', '/box/road/m/f.md:file'] errors=['vfs.unavailable.backend/warning path=/box target=None']
- tree /, /box denied: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory', '/box/road/m/f.md:file'] errors=['vfs.permission_denied/warning path=/box target=None']
- glob **, /box denied: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory', '/box/road/m/f.md:file'] errors=['vfs.permission_denied/warning path=/box target=None']
- tree /, the storage lists its own root: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory'] errors=[]
- glob m, the storage lists its own root: success=True rows=['/box/road/m:directory'] errors=[]
- tree /, the storage lists its own root as a file: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory'] errors=[]

#### 6. a directory above a mount, to a caller who holds nothing there
- ada stat /a: success=True rows=['/a:directory'] errors=[]
- ada read /a: success=False rows=[] errors=['vfs.wrong_kind/error path=/a target=None']
- ada stat /a/b: success=True rows=['/a/b:directory'] errors=[]
- ada read /a/b: success=False rows=[] errors=['vfs.wrong_kind/error path=/a/b target=None']
- ada stat /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- ada read /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- ada stat /a/real: success=False rows=[] errors=['vfs.not_found/error path=/a/real target=None']
- ada stat /a/nope/deep: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=/a/nope/deep']
- ada stat /a/real/x.md: success=False rows=[] errors=['vfs.not_found/error path=/a/real target=/a/real/x.md']
- ada stat /nope/x: success=False rows=[] errors=['vfs.not_found/error path=/nope target=/nope/x']
- ada stat /a/b/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/b/nope target=None']
- ada stat /: success=True rows=['/:directory'] errors=[]
- ada read /: success=False rows=[] errors=['vfs.wrong_kind/error path=/ target=None']
- ada read [/a, /a/b, /a/nope]: success=False rows=[] errors=['vfs.wrong_kind/error path=/a target=None', 'vfs.not_found/error path=/a/nope target=None', 'vfs.wrong_kind/error path=/a/b target=None']
- ada tree /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- ada ls /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- system stat /a: success=True rows=['/a:directory'] errors=[]
- system read /a: success=False rows=[] errors=['vfs.wrong_kind/error path=/a target=None']
- system stat /a/b: success=True rows=['/a/b:directory'] errors=[]
- system read /a/b: success=False rows=[] errors=['vfs.wrong_kind/error path=/a/b target=None']
- system stat /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- system read /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- system stat /a/real: success=True rows=['/a/real:directory'] errors=[]
- system stat /a/nope/deep: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=/a/nope/deep']
- system stat /a/real/x.md: success=True rows=['/a/real/x.md:file'] errors=[]
- system stat /nope/x: success=False rows=[] errors=['vfs.not_found/error path=/nope target=/nope/x']
- system stat /a/b/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/b/nope target=None']
- system stat /: success=True rows=['/:directory'] errors=[]
- system read /: success=False rows=[] errors=['vfs.wrong_kind/error path=/ target=None']
- system read [/a, /a/b, /a/nope]: success=False rows=[] errors=['vfs.wrong_kind/error path=/a target=None', 'vfs.not_found/error path=/a/nope target=None', 'vfs.wrong_kind/error path=/a/b target=None']
- system tree /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- system ls /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- anonymous stat /a: success=False rows=[] errors=['vfs.unauthenticated/error path=/a target=None']
- anonymous read /a: success=False rows=[] errors=['vfs.unauthenticated/error path=/a target=None']
- anonymous stat /a/b: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/b target=None']
- anonymous read /a/b: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/b target=None']
- anonymous stat /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']
- anonymous read /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']
- anonymous stat /a/real: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/real target=None']
- anonymous stat /a/nope/deep: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope/deep target=None']
- anonymous stat /a/real/x.md: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/real/x.md target=None']
- anonymous stat /nope/x: success=False rows=[] errors=['vfs.unauthenticated/error path=/nope/x target=None']
- anonymous stat /a/b/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/b/nope target=None']
- anonymous stat /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- anonymous read /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- anonymous read [/a, /a/b, /a/nope]: success=False rows=[] errors=['vfs.unauthenticated/error path=/a target=None', 'vfs.unauthenticated/error path=/a/nope target=None', 'vfs.unauthenticated/error path=/a/b target=None']
- anonymous tree /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']
- anonymous ls /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']

#### 7. a directory above a mount that another file system replaced with a file
- ls /: success=True rows=['/a:directory'] errors=[]
- ls /a: success=True rows=['/a/m:directory'] errors=[]
- tree /: success=True rows=['/a:directory', '/a/m:directory'] errors=[]
- tree /a: success=True rows=['/a/m:directory'] errors=[]
- glob /*: success=True rows=['/a:directory'] errors=[]
- stat /a: success=True rows=['/a:directory'] errors=[]
- read /a: success=False rows=[] errors=['vfs.wrong_kind/error path=/a target=None']
- locate /a: Location(path='/a', mount='/', storage_name='memory', storage_type='InMemoryStorage', storage_path='/a', exists=True, kind='directory', note=None)

#### 8. /home and a caller's own home, which no storage may hold yet
- ada stat /home: success=True errors=[]
- ada read /home: success=False errors=[('vfs.wrong_kind', '/home')]
- ada stat /home/ada: success=True errors=[]
- ada read /home/ada: success=False errors=[('vfs.wrong_kind', '/home/ada')]
- ada stat /home/ada/nope: success=False errors=[('vfs.not_found', '/home/ada/nope')]
- ada read /home/ada/nope: success=False errors=[('vfs.not_found', '/home/ada/nope')]

#### 9. a storage removed and closed while a glob holds it
- stat of the closed storage: False [('vfs.unavailable.backend', 'Backend unavailable: the storage is closed; its host starts it again with first_touch()')]

#### 10. a storage that wraps the file system it is mounted in, called at most 60 times
- stat: entered the storage 16 times, ended: ['vfs.budget_exhausted']
- ls: entered the storage 16 times, ended: ['vfs.budget_exhausted']
- read: entered the storage 16 times, ended: ['vfs.budget_exhausted']
- write: entered the storage 16 times, ended: ['vfs.budget_exhausted']
- delete: entered the storage 16 times, ended: ['vfs.budget_exhausted']
- locate: entered the storage 16 times, ended: Location(path='/loop/x', mount='/loop', storage_name='recorder', storage_type='Loop', storage_path='/x', exists=False, kind=None, note=None)

### What a page asks of the mounted roots, on the trial

#### SQLite in memory
- tree {'path': '/'} limit=4: pages=45, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- ls {'path': '/'} limit=2: pages=4, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- ls {'path': '/'} limit=1: pages=8, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- glob {'pattern': '**'} limit=4: pages=45, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- glob {'pattern': '**/*.md'} limit=4: pages=15, stats of /m and /n=[0, 0], rows as the unpaged listing=True
- one stat of a mounted root, by the system: 2 statements
- one stat of a mounted root, by the anonymous caller: 5 statements

#### Postgres 16
- tree {'path': '/'} limit=4: pages=45, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- ls {'path': '/'} limit=2: pages=4, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- ls {'path': '/'} limit=1: pages=8, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- glob {'pattern': '**'} limit=4: pages=45, stats of /m and /n=[1, 1], rows as the unpaged listing=True
- glob {'pattern': '**/*.md'} limit=4: pages=15, stats of /m and /n=[0, 0], rows as the unpaged listing=True
- one stat of a mounted root, by the system: 1 statements
- one stat of a mounted root, by the anonymous caller: 5 statements

#### 200 mounts in one directory: the most calls in flight on mounted storages
- ls: mount points shown=200, most in flight=16
- tree: mount points shown=200, most in flight=16
- glob: mount points shown=200, most in flight=16

## Existing tests on the trial

46 passed and 7 failed.

- failed: `tests/base/test_exec_scripts.py::test_a_line_run_on_a_file_system_is_bounded_by_its_hop_budget`
- failed: `tests/base/test_exec_scripts.py::test_the_depth_of_exec_is_counted_apart_from_the_hops`
- failed: `tests/base/test_mount_listing.py::test_a_batch_keeps_each_miss_beneath_a_directory_above_a_mount`
- failed: `tests/base/test_mount_listing.py::test_a_batch_keeps_the_miss_of_the_path_that_is_missing_beside_directories_above_mounts`
- failed: `tests/base/test_mount_listing.py::test_a_named_caller_who_holds_nothing_is_told_the_first_missing_part_of_a_path`
- failed: `tests/base/test_mount_listing.py::test_a_probe_failure_that_names_no_root_hides_only_the_mount_points_of_the_mount_probed`
- failed: `tests/base/test_mount_listing.py::test_a_root_that_fails_its_probe_hides_no_mount_point_beneath_another_root`
- passed: `tests/base/test_dispatch.py::test_glob_max_count_bounds_the_merged_result`
- passed: `tests/base/test_dispatch.py::test_hop_grant_exit_restores_the_callers_budget`
- passed: `tests/base/test_glob_namespace.py::test_a_path_arm_never_serves_a_scope_roots_own_row`
- passed: `tests/base/test_glob_namespace.py::test_a_root_probe_past_its_wall_warns`
- passed: `tests/base/test_glob_namespace.py::test_a_root_row_and_a_mount_point_are_judged_under_the_calls_case_mode`
- passed: `tests/base/test_glob_namespace.py::test_max_count_returns_a_merge_order_prefix_of_the_set`
- passed: `tests/base/test_glob_namespace.py::test_name_arm_root_covered_by_a_region_keeps_its_assertion`
- passed: `tests/base/test_glob_namespace.py::test_root_row_service_honors_every_channel`
- passed: `tests/base/test_glob_namespace.py::test_roots_stay_assertions`
- passed: `tests/base/test_glob_namespace.py::test_the_root_probe_builds_each_name_arm_once`
- passed: `tests/base/test_listing_cursor.py::test_a_mount_that_fails_mid_listing_is_a_warning_and_the_listing_ends`
- passed: `tests/base/test_listing_cursor.py::test_ls_pages_one_directory_with_its_mount_point`
- passed: `tests/base/test_listing_cursor.py::test_shadowed_cursor_skip_guards_failures_wall_cuts_deadlines_and_stuck_keys`
- passed: `tests/base/test_listing_cursor.py::test_shadowed_parent_rows_never_leak_in_next_after_or_lose_following_rows`
- passed: `tests/base/test_mount_listing.py::test_a_batch_answers_for_a_directory_above_a_mount_and_keeps_the_error_of_a_missing_one`
- passed: `tests/base/test_mount_listing.py::test_a_close_that_lands_while_mounted_roots_are_asked_stops_the_ones_not_yet_asked`
- passed: `tests/base/test_mount_listing.py::test_a_directory_above_a_mount_that_its_storage_misses_keeps_the_other_rows_and_records`
- passed: `tests/base/test_mount_listing.py::test_a_failed_probe_of_a_root_hides_only_what_lies_strictly_beneath_it`
- passed: `tests/base/test_mount_listing.py::test_a_failure_no_target_can_claim_withholds_every_bare_row`
- passed: `tests/base/test_mount_listing.py::test_a_limit_is_spent_only_on_mount_points_the_glob_shows`
- passed: `tests/base/test_mount_listing.py::test_a_listing_returns_one_row_at_a_mount_point_with_no_field_of_the_directory_beneath_it`
- passed: `tests/base/test_mount_listing.py::test_a_miss_beneath_a_directory_above_a_mount_is_a_miss_like_any_other`
- passed: `tests/base/test_mount_listing.py::test_a_miss_that_names_no_target_is_kept_and_recovers_nothing`
- passed: `tests/base/test_mount_listing.py::test_a_mount_point_whose_parent_refused_the_glob_is_left_out_with_its_warning`
- passed: `tests/base/test_mount_listing.py::test_a_mount_point_whose_parent_was_not_asked_to_glob_still_shows`
- passed: `tests/base/test_mount_listing.py::test_a_mount_that_loops_back_on_its_kernel_shows_bare_with_the_budget_spent`
- passed: `tests/base/test_mount_listing.py::test_a_mount_that_refuses_the_caller_in_any_way_shows_bare_with_no_record`
- passed: `tests/base/test_mount_listing.py::test_a_parent_that_fails_one_root_keeps_the_mount_points_beneath_its_other_roots`
- passed: `tests/base/test_mount_listing.py::test_a_row_that_comes_with_a_failure_is_not_shown_at_a_mount_point`
- passed: `tests/base/test_mount_listing.py::test_a_single_path_and_a_batch_of_that_path_give_the_same_answer`
- passed: `tests/base/test_mount_listing.py::test_each_target_of_a_batch_is_judged_on_its_own_errors`
- passed: `tests/base/test_mount_listing.py::test_glob_beneath_roots_that_hold_no_mount_point_judges_no_mount_point`
- passed: `tests/base/test_mount_listing.py::test_glob_reports_a_mount_that_fails_once`
- passed: `tests/base/test_mount_listing.py::test_glob_shows_no_mount_name_to_a_caller_whose_listing_is_refused`
- passed: `tests/base/test_mount_listing.py::test_glob_under_a_limit_asks_no_more_mounted_roots_than_the_limit_can_use`
- passed: `tests/base/test_mount_listing.py::test_locate_and_stat_agree_on_a_directory_above_a_mount`
- passed: `tests/base/test_mount_listing.py::test_no_storage_is_called_once_a_close_lands_beside_a_call`
- passed: `tests/base/test_mount_listing.py::test_stat_of_a_batch_makes_one_storage_call_however_many_directories_lead_to_mounts`
- passed: `tests/base/test_mount_listing.py::test_the_containment_checks_of_a_listing_do_not_grow_with_mounts_times_rows`
- passed: `tests/base/test_mount_listing.py::test_tree_judges_a_mounted_storage_before_it_adds_a_directory_that_storage_holds`
- passed: `tests/base/test_mount_listing.py::test_tree_puts_a_directory_above_a_mount_under_the_mount_that_holds_it`
- passed: `tests/base/test_root_layout.py::test_views_enforce_anonymous_posture_hop_budget_and_transport_errors`
- passed: `tests/base/test_trash_view.py::test_deleted_outer_row_beneath_mount_is_hidden_until_unmounted`
- passed: `tests/base/test_trash_view.py::test_trash_listing_edge_cases_and_failure_recovery`
- passed: `tests/base/test_trash_view.py::test_trash_scoped_and_unscoped_glob_grep_and_search`
- passed: `tests/shell/test_refusal_words.py::test_a_refused_stat_is_a_warning_of_the_line`
