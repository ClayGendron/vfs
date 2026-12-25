# Output of `which_race_tests_wait_for_themselves.py`

Run on 2026-12-25 against `0b0dbfda`, on Postgres 16.16, as `2-5 18-30 34-37 43-44 57-60` and then `60-74`. The words "waits for its own test" stand for a rival, awaited inside the verb's window, that ended in the plugin's lock timeout; in the first run the probe printed that error's text instead, and it is put in these words here. An earlier run with no lock timeout showed nodes 0 to 57 passing but for the ones named here and node 42, `[postgres-full-chunk]`, which has no rival and met a deadline of 40 seconds on a loaded machine.

The prototype makes `serialize` a no-op in `trash.py` whole, so `destroy_expired_roots` runs without the mount lock too. That is why the last node fails, with 18 roots reported where 12 were destroyed. The part keeps the lock there, and its decision 4 mends the report.

- waits for its own test | `TestReverseOrdering::test_delete_recollects_a_child_committed_post_collect[postgres]`
- waits for its own test | `TestReverseOrdering::test_move_recollects_a_child_committed_post_collect[postgres]`
- passes | `TestReverseOrdering::test_delete_recollects_a_depth_two_child_committed_post_collect[postgres]`
- passes | `TestCascadeAfterALateCreate::test_a_cascade_leaves_no_row_the_create_made_beneath_it[read_committed-write_parents-delete-two-postgres]`
- passes | `TestCascadeAfterALateCreate::test_a_cascade_leaves_no_row_the_create_made_beneath_it[read_committed-write_parents-move-one-postgres]`
- passes | `TestCascadeAfterALateCreate::test_a_cascade_leaves_no_row_the_create_made_beneath_it[read_committed-mkdir_parents-delete-one-postgres]`
- passes | `TestCascadeAfterALateCreate::test_a_cascade_leaves_no_row_the_create_made_beneath_it[read_committed-mkdir_parents-delete-two-postgres]`
- passes | `TestCascadeAfterALateCreate::test_a_cascade_leaves_no_row_the_create_made_beneath_it[read_committed-mkdir_parents-move-one-postgres]`
- passes | `TestTransferCollision::test_copy_child_collision_redrives_to_the_honest_refusal[postgres]`
- waits for its own test | `TestTransferCollision::test_replacing_move_and_copy_redrive_on_rival_occupant_write[postgres]`
- waits for its own test | `TestTransferCollision::test_replacing_transfer_destination_if_vids_redrive_on_rival_commit[postgres]`
- waits for its own test | `TestRequiredVidRivals::test_a_rival_inside_the_window_refuses_a_required_delete_or_move[delete-postgres]`
- waits for its own test | `TestRequiredVidRivals::test_a_rival_inside_the_window_refuses_a_required_delete_or_move[move-postgres]`
- waits for its own test | `TestRequiredVidRivals::test_a_rival_inside_the_window_refuses_a_required_covered_target[delete:post-snapshot-postgres]`
- waits for its own test | `TestRequiredVidRivals::test_a_rival_inside_the_window_refuses_a_required_covered_target[delete:post-collect-postgres]`
- waits for its own test | `TestRightsAtCommit::test_a_row_landed_beneath_a_topology_root_is_never_acted_on_unjudged[postgres-delete-1]`
- passes | `TestRightsAtCommit::test_a_row_landed_beneath_a_topology_root_is_never_acted_on_unjudged[postgres-delete-2]`
- waits for its own test | `TestRightsAtCommit::test_a_row_landed_beneath_a_topology_root_is_never_acted_on_unjudged[postgres-move-1]`
- passes | `TestRightsAtCommit::test_a_revoke_committed_inside_the_window_is_seen[postgres-write]`
- waits for its own test | `TestRightsAtCommit::test_a_posture_tightening_committed_inside_the_window_is_seen[postgres-delete]`
- waits for its own test | `TestRightsAtCommit::test_a_posture_tightening_committed_inside_the_window_is_seen[postgres-move]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-move-granted-tightening]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-move-granted-loosening]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-move-system-tightening]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-move-system-loosening]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-copy-granted-tightening]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-copy-granted-loosening]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-copy-system-tightening]`
- passes | `TestRightsAtCommit::test_a_row_moved_or_copied_across_a_posture_change_carries_the_standing_postures_label[postgres-copy-system-loosening]`
- passes | `TestRightsAtCommit::test_a_restored_row_carries_the_label_the_standing_posture_gives[postgres]`
- passes | `TestRightsAtCommit::test_only_a_create_waits_while_a_posture_write_is_open[postgres]`
- passes | `TestRightsAtCommit::test_a_grant_landed_before_an_in_place_refusal_redrives_into_success[postgres]`
- passes | `TestRetentionSliceRaces::test_a_restore_between_retention_slices_survives_whole[postgres]`
- passes | `TestRetentionSliceRaces::test_a_create_at_an_expired_name_between_slices_survives[postgres]`
- passes | `TestRetentionSliceRaces::test_a_rival_delete_lands_between_two_retention_slices[postgres]`
- fails: AssertionError: assert (18 == 12) | `TestRetentionSliceRaces::test_two_passes_at_once_destroy_each_root_once[postgres]`
