# Adversarial code review: Spec 08 (destination `if_vids` on replacing transfers)

Reviewed commit `1b8c4cb8` against [08-transfer-destination-vids.md](../08-transfer-destination-vids.md).

**Verdict: Lands** (0 High, 1 Medium test gap, 2 Low).

## Findings

### High

None.

### Medium

1. **Sync facade `VirtualFileSystem.copy(..., if_vids=...)` forwarding lacks a mutation-guard test** (`tests/test_sync.py:236-265`).
   - `test_the_facade_forwards_each_verbs_required_vid` covers `delete`, `move`, and `restore`, but not `copy`. Live verification confirmed `VirtualFileSystem.copy` forwards `if_vids` properly, but dropping `if_vids=if_vids` in `src/vfs/sync.py:611` would leave the test suite green.
   - **Fix:** Add a `copy` arm to `test_the_facade_forwards_each_verbs_required_vid`.

### Low

2. **Additional regression corners verified passing by adversarial probe, not yet pinned in the repo suite:**
   - Direct `storage.copy(..., if_vids={src: stale, dest: valid})` confirming `copy` ignores source keys (`topology.py:209`).
   - Steady-state and mid-window `transfer:post-snapshot` `add`-only caller with `if_vids={dest: ABSENT}` over another user's file refusing `permission_denied` without leaking `occupant_exists` metadata.
   - Multi-mount partial keying (`vid=True` + `vid=False`) keying only the `vid` mount.
   - Unhashed occupant (`content_hash=None`) under `ABSENT`, and `own`-before-`dest_req` ordering on duplicate-dest batches.

3. **Minor glossary staleness outside Spec 08 scope** (`documentation/reference/glossary.md:341`).
   - The `vid` glossary entry does not yet mention `copy` accepting `if_vids` on batch form with `replace=True`.

## Verified clean

- Ingress validation (`ShapeRule` before `Requires`, non-bool `replace`, invalid `if_vids` shapes, zero storage calls on refusal).
- Multi-mount routing (`routed_pair_vids`, self-pairs, chained overlap ambiguity, duplicate normalized/Unicode keys, `vid`-less mount refusal).
- Unified transfer ladder (Step 1 absent destination with visibility-filtered `vfs.trashed`, Step 6 `ABSENT` -> `occupant_exists` and stale vid -> `stale_vid`, identical-body `copy` guarding, directory-into-self ordering, atomic rollback, `SQLiteStorage` race redrives).
- Replay fingerprinting, session exclusion, sync facade forwarding, 100% changed-line coverage, and lint/format/type/docs-export/line-baseline gates.
