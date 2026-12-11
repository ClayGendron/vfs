# Adversarial Code Review — Commit `73c125a4` (Spec 18)

**Verdict: Lands** (no High or Medium defects found; 3 Low cleanup items).

## High Severity
None.

## Medium Severity
None.

## Low Severity

1. **Dead field `_Admitted.entry_version`** (`src/vfs/storage/backends/database/version_reads.py:57, 300`): Populated and never read after unifying `_fetch_version_meta`. Remove `entry_version` from `_Admitted`.
2. **Unused `"source"` column in `_admit_targets`** (`src/vfs/storage/backends/database/version_reads.py:258`): Narrow projection to `ALWAYS_ON_FIELDS | {"content_hash", "body_version"}`.
3. **Stale `read_versions` wording and `_target_v` cast consistency**: Update comments/docstrings in `tests/storage/database/test_versions.py:381` and `tests/storage/database/test_history.py:198` to `_read_versions`, and coerce `int(row["_target_v"])` at `version_reads.py:401`.
