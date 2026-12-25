# Which tests change under the prototype of part 2

Run on 2026-12-25 on a copy of `src/` and `tests/` at `0b0dbfda` with [the prototype](part_2_prototype.diff) applied, SQLite alone, one node at a time (`pytest -n 0 <file>::<node>`). The prototype holds the three kinds, the default that follows the kind, the line that follows the flag, the column type, the 28 false flags and the moved kinds. It does not hold the flag of the MCP carriers, and it passes no flag for a tool that may still be running. A node that is not listed was not run.

```text
== tests/results/test_render.py::TestErrorRendering :: 1 failed, 19 passed
FAILED tests/results/test_render.py::TestErrorRendering::test_errors_append_after_body_on_partial_success
== tests/results/test_render.py::TestRenderBudget :: 29 passed
== tests/results/test_render.py::TestActionRendering :: 16 passed
== tests/results/test_result_laws.py::TestKindContracts :: 1 failed, 11 passed
FAILED tests/results/test_result_laws.py::TestKindContracts::test_unknown_child_degrades_to_longest_known_prefix
== tests/results/test_result_laws.py::TestRollup :: 5 passed
== tests/results/test_result_laws.py::TestWireLeniency :: 18 passed
== tests/results/test_result_laws.py::TestSeverity :: 4 passed
== tests/results/test_result_laws.py::TestMergePolicy :: 1 failed, 5 passed
FAILED tests/results/test_result_laws.py::TestMergePolicy::test_merge_branches_demotes_when_any_branch_progressed
== tests/results/test_results.py::TestResultError :: 9 passed
== tests/storage/database/test_schemas.py::test_a_role_that_may_not_make_the_schema_is_refused_naming_it_and_create :: 1 failed
FAILED tests/storage/database/test_schemas.py::test_a_role_that_may_not_make_the_schema_is_refused_naming_it_and_create
== tests/storage/database/test_schemas.py::test_first_touch_refusal_reads_privilege_and_missing_schema_only :: 1 failed
FAILED tests/storage/database/test_schemas.py::test_first_touch_refusal_reads_privilege_and_missing_schema_only
== tests/storage/database/test_engine.py::TestFirstTouch::test_a_sqlite_file_whose_text_is_not_utf8_is_refused_at_first_touch :: 1 failed, 1 passed
FAILED tests/storage/database/test_engine.py::TestFirstTouch::test_a_sqlite_file_whose_text_is_not_utf8_is_refused_at_first_touch[UTF-16le]
== tests/storage/database/test_engine.py::TestFirstTouch::test_history_days_is_seeded_and_changed_as_trash_days_is :: 1 failed
FAILED tests/storage/database/test_engine.py::TestFirstTouch::test_history_days_is_seeded_and_changed_as_trash_days_is
== tests/storage/database/test_engine.py::TestFirstTouch::test_half_provisioned_database_refuses_with_a_classified_error :: 1 failed
FAILED tests/storage/database/test_engine.py::TestFirstTouch::test_half_provisioned_database_refuses_with_a_classified_error
== tests/storage/database/test_engine.py::TestServerFloor::test_a_server_older_than_the_oldest_supported_is_refused_at_first_touch :: 1 failed
FAILED tests/storage/database/test_engine.py::TestServerFloor::test_a_server_older_than_the_oldest_supported_is_refused_at_first_touch
== tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_that_may_not_create_the_tables_is_refused_naming_the_schema_and_create :: 1 failed
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_that_may_not_create_the_tables_is_refused_naming_the_schema_and_create
== tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_privilege_refusal_outside_provisioning_names_the_schema_only :: 1 failed
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_privilege_refusal_outside_provisioning_names_the_schema_only
== tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_verbs_privilege_refusal_is_still_internal :: 1 passed
== tests/storage/database/test_trash.py::TestStoredTrashRetention::test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear :: 1 failed, 1 deselected
FAILED tests/storage/database/test_trash.py::TestStoredTrashRetention::test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear[sqlite]
== tests/storage/database/test_integrity.py::test_a_restamped_body_that_is_not_utf8_is_unavailable_and_never_retried :: 1 passed
== tests/storage/database/test_integrity.py::test_a_rendering_that_is_not_utf8_is_served_without_its_text :: 1 passed
== tests/storage/database/test_ranged_reads.py::test_malformed_ranged_salvage_uses_the_whole_text_representation :: 1 passed
== tests/storage/database/test_statistics.py::TestPlannerStatistics::test_a_failed_pass_keeps_the_write_and_the_next_public_write_reports_it :: 1 passed
== tests/storage/database/test_statistics.py::TestPlannerStatistics::test_a_failed_detection_keeps_the_write_and_reports_once :: 1 passed
== tests/storage/database/test_embed.py::TestRefusals::test_a_text_refused_alone_is_set_aside_and_never_resent :: 1 passed
== tests/storage/database/test_refresh.py::TestScale::test_the_rebuilds_unrendered_count_seeks :: 2 passed
== tests/storage/database/test_version_reads.py::test_read_version_salvage_serves_damaged_snapshot_and_live_head_with_warning :: 1 passed
== tests/storage/database/test_failures.py::TestClassifiedFailures::test_every_branch_of_the_classifier_carries_the_field :: 1 passed
== tests/storage/database/test_indexing.py::TestRebuild::test_rebuild_repairs_directories_written_before_the_rule :: 1 passed
== tests/base/test_dispatch.py::test_fanout_one_dead_mount_demotes_to_warning :: 1 passed
== tests/base/test_dispatch.py::test_ranged_verification_follows_the_mount_that_supplied_the_bytes :: 1 passed
== tests/base/test_session_changes.py::test_a_store_that_cannot_be_read_refuses_the_change_and_calls_no_storage :: 1 passed
== tests/kernel_store/test_store.py::test_a_lost_connection_in_a_store_try_is_backend_unavailable :: 1 passed
== tests/kernel_store/test_sessions.py::test_a_row_that_is_closing_refuses_the_call_and_past_the_grace_says_who_ends_it :: 2 passed
== tests/kernel_store/test_sessions.py::test_a_forming_row_is_refused_by_session_and_remove_session_as_being_made_or_removed :: 1 passed, 2 deselected
== tests/kernel_store/test_sessions.py::test_a_pass_goes_on_past_a_name_whose_ending_always_raises :: 2 passed
== tests/storage/database/test_search.py::TestUnrendered::test_pending_binaries_in_scope_add_one_record_with_their_count :: 1 passed
== tests/storage/database/test_render.py::TestUnrenderedRecords::test_a_floor_is_marked_on_the_record :: 1 passed
== tests/programs/test_caller_files.py::test_every_error_kind_is_in_the_errno_table :: 1 failed
FAILED tests/programs/test_caller_files.py::test_every_error_kind_is_in_the_errno_table
== tests/models/test_rows.py::TestBuildVFSTables :: 2 failed, 40 passed
FAILED tests/models/test_rows.py::TestBuildVFSTables::test_the_trash_history_tables_key_their_changes_and_index_all_five_lookups
FAILED tests/models/test_rows.py::TestBuildVFSTables::test_the_rights_history_tables_key_their_changes_and_index_their_subjects
== tests/kernel_store/test_store.py::test_a_refused_privilege_is_never_a_defect :: 1 failed
FAILED tests/kernel_store/test_store.py::test_a_refused_privilege_is_never_a_defect
== tests/kernel_store/test_store.py::test_an_unwrapped_driver_error_at_the_stores_first_touch_is_raised_as_its_one_exception_only_if_refused :: 1 failed
FAILED tests/kernel_store/test_store.py::test_an_unwrapped_driver_error_at_the_stores_first_touch_is_raised_as_its_one_exception_only_if_refused
== tests/kernel_store/test_store.py::test_record_after_returns_a_warning_when_the_store_cannot_be_written :: 2 passed
== tests/shell/test_refusal_words.py::test_a_read_the_store_could_not_make_prints_an_input_output_error :: 7 passed
== tests/lint/test_code_shape.py::test_imports_point_down_the_ladder :: 1 passed
== tests/results/test_results.py::TestRetryableFlag :: 3 passed
== tests/results/test_execution.py::test_exit_status_reads_the_kind_and_its_parents :: 1 failed
== tests/storage/database/test_engine.py::TestFirstTouch::test_an_existing_mount_is_verified_never_repaired :: 1 passed
== tests/storage/database/test_engine.py::TestDurability::test_a_refused_mount_declares_no_durability :: 1 failed
FAILED tests/storage/database/test_engine.py::TestDurability::test_a_refused_mount_declares_no_durability
== tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_missing_schema_at_first_touch_is_never_retryable :: 1 failed
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_missing_schema_at_first_touch_is_never_retryable
== tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_an_unwrapped_driver_error_at_first_touch_is_answered_only_for_a_refused_privilege :: 1 failed
FAILED tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_an_unwrapped_driver_error_at_first_touch_is_answered_only_for_a_refused_privilege
== tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_the_schema_step_runs_between_two_passes_and_never_on_a_reopen :: 1 passed
== tests/mcp_servers/test_claim.py::test_a_commit_that_did_not_answer_refuses_with_the_call_was_not_sent :: 1 passed
== tests/results/test_facts.py::test_the_message_is_the_phrase_then_the_detail :: 1 passed
== tests/results/test_facts.py::test_every_kind_has_a_phrase_that_names_no_locus_and_no_language :: 1 passed
```
