# Adversarial code review: Spec 07 (in-mount transfer replacement)

Reviewed commit `203b1924` against [07-transfer-replace.md](../07-transfer-replace.md).

**Verdict: Needs fixes before landing** (2 High, 2 Medium, 1 Low).

## Findings

### High

1. **Damaged or unhashed source whose actual bytes match a healthy occupant skips version minting, corrupting the prior healthy version on the next write** (`src/vfs/storage/backends/database/versions.py:241-242`, `mint_replaced_copy_version`).
   - The early return for a pure `mime_type` change checks `old_source == new_source and src_actual_digest is not None and m.digest == src_actual_digest`, without checking that `src` is also healthy (`src_full["content_hash"] == src_actual_digest`).
   - When a damaged or unhashed source whose actual bytes match the healthy occupant replaces it, `vfs_entries` advances to version 2 with the source's corrupted or `None` `content_hash`, while `mint_replaced_copy_version` returns `[]` and leaves version 1 as the only `body_is_live=True` row in `vfs_versions`.
   - On the next write, `_mint_replaced` reads `staged.base_content_hash` from `vfs_entries`, overwrites version 1's `content_hash` with the corrupted hash, and emits a false `vfs.unavailable.integrity` warning blaming version 1. Reading version 1 then fails permanently with `vfs.unavailable.integrity`.
   - **Fix:** Require `src_full["content_hash"] == src_actual_digest` in the pure-`mime_type` skip condition.

2. **Rename-to-self (`dest == src`) omits `own.add(src_row["entry_id"])`, bypassing the `own` guard and corrupting `result.rows[0]`** (`src/vfs/storage/backends/database/topology.py:208-211`, `transfer_rows`).
   - In a replacing batch such as `[("/a.txt", "/a.txt"), ("/b.txt", "/a.txt")]`, Pair 1 appends an `unchanged` pending row without registering `src_row["entry_id"]` in `own`. Pair 2 then replaces `/a.txt`, and `observe_final` overwrites both pending rows with the post-Pair-2 row, causing `result.rows[0]` to report `status="unchanged"` alongside Pair 2's `version`, `size_bytes`, `content_hash`, and `vid`.
   - **Fix:** Add `own.add(src_row["entry_id"])` in the `dest == src` branch.

### Medium

3. **`_execute_replace_copy` omits `chunk_generation=None` and `link_generation=None`, leaving stale markdown links after replacing with an unhashed source** (`src/vfs/storage/backends/database/topology.py:789-800`).
   - Replacing a previously indexed `.md` occupant with an unhashed `.md` source (`content_hash=None`) leaves `link_source_hash == None == content_hash` and `link_generation == current_generation`, so `extract_link_work` (`src/vfs/storage/backends/database/links.py:74`) skips the file on `refresh()`.
   - **Fix:** Set `chunk_generation=None` and `link_generation=None` in `_execute_replace_copy` (matching `acceptance.py:405-408`), and guard `links.py:74` with `row.content_hash is not None`.

4. **Large-body hashing and measurement in replacing copy run inline on the event loop** (`src/vfs/storage/backends/database/topology.py:778`, `src/vfs/storage/backends/database/versions.py:188,220`).
   - `content_digest` and `_measure_raw` run synchronously on the event loop even for bodies `>= MEASURE_OFFLOAD_BYTES`.
   - **Fix:** Offload hashing and measurement via `offload_pool()` when body size `>= MEASURE_OFFLOAD_BYTES`.

### Low

5. **Anonymous `replace=False` vs `replace=True` divergence under `posture in ("add", "contribute")` on hidden files and visible directories** (`src/vfs/storage/backends/database/rights.py:884-893`).
   - `mode="replace"` checks `key in seen and rows[key]["kind"] == "file"` and returns `vfs.exists`, whereas pre-existing `mode="create"` checks `key not in rows` and returns `vfs.unauthenticated`. `mode="replace"` follows the spec and is strictly tighter against disclosure; noted for parity awareness.

## Verified clean

- Hidden-occupant non-disclosure for named callers and road directories, owner floor under `posture=none`, and all 6 anonymous postures.
- Posture-watch avoidance (`_WATCHED_KEY` absent on pure replacing copy, armed on mixed batch) and mid-window race redrives (`transfer:post-snapshot`, `transfer:post-collect`, file-to-dir source swap).
- Replacing copy non-laundering, metadata-gap archive attribution, cross-source body table cleanup (`vfs_content` <-> `vfs_blobs` with renderings), non-UTF-8 text fallback, rollback warning drop, and `request_key` replay preserving warnings.
- Replacing move tombstone creation, edge preservation, `ext`/`everyone_level` update, subtree descendant `own` guard, all four faces, multi-mount trait gating, Postgres SQL compilation, and lint/format/type/line-baseline gates.
