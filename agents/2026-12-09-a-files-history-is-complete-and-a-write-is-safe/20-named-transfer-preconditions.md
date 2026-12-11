# Spec 20: Named transfer preconditions (`if_dest_vid` / `if_dest_vids`)

Fulfills Ruling 3 (finding S-2). Replaces Spec 08 decision 1.

## Problem

Today `move` and `copy` overload one path-keyed `if_vids` mapping for two distinct roles:

1. On `move` with `replace=True`, `if_vids` holds both source and destination keys, requiring a hidden `source_only` flag for single-form `if_vid` and an overlap refusal whenever a path is both a source and a destination in a batch (e.g. `[("/a", "/b"), ("/b", "/c")]`).
2. On `copy`, `if_vids` keys destinations only, is refused on the single form (`copy(src, dest, replace=True)` takes no precondition at all), and can never condition the source file's version on either single or batch forms (in-mount or cross-mount).

## Decisions

### 1. Role-named parameters on both `move` and `copy`

Both `AsyncVirtualFileSystem.move` / `copy` and `VirtualFileSystem.move` / `copy` accept the same four optional keyword-only precondition arguments, placed in order immediately before `request_key` and `authority`:

- Single form (`src`, `dest`):
  - `if_vid: Vid | Literal["absent"] | None = None` — conditions the **source** at `src`.
  - `if_dest_vid: Vid | Literal["absent"] | None = None` — conditions the **destination** at `dest`; lawful only with `replace=True`.
- Batch form (`moves` / `copies`):
  - `if_vids: Mapping[str, Vid | Literal["absent"]] | None = None` — conditions each named **source**.
  - `if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = None` — conditions each named **destination**; lawful only with `replace=True`.

Validation in `src/vfs/params.py`:

- Declare `if_vid`, `if_vids`, `if_dest_vid`, and `if_dest_vids` immediately before `_REQUEST_KEY` and `_AUTHORITY` in `PARAMS["move"]` and `PARAMS["copy"]`, with accurate `ParamSpec.doc` descriptions.
- `RULES["move"]` and `RULES["copy"]`:
  - Keep existing `ShapeRule` pair for `if_vid` / `if_vids` (`"move takes if_vid with src and dest, and if_vids with moves"`, `"copy takes if_vid with src and dest, and if_vids with copies"`).
  - Add matching `ShapeRule` pair for `if_dest_vid` / `if_dest_vids` (`"move takes if_dest_vid with src and dest, and if_dest_vids with moves"`, `"copy takes if_dest_vid with src and dest, and if_dest_vids with copies"`).
- `VALUE_RULES["move"]` and `VALUE_RULES["copy"]`:
  - `Requires("if_dest_vid", "replace", True, ...)` refuses `if_dest_vid` without `replace=True` as `ErrorKind.invalid` (naming `if_dest_vid`).
  - `Requires("if_dest_vids", "replace", True, ...)` refuses `if_dest_vids` without `replace=True` as `ErrorKind.invalid` (naming `if_dest_vids`, including `{}`).
- `if_vid` and `if_vids` are lawful with either `replace=False` or `replace=True` on both `move` and `copy`, and may be combined freely with `if_dest_vid` / `if_dest_vids`.

### 2. Kernel precondition routing (`preconditions.py` and `base.py`)

