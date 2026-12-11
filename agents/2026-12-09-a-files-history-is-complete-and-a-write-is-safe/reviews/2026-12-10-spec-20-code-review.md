# Code Review: Spec 20 (`29de3f6d` — Separate source and destination vid preconditions on move and copy)

**Verdict: Revise before landing.** The public API surface, parameter validation (`src/vfs/params.py`), router precondition splitting (`src/vfs/preconditions.py`, `src/vfs/base.py`), replay fingerprinting (`src/vfs/storage/backends/database/replays.py`, `backend.py`), sync facade (`src/vfs/sync.py`), and reference documentation match Spec 20 cleanly, and static gates (`ruff check`, `ruff format --check`, `ty check`, `tests/lint/test_code_shape.py`) pass. However, adversarial testing uncovered two High-severity defects in `src/vfs/storage/backends/database/topology.py` — a Postgres-reproducible authorization race leaking post-revocation vids and two chained-batch paths leaking rolled-back synthetic vids — plus one Medium-severity retryability defect in `src/vfs/pairs.py` and two Low-severity findings.

---

## High-Severity Findings

### H-1. Missing post-gate `admit(...)` on `src_row` before `if_vids` and self-transfer `if_dest_vids` checks leaks revoked vids on Postgres

- **Locations:** `src/vfs/storage/backends/database/topology.py:215,234-251`; contrast `src/vfs/storage/backends/database/topology.py:278-287` and `src/vfs/storage/backends/database/authorized.py:6-8,244-250`.
- **Issue:** In `transfer_rows`, after `gate_transfer` passes (`topology.py:185`) and `seam("transfer:post-snapshot")` runs (`topology.py:194`), `src_row` is re-read via `point_row(session, entry, str(src), _SOURCE_COLUMNS)` (`topology.py:215`), which fetches `owner_id` and `everyone_level`. Neither the `src_required` check (`topology.py:234-242`, now enabled for `copy` as well as `move`) nor the `dest == src` `replace=True` `dest_required` check (`topology.py:243-251`) invokes `admit(...)` on `src_row` before comparing vids or building `occupant_exists`. Because `fenced()` (`authorized.py:247`) calls `hold_rights()` only when `result.success` is `True`, a refusal returned directly from `required_refusal`, `stale_vid`, or `occupant_exists` bypasses the rights fence. On Postgres (`READ COMMITTED`), a rival posture narrowing and file update committed between `gate_transfer` and `point_row` causes the caller to receive the post-revocation `version` and `vid` (or an `exists` confirmation of a now-hidden file) instead of raising `StaleSnapshot(BEYOND_RIGHTS)` and redriving into a fresh gate that refuses `not_found`.
- **Repro (verified against Postgres 19 at `VFS_TEST_POSTGRES_URL`):**
  1. **Source `if_vids` race on `copy`:** With root posture `"none"`, `/open` granted `add` to `alice`, `/pub` posture `"read"`, and `/pub/a.txt` at `v1`, run `storage.copy(operations=[ResolvedPair(Path("/pub/a.txt"), Path("/open/out.txt"))], if_vids={Path("/pub/a.txt"): v1}, authority=alice)`. Install a `transfer:post-snapshot` seam handler that executes `set_posture("/pub/a.txt", "none", authority=SYSTEM)` followed by `write("/pub/a.txt", "secret-v2", authority=SYSTEM)` (producing `version=2`, `vid=v2`).
     - **Observed:** `ErrorKind.conflict` at `"/pub/a.txt"` with `data={"version": 2, "vid": v2}` (`v2` leaked).
     - **Expected:** `StaleSnapshot` redrive into a fresh gate returning `ErrorKind.not_found` at `"/pub/a.txt"` with no vid.
  2. **Self-transfer `if_dest_vids` race on `copy(replace=True)`:** With `/pub2` posture `"contribute"` and `/pub2/b.txt` at `vb1`, run `storage.copy(operations=[ResolvedPair(Path("/pub2/b.txt"), Path("/pub2/b.txt"))], replace=True, if_dest_vids={Path("/pub2/b.txt"): vb1}, authority=alice)` with the same seam handler narrowing `/pub2/b.txt` to `"none"` and writing `vb2`.
     - **Observed:** `ErrorKind.conflict` at `"/pub2/b.txt"` with `data={"version": 2, "vid": vb2}` (`vb2` leaked). Running the same race with `if_dest_vids={Path("/pub2/c.txt"): ABSENT}` returns `ErrorKind.exists` at `"/pub2/c.txt"` (disclosing existence of a hidden path) rather than `ErrorKind.not_found`.
