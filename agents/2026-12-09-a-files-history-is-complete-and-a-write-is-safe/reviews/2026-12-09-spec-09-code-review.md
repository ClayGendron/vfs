# Adversarial code review: Spec 09 (`d9463e42`)

Reviewed on 2026-12-09 against commit `d9463e42` on branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Needs fixes before landing (1 High, 1 Medium, 2 Low).

## Findings

### High

1. **Delete + recreate at `version=1` between sizing and body read bypasses the drift guard (`src/vfs/pairs.py:330-337, 387-393`).**
   - `_read_page_bodies` checks `row.version != sizing_row.version` and `(row.source == "bytes") != was_bytes`, but omits `row.vid != sizing_row.vid`.
   - If a rival deletes a `version=1` file (`executable=True`) and creates a new file at the same path (`version=1`, `executable=False`, new `vid`) between the sizing read and the body read, the drift check passes and `copy_across_mounts` copies the stale `executable` bit from the deleted file onto the new file's body.
   - Fix: Check `row.vid != sizing_row.vid` in `_read_page_bodies` and include `"vid": row.vid` in the conflict `data` when present.

### Medium

2. **`_probe_absent` silently swallows non-`not_found` `stat` failures (`src/vfs/pairs.py:248-262, 374-379`).**
   - When `dest_mount.stat(...)` fails with a non-`not_found` error (`unavailable`, `timeout`, `backend_unavailable`, `permission_denied`), `_probe_absent` discards the error and returns an empty `absent` set, which can silently strip `+x` from a newly created executable file (if the subsequent `write` succeeds) or run offload hashing on a closed/failed mount before `write` fails.
   - Fix: Return `(set[Path] | None, list[ResultError])` from `_probe_absent`; retain non-fatal warnings and fail the group before hashing/writing on any fatal non-`not_found` error.

### Low

3. **No direct Rust unit test for `MemoryHost` rejecting `replace: false` onto existing targets (`crates/vfs-shell/src/host/memory.rs:487-529`).**
   - Shell `-n` short-circuits via `stat`, so `MemoryHost::handle`'s `replace: false` `HostError::Exists` guards were not exercised directly.
   - Fix: Add a unit test in `crates/vfs-shell` calling `MemoryHost::handle` with `replace: false` for file copy, directory copy, and move.

4. **Duplicate sources within one page are hashed once per destination (`src/vfs/pairs.py:380-381`).**
   - Hashing `unique_srcs = list(dict.fromkeys(p.src_full for p in page))` once and looking up `metrics_by_src[pair.src_full]` avoids redundant SHA-256 work on fan-out batches.