- Remove `routed_pair_vids`, the hidden `source_only` flag, and the source/destination overlap refusal in `src/vfs/preconditions.py`; update its module docstring to note `if_dest_vid` / `if_dest_vids`.
- Add a `param: str = "if_vids"` parameter to `required_by_mount` and `routed_vids` so refusal messages name the exact parameter (`"each key of if_vids must be the path of a source in moves"`, `"each key of if_dest_vids must be the path of a destination in copies"`, `"if_dest_vids names one path twice"`).
- Note layer ladder: `vfs.pairs` and `vfs.preconditions` share rung 13 and must not import each other (`vfs.pairs` imports `stale_vid` from `vfs.results`; `vfs.base` orchestrates both).
- In `AsyncVirtualFileSystem._route_pairs`:
  - Return empty `Rows[Change](ops=(op,))` only when `not operations and not src_required and not dest_required` (so an empty batch with non-empty `if_vids` or `if_dest_vids` is refused `invalid`).
  - Preserve `invalid`-before-`unsupported` precedence: run `required_by_mount` on both `src_required` (against `sources`, `param="if_vids"`) and `dest_required` (against `dests`, `param="if_dest_vids"`) first, returning any `invalid` refusal immediately; only after both succeed, run `vids_unissued` on `src_keyed` and `dest_keyed` against `vid_mounts`.
  - Build `vid_mounts` from all mounts in `in_groups` **plus both `src_mount` and `dest_mount`** of every group in `cross_groups`, so a source precondition on a source mount declaring no `vid` trait refuses `ErrorKind.unsupported` up front before any storage call.
  - For each in-mount `(mount, group)` dispatch, filter `mount_src_vids` to `{p.src for p in group}` and `mount_dest_vids` to `{p.dest for p in group}`, passing `"if_vids"` and `"if_dest_vids"` only when non-empty.
  - Pass both `src_keyed` and `dest_keyed` to `run_cross_groups`.

### 3. Storage protocol and database backend (`protocol.py`, `backend.py`, `authorized.py`, `topology.py`, `replays.py`)

- Update `SupportsMutation.move`, `SupportsMutation.copy` (`src/vfs/storage/protocol.py`), `DatabaseStorage.move`, `DatabaseStorage.copy`, `DatabaseStorage._execute_transfer`, and `transfer_rows` to accept both:
  - `if_vids: Mapping[Path, VidOrAbsent] | None = None` (source preconditions)
  - `if_dest_vids: Mapping[Path, VidOrAbsent] | None = None` (destination preconditions)
- Update `SupportsTraits` docstring (`protocol.py:750`) to note `if_dest_vids` on `move` and `copy`.
- In `_execute_transfer` (`backend.py`):
  - Check `if not replace and if_dest_vids is not None:` **before** `self._keyed(...)` and before opening any transaction, returning `refused(op, classified(ErrorKind.invalid, detail=...))` so direct storage calls match `params.py`'s `Requires` rule (including `if_dest_vids={}`).
  - Include both `"if_vids": if_vids` and `"if_dest_vids": if_dest_vids` in the replay `call` dict (updating `PINNED_FINGERPRINTS["move"]` and `PINNED_FINGERPRINTS["copy"]` in `tests/storage/database/test_replays.py`).
  - Remove `**cast("Any", kw)` when invoking `transfer_rows`, passing all arguments explicitly for static type checking.
- In `replays.py`, accept any `Mapping` (not just `dict`) in `_canonical` so read-only mappings passed directly to storage canonicalize cleanly.
- In `authorized.py` (`gate_transfer`):
  - Authorize `pair.dest` under `dest_mode="replace"` even when `pair.dest == pair.src` (`[pair.dest for pair in operations if replace or pair.dest != pair.src]`), so `copy("/a", "/a", replace=True)` enforces `needs.replaced` (`contribute` or ownership) while `replace=False` keeps POSIX self-transfer semantics unchanged.