- **Fix:** Immediately after the `ROOT` check (`topology.py:233`, before line 234), re-judge `src_row` at its source rung: `admit(judging(session, needs.primary if op == "move" else needs.passing or needs.primary), [src_row])`. Inside `if dest == src:` when `replace` is `True` (before line 244), re-judge `src_row` at its destination rung: `admit(judging(session, needs.replaced if src_row["kind"] == "file" else needs.create), [src_row])` (mirroring `WriteGate._decide` in `rights.py:935-940` and the `dest != src` path in `topology.py:278-279`). Pin both races with `transfer:post-snapshot` seam tests in `tests/storage/database/test_topology.py`.

### H-2. Rolled-back synthetic vids and uncommitted entries leak on chained self-transfers and directory copy/move descendants

- **Locations:** `src/vfs/storage/backends/database/topology.py:243-251,368-369,395,693,782`.
- **Issue:** Spec 20 §3 introduces `mutated_own` so a chained batch refuses `ErrorKind.invalid` rather than surfacing a rolled-back mid-batch vid. Two paths bypass this guard and leak uncommitted state after transaction rollback:
  1. **Chained self-transfer with `if_dest_vids` (`topology.py:243-251`):** When Pair 1 moves, updates, or creates a row at `/b` (adding its `entry_id` to `mutated_own`), Pair 2 `("/b", "/b")` with `replace=True` and `/b` in `if_dest_vids` does not check `src_row["entry_id"] in mutated_own` (unlike `dest != src` at line 274 and `src_req` at line 235). It evaluates `dest_req` against the uncommitted mid-batch `src_row`, rolls back the batch, and returns `stale_vid` (`ErrorKind.conflict`) or `occupant_exists` (`ErrorKind.exists`) carrying the rolled-back synthetic version/vid/hash.
  2. **Copied and moved directory descendants omitted from `mutated_own` (`topology.py:368-369,395,693,782`):** `_execute_copy` adds all newly minted subtree entry IDs (`id_map.values()`) to `own` (line 782), but `transfer_rows` only adds the root `landed` to `mutated_own` (line 395). Likewise, `_rewrite_descendants` adds moved descendants to `own` (line 693) without adding them to `mutated_own`. A later pair referencing a copied or moved descendant path with `if_vids` (or `if_dest_vids` on a self-pair) skips the `mutated_own` guard and returns `ErrorKind.conflict` carrying a rolled-back synthetic ULID's vid (or a moved child's vid at a path that does not exist after rollback).
