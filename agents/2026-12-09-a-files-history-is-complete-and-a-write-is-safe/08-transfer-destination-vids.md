# Destination `if_vids` preconditions on replacing `move` and `copy`

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe` at `f57a2e4a`, amended after [spec design review](reviews/2026-12-09-spec-08-design-review.md). This is the second small spec of piece 3 in [this work directory](overview.md), adapting Landing 2 (Decision 10) of [the 2026-11-25 `replace=` draft](../2026-11-25-move-and-copy-take-replace-and-a-move-keeps-the-moved-file/spec.md) to today's landed vid preconditions (`src/vfs/preconditions.py`, `src/vfs/vid.py`).

## The outcome wanted

A caller that read a destination file before replacing it can guard the destination against concurrent changes via `if_vids`:

```python
# Replace /proj/final.md only if it still holds the vid the caller read (and optionally guard src too):
await fs.move(
    moves=[("/proj/draft.md", "/proj/final.md")],
    replace=True,
    if_vids={"/proj/draft.md": draft_vid, "/proj/final.md": final_vid},
    authority=who,
)

# Replacing copy guarded on the destination vid (or ABSENT to require free destination):
await fs.copy(
    copies=[("/proj/template.md", "/proj/notes.md")],
    replace=True,
    if_vids={"/proj/notes.md": notes_vid},
    authority=who,
)
```

If a rival modified or replaced the destination since the caller read it, the transfer refuses the batch with `vfs.conflict` (`stale_vid`) carrying the standing destination `version` and `vid`, leaving both source and destination untouched.

## Builds on

- [07-transfer-replace.md](07-transfer-replace.md) — `replace=True` on `move` and `copy`, occupant visibility rules, and transfer ladder steps 1–7.
- Landed vid preconditions (`src/vfs/preconditions.py:routed_vids`, `src/vfs/vid.py:ABSENT`, `src/vfs/results/errors.py:stale_vid`, `src/vfs/storage/backends/database/staging.py:{occupant_exists,required_refusal}`).

## What the code does today

- `move` accepts `if_vid` (single form, source only) and `if_vids` (batch form, source paths only; `src/vfs/base.py:1515-1557`), collapsing them via `single_or_batch`.
- `copy` accepts neither `if_vid` nor `if_vids` (`src/vfs/base.py:1559-1585`, `src/vfs/params.py`, `src/vfs/storage/protocol.py`).
- `_route_two_path` builds `sources` only and passes it to `routed_vids`, refusing any destination key in `if_vids` as `invalid`.
- `transfer_rows` (`src/vfs/storage/backends/database/topology.py:195`) evaluates `required.get(src)` without checking `if op == "move":` and never checks `required.get(dest)`.

## Decisions

1. **Extend `move`'s `if_vids` to allow destination keys under `replace=True`, and add `if_vids` to `copy`.**
   - **`move`:** Under `replace=True`, a key in `if_vids` may name a source OR a destination of a pair in `moves` (and may name both endpoints of a pair independently). `if_vid` on single-form `move(src, dest, ...)` remains source-only — a caller requiring a destination vid uses `moves=[(src, dest)]`.
   - **`copy`:** Add keyword-only `if_vids: Mapping[str, Vid | Literal["absent"]] | None = None` to `AsyncVirtualFileSystem.copy`, `VirtualFileSystem.copy`, `SupportsMutation.copy`, and `PARAMS["copy"]` (kind `"vids"`). `copy` takes no `if_vid`. Neither `AsyncSession` nor `Session` carries `if_vids` (matching all other verbs' session signature parity).
   - Include `if_vids` in `DatabaseStorage.copy`'s `request_key` replay fingerprint (matching `DatabaseStorage.move`, updating `PINNED_FINGERPRINTS["copy"]` in `tests/storage/database/test_replays.py`).
   - Update `PARAMS["move"]`'s `if_vids` doc and `move`/`copy` docstrings in `src/vfs/base.py` (documenting last-writer-wins for unkeyed destinations).

2. **Enforce crisp ingress and routing validation before any storage is called via `routed_pair_vids` in `src/vfs/preconditions.py`.**
   All of the following refuse `ErrorKind.invalid` with zero storage calls:
   - `copy` passing `if_vids` beside single-form `src`/`dest` (`"copy takes if_vids with copies"` — `ShapeRule`, runs before `VALUE_RULES`).
   - `copy` passing any non-`None` `if_vids` (including `{}`) when `replace` is `False` or omitted (`"copy takes if_vids only with replace=True: a copy without it lands only on a free path"` — checked in `params.py` treating omitted `replace` as `False`, matching `write`'s `if_absent` rule).
   - `move` passing a destination key in `if_vids` when `replace=False` (keeps `"each key of if_vids must be the path of a source in moves"`).
   - **Source/destination overlap ambiguity:** Under `replace=True`, a key in `if_vids` (never single-form `if_vid`) naming a path that appears as **both** a source and a destination in the same call (`"if_vids names a path that is both a source and a destination"`, `data={"raw": str(key)}`), whether in a self-pair `(a, a)` or across chained pairs `[(a, b), (b, c)]`, for both `move` and `copy`. Under `replace=False`, `move`'s `if_vids` names sources only and is never ambiguous (so `move(moves=[(a, a)], if_vids={a: v})` stays valid). Pass `source_only=(if_vid is not None)` into `_route_pairs`/`_route_two_path` so single-form `move(a, a, replace=True, if_vid=v)` routes against `sources` only and keeps verifying `src`'s vid before returning `unchanged`. Chained pairs keying only non-overlapping endpoints (e.g. `moves=[(a, b), (b, c)], replace=True, if_vids={a: v1, c: v2}`) stay valid.
   - **Dedicated routing helper `routed_pair_vids` (`src/vfs/preconditions.py`, keeping `base.py` within `MODULE_LINE_BASELINE`):**
     - Uses `dests[dest_full] = Site(dest_terminal.mount.path, dest_terminal.rel)` (bound to `dest_terminal`, reusable by Spec 09 cross-mount `copy`).
     - Per-key order: (1) `resolve_path(key, mutation=True)` in allowed `sites` (`sources`, `sources | dests`, or `dests`) with exact noun (`"a source in moves"`, `"a source or destination in moves"`, or `"a destination in copies"`) -> `invalid`, `data={"raw": str(key)}`; (2) if `replace and not source_only` and `resolved.path in (sources.keys() & dests.keys())` -> `invalid` (`"if_vids names a path that is both a source and a destination"`, `data={"raw": str(key)}`); (3) duplicate normalized local path -> `invalid` (`"if_vids names one path twice"`, `data={"raw": str(key)}`); then (4) `vids_unissued` -> `unsupported` at the mount's path (only mounts receiving a key are checked and passed `if_vids`).

3. **Adjudicate destination `if_vids` in the unified transfer ladder (`topology.py`).**
   - Guard the existing source precondition check (`topology.py:195`) with `if op == "move":` so `copy` evaluates `if_vids` exclusively on `dest`.
   - Unified ladder under `replace=True` for `dest_req = required.get(dest)` (`point_row` on `dest` projects `(*SNAPSHOT_COLUMNS, "owner_id", "everyone_level", "content_hash", "source", "mime_type", "lines")`):
     1. **No live occupant (`occupant is None`):**
        - `dest_req` is a concrete `Vid` -> build `err = classified(ErrorKind.not_found, dest)` and pass it through `attempt.gate.view.hint(session, [err])` when `attempt := session.info.get(ATTEMPT_KEY)` is present and not `attempt.gate.whole` (otherwise `hinted(session, entry, [err], profile, membership_budget)`) — never unfiltered `classify_misses`, so hidden deleted rows never leak `vfs.trashed` / `vfs.deleted_at`.
        - `dest_req` is `None` or `ABSENT` -> proceed as plain transfer (even when `src` is a directory).
     2. **Kind check:** `src_row["kind"] != "file"` or `occupant["kind"] != "file"` -> `already_exists(dest, target=src)` (bare, zero occupant metadata).
     3. **Visibility check:** Caller cannot `list` `occupant` -> `already_exists(dest, target=src)` (bare, zero occupant metadata).
     4. **`own` guard:** `occupant["entry_id"] in own` -> `ErrorKind.invalid` at `dest` (`"the destination holds a file this call already moved or made there"`).
     5. **Re-admit visible occupant:** `admit(judging(session, needs.replaced), [occupant])` — redrives on mid-window occupant arrival or rights revocation and proves caller holds `needs.replaced` (`read_write` / `contribute`, or owner floor) ≥ `read` before emitting any occupant metadata.
     6. **Destination precondition (`dest_req`):**
        - `dest_req == ABSENT` -> `occupant_exists(dest, occ["version"], occ["content_hash"], occ_vid)` (omits `content_hash` when `None`, omits `vfs.target`, matching `write`).
        - `dest_req` is a concrete `Vid` and `!= occ_vid` -> `stale_vid(dest, occ["version"], occ_vid)` (`ErrorKind.conflict`, `retryable=False`).
        - `dest_req` matches `occ_vid` or is `None` -> proceed to Step 7 (`seam("transfer:post-collect")` + execution).
   - **In-mount same-body & `add`-only contracts:** Because Step 6 runs before Step 7's apparent no-op check, an in-mount `copy(replace=True, if_vids={dest: stale_vid})` onto a destination holding the same body returns `conflict` (`stale_vid`) (use `request_key` for replayable guarded copies); an `add`-only caller passing `if_vids={dest: ABSENT}` over another user's file is refused `permission_denied` at `gate_transfer` (`needs.replaced = contribute`). *(Spec 09 documents the explicit `write`-delegation deltas on cross-mount `copy`.)*

## Cost

- **Happy path & occupied refusals:** Zero extra SQL statements; `point_row` already fetches the occupant row, and checking `vid_at` is one in-memory keyed BLAKE2b digest only for destinations named in `if_vids`.
- **Absent-dest concrete-`Vid` refusal:** One bounded deleted-side lookup for the visibility-filtered `vfs.trashed` hint.
- **Zero extra locks or round trips.**

## Tests

- `tests/support/vid_contract.py` (Memory, SQLite, and Postgres conformance legs):
  - `move(..., replace=True, if_vids={dest: v})` and `copy(..., replace=True, if_vids={dest: v})` across all 5 table cells: matching vid (succeeds), stale vid (`conflict` via `stale_vid`), `ABSENT` over occupied file (`occupant_exists` with `version`, `content_hash`, `vid`), concrete vid over absent dest (`not_found` with `vfs.trashed` hint if visible tombstone, bare `not_found` if hidden tombstone), `ABSENT` over absent dest (plain transfer, including directory source).
  - Combined `if_vids={src: s_vid, dest: d_vid}` on `move` guards both endpoints independently; chained `moves=[(a, b), (b, c)], replace=True, if_vids={a: v1, c: v2}` succeeds.
  - Single-form `move(a, a, replace=True, if_vid=v)` succeeds (`unchanged`) and `move(moves=[(a, a)], replace=False, if_vids={a: v})` stays valid, while `move(moves=[(a, a)], replace=True, if_vids={a: v})` refuses `invalid`.
  - Hidden occupant at `dest` with `if_vids={dest: v}` or `if_vids={dest: ABSENT}` answers bare `exists` with zero data leak; directory occupant answers bare `exists`; in-mount `copy(replace=True, if_vids={dest: stale})` over identical body answers `conflict`.
- `tests/storage/database/test_races.py`:
  - Rival write to occupant at `transfer:post-collect` under `if_vids={dest: v}` redrives and returns `stale_vid`; rival create at free `dest` at `transfer:post-collect` under `if_vids={dest: ABSENT}` redrives and returns `occupant_exists`.
- `tests/storage/database/test_replays.py`, `tests/base/test_gates.py`, `tests/base/test_dispatch.py`, `tests/test_params.py`, `tests/test_sync.py`:
  - Update `PINNED_FINGERPRINTS["copy"]` and add `copy` `if_vids` replay variant; all ingress refusals (`copy` + `if_vids={}` or non-empty without `replace=True` or with omitted `replace`, `copy` + `if_vids` with `src`/`dest`, `move` dest key without `replace=True`, overlap ambiguity in self or chained pairs, mount lacking `vid` trait) with zero storage calls; session signature parity (`if_vids` excluded from `AsyncSession`/`Session`).

## Scope

- **In:** `src/vfs/params.py`, `src/vfs/preconditions.py`, `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{backend,topology}.py`, and the tests above. Keep `base.py` and `backend.py` within `MODULE_LINE_BASELINE` and run `scripts/docs.sh check`.
- **Out:** Cross-mount `copy` forwarding of `if_vids` (Spec 09), session read-memory auto-filling of destination vids.

## One line

`move(..., replace=True)` and `copy(..., replace=True)` accept destination keys in `if_vids` to guard replaced files against concurrent modification without leaking hidden occupants or hidden tombstones.