- In `topology.py` (`transfer_rows`):
  - Expand `_SOURCE_COLUMNS` to include `"owner_id"` and `"everyone_level"` (matching `OCCUPANT_COLUMNS`), so `occupant_exists(dest, src_row, ...)` never raises `KeyError` for non-system callers.
  - Check `src_required.get(src)` via `required_refusal(mint, src, src_row, src_required.get(src))` for **both** `"move"` and `"copy"` inside the topology-locked transaction (removing the `if op == "move"` restriction). Track `reported_stale_src: set[Path]` so duplicate sources in a `copy` batch emit one `stale_vid` per stale source path (matching cross-mount `copy`).
  - Track `mutated_own: set[str]` (entry ids created, moved, or updated by earlier pairs in this batch, excluding unchanged self-transfers). If a later pair has `src_row["entry_id"] in mutated_own` and `src_required.get(src) is not None`, refuse `ErrorKind.invalid` (naming `src`) rather than surfacing a rolled-back mid-batch vid. Valid chains such as `[("/b", "/c"), ("/a", "/b")]` with `if_vids={"/b": vb, "/a": va}` and `if_dest_vids={"/c": vc, "/b": ABSENT}` succeed sequentially, as do `copies=[("/a", "/a"), ("/a", "/b")]` and `copies=[("/a", "/b"), ("/a", "/c")]` with `if_vids={"/a": va}`.
  - On `dest == src` (file or directory self-transfer): after the source check passes, if `replace` and `(dest_req := dest_required.get(dest)) is not None`, check `dest_req` against `src_row` (`ABSENT` -> `occupant_exists`; mismatched vid -> `stale_vid`) before recording `unchanged`.
  - On `dest != src`: read `dest_req = dest_required.get(dest) if replace else None` and preserve the VFS precondition error contract:
    - Missing source (with any `if_vid`, including `ABSENT`): `ErrorKind.not_found`.
    - Live source mismatch (including `ABSENT` on a live source): `stale_vid(src, src_row["version"], src_vid)` (`ErrorKind.conflict`, `data={"version": ..., "vid": ...}`, `retryable=False`).
    - Occupied destination with `dest_req == ABSENT`: `occupant_exists(dest, occupant, mint, judging(session, "read"))` (`ErrorKind.exists`, with occupant record when readable; after `needs.replaced` authorization so non-disclosure holds).
    - Occupied destination with mismatched specific `dest_req`: `stale_vid(dest, occupant["version"], occ_vid)` (`ErrorKind.conflict`, `data={"version": ..., "vid": ...}`, `retryable=False`).
    - Absent destination with `dest_req == ABSENT`: succeeds and creates the destination.
    - Absent destination with specific `dest_req != ABSENT`: `ErrorKind.not_found` at `dest` (with trash hint where visible), matching `write(if_vid=V)` and cross-mount `copy`.

### 4. Cross-mount copy source and destination preconditions (`src/vfs/pairs.py`)

- Update `run_cross_groups` and `copy_across_mounts` to accept `src_vids: Mapping[Path, VidOrAbsent]` alongside `dest_vids: Mapping[Path, VidOrAbsent]`.
- Precedence: `_size_group` runs first, so missing sources (`not_found`) and directory sources (`cross_mount`) are reported before source vid checks.
- Immediately after `_size_group` succeeds and **before** any body read or destination write, collect source precondition failures in a dedicated `stale: list[ResultError]` list (never testing `if errors:`, since `_size_group` may carry non-fatal warnings):
  - For each deduplicated `pair.src_full` whose `pair.src_rel` is in `src_vids`, compare `row = sized[pair.src_full]` against `src_vids[pair.src_rel]`.
  - If `src_vids[pair.src_rel] != row.vid` (including `ABSENT` or `row.vid is None`), append `stale_vid(pair.src_full, row.version, row.vid)`.
  - If `stale` is non-empty, return `Rows[Change](ops=("copy",), errors=[*errors, *stale])` without touching the destination mount.
- Pass `src_vids` into `_read_page_bodies`: if a guarded source drifts between `_size_group` and `_read_page_bodies` (`row.vid != src_vids[pair.src_rel]`), emit non-retryable `stale_vid(src_full, row.version, row.vid)` (`retryable=False`) instead of a retryable drift conflict.
- Destination preconditions (`dest_vids`) continue to be forwarded per page to `dest_mount.write(..., if_vids=page_vids)` under `replace=True` (carrying write-delegation semantics on both single and batch forms: concrete `if_dest_vid` over a live directory returns `conflict`, and identical-body destination returns `unchanged`; stale source `if_vid` always returns `conflict` before body read).

### 5. Sync face, replay docs, session parity, and reference documentation

