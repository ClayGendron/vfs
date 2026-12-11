## Adversarial Review: Wave 4A–4C Refactors (`d0742592..c3ba34be`)

### Verdict
**Lands (0 High, 0 Medium, 2 Low).**
Commits `acd30bb8` (Wave 4A), `d3a4666e` (Wave 4B), and `c3ba34be` (Wave 4C) are behavior-preserving across all 23 changed files. Static checks (`ruff check`, `ruff format --check`, `ty check`), docs-export cross-reference tests (`tests/scripts/test_docs_export.py`, 65 passed), and targeted adversarial probes across all nine review areas found no regressions, lost invariants, or SQL/type mismatches.

---

### High Findings
None.

---

### Medium Findings
None.

---

### Low Findings

1. **Stale pre-`PreImage` field names in module docstrings (`src/vfs/storage/backends/database/staging.py:14`, `src/vfs/storage/backends/database/versions.py:16`)**
   - `staging.py:14` still refers to ``base_version`` (now `StagedEntry.base.version`).
   - `versions.py:16` still refers to ``base_content`` / ``base_data`` (now `base.content` / `base.data`).

2. **Weakened single-moved-claim assertion (`src/vfs/storage/backends/database/trash.py:495-506`)**
   - Replacing `[(m_target, m_row, m_dest, m_parent_id)] = moved_claims` with `moved_claims[0]` drops the explicit `len(moved_claims) == 1` guard.
   - Unreachable under the current signature (`to: Path | None` is a single destination and `_RestoreLadder` rejects duplicate destinations before line 494), so this is not a bug; unpacking `[moved_claim] = moved_claims` would preserve the defensive invariant check.

---

### Verification Summary

- **`PreImage` & `verify_base` (`staging.py`, `write_checks.py`, `writes.py`, `versions.py`)**: Verified bytes rows with text renderings across append and overwrite, `base is None` vs `base.verified` handling in `prove_unchanged` and `_mint_replaced_page`, and `VerifiedBase` propagation.
- **`Finding.salvaged` & confirmation (`integrity.py`, `version_reads.py`)**: Verified dual-target `read_versions` requesting the same corrupt `(path, version)` under both `verify=True` and `verify=False` (confirms across retry to `[error, warning]`, serves only the salvaged row), plus live hash disagreement (`entry.content_hash != vrow.content_hash` and `entry.content_hash=None`) under both `verify=True` and `verify=False`.
- **`raw_content` / `raw_text_bind` & SQL compilation (`dialects.py`, `writes.py`, `write_checks.py`, `versions.py`, `version_reads.py`, `topology.py`, `history.py`)**: Verified column labels (`content`, `body`, `_target_v`), `CAST(:u_content AS TEXT)` bind compilation, and `target_seek == "lateral"` vs `"scalar_join"` SQL output on both SQLite and PostgreSQL dialects.
- **`_ArchiveQueue` & fallback rows (`versions.py`, `acceptance.py`)**: Verified all 18 columns of `_version_row` match `vfs_versions`, including `accepted_as_version` in `acceptance.py` and key-derived `_insert_fallback_texts` on SQLite (`content_bytes=True`) with both corrupt non-UTF-8 `bytes` and `content=None` pre-images.
- **Retention slice retry resets (`retention.py`)**: Verified `_RootsSlice.has_more` and `_OrphanSlice.next_after` / `reclaimed` reset on every retry invocation, and failing slices contribute zero rows/orphans to `RetentionOutcome`.
- **Topology & trash helpers (`topology.py`, `trash.py`)**: Verified `_admit_occupant`, `_plan_moved_restore`, `_LIVE_AGAIN` tombstone clear columns (`deleted_at=None, trash_root_id=None, name_generation=0`), and `(p.depth, p)` ordering on moved directory restores with `parents=True`.
- **Router, pairs, and backend (`base.py`, `pairs.py`, `backend.py`)**: Proved `seen_dests` / `cross_dests` equivalence across all copy batch orderings (in+cross, cross+in, cross+cross, in+in for `replace=False` and `replace=True`), verified `_executable_for` exhaustively against the prior inline logic across all 72 input combinations plus end-to-end cross-mount copies, verified `_execute_locked_write` delegation, and confirmed all docstring cross-references via `test_docs_export.py`.