- **Repros (verified on `InMemoryStorage`):**
  1. `storage.move(operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt")), ResolvedPair(Path("/b.txt"), Path("/b.txt"))], replace=True, if_dest_vids={Path("/b.txt"): vb})` -> `ErrorKind.conflict` at `"/b.txt"` with `data={"version": 2, "vid": "<rolled-back ea@2 vid>"}` (committed `/a.txt` and `/b.txt` remain at version 1).
  2. `storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt")), ResolvedPair(Path("/b.txt"), Path("/b.txt"))], replace=True, if_dest_vids={Path("/b.txt"): vb})` -> `ErrorKind.conflict` at `"/b.txt"` with `data={"version": 2, "vid": "<rolled-back eb@2 vid>"}`.
  3. `storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/new.txt")), ResolvedPair(Path("/new.txt"), Path("/new.txt"))], replace=True, if_dest_vids={Path("/new.txt"): ABSENT})` (with `/new.txt` absent) -> `ErrorKind.exists` at `"/new.txt"` with `data={"kind": "file", "version": 1, "vid": "<synthetic ULID vid>", "content_hash": ...}`, while `stat("/new.txt")` fails after rollback. The same leak occurs on `storage.move` with the same pairs and `if_dest_vids={Path("/new.txt"): ABSENT}` (leaking `version=2` of `ea`).
  4. `storage.copy(operations=[ResolvedPair(Path("/d1"), Path("/d2")), ResolvedPair(Path("/d2/f.txt"), Path("/out.txt"))], if_vids={Path("/d2/f.txt"): wrong})` (and with `ABSENT`) -> `ErrorKind.conflict` at `"/d2/f.txt"` with `data={"version": 1, "vid": "<synthetic ULID vid>"}`, while `/d2/f.txt` does not exist after rollback.
  5. `storage.move(operations=[ResolvedPair(Path("/d1"), Path("/d2")), ResolvedPair(Path("/d2/f.txt"), Path("/out.txt"))], if_vids={Path("/d2/f.txt"): wrong})` -> `ErrorKind.conflict` at `"/d2/f.txt"` with `data={"version": 1, "vid": "<vid of /d1/f.txt>"}`, reporting a vid at a path that does not exist after rollback.
- **Fix:**
  - Record all moved descendants (`_rewrite_descendants`) and all copied subtree IDs (`_execute_copy`) in `mutated_own` alongside `own`.
  - In `if dest == src:` (`topology.py:244`), before evaluating `dest_req` against `src_row`, refuse `ErrorKind.invalid` when `src_row["entry_id"] in mutated_own` (e.g., `classified(ErrorKind.invalid, dest, detail="if_dest_vids names a destination that an earlier pair in this call already moved or wrote")`).

---

## Medium-Severity Findings

### M-1. Cross-mount `copy` mid-copy replacement of a guarded source by a directory returns `retryable=True`

- **Locations:** `src/vfs/pairs.py:320-325`.
- **Issue:** Spec 20 §4 requires mid-copy drift on a guarded source (`src_vids`) to return a non-retryable conflict (`retryable=False`) because resending the call with the same `if_vid` cannot succeed once the guarded file is gone. `_read_page_bodies` handles version/vid/source drift at lines 340-344 with non-retryable `stale_vid`, but when a rival deletes a guarded source file and creates a directory at that path between `_size_group` and `_read_page_bodies`, lines 321-323 classify `_is_dir_wrong_kind(err)` with `retryable=True` unconditionally.
- **Repro (verified on `AsyncVirtualFileSystem` with two `InMemoryStorage` mounts):** Intercepting the second `src_mount.read` during `fs.copy("/src/a.txt", "/dst/dir_swap.txt", if_vid=va)` to delete `/a.txt` and `mkdir("/a.txt")` returns `ErrorKind.conflict`, `path="/src/a.txt"`, `retryable=True`, `message="Conflict: source changed to a directory during copy"`. Retrying with `if_vid=va` deterministically fails with non-retryable `ErrorKind.cross_mount`.
- **Fix:** Build `rel_by_full = {p.src_full: p.src_rel for p in page}` before the read loop in `_read_page_bodies` and set `retryable=not (err.path in rel_by_full and rel_by_full[err.path] in src_vids)` at line 323.

---

## Low-Severity Findings

### L-1. Single-form `fs.copy("/", "/backup", if_vid=...)` emits a misleading key-membership error instead of the root-directory error

