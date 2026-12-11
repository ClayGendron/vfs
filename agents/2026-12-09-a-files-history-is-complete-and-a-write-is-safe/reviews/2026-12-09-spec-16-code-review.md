# Adversarial Code Review — Spec 16 (`8db17d47`)

**Commit:** `8db17d47` ("Support selective member restore, to=/parents=, and missing-folder hints") on `a-files-history-is-complete-and-a-write-is-safe`
**Verdict:** **Needs fixes**

---

## High Severity (Blocking)

### 1. Security / Information Disclosure: `restore(..., to=...)` is a deterministic existence oracle for hidden directories, hidden files inside them, and hidden children in road-only directories
- **Where:** `src/vfs/storage/backends/database/trash.py` (`_RestoreLadder.verdict`, `restore_rows`) and `src/vfs/storage/backends/database/backend.py` (`DatabaseStorage.restore`)
- **Root cause:** Unlike `write`, `mkdir`, `move`, and `copy` — which gate their destination through `WriteGate.check(..., mode="create", parents=parents)` — `DatabaseStorage.restore` never runs `WriteGate` on `to`. Instead, `_RestoreLadder.verdict` inspects raw committed `live` rows at `dest` and `ancestor_chain(dest)` before destination visibility or create rights are checked, and `permit` only rewords missing-ancestor errors (when `verdict.path` is a strict prefix of `dest`), not `exists` at `dest` or `None` verdicts inside a hidden directory.
- **Probe evidence** (non-system user `ANN`; `/secret` is a live directory owned by `BOB` with `posture="none"` containing `/secret/existing.txt`; `/no_secret` has `posture="none"` and does not exist; `/road` has `posture="none"` with `ANN` granted `read` on `/road/visible` and hidden `/road/hidden.txt` owned by `BOB`):
  ```text
  # Baseline (write & move hide existence completely):
  write  /no_secret/x.txt:          [(ErrorKind.not_found, '/no_secret')]
  write  /secret/missing.txt:       [(ErrorKind.not_found, '/secret')]
  write  /secret/existing.txt:      [(ErrorKind.not_found, '/secret')]
  move   /no_secret/x.txt:          [(ErrorKind.not_found, '/no_secret')]
  move   /secret/missing.txt:       [(ErrorKind.not_found, '/secret')]
  move   /secret/existing.txt:      [(ErrorKind.not_found, '/secret')]
  write(parents) /no_secret/sub/x:  [(ErrorKind.permission_denied, '/no_secret')]
  write(parents) /secret/sub/x:     [(ErrorKind.permission_denied, '/secret')]
  write  /road/new.txt:             [(ErrorKind.permission_denied, '/road/new.txt')]
  write  /road/hidden.txt:          [(ErrorKind.permission_denied, '/road/hidden.txt')]

  # Broken (restore to= distinguishes every hidden state):
  restore to /no_secret/x.txt:      [(ErrorKind.not_found, '/no_secret')]
  restore to /secret/missing.txt:   [(ErrorKind.permission_denied, '/secret/missing.txt')]  <-- reveals /secret exists!
  restore to /secret/existing.txt:  [(ErrorKind.exists, '/secret/existing.txt')]            <-- reveals hidden file exists!
  restore(parents) /no_secret/sub/x:[(ErrorKind.permission_denied, '/no_secret')]
  restore(parents) /secret/sub/x:   [(ErrorKind.permission_denied, '/secret/sub')]          <-- reveals /secret exists!
  restore to /road/new.txt:         [(ErrorKind.permission_denied, '/road/new.txt')]
  restore to /road/hidden.txt:      [(ErrorKind.exists, '/road/hidden.txt')]                <-- reveals hidden child in road dir!
  ```
- **Suggested fix:** When `to is not None` and `dest != stored` (preserving owner-floor in-place restore when `to == stored`), validate `to` through `checks.check(session, [to], mode="create", parents=parents)` (ordered after confirming source visibility/rights so a hidden source still answers `not_found` on the source rather than probing `to`).

---

## Medium Severity

