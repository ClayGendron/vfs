# In-mount transfer replacement: `move` and `copy` take `replace=True`

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe` at `f57a2e4a`, amended after [spec design review](reviews/2026-12-09-spec-07-design-review.md). This is the first small spec of piece 3 in [this work directory](overview.md), adapting [the 2026-11-25 `replace=` draft](../2026-11-25-move-and-copy-take-replace-and-a-move-keeps-the-moved-file/spec.md) (`167-7`, roadmap story F4, rulings D7 and D55) to today's tree: free deleted names (`name_generation`), `executable`, body-start `vfs_versions` rows (`01-body-start-attribution-and-diff-stats.md`), and non-laundering writes (`05-non-laundering-writes.md`).

## The outcome wanted

Programmatic callers and pipelines can atomically replace an existing file during an in-mount `move` or `copy` by opting in with `replace=True`:

```python
# Atomic move: keeps draft.md's entry_id, history, and edges at final.md;
# old final.md is soft-deleted into /.vfs/trash/proj/final.md and stays restorable.
await fs.move("/proj/draft.md", "/proj/final.md", replace=True, authority=who)

# Replacing copy: keeps notes.md's entry_id, owner_id, and executable bit;
# old notes.md body is archived in vfs_versions (with integrity warning if damaged).
await fs.copy("/proj/template.md", "/proj/notes.md", replace=True, authority=who)

