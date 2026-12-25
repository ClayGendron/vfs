# Which tests change under the prototype of part 2, over whole files

Run on 2026-12-25 on a copy of the tree at `0b0dbfda` with [the prototype](part_2_prototype.diff) and then [its extension](part_2_prototype_extension.diff) applied, one file at a time. The files are the 181 under `tests/` that name one of these: `DateTime`, `TypeDecorator`, `.type`, `tzinfo`, a name ending in `_at`, `unavailable`, `retry`, `ErrorKind.timeout`, `ErrorKind.cancelled`, or the phrase "Unavailable: ". `tests/documentation/test_record_pages.py` and `tests/lint/test_code_shape.py` are among them. No file outside that list was run. A test function with several cases is counted by case.

The extension's behaviour is what the text of the part says. Neither diff holds the lint of decision 8, the removal of `_utc`, or a docstring.

## SQLite: 181 files, 32 failed cases

`deselected` is a Postgres leg, or a run that needs a downloaded program.

```text
tests/base/test_bin_entries.py :: 89 passed
tests/base/test_copy_across_mounts.py :: 23 passed
tests/base/test_dispatch.py :: 353 passed, 1 deselected
tests/base/test_exec.py :: 13 passed
tests/base/test_exec_scripts.py :: 38 passed
tests/base/test_gates.py :: 159 passed
tests/base/test_glob_namespace.py :: 77 passed
tests/base/test_homes.py :: 17 passed
tests/base/test_listing_cursor.py :: 79 passed
tests/base/test_mount_admin.py :: 42 passed
tests/base/test_mount_authority.py :: 34 passed
tests/base/test_mount_listing.py :: 121 passed
tests/base/test_mount_posture.py :: 57 passed
tests/base/test_mounts.py :: 142 passed
tests/base/test_paths_in.py :: 18 passed
tests/base/test_policies.py :: 169 passed
tests/base/test_root_layout.py :: 16 passed, 1 deselected
tests/base/test_saved_output.py :: 25 passed
tests/base/test_search_merge.py :: 42 passed
tests/base/test_session_changes.py :: 22 passed
tests/base/test_session_folder.py :: 53 passed
tests/base/test_session_folder_leak.py :: 3 passed, 2 deselected
tests/base/test_session_fork.py :: 42 passed
tests/base/test_session_guard.py :: 138 passed
tests/base/test_session_handle.py :: 43 passed
tests/base/test_session_make.py :: 14 passed
tests/base/test_session_management.py :: 14 passed
tests/base/test_session_rewind.py :: 45 passed
tests/base/test_session_rewind_files.py :: 135 passed, 3 deselected
tests/base/test_session_turns.py :: 27 passed
tests/base/test_tool_edges.py :: 6 passed
tests/base/test_tools.py :: 111 passed, 1 deselected
tests/base/test_trash_view.py :: 53 passed
tests/base/test_write_at_scale.py :: 6 passed
tests/documentation/test_record_pages.py :: 2 failed, 19 passed, 6 deselected
FAILED tests/documentation/test_record_pages.py::test_every_columns_type_key_and_null_rule_are_the_tables[rights-history]
FAILED tests/documentation/test_record_pages.py::test_every_columns_type_key_and_null_rule_are_the_tables[trash-history]
tests/kernel_store/test_behind.py :: 82 passed, 5 deselected
tests/kernel_store/test_calls.py :: 9 passed, 16 deselected
tests/kernel_store/test_destroy.py :: 44 passed, 4 deselected
tests/kernel_store/test_forks.py :: 43 passed, 98 deselected
tests/kernel_store/test_rewind.py :: 24 passed, 68 deselected
tests/kernel_store/test_sessions.py :: 111 passed, 24 deselected
tests/kernel_store/test_stamps.py :: 45 passed, 56 deselected
tests/kernel_store/test_store.py :: 3 failed, 76 passed, 49 deselected
FAILED tests/kernel_store/test_store.py::test_a_missing_schema_at_the_stores_first_touch_is_refused_as_no_retry_helps
FAILED tests/kernel_store/test_store.py::test_a_refused_privilege_is_never_a_defect
FAILED tests/kernel_store/test_store.py::test_an_unwrapped_driver_error_at_the_stores_first_touch_is_raised_as_its_one_exception_only_if_refused
tests/kernel_store/test_turns.py :: 60 passed, 48 deselected
tests/lint/test_code_shape.py :: 41 passed
tests/mcp/test_reply.py :: 257 passed
tests/mcp/test_serve.py :: 260 passed
tests/mcp_servers/test_add_mcp.py :: 27 passed
tests/mcp_servers/test_call.py :: 31 passed
tests/mcp_servers/test_carrier.py :: 8 passed
tests/mcp_servers/test_claim.py :: 16 passed, 9 deselected
tests/mcp_servers/test_credentials.py :: 7 passed
tests/mcp_servers/test_directory.py :: 25 passed, 3 deselected
tests/mcp_servers/test_edges.py :: 11 passed
tests/mcp_servers/test_encoded_replies.py :: 101 passed
tests/mcp_servers/test_filters.py :: 12 passed
tests/mcp_servers/test_leaks.py :: 12 passed
tests/mcp_servers/test_manual.py :: 13 passed
tests/mcp_servers/test_owner.py :: 30 passed, 1 warning
tests/mcp_servers/test_pool.py :: 42 passed
tests/mcp_servers/test_reply.py :: 15 passed
tests/mcp_servers/test_resources.py :: 11 passed
tests/mcp_servers/test_search.py :: 16 passed
tests/mcp_servers/test_store.py :: 9 passed
tests/mcp_servers/test_views.py :: 22 passed
tests/mcp_servers/test_walk.py :: 16 passed
tests/models/test_kernel_rows.py :: 18 passed
tests/models/test_models.py :: 118 passed
tests/models/test_rows.py :: 3 failed, 85 passed
FAILED tests/models/test_rows.py::TestBuildVFSTables::test_the_rights_history_tables_key_their_changes_and_index_their_subjects
FAILED tests/models/test_rows.py::TestBuildVFSTables::test_the_trash_history_tables_key_their_changes_and_index_all_five_lookups
FAILED tests/models/test_rows.py::TestDDL::test_every_instant_keeps_sub_second_precision_and_its_zone_on_every_engine
tests/programs/test_caller_files.py :: 1 failed, 102 passed
FAILED tests/programs/test_caller_files.py::test_every_error_kind_is_in_the_errno_table
tests/programs/test_caller_files_writes.py :: 139 passed
tests/programs/test_door.py :: 41 passed
tests/programs/test_javascript_runs.py :: 61 deselected
tests/programs/test_limit_runs.py :: 6 deselected
tests/programs/test_limits.py :: 41 passed
tests/programs/test_python_image.py :: 43 passed
tests/programs/test_store.py :: 18 passed
tests/programs/test_words.py :: 76 passed
tests/rendering/test_registry.py :: 10 passed
tests/rendering/test_renderers.py :: 44 passed
tests/rendering/test_seam.py :: 40 passed
tests/results/test_answers.py :: 7 passed
tests/results/test_execution.py :: 1 failed, 70 passed
FAILED tests/results/test_execution.py::test_exit_status_reads_the_kind_and_its_parents
tests/results/test_facts.py :: 52 passed
tests/results/test_grants.py :: 8 passed
tests/results/test_graph.py :: 10 passed
tests/results/test_maintenance.py :: 5 passed
tests/results/test_outcome.py :: 7 passed
tests/results/test_projection.py :: 23 passed
tests/results/test_render.py :: 1 failed, 217 passed
FAILED tests/results/test_render.py::TestErrorRendering::test_errors_append_after_body_on_partial_success
tests/results/test_result_laws.py :: 2 failed, 80 passed
FAILED tests/results/test_result_laws.py::TestKindContracts::test_unknown_child_degrades_to_longest_known_prefix
FAILED tests/results/test_result_laws.py::TestMergePolicy::test_merge_branches_demotes_when_any_branch_progressed
tests/results/test_results.py :: 65 passed
tests/results/test_rows.py :: 15 passed
tests/results/test_versions.py :: 7 passed
tests/shell/test_file_times.py :: 3 passed
tests/shell/test_host.py :: 441 passed
tests/shell/test_host_components.py :: 13 passed
tests/shell/test_host_values.py :: 8 passed
tests/shell/test_lines.py :: 21 passed
tests/shell/test_lookup.py :: 31 passed
tests/shell/test_programs.py :: 468 passed
tests/shell/test_refusal_words.py :: 93 passed
tests/shell/test_session_lines.py :: 45 passed
tests/shell/test_skills_program.py :: 21 passed
tests/storage/database/test_attempts.py :: 36 passed
tests/storage/database/test_authorized.py :: 56 passed, 2 deselected
tests/storage/database/test_bulk.py :: 40 passed
tests/storage/database/test_closing.py :: 13 passed
tests/storage/database/test_coherence.py :: 39 passed, 1 deselected
tests/storage/database/test_commits.py :: 1 failed, 15 passed, 9 deselected
FAILED tests/storage/database/test_commits.py::test_a_rights_change_and_its_history_row_commit_together[sqlite]
tests/storage/database/test_core.py :: 17 passed, 1 deselected
tests/storage/database/test_descent.py :: 5 passed, 1 deselected
tests/storage/database/test_dialects.py :: 79 passed
tests/storage/database/test_drivers.py :: 89 passed
tests/storage/database/test_durability.py :: 23 passed
tests/storage/database/test_edges.py :: 31 passed
tests/storage/database/test_embed.py :: 62 passed, 1 deselected
tests/storage/database/test_engine.py :: 9 failed, 60 passed, 22 deselected
FAILED tests/storage/database/test_engine.py::TestDurability::test_a_refused_mount_declares_no_durability
FAILED tests/storage/database/test_engine.py::TestFirstTouch::test_a_sqlite_file_whose_text_is_not_utf8_is_refused_at_first_touch[UTF-16le]
FAILED tests/storage/database/test_engine.py::TestFirstTouch::test_half_provisioned_database_refuses_with_a_classified_error
FAILED tests/storage/database/test_engine.py::TestFirstTouch::test_history_days_is_seeded_and_changed_as_trash_days_is
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_missing_schema_at_first_touch_is_never_retryable
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_privilege_refusal_outside_provisioning_names_the_schema_only
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_that_may_not_create_the_tables_is_refused_naming_the_schema_and_create
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_an_unwrapped_driver_error_at_first_touch_is_answered_only_for_a_refused_privilege
FAILED tests/storage/database/test_engine.py::TestServerFloor::test_a_server_older_than_the_oldest_supported_is_refused_at_first_touch
tests/storage/database/test_failures.py :: 17 passed, 4 deselected
tests/storage/database/test_fresh.py :: 103 passed, 93 deselected
tests/storage/database/test_grammar_pass.py :: 20 passed
tests/storage/database/test_grants_read.py :: 19 passed, 17 deselected
tests/storage/database/test_grep.py :: 130 passed, 5 deselected, 2 warnings
tests/storage/database/test_indexing.py :: 93 passed
tests/storage/database/test_integrity.py :: 17 passed
tests/storage/database/test_judgement_answers.py :: 3 passed
tests/storage/database/test_labels.py :: 25 passed, 3 deselected
tests/storage/database/test_ladder.py :: 59 passed
tests/storage/database/test_lexical.py :: 30 passed
tests/storage/database/test_modes.py :: 4 passed
tests/storage/database/test_pathterms.py :: 73 passed
tests/storage/database/test_races.py :: 7 passed, 152 deselected
tests/storage/database/test_ranged_reads.py :: 25 passed, 21 deselected
tests/storage/database/test_reads.py :: 122 passed, 1 deselected
tests/storage/database/test_refresh.py :: 46 passed
tests/storage/database/test_render.py :: 45 passed
tests/storage/database/test_replays.py :: 65 passed, 32 deselected
tests/storage/database/test_rights.py :: 115 passed, 17 deselected
tests/storage/database/test_roads.py :: 14 passed
tests/storage/database/test_schemas.py :: 3 failed, 11 passed
FAILED tests/storage/database/test_schemas.py::test_a_role_that_may_not_make_the_schema_is_refused_naming_it_and_create
FAILED tests/storage/database/test_schemas.py::test_every_refusal_reads_as_a_sentence_with_and_without_a_schema_name
FAILED tests/storage/database/test_schemas.py::test_first_touch_refusal_reads_privilege_and_missing_schema_only
tests/storage/database/test_search.py :: 113 passed, 3 deselected
tests/storage/database/test_session_changes.py :: 70 passed, 75 deselected
tests/storage/database/test_session_folder_index.py :: 16 passed, 8 deselected
tests/storage/database/test_session_folder_purge.py :: 24 passed, 4 deselected
tests/storage/database/test_signals.py :: 14 passed, 1 deselected
tests/storage/database/test_slices.py :: 1 failed, 23 passed, 10 deselected
FAILED tests/storage/database/test_slices.py::test_trash_history_edge_cases_retries_and_gating
tests/storage/database/test_sqlite_vec.py :: 3 failed, 15 passed, 1 deselected
FAILED tests/storage/database/test_sqlite_vec.py::TestInstallExtensions::test_off_sqlite_the_verb_runs_in_its_callers_task
FAILED tests/storage/database/test_sqlite_vec.py::TestSqliteVec::test_an_interpreter_without_extension_loading_refuses_at_first_touch
FAILED tests/storage/database/test_sqlite_vec.py::TestVectorProbe::test_a_probe_answering_no_row_refuses_naming_the_fix
tests/storage/database/test_statistics.py :: 34 passed
tests/storage/database/test_topology.py :: 56 passed
tests/storage/database/test_trash.py :: 2 failed, 132 passed, 4 deselected, 1 warning
FAILED tests/storage/database/test_trash.py::TestStoredTrashRetention::test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear[sqlite]
FAILED tests/storage/database/test_trash.py::TestStoredTrashRetention::test_trash_days_warning_latch_missing_meta_legacy_schema_and_int_subclass
tests/storage/database/test_traverse.py :: 232 passed
tests/storage/database/test_vector_leg.py :: 22 passed, 2 deselected
tests/storage/database/test_version_reads.py :: 9 passed
tests/storage/database/test_versions.py :: 16 passed, 2 deselected
tests/storage/database/test_write_checks.py :: 3 passed
tests/storage/database/test_writes.py :: 111 passed, 3 deselected
tests/storage/test_cancelled_call.py :: 77 passed
tests/storage/test_cancelled_start.py :: 3 passed
tests/storage/test_conformance.py :: 1801 passed, 13 skipped, 1846 deselected, 2 warnings
tests/storage/test_grants.py :: 87 passed
tests/storage/test_named_storages.py :: 23 passed, 2 deselected, 1 warning
tests/storage/test_protocol.py :: 40 passed
tests/test_bin_words.py :: 26 passed
tests/test_call_log.py :: 31 passed
tests/test_call_log_lifetime.py :: 22 passed, 44 deselected
tests/test_call_log_losses.py :: 17 passed, 32 deselected
tests/test_call_log_text.py :: 21 passed, 34 deselected
tests/test_cli.py :: 59 passed
tests/test_credentials.py :: 7 passed
tests/test_grammar.py :: 99 passed
tests/test_manual_search.py :: 31 passed
tests/test_offload.py :: 44 passed
tests/test_pages_support.py :: 8 passed
tests/test_session_ids.py :: 79 passed
tests/test_session_records.py :: 41 passed
tests/test_skills.py :: 58 passed
tests/test_steps.py :: 49 passed
tests/test_sync.py :: 244 passed, 1 deselected, 1 warning
tests/test_tool_binding.py :: 13 passed
tests/test_tools.py :: 47 passed
tests/test_turns.py :: 19 passed
```

