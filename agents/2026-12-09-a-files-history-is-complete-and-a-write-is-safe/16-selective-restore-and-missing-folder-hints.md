# Spec 16: Selective restore (`to=`, `parents=True`, member restore) and missing-folder restore hints

Part of Item 7 ([overview](overview.md), Piece 6); amended after [Spec 16 design review](reviews/2026-12-09-spec-16-design-review.md). Implements:
- [2026-11-24 one file is restored out of a deleted directory, and a file is restored to another place](../../2026-11-24-one-file-is-restored-out-of-a-deleted-directory/spec.md)
- [2026-12-04 a restore refused for a missing folder says how to bring the folder back](../../2026-12-04-a-restore-refused-for-a-missing-folder-says-how-to-bring-the-folder-back/spec.md)

## Outcome wanted

1. A caller who deleted a directory containing many files can restore one file (or one subdirectory) out of that deleted directory without restoring the whole directory, leaving its siblings deleted in trash.
2. `restore(path, *, to=...)` restores a deleted entry (root or member of a deleted directory) to a new path on the same mount while preserving its `entry_id`, version history (`vfs_versions`), edges, owner, and executable bit.
3. `restore(..., parents=True)` creates missing live parent directories along the destination path (as `write(parents=True)` and `mkdir(parents=True)` do), leaving deleted ancestors untouched in trash.
4. When a restore (or any verb climbing a missing ancestor chain) is refused because an ancestor folder is missing, a trashed ancestor carries `vfs.trash_path` in `data` (rebased under sub-mounts with overflow guarding) and renders `Restore <trash_path> first, or pass parents=True.`, while a destroyed/absent ancestor renders `Create <path> first (mkdir <path>), or pass parents=True.`.

## Decisions

### 1. Public surface (`restore` parameters across all four faces)

Add keyword-only `to: str | None = None` and `parents: bool = False` BEFORE `if_vid`/`if_vids`/`request_key`/`authority`:
- `AsyncVirtualFileSystem.restore` (`src/vfs/base.py`) & `VirtualFileSystem.restore` (`src/vfs/sync.py`): `(self, path=None, paths=None, *, to=None, parents=False, if_vid=None, if_vids=None, request_key=None, authority=None)`
- `AsyncSession.restore` (`src/vfs/session.py`) & `Session.restore` (`src/vfs/sync_session.py`): `(self, path=None, paths=None, *, to=None, parents=False, request_key=None)`
- `SupportsMutation.restore` (`src/vfs/storage/protocol.py`): `to: Path | None = None, parents: bool = False`
- `src/vfs/params.py`: register `to` with `kind="path"` and `parents` (`kind="bool"`, default `False`) in `PARAMS["restore"]`; add `ShapeRule((("to",), ("paths",)), exactly_one=False, msg_both="restore to applies to a single path, not paths")` in `RULES["restore"]`.
- Router gating (`src/vfs/base.py`):
  - `to` with `path is None` or `paths is not None` → `ErrorKind.invalid`.
  - Validate `to` via `resolve_path(to, mutation=True)` and check `dest_terminal.rel` with `check_target_path(dest_terminal.rel, verb="write")` (never `verb="restore"`, blocking sub-mount `to="/m/.vfs/trash/..."`).
  - Gate `dest_res.path` with `subtree=True` on composed permission maps when `to is not None`.
  - Cross-mount `to` (resolved mount of `path` != resolved mount of `to`) → `ErrorKind.cross_mount` (`EXDEV`).
  - Busy-mount guard applies to both source stored path and `to`.
  - Forward `to` when not `None` and `parents` when `True` from `base.py` (dispatch already forwards `**kwargs`).
- Direct-storage guard & replay fingerprinting (`DatabaseStorage.restore`):
  - Guard `to is not None and (paths is not None or path is None)` and `to == ROOT or not check_target_path(to, verb="write")[0]` -> `ErrorKind.invalid`.
  - Always pass `call = {"targets": targets, "to": to, "parents": parents, "if_vids": if_vids}` for replay fingerprinting.

