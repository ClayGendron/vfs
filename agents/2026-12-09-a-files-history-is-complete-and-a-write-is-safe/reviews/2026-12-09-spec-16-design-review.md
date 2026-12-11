# Spec 16 Design Review Report

Audit of `16-selective-restore-and-missing-folder-hints.md` against the live codebase (`src/vfs/` and `tests/`).

## Blocking Issues & Required Amendments

1. **Sub-mount `to="/m/.vfs/trash/..."` bypasses `_gate_entry`:** Validate `dest_terminal.rel` with `check_target_path(dest_terminal.rel, verb="write")` (never `verb="restore"`), guard `to` inside `DatabaseStorage.restore` for direct-storage callers too, and gate `dest_res.path` with `subtree=True` on composed permission maps when `to is not None`.
2. **Authorization & `VERB_RUNGS["restore"]`:**
   - Give `VERB_RUNGS["restore"]` a `create` rung (`Needs("read_write", create="add")` or `Needs("read_write", create="read_write")` — use `create="read_write"` to require `read_write` at `to` and minted parents, matching restore's own rung, OR check `create="add"`? Wait: `restore` requires `read_write` on the restored path, so `Needs("read_write", create="read_write")` keeps destination rights consistent with restore's rung while still satisfying every `test_ops.py` invariant!).
   - Preserve the owner-floor contract (`grants_contract.py:876-906`): when `to is None` and `parents=True`, check create rights ONLY on actually missing ancestors being minted (never re-check existing live parents under `to is None`).
   - For directory `to=`, fetch `postures = await posture_beneath(session, tables, profile, membership_budget, str(dest))` and verify every mapped descendant path `(new_path, desc["entry_id"])` against `rights.reaches(new_path, label_of(postures, new_path))` (and `unauthenticated_at` for anonymous), closing the empty-dest closed-posture hole.
   - Re-word missing-ancestor verdicts via `checks.missing(session, dest)` regardless of trash-path spelling (fixes hidden-ancestor leak on `/.vfs/trash/...`).
   - Strip trash heads before `checks.anonymous` and include `to` when given.
3. **`restore_rows` (`trash.py`) semantics for `dest != stored`, member dirs, `vfs_segments`, and `parents=True`:**
   - Fetch `live` over `targets_with_ancestors([*stored.values(), to])` when `to is not None`.
   - Check live occupancy and `live_beneath` at **`dest`** (never let a live occupant at `stored` block `to=`, and always pass the deleted source row to `permit` when `dest != stored`). Record `PendingRow(dest, ...)`.
   - In `_RestoreLadder.restore`, for a directory `root`, mark descendants from `self._sets[root["trash_root_id"]]` filtered to strict descendants `member["path"].startswith(root["path"] + "/")`, mapped under `dest`.
   - Four descendant-clearing cases: (a) file (root or member): no descendants; (b) root dir in place: keep flat `_restore_sets`; (c) member dir in place: `trash_root_id == row["trash_root_id"]` AND `bound_descendants(row["path"])` AND `deleted_at IS NOT NULL`; (d) any moved entry/dir (`dest != stored`): collect descendants in same `trash_root_id` set, check `MAX_PATH_LENGTH` + `profile.key_byte_budget` -> **`ErrorKind.unaddressable`** (not `invalid`), authorize mapped paths against `posture_beneath`, update paths + `everyone_level` + `encoded`, call `rehome_fs_rows` and **`move_postings`** synchronously inside the transaction!
   - Keep `dest == stored` with no minted parents touching zero `vfs_segments` / `postures` rows (preserves `test_trash.py:1215` flat-statement and zero-segment pin).
   - For `parents=True`: refuse live non-directory ancestor with `wrong_kind` unconditionally; deduplicate minted parents across batch targets; insert shallowest-depth-first inside `begin_nested()` catching `IntegrityError -> StaleSnapshot`; call `insert_postings` + `insert_fs_rows`; bump only pre-existing live anchor parents (never freshly minted `version=1` dirs); omit implicitly minted parents from `Rows[Change].rows`.
4. **`render.py::_error_line` missing-folder hint filter & sub-mount fallback:**
   - Trigger ONLY when `family == ErrorKind.not_found`, `error.severity == Severity.error`, `error.path is not None`, `isinstance(target, str) and target.startswith(str(error.path) + "/")`, and `"dest" not in data and "edge_type" not in data` (avoids false positives on `move` source-miss and `rmedge` warnings).
   - When `TRASH_PATH_KEY` is absent (e.g. overflowed to `data["vfs.overflow"]["trash_path"]`), avoid calling `trash_path_of(str(error.path))` on a rebased mount path.
5. **`ResultError.with_mount` / `without_mount` overflow for `TRASH_PATH_KEY`:**
   - Rebase `data[TRASH_PATH_KEY]` with the same append-once overflow guard (`overflow.setdefault("trash_path", ...)`) used for `vfs.target`; strip mount on `without_mount`.
6. **Parameter table, face signatures, and replay fingerprinting:**
   - Register `to` with `kind="path"` in `PARAMS["restore"]` and add `ShapeRule((("to",), ("paths",)), exactly_one=False, msg_both=...)` in `RULES["restore"]`.
   - Exact keyword order across `AsyncVirtualFileSystem.restore`, `VirtualFileSystem.restore`, `AsyncSession.restore`, and `sync_session.Session.restore`: `to`, `parents` precede `if_vid`/`if_vids`/`request_key`/`authority`.
   - Always pass `call = {"targets": targets, "to": to, "parents": parents, "if_vids": if_vids}` in `DatabaseStorage.restore` (required by `test_every_keyed_method_fingerprints_every_argument`).

## Affected Existing Tests

- Update `storage_contract.py:982-1000`, `test_trash.py:362-370` (new selective-restore semantics); check `test_trash.py:1221-1260` & `:1875-1896` pinned statement counts.
- Update `src/vfs/ops.py:197-206` (`REPLAY["delete"]` data keys gain `"vfs.trash_path"`), `tests/results/test_facts.py:175-180`, and `tests/results/test_results.py:603-604` for `TRASH_PATH_KEY`.