## Postgres 16.16, asyncpg and psycopg: 12 files, 14 failed cases

A file whose every test was deselected has no Postgres leg. `tests/storage/test_conformance.py` was cut by its limit in a first run in one process, still passing, and is shown from a second run in two.

```text
tests/documentation/test_record_pages.py, Postgres legs :: 6 passed
tests/kernel_store/test_sessions.py, Postgres legs :: 24 passed
tests/kernel_store/test_store.py, Postgres legs :: 5 failed, 44 passed, 79 deselected
FAILED tests/kernel_store/test_store.py::test_a_role_that_may_not_create_is_told_the_grant[missing]
FAILED tests/kernel_store/test_store.py::test_a_role_that_may_not_create_is_told_the_grant[present]
FAILED tests/kernel_store/test_store.py::test_a_schema_dropped_after_the_stores_step_is_refused_as_the_mount_refuses_it
FAILED tests/kernel_store/test_store.py::test_a_store_whose_role_is_refused_connect_raises_its_one_exception
FAILED tests/kernel_store/test_store.py::test_a_store_whose_role_may_not_make_the_schema_names_it_and_create
tests/storage/database/test_bulk.py, Postgres legs :: 40 deselected
tests/storage/database/test_commits.py, Postgres legs :: 2 failed, 7 passed, 16 deselected
FAILED tests/storage/database/test_commits.py::test_a_rights_change_and_its_history_row_commit_together[postgres]
FAILED tests/storage/database/test_commits.py::test_a_rights_change_and_its_history_row_commit_together[psycopg]
tests/storage/database/test_engine.py, Postgres legs :: 6 failed, 16 passed, 69 deselected
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_failed_first_touch_after_the_step_leaves_the_schema_and_the_next_one_uses_it
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_refused_connect_is_answered_unavailable_and_never_raises
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_that_may_not_create_tables_is_refused_naming_create
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_that_may_not_use_a_provisioned_mount_names_the_schema_only
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_without_create_is_refused_naming_the_schema_and_the_privilege
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_no_refusal_names_the_database_a_role_the_server_version_or_the_drivers_words
tests/storage/database/test_replays.py, Postgres legs :: 32 passed, 65 deselected
tests/storage/database/test_schemas.py, Postgres legs :: 14 deselected
tests/storage/database/test_slices.py, Postgres legs :: 10 passed
tests/storage/database/test_sqlite_vec.py, Postgres legs :: 1 passed
tests/storage/database/test_trash.py, Postgres legs :: 1 failed, 3 passed, 134 deselected
FAILED tests/storage/database/test_trash.py::TestStoredTrashRetention::test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear[postgres]
tests/storage/test_conformance.py, Postgres legs :: 1835 passed, 11 skipped, 2 warnings
```
