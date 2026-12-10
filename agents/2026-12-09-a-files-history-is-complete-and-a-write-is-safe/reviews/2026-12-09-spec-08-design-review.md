# Spec Design Review: `08-transfer-destination-vids.md`

Reviewed [08-transfer-destination-vids.md](../08-transfer-destination-vids.md) against `src/vfs/params.py`, `src/vfs/preconditions.py`, `src/vfs/vid.py`, `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{backend,topology,staging,replays}.py`, `tests/support/vid_contract.py`, and `AGENTS.md`.

## Verdict

**Needs amendments** — 4 High, 4 Medium, 2 Low findings (all folded into `08-transfer-destination-vids.md`).

## Findings

1. **H1. Single-form `move(a, a, replace=True, if_vid=v)` collided with batch `if_vids` ambiguity check, and `replace=False` ambiguity scope was unstated** (`READ`, `INFERRED`).
   - Pass `source_only=(if_vid is not None)` into `_route_pairs`/`_route_two_path` and restrict the overlap ambiguity check to `replace=True` and `if_vids` (keeping `move(a, a, replace=True, if_vid=v)` and `move(moves=[(a, a)], replace=False, if_vids={a: v})` valid).
2. **H2. `topology.py:195` enforced `required.get(src)` unconditionally for both `move` and `copy`** (`READ`, `INFERRED`).
   - Guard with `if op == "move":` so `copy` evaluates `if_vids` exclusively on `dest`.
3. **H3. Ladder ordering conflict (Spec 07 Step 1 vs Spec 08 Step 5) and `admit(needs.replaced)` placement** (`READ`, `INFERRED`).
   - Unified Steps 1–7: absent `dest` checks concrete `Vid` → `not_found` at Step 1 (before directory/cycle checks), and `admit(needs.replaced)` runs at Step 5 strictly before Step 6 (`if_vids`).
4. **H4. Unfiltered `classify_misses` leaked `vfs.trashed` / `vfs.deleted_at` on hidden deleted rows at absent `dest`** (`READ`, `INFERRED`).
   - Construct `classified(ErrorKind.not_found, dest)` and pass through `attempt.gate.view.hint(session, [err])` (or `hinted(...)` when `whole`).
5. **M1. `copy` with `replace=False` (or omitted) and `if_vids={}`** — refuse any non-`None` `if_vids` (including `{}`) when `replace` is `False` or omitted, avoiding the `OnlyWith` default-omission trap.
6. **M2. Error helper and `point_row` columns** — specify `occupant_exists` (not `already_exists`, omitting `vfs.target` and omitting `content_hash` when `None`) and full `point_row` projection.
7. **M3. Routing helper, exact nouns, `data={"raw": str(key)}`, and Spec 09 reuse** — place `routed_pair_vids` in `src/vfs/preconditions.py`, bind `dests` to `dest_terminal`, and pin the three error nouns.
8. **M4. In-mount vs cross-mount deltas** — pinned in-mount `conflict` on same-body stale `vid` and `permission_denied` on `add`-only `ABSENT`, with cross-mount `write`-delegation deltas documented in Spec 09.
9. **L1–L2.** Add `tests/storage/database/test_replays.py` (`PINNED_FINGERPRINTS["copy"]`) and `tests/storage/database/test_races.py` pins; correct `HMAC` → `keyed BLAKE2b`, clarify 1 deleted-side lookup on absent-dest concrete-`Vid` refusal, and include `PARAMS["move"]` + docstring updates and `scripts/docs.sh check`.