- Update `VirtualFileSystem.move` and `VirtualFileSystem.copy` in `src/vfs/sync.py` to accept and forward `if_vid`, `if_vids`, `if_dest_vid`, and `if_dest_vids`.
- Update `tests/base/test_authority.py:340` (`withheld = {"authority", "if_vid", "if_vids", "if_dest_vid", "if_dest_vids"}`) so session parity stays green.
- Update docstrings and docs: `AsyncVirtualFileSystem.move`, `AsyncVirtualFileSystem.copy`, `SupportsMutation.move`, `SupportsMutation.copy`, `SupportsTraits`, `src/vfs/preconditions.py`, `src/vfs/ops.py` (`REPLAY` docstring), `documentation/reference/python-api/entry.md`, `documentation/reference/python-api/storage.md`, `documentation/reference/glossary.md`, and `documentation/reference/planned-api/sessions-and-turns.md`.

## Affected files

- `src/vfs/params.py`
- `src/vfs/preconditions.py`
- `src/vfs/base.py`
- `src/vfs/pairs.py`
- `src/vfs/sync.py`
- `src/vfs/ops.py`
- `src/vfs/storage/protocol.py`
- `src/vfs/storage/backends/database/authorized.py`
- `src/vfs/storage/backends/database/backend.py`
- `src/vfs/storage/backends/database/replays.py`
- `src/vfs/storage/backends/database/topology.py`
- `documentation/reference/python-api/entry.md`, `documentation/reference/python-api/storage.md`, `documentation/reference/glossary.md`, `documentation/reference/planned-api/sessions-and-turns.md`
- Tests: `tests/base/test_authority.py`, `tests/base/test_dispatch.py`, `tests/base/test_copy_across_mounts.py`, `tests/storage/database/test_topology.py`, `tests/storage/database/test_replays.py`, `tests/support/vid_contract.py`, `tests/test_params.py`, `tests/test_sync.py`

## Verification

- Single and batch forms of both `move` and `copy` (async and sync) with:
  - `if_vid` / `if_vids` on source (with and without `replace=True`), matching, stale (`ErrorKind.conflict` with `version`/`vid`, `retryable=False`), `ABSENT` on live source (`conflict`), and missing source (`not_found`).
  - `if_dest_vid` / `if_dest_vids` without `replace=True` (`ErrorKind.invalid`, including `if_dest_vids={}` on both router and direct storage before `_keyed`).
  - `if_dest_vid` / `if_dest_vids` with `replace=True` on occupied (match succeeds, stale `conflict`, `ABSENT` -> `exists` with occupant record or `permission_denied` if caller lacks replace right) and absent (`ABSENT` succeeds, specific vid -> `not_found` with trash hint if deleted).
  - Combined `if_vid` + `if_dest_vid`, valid chained batch `[("/b", "/c"), ("/a", "/b")]` with `if_vids` + `if_dest_vids`, and mutated-source refusal on `[("/a", "/b"), ("/b", "/c")]` with `if_vids={"/b": vb}` (`invalid`, no rolled-back vid leaked).
  - Self-move / self-copy (`dest == src`) with `replace=True` + `if_vid` + `if_dest_vid` (including non-system caller with `if_dest_vid=ABSENT` and non-owner `read`-only caller refused `permission_denied`).
  - Router `invalid`-before-`unsupported` precedence when `if_vids` targets a non-vid mount and `if_dest_vids` names a non-destination key.
  - Cross-mount `copy` (single and batch) with `if_vid` / `if_vids` (match, stale -> `conflict` with zero destination writes, mid-copy drift -> non-retryable `stale_vid`, `ABSENT` -> `conflict`, unsupported source mount -> `unsupported`, directory source -> `cross_mount`), `if_dest_vid` / `if_dest_vids`, and both combined.
  - Keyed replay distinguishes `if_dest_vids` from `if_vids` (`PINNED_FINGERPRINTS` and variant tests).
  - Verified on SQLite and Postgres 19, 100% coverage on touched files, zero `ruff`/`format`/`ty`/`test_code_shape`/`test_docs_export` errors.