### 2. Selective restore of members, `to=`, and `parents=True` (`trash.py` & `backend.py`)

- **Member restore permitted:**
  - Remove the `"inside a deleted tree; restore its root"` refusal in `_RestoreLadder.verdict`.
  - Destination path: `dest = to if to is not None else stored`.
  - Fetch `live` over `targets_with_ancestors([*stored.values(), to])` when `to is not None`; `gone` over `targets_with_ancestors(stored.values()) - {str(ROOT)}`.
  - Check live occupancy and `live_beneath` at **`dest`** (never let a live occupant at `stored` block `to=`; always pass the deleted source row to `permit` when `dest != stored`). Record `PendingRow(dest, ...)`.
  - In `_RestoreLadder.restore`, for a directory `root`, mark descendants from `self._sets[root["trash_root_id"]]` filtered to strict descendants `member["path"].startswith(root["path"] + "/")`, mapped under `dest`.
- **Four descendant-clearing cases:**
  1. **File (root or member):** restores only that file; never clears siblings by `trash_root_id`.
  2. **Root directory in place (`trash_root_id == entry_id` and `dest == stored`):** keep flat `_restore_sets` (`WHERE trash_root_id IN (...)`); touch zero `vfs_segments` / `postures` rows.
  3. **Member directory in place (`trash_root_id != entry_id` and `dest == stored`):** `UPDATE ... WHERE trash_root_id = :b_root AND <bound_descendants(entry.c.path, profile)> AND deleted_at IS NOT NULL`, restoring `/d/sub/**` from that delete set alone while leaving `/d`, `/d/a.txt`, and earlier-deleted rows (different `trash_root_id`) deleted.
  4. **Any moved entry/dir (`dest != stored`):** collect deleted descendants sharing `trash_root_id` beneath `stored`; validate `MAX_PATH_LENGTH` and `profile.key_byte_budget` on `dest` and every rewritten descendant (emitting **`ErrorKind.unaddressable`** on overflow); authorize mapped descendant paths against `posture_beneath(dest)`; update root + descendants (`path`, `name`, `ext`, `parent_id`, `everyone_level = label_of(postures, new_path)`, `deleted_at=None`, `trash_root_id=None`, `name_generation=0`, `encoded`) inside `begin_nested()` catching `IntegrityError -> StaleSnapshot`; call `rehome_fs_rows` on moved root and **`move_postings`** synchronously on root + rewritten descendants.
- **`parents=True`:**
  - Any live non-directory ancestor along `ancestor_chain(dest)` refuses `wrong_kind(kind, ancestor, target=dest)` unconditionally, even with `parents=True`.
  - Deduplicate missing live ancestors across batch targets, mint shallowest-depth-first inside `begin_nested()` catching `IntegrityError -> StaleSnapshot` (`version=1`, `name_generation=0`, `encoded=True`, `owner_id=owner_for(authority)`, `everyone_level=labels[str(p)]`), call `insert_postings` + `insert_fs_rows`, bump only pre-existing live anchor parents, leave deleted directories at those paths untouched in trash, and omit implicitly minted parents from `Rows[Change].rows`.
- **Authorization (`ops.py` & `backend.py::restore`):**
  - Set `VERB_RUNGS["restore"] = Needs("read_write", create="read_write")`.
  - Strip trash heads before `checks.anonymous` and include `to` when given.
  - When `to is None` and `parents=True`: check create rights ONLY on actually missing ancestors being minted (preserving owner-floor restore under live `posture="none"` parents).
  - When `to is not None`: check create rights at `dest` (and `posture_beneath` for every mapped descendant path when restoring a directory).
  - Whenever `verdict` blames a missing ancestor of `dest`, re-word via `checks.missing(session, dest)` regardless of trash-path spelling (eliminating hidden-ancestor leaks).
- **Single-set `destroy` unchanged:** `destroy("/.vfs/trash/d/f.txt")` keeps `"inside a deleted tree; destroy its root"` + `TRASH_ROOT_KEY`.