- **Locations:** `src/vfs/pairs.py:178`; `src/vfs/preconditions.py:84`; `src/vfs/base.py:2832`.
- **Issue:** `plan_two_path` resolves copy sources with `mutation=False` (`pairs.py:178`), so `Path("/")` enters `plan.sources` (without `if_vid`, `transfer_rows` refuses it as `Invalid: copy: the root directory may be neither source nor destination` with `path="/"`). However, `required_by_mount` resolves every key with `mutation=True` (`preconditions.py:84`), which rejects `"/"` (`path=None`). Single-form `fs.copy("/", "/backup", if_vid=vid)` therefore returns `ErrorKind.invalid` with `path=None` and `"each key of if_vids must be the path of a source in copies"`, contradicting the caller's own `src="/"`.
- **Fix:** Parameterize `required_by_mount(..., mutation: bool = True)` and pass `mutation=op == "move"` for `src_required` in `_route_pairs` (matching `pairs.py:178`).

### L-2. Direct-storage replay non-claim lacks a dedicated test, and `topology.py` has 1 line of headroom under the 1,000-line ceiling

- **Locations:** `tests/storage/database/test_topology.py:1124-1128`; `tests/storage/database/test_replays.py:353-381`; `src/vfs/storage/backends/database/topology.py:999`.
- **Issues:**
  1. Spec 20 §3 and Verification require that direct `storage.move` / `storage.copy` with `replace=False`, `if_dest_vids` (including `{}`), and `request_key` refuses `ErrorKind.invalid` **before** `self._keyed(...)` without claiming a replay row. Probe verification confirmed `backend.py:1725-1728` satisfies this (a subsequent valid call reusing the same `request_key` succeeds), but neither `test_topology.py:1124-1128` nor `test_replays.py` passes `request_key` to pin that invariant.
  2. `src/vfs/storage/backends/database/topology.py` stands at 999 lines (the cap in `tests/lint/test_code_shape.py` is 1,000). Adding the H-1 and H-2 fixes will exceed 1,000 lines unless helper lines are compacted or a small helper is extracted.

---

## Verified Clean Areas

- **Ingress & facade parity:** `src/vfs/params.py`, `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/storage/protocol.py`, and `tests/base/test_authority.py` match Spec 20 §1 and §5 across single and batch forms, parameter ordering before `request_key` and `authority`, `ShapeRule` pairs, and `Requires(..., "replace", True)` including empty `{}`.
- **Router precedence & fan-out:** `_route_pairs` enforces `invalid` before `unsupported`, rejects empty batches with non-empty `if_vids` or `if_dest_vids`, includes both `src_mount` and `dest_mount` in `vid_mounts`, and filters `mount_src_vids`/`mount_dest_vids` cleanly across mixed in-mount and cross-mount batches (including shared source paths).
- **Replay digests & canonicalization:** `replays.py` `_canonical` accepts arbitrary `Mapping` instances (`MappingProxyType` matches `dict` identically, `{}` canonicalizes to `None` under `replace=True`, and `if_vids` vs `if_dest_vids` produce distinct fingerprints); direct `replace=False` with `if_dest_vids={}` and `request_key` does not claim a replay row.
- **Synchronous authorization & non-disclosure:** `gate_transfer` (`authorized.py:488-490`) enforces `needs.replaced` on self-transfers with `replace=True` (refusing non-owners with `read` or `add` posture); hidden source/destination paths and missing-source + hidden-destination pairs leak zero metadata on both in-mount and cross-mount calls.
- **Cross-mount copy semantics:** `_size_group` precedence (`not_found` for missing source even under `if_vid=ABSENT`, `cross_mount` for directory source even under stale `if_vid`), identical-body destination (`stale if_dest_vid` -> `unchanged`, `stale if_vid` -> `conflict`), single-form `if_dest_vid` over a live directory (`conflict` / `exists`), binary source files, and mid-copy version/vid drift (`stale_vid`, `retryable=False`) behave as specified.
- **Standards & static checks:** `ruff check`, `ruff format --check`, `ty check`, and `tests/lint/test_code_shape.py` (35/35) pass with zero errors; no spec numbers or `agents/`/`context/` references appear in modified `src/` or `documentation/` files; docstrings and reference docs are consistent.