### 2. Anonymous callers get `permission_denied` instead of `unauthenticated` on closed destination descendants (`to=`) and closed minted ancestors (`parents=True`)
- **Where:** `src/vfs/storage/backends/database/trash.py` (`restore_rows`, lines 474–478 and 510–513)
- **Root cause:** `checks.anonymous(session, checked)` in `backend.py` only checks the top-level source and top-level `to`. When a deeper posture beneath `to` is closed or an intermediate missing ancestor under `parents=True` is closed, `restore_rows` unconditionally emits `denied(...)` (`permission_denied`) without checking `unauthenticated_at`.
- **Probe evidence:**
  ```text
  anon move    /d_live -> /dest2 (sub closed): [(ErrorKind.unauthenticated, '/dest2/sub')]
  anon restore /d      -> /dest  (sub closed): [(ErrorKind.permission_denied, '/dest')]
  anon restore /a/b/f.txt parents=True (/a closed, /a/b open): [(ErrorKind.permission_denied, '/a')]
  ```
- **Suggested fix:** Check `unauthenticated_at` on both the `mint_ids` loop and the `all_new_paths` loop, aligning with `admit_destinations`.

### 3. `_mint_missing_parents` hardcodes `"ext": None` on minted directories, breaking `ext=` filtering
- **Where:** `src/vfs/storage/backends/database/trash.py:918` (`_mint_missing_parents`)
- **Root cause:** `_mint_missing_parents` writes `"ext": None` instead of `"ext": ancestor.ext`. Every other directory creation/rename path stores `path.ext`.
- **Probe evidence:**
  ```text
  DB rows: [('/dir.ext', None), ('/dir2.ext', 'ext')]
  glob("*", ext=("d",), kind="directory"): ['/pkg2.d']   # /pkg.d silently missed!
  ```
- **Suggested fix:** Change `"ext": None` to `"ext": ancestor.ext`.

### 4. Inconsistent ladder precedence (`exists` before `not_found`) on `restore(nonexistent, to=live_occupant)`
- **Where:** `src/vfs/storage/backends/database/trash.py:326-334` (`_RestoreLadder.verdict`)
- **Root cause:** `_RestoreLadder.verdict` checks live occupancy at `dest` before checking `if row is None:`. For `Authority.system()`, restoring a nonexistent source to an occupied destination returns `exists` on `dest`, whereas for a non-`whole` caller, `permit` returns `not_found` on the source.
- **Probe evidence:**
  ```text
  system restore("/a/does_not_exist.txt", to="/live.txt"): [(ErrorKind.exists, '/live.txt')]
  ann    restore("/a/does_not_exist.txt", to="/live.txt"): [(ErrorKind.not_found, '/a')]
  ```
- **Suggested fix:** When `dest != stored`, check `if row is None:` before `self._live.get(str(dest))`.

---

## Low Severity / Notes

### 5. Rendered missing-folder hint advises `or pass parents=True.` on verbs that do not accept `parents=True`
- **Where:** `src/vfs/results/render.py:469-488` (`_error_hint`)
- **Detail:** `read`, `delete`, `move`, etc. emit `, or pass parents=True.` or `Create ... first` even though those verbs do not take `parents=True`. Scoping `, or pass parents=True.` and absent-ancestor creation hints to ops accepting `parents=True` (`{"write", "mkdir", "restore"}`, plus direct `render_errors` when `ops` is empty) avoids guiding agents into invalid retries.

### 6. Validation order on sub-mounts in `_route_restore_to`
- **Where:** `src/vfs/base.py:1397-1404` (`AsyncVirtualFileSystem._route_restore_to`)
- **Detail:** `_gate_entry` runs before `check_target_path(dest_terminal.rel, verb="write")`, so on a read-only sub-mount `restore("/m/a.txt", to="/m/.vfs/trash/x")` returns `read_only` before `invalid`. Swapping those two checks aligns sub-mount and root-mount behavior.

---

## Verified Clean
- Selective member restore & subsequent `destroy("/.vfs/trash/d")` leaves restored files/subtrees and earlier-deleted siblings intact.
- Directory restored into its own original descendant (`restore("/d", to="/d/sub", parents=True)`) works cleanly across `glob`, `grep`, `traverse`, and `rebuild`.
- Batch `restore(paths=[...], parents=True)` deduplicates shared missing parents and repoints `parent_id` and `fs` edges.
- Live occupant at source path with `to=`, in-place via `to=`, wildcard escaping, O(1) statement counts at 500-file scale, posture fence wiring (`watch_postures` + `hold_postures`), sub-mount `TRASH_PATH_KEY` rebasing/overflow, and static/lint gates all verified clean.
