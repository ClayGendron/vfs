# What regrouping a copy of the tree shows

The copy is `src/`, `tests/` and `pyproject.toml` of the checkout, regrouped by the script. Its output:

```
base.py: AsyncVirtualFileSystem: 7315 lines before, 7319 after, 159 members, no body changed
sync.py: VirtualFileSystem: 1162 lines before, 1170 after, 67 members, no body changed
session.py: AsyncSession: 784 lines before, 792 after, 44 members, no body changed
sync_session.py: Session: 643 lines before, 651 after, 45 members, no body changed
families: 15 ops: 28
```

`ty check src tests` on the copy, with the composite test protocols widened and no other test edited:

```
tests/base/test_chmod.py:23:40: error[missing-module-member] Module `vfs.storage` has no member `SupportsMutation`
tests/storage/test_protocol.py:38:5: error[missing-module-member] Module `vfs.storage` has no member `SupportsMutation`
tests/test_ops.py:44:39: error[missing-module-member] Module `vfs.storage` has no member `SupportsMutation`
Found 3 diagnostics
```

Test nodes run one at a time against the copy, with `SupportsMutation` replaced by `SupportsFileWrite` in `tests/base/test_chmod.py` and `tests/storage/test_protocol.py` and by `SupportsTrash` in `tests/test_ops.py`; every one passed:

- `tests/test_steps.py::test_every_op_has_one_step_class`, `::test_the_table_built_equals_the_frozen_table`
- `tests/test_params.py::test_every_verb_signature_matches_the_table`
- `tests/test_ops.py`, its 37 cases
- `tests/storage/test_protocol.py::test_family_map_covers_the_whole_op_vocabulary`, `::test_mutation_family_is_exactly_the_write_gated_ops`, `::test_the_old_family_names_are_gone`
- `tests/base/test_dispatch.py::test_every_guarded_funnel_arm_backstops_a_missing_family`, 24 cases
- `tests/base/test_mounts.py::test_init_rejects_backend_missing_the_read_family`
- `tests/base/test_mount_listing.py::test_tree_puts_a_directory_above_a_mount_under_the_mount_that_holds_it`
- `tests/base/test_authority.py::test_a_session_cannot_reach_a_mount`, 2 cases
- `tests/base/test_session_handle.py`, its 43 cases
- `tests/test_call_log.py::test_every_op_leaves_exactly_one_row`
- `tests/storage/test_conformance.py::TestSqliteConformance::test_tree_max_depth_budgets_the_subtree` and the same node of `TestPostgresConformance`, on Postgres 16.16