# Directories never replace: stays vfs.exists.
await fs.move("/proj/dir_a", "/proj/dir_b", replace=True, authority=who)
```

Without `replace=True`, both verbs continue to refuse any live occupant with `vfs.exists`, preserving Plan 9 `wstat` conservatism on the Python API.

## Builds on

- Landed free deleted names (`src/vfs/storage/backends/database/trash.py:532`, `name_generation` unique key on live rows alone).
- [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md) & [05-non-laundering-writes.md](05-non-laundering-writes.md) — in-place body-start version completion, raw-octet archival, and damaged pre-image warnings.
- Existing `SupportsMutation`, `VERB_RUNGS`, `GateMode`, and `TRAIT_KEYS`/`TRAIT_VALUES`.

## What the code does today

- `move` and `copy` take no `replace` parameter on `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession`, `Session`, `PARAMS`, or `SupportsMutation` (`src/vfs/base.py:1515-1585`, `src/vfs/params.py`, `src/vfs/storage/protocol.py`).
- `transfer_rows` (`src/vfs/storage/backends/database/topology.py:208-210`) refuses every live occupant at `dest` with `already_exists(dest, target=src)`, and `point_row` fetches only `SNAPSHOT_COLUMNS`.
- `gate_transfer` (`src/vfs/storage/backends/database/authorized.py:457`) judges every destination in `"create"` mode; `Needs` (`src/vfs/ops.py:160`) has three fields (`primary`, `create`, `passing`) and `GateMode` (`src/vfs/storage/backends/database/rights.py:177`) has four modes (`modify`, `upsert`, `create`, `read`).
- `trash._tombstone_roots` (`src/vfs/storage/backends/database/trash.py:532`) is private to `trash.py`; `PendingRow.status` (`src/vfs/storage/backends/database/serialized.py:112`) is `Literal["created", "unchanged"]`.

## Decisions

1. **Add keyword-only `replace: bool = False` to `move` and `copy` on all four faces, `PARAMS`, and `SupportsMutation`.**
   - Signatures:
     - `move(src=None, dest=None, moves=None, *, replace: bool = False, if_vid=None, if_vids=None, request_key=None, authority=None) -> Rows[Change]`
     - `copy(src=None, dest=None, copies=None, *, replace: bool = False, request_key=None, authority=None) -> Rows[Change]`
     - Session twins carry `replace: bool = False` (without `authority`/`if_vid`/`if_vids`).
   - Add `ParamSpec("replace", "bool", nullable=False, default=False, doc="land on an occupied file: a move deletes it, restorably; a copy writes over it")` to `PARAMS["move"]` and `PARAMS["copy"]`. Non-bool values fail at `_gate_params` with `invalid` before dispatch.
   - `SupportsMutation.move` and `SupportsMutation.copy` gain `replace: bool = False`. The router forwards `replace=True` only when requested, so storages that do not declare `transfer_replace` never see the keyword.
   - `replace` applies uniformly to every pair in a batch and is included in the `request_key` replay fingerprint on `DatabaseStorage.move` and `DatabaseStorage.copy` (updating `PINNED_FINGERPRINTS` in `tests/storage/database/test_replays.py`).
   - Update `move`, `copy`, `Needs`, and `SupportsTraits` docstrings (noting on `move` that pipelines replacing bodies at scale should prefer `write` or `copy(replace=True)` to avoid unbounded tombstones).

2. **Declare the `transfer_replace` trait and gate in-mount `replace=True` at the router.**
   - Add `"transfer_replace"` to `TraitKey` / `TRAIT_VALUES` (`src/vfs/storage/protocol.py`) with single value `"undoable"`.
   - `DatabaseStorage` declares `"transfer_replace": "undoable"` on every dialect (including `GENERIC`).
   - Add `transfer_replace_refusal(mounts)` in `src/vfs/mounts.py` checking `isinstance(storage, SupportsTraits) and storage.traits().get("transfer_replace") == "undoable"`. In `_route_two_path`, when `replace=True`, call `transfer_replace_refusal(mounts.values())` right beside `replay_refusal` (after per-pair checks and `routed_vids`, before `gather_settled`); any incapable mount is refused `ErrorKind.unsupported` at the mount's path (`detail="the storage mounted here cannot replace a file at a transfer's destination"`) with zero storage calls. (Cross-mount `copy` pairs in Spec 09 do not require `transfer_replace` on the destination mount because they dispatch `write`.)

3. **`replace=True` applies only to file-over-file pairs.**
   - A pair is a **replacing pair** only when both the live source and the live occupant at `dest` have `kind == "file"`.
   - Directory over directory, file over directory, and directory over file all continue to answer `ErrorKind.exists` at `dest` (target `src`) with zero mutation.
   - A destination holding only tombstones is free and runs as a plain transfer. Rename-to-self (`dest == src`) remains `status="unchanged"` with zero mutation.

4. **Judge the replaced file at the verb's replacement rung without leaking hidden occupants or breaking anonymous/owner-floor rules.**
   - Add `replaced: Rung | None = None` to `Needs` (`src/vfs/ops.py`). Set `VERB_RUNGS["move"] = Needs("read_write", create="add", replaced="read_write")` (matching `VERB_RUNGS["delete"].primary`) and `VERB_RUNGS["copy"] = Needs("read_write", create="add", passing="read", replaced="contribute")` (matching `VERB_RUNGS["write"].primary`).
   - Add `"replace"` to `GateMode` (`src/vfs/storage/backends/database/rights.py`). Under `replace=True`, `gate_transfer` judges destinations in `"replace"` mode with exact rules in `WriteGate`:
     - `_slot("replace") -> needs.create`; `creating = mode in ("create", "upsert", "replace")` (so absent destinations, batch-minted ancestors, road-directory checks, and hidden occupants all evaluate identically to `"create"`).
     - `_lowest(key, rows, seen, mode)` for `"replace"`: returns `needs.replaced` when `key in seen and rows[key]["kind"] == "file"`, else `needs.create` (never inspects hidden rows in `rows - seen`, and never falls through to `needs.primary` so anonymous `copy(replace=True)` works under `"contribute"` and fails `unauthenticated` under `"add"`).
     - `_decide` for `key in seen` and `mode == "replace"`: `held = needs.replaced if rows[key]["kind"] == "file" else needs.create`, with the owner floor riding for visible files.
     - Hidden live occupants (caller cannot `list`) evaluate identically to `replace=False`; if creation passes, ladder step 3 refuses bare `exists` with zero data, disclosing nothing.

5. **Unified per-pair occupant ladder under `replace=True` (in exact order).**
   Under `replace=True`, `point_row(session, entry, str(dest), ...)` selects `(*SNAPSHOT_COLUMNS, "owner_id", "everyone_level", "content_hash", "source", "mime_type", "lines")`. After source lookup, root check, source `if_vid` check (`op == "move"`), rename-to-self check, and destination parent check:
   1. **No live occupant (`occupant is None`):** *(Spec 08 adds concrete-`Vid` absent check here)* -> plain transfer.
   2. **Kind check:** Source or occupant is not a file (`kind != "file"`) -> `already_exists(dest, target=src)`.
   3. **Visibility check:** `listing = judging(session, "list")`; if `listing is not None and not listing.admits(str(dest), occupant["owner_id"], occupant["everyone_level"])` -> `already_exists(dest, target=src)` (bare, zero occupant metadata).
   4. **`own` guard:** `occupant["entry_id"] in own` -> `ErrorKind.invalid` at `dest` (`detail="the destination holds a file this call already moved or made there"`), failing the batch whole.
   5. **Re-admit visible occupant:** `admit(judging(session, needs.replaced), [occupant])` — raises `StaleSnapshot` to redrive into `gate_transfer`'s `permission_denied` if an occupant arrived or rights narrowed mid-window, while proving the caller holds `needs.replaced` (or owner floor) before any precondition or no-op check runs.
   6. *(Reserved for Spec 08 destination `if_vids` check.)*
   7. `await seam("transfer:post-collect")`, then execute replacing move (Decision 6) or replacing copy (Decision 7).

6. **Replacing `move`: tombstone the occupant in place and keep the moved file's identity.**
   - Rename `trash._tombstone_roots` to `trash.tombstone_roots` and call it after `seam("transfer:post-collect")` inside the serialized transfer transaction with the occupant's `(entry_id, version)` claim before the move's root claim. Propagate any returned `ResultError` (e.g. unverifiable `GENERIC` dialect); a guard miss raises `StaleSnapshot` and redrives.
   - The replaced occupant stays at its own path as a deleted row (`deleted_at = now`, `trash_root_id = occ_id`, `name_generation = occ_db_id`, `version = occ_version + 1`, `encoded` demoted), keeping its body, edges, postings, and version rows, visible at `/.vfs/trash/<dest>` and restorable once `<dest>` is free.
   - The moved source keeps its `entry_id`, version history, edges, owner, and `executable` bit, takes `dest`'s path and posture label, and lands at `src.version + 1`.
   - Parent bumps match plain move (source parent + dest parent, zero extra bump from tombstoning the occupant).
   - Return one `Change` row for the pair: moved file at `dest`, `status="created"`, `version = src.version + 1`. The tombstoned occupant is not emitted as a second row.

7. **Replacing `copy`: update the occupant in place, keep its identity/owner/`executable`, archive its displaced body without laundering, and skip unnecessary posture/create locks.**
   - **No posture lock or create gate:** Because a replacing copy updates an existing row in place and keeps `occ["everyone_level"]`, it skips `destination_postures` (never arming `watch_postures`/`hold_postures` behind an open `set_posture`) and skips `admit_created` (so owner-floor replacements succeed even when the owner lacks `"add"`).
   - **What stays on the occupant row:** `entry_id`, `owner_id`, `created_at`, `path`, `parent_id`, `everyone_level`, `ext`, **`executable`** (matching Unix `cp` onto an existing file), edges, and path postings.
   - **Single guarded read of `src` body (after `seam("transfer:post-collect")`):** Read `src`'s authoritative body (and bytes rendering if any) once using raw-octet SQLite `CAST` when `profile.content_bytes`, joined against `vfs_entries` with `(entry_id == src_id, version == src_version, content_hash == src_hash)` (`StaleSnapshot` if `src` moved or changed mid-window).
   - **Apparent no-op check (non-laundering):** If `occ["content_hash"] is not None`, `occ["content_hash"] == src["content_hash"]`, `occ["source"] == src["source"]`, and `occ["mime_type"] == src["mime_type"]`, read `occ`'s authoritative body joined with `(entry_id == occ_id, version == occ_version, content_hash == occ_hash)` (`StaleSnapshot` on shift). Emit `status="unchanged"` at `occ["version"]` and add `occ_id` to `own` **only** if `occ`'s body is present, hashes to `occ["content_hash"]`, AND `src`'s body is present and byte-equal to `occ`'s raw body. Otherwise proceed with replacement so damaged occupants or damaged sources are never laundered!
   - **Material update:** Guarded `serialized.claim` on `(occ_id, occ_version)` and `deleted_at IS NULL` (propagating any `ResultError`) updating `content_hash` (from `src`, unlaundered — stays `None` if `src` is unhashed), `mime_type`, `source`, `size_bytes`, `lines`, render stamps/dimensions from source, resetting index flags (`chunked=False`, `encoded=False`, `indexable=False`, `indexed_epoch=None`, `chunk_source_hash=None`, `link_source_hash=None`), `version = occ_version + 1`, `updated_at = now`. (Zero parent directory version bump.) Widen `PendingRow.status` in `serialized.py` to `Literal["created", "updated", "unchanged"]`.
   - **History archival (Piece 1/2 alignment, source-fault safe):**
     - Measure `occ`'s displaced pre-image (reusing the body already read in the no-op check if present, else reading once with raw SQLite `CAST`) and compare against **`src`'s actual body digest** (never `src["content_hash"]`, and never skipping when `src`'s body is missing).
     - Skip minting a new body-start row **only** when `occ` is healthy, `occ["source"] == src["source"]`, `src`'s body is present, and `occ_actual_digest == src_actual_digest` (pure `mime_type` change — keeps existing `body_is_live=True` row, matching `write`).
     - Otherwise complete `occ`'s existing `body_is_live=True` row in place (preserving original writer, subjects, timestamp, and diff stats; preserving raw SQLite octets and emitting `ErrorKind.integrity` `Severity.warning` naming `archived_version` if `occ`'s pre-image was damaged, missing, or unhashed), and insert the new `body_is_live=True` row at `occ_version + 1` credited to the caller with `vfs_versions.content_hash = src["content_hash"] or src_actual_digest or content_digest(b"")` (keeping `NOT NULL` even when `src` is unhashed/missing) and text diff stats `(lines_added, lines_removed)` when both old and new bodies are valid UTF-8 text (decoding raw SQLite `src` text with `UnicodeDecodeError -> None`, yielding `(None, None)` on binary/source-switch/invalid UTF-8/missing `src`).
   - **Body replacement:** Delete `occ`'s rows from both `vfs_content` and `vfs_blobs` and insert `src`'s already-fetched body rows (if present — a missing `src` body leaves no body row, preserving the fault) with raw SQLite octets preserved.
   - Add `occ_id` to `own`. Return `Change` at `dest` with `status="updated"`, `version = occ_version + 1`, plus accumulated integrity warnings on `Rows.errors` (dropped if any later pair fails the batch).

8. **Batch order and idempotence on resend.**
   - Pairs execute in order so `moves=[("/a", "/b"), ("/b", "/c")], replace=True` replaces `/b` with `/a` and moves that file onto `/c`, leaving two deleted rows (`/b`, `/c`). Conversely `moves=[("/a", "/b"), ("/c", "/b")], replace=True` and `copies=[("/a", "/b"), ("/c", "/b")], replace=True` (including when `/a` and `/b` have identical bodies) fail at pair 2 via the `own` guard (`invalid`) and roll back whole.
   - Resending `move(src, dest, replace=True)` returns `not_found` at `src` (never touching a second occupant). Resending `copy(src, dest, replace=True)` returns `unchanged` at the version left by the first call.

## Cost

- **Per replacing move pair:** One extra guarded PK `UPDATE` (`tombstone_roots`) on the occupant; zero extra reads in the gate (destination occupant is already fetched by `targets`).
- **Per replacing copy pair:** Replaces the plain copy's entry insert, posting insert, fs-edge insert, parent bump, and posture lock with one guarded PK `UPDATE`, two body-table PK deletes, single guarded source body read, and version completion + live-head insert (bounded by `BLOB_PAGE_BYTES`); healthy `unchanged` pairs issue zero writes.
- **Per batch (10,000 files):** Every statement remains chunked by `membership_budget` and `BLOB_PAGE_BYTES`; no statement grows with batch size.
- **Per lock:** Runs inside the existing serialized transfer transaction; replacing `copy` skips `hold_postures`.

## Tests

- `StorageContract` (`tests/support/storage_contract.py`):
  - Replacing `move` keeps moved `entry_id`, history, edges, owner, and `executable`; occupant appears at `/.vfs/trash/<dest>` and restores once path is free.
  - Replacing `copy` keeps destination `entry_id`, `owner_id`, `created_at`, `ext`, and `executable`; advances `version + 1`; archives old body in `vfs_versions` (with original writer) and mints live-body row under caller with text diff stats; same-body resend returns `unchanged`; pure `mime_type` change keeps existing live-body row.
  - Free destination behaves identically to plain transfer; rename-to-self stays `unchanged`; all 6 directory combinations (`dir->dir`, `file->dir`, `dir->file` for `move` and `copy`) refuse `exists` with zero mutation.
  - `own` guard refuses `[(a, b), (c, b)]` whole with `invalid` for `move` and `copy` (including when `/a` and `/b` hold identical bodies); chained `[(a, b), (b, c)]` runs in order leaving 2 deleted rows.
  - Parent version bump counts (move bumps source/dest parents once each, zero extra for tombstone; replacing copy bumps zero parents).
  - Trait pin: `traits()["transfer_replace"] == "undoable"`.
- `GrantsContract` (`tests/support/grants_contract.py`):
  - Replacing `move` needs `read_write` (or owner floor) on occupant; replacing `copy` needs `contribute` (or owner floor, including under posture `"none"` with no `"add"` grant) on occupant; hidden occupant answers identically to `replace=False` with zero data leak; anonymous replacing `copy` succeeds under `"contribute"` and fails `unauthenticated` under `"add"`.
- `IntegrityContract` (`tests/support/integrity_contract.py`):
  - Replacing `copy` onto a damaged occupant (including apparent no-op with equal `content_hash`) archives the damaged pre-image with an `integrity` warning rather than returning `unchanged`.
  - Replacing `copy` from a damaged source whose recorded `content_hash` equals a healthy occupant's `content_hash` (same and different `mime_type`) archives the healthy occupant and preserves the source's fault.
  - Replacing `copy` from an unhashed source (`content_hash=None`), a missing-body source, and a non-UTF-8 SQLite text source preserves each fault without crashing `vfs_versions`.
- `tests/storage/database/test_topology.py`, `tests/storage/database/test_races.py`, `tests/storage/database/test_replays.py`, `tests/base/test_dispatch.py`, `tests/test_ops.py`, `tests/test_params.py`, `tests/test_sync.py`:
  - Cross-source replacing copy (bytes -> text and text -> bytes) clears both body tables cleanly; rival write to occupant at `transfer:post-collect` redrives; rival create at free `dest` at `transfer:post-collect` when caller holds `add` but not `needs.replaced` redrives into `permission_denied` (no leak); missing or non-`"undoable"` `transfer_replace` trait refuses `unsupported` with zero dispatch; `replace` keyword forwarded only when `True`; `PINNED_FINGERPRINTS` updated and `replace=False` vs `replace=True` replay mismatch rejected; `VERB_RUNGS` and `PARAMS` pins.

## Scope

- **In:** `src/vfs/ops.py`, `src/vfs/params.py`, `src/vfs/mounts.py`, `src/vfs/base.py`, `src/vfs/session.py`, `src/vfs/sync.py`, `src/vfs/sync_session.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{authorized,backend,drivers,rights,serialized,topology,trash,versions}.py`, `tests/lint/allowlist.py` (if any baselined file shrinks), and the tests above. Keep `base.py` (3,227), `backend.py` (1,672), and `rights.py` (1,536) within `MODULE_LINE_BASELINE` and keep `protocol.py` (970) and `sync.py` (977) under the 1,000-line ceiling; run `scripts/docs.sh check`.
- **Out:** Destination `if_vids` (Spec 08), cross-mount `copy` and shell `mv`/`cp` wire changes (Spec 09), replacing directories, and `REPLAY` table (Piece 4).

## One line

`move` and `copy` accept `replace=True` for file-over-file replacements inside a mount — tombstoning the occupant restorably on `move` and updating the occupant in place with full Piece 1/2 version archival and zero laundering on `copy`.