### 3. Missing-folder restore hints (`result_errors.py`, `descent.py`, `render.py`)

- Add `TRASH_PATH_KEY: Final = "vfs.trash_path"` in `src/vfs/result_errors.py` (re-exported in `vfs.results.kinds`, excluded from `vfs.results.__all__`).
- In `ResultError.with_mount` / `without_mount`: rebase `data[TRASH_PATH_KEY]` with the same append-once overflow guard (`overflow.setdefault("trash_path", ...)`) used for `vfs.target`; strip mount on `without_mount`.
- In `descent.py` (`hinted` / `trashed_hint`) and `rights.py` (`Visibility.hint`): attach `TRASH_PATH_KEY: trash_path_of(str(error.path))` whenever `TRASHED_KEY` is attached on a `not_found` hint. Update `REPLAY["delete"]` in `src/vfs/ops.py` and key pins in `tests/results/test_facts.py` / `tests/results/test_results.py`.
- In `src/vfs/results/render.py::_error_line`: compute hint via `_error_hint(error, family, contract)`. Emit the missing-folder hint ONLY when `family == ErrorKind.not_found`, `error.severity == Severity.error`, `error.path is not None`, `isinstance(target, str) and target.startswith(str(error.path) + "/")`, and `"dest" not in data and "edge_type" not in data`:
  - Trashed ancestor (`data.get(TRASHED_KEY)`): `Restore {trash_path} first, or pass parents=True.` (reading `data.get(TRASH_PATH_KEY)` with mount-aware fallback if absent).
  - Absent/destroyed ancestor: `Create {error.path} first (mkdir {error.path}), or pass parents=True.`

## Tests (write first, confirm failure)

1. `tests/support/storage_contract.py` & `tests/storage/database/test_trash.py`:
   - Selective file restore out of a deleted directory (via `parents=True`, `to=`, and after `mkdir("/d")`): leaves siblings deleted, preserves `entry_id`, `versions()` + `read(version=1)`, edges, owner, and `executable`.
   - Selective subdirectory restore (`/d/sub` out of deleted `/d` with `parents=True` and `to="/moved_sub"`), preserving earlier-deleted files in `/d/sub` (different `trash_root_id`) as deleted.
   - Restore root directory to another path (`to="/d2"`) while `/d` is occupied: rebases descendants, updates `everyone_level` and `vfs_segments` (`glob`/`grep` find files at `/d2`, `rebuild()` reports zero segment drift), rejects descendant path overflow as `unaddressable`.
   - Validation & rights: `to` with `paths` (`invalid`), sub-mount `to="/m/.vfs/trash/x"` (`invalid`), cross-mount `to` (`cross_mount`), live file ancestor (`wrong_kind` even with `parents=True`), occupied `to` (`exists` with read-gated occupant), closed-posture directory `to=` refused (`permission_denied`), owner-floor `restore(parents=True)` under live `posture="none"` preserved, hidden ancestor leaks nothing on trash paths, `if_vid` + `request_key` with `to=` and `parents=True`.
   - Update `test_a_covered_target_rides_with_its_root_and_only_the_root_restores` and `test_only_a_root_restores`.
2. `tests/results/test_render.py` & `tests/results/test_facts.py` & `tests/results/test_results.py`:
   - Trashed ancestor hint (`Restore /.vfs/trash/d first, or pass parents=True.`, plus sub-mount `/m/.vfs/trash/d`) and destroyed/absent ancestor hint (`Create /d first (mkdir /d), or pass parents=True.`), two-level-deep ancestor, no false positive on `move` source-miss or `rmedge` warnings, `with_mount`/`without_mount` rebasing + overflow of `vfs.trash_path`.
3. `tests/test_params.py`, `tests/base/test_authority.py`, `tests/test_sync.py`, `tests/base/test_dispatch.py`:
   - All four faces (`AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession`, `sync_session.Session`) accept `to=` and `parents=True` cleanly.
