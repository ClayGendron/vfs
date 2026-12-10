# Destination `if_vids` preconditions on replacing `move` and `copy`

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe` at `f57a2e4a`. This is the second small spec of piece 3 in [this work directory](overview.md), adapting Landing 2 (Decision 10) of [the 2026-11-25 `replace=` draft](../2026-11-25-move-and-copy-take-replace-and-a-move-keeps-the-moved-file/spec.md) to today's landed vid preconditions (`src/vfs/preconditions.py`, `src/vfs/vid.py`).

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

- [07-transfer-replace.md](07-transfer-replace.md) — `replace=True` on `move` and `copy`, occupant visibility rules, and transfer ladder step 5.
- Landed vid preconditions (`src/vfs/preconditions.py:routed_vids`, `src/vfs/vid.py:ABSENT`, `src/vfs/results/errors.py:stale_vid`, `src/vfs/storage/backends/database/staging.py:required_refusal`).

## What the code does today

- `move` accepts `if_vid` (single form, source only) and `if_vids` (batch form, source paths only; `src/vfs/base.py:1515-1557`).
- `copy` accepts neither `if_vid` nor `if_vids` (`src/vfs/base.py:1559-1585`, `src/vfs/params.py`, `src/vfs/storage/protocol.py`).
- `_route_two_path` builds `sources` only and passes it to `routed_vids`, so any destination key in `if_vids` is refused `invalid` (`"each key of if_vids must be the path of a source in moves"`).
- `transfer_rows` (`src/vfs/storage/backends/database/topology.py:195`) checks `required.get(src)` only and never checks `required.get(dest)`.

## Decisions

1. **Extend `move`'s `if_vids` to allow destination keys under `replace=True`, and add `if_vids` to `copy`.**
   - **`move`:** Under `replace=True`, a key in `if_vids` may name a source OR a destination of a pair in `moves` (and may name both endpoints of a pair independently). `if_vid` on single-form `move(src, dest, ...)` remains source-only — a caller requiring a destination vid uses `moves=[(src, dest)]`.
   - **`copy`:** Add keyword-only `if_vids: Mapping[str, Vid | Literal["absent"]] | None = None` to `AsyncVirtualFileSystem.copy`, `VirtualFileSystem.copy`, `SupportsMutation.copy`, and `PARAMS["copy"]` (kind `"vids"`). `copy` takes no `if_vid`. Neither `AsyncSession` nor `Session` carries `if_vids` (matching all other verbs' session signature parity).
   - Include `if_vids` in `DatabaseStorage.copy`'s `request_key` replay fingerprint (matching `DatabaseStorage.move`).

2. **Enforce crisp ingress and routing validation before any storage is called.**
   All of the following refuse `ErrorKind.invalid` with zero storage calls:
   - `copy` passing `if_vids` beside single-form `src`/`dest` (`"copy takes if_vids with copies"`).
   - `copy` passing non-empty `if_vids` with `replace=False` (`"copy takes if_vids only with replace=True: a copy without it lands only on a free path"`).
   - `move` passing a destination key in `if_vids` with `replace=False` (keeps existing `"each key of if_vids must be the path of a source in moves"`).
   - A key in `if_vids` naming a path that appears as **both** a source and a destination in the same call (`"if_vids names a path that is both a source and a destination"`), whether in one self-pair `(a, a)` or across chained pairs `[(a, b), (b, c)]`.
   - Any key not naming a valid source (for `move`) or destination (under `replace=True`) of the batch, or two keys normalizing to the same path (`routed_vids`).
   - Any mount receiving an `if_vids` key that does not declare the `"vid"` trait -> `ErrorKind.unsupported` at that mount's path before dispatch.

3. **Adjudicate destination `if_vids` at step 5 of the transfer ladder (`topology.py`).**
   For a pair with `dest_req = required.get(dest)` (only reachable when `replace=True`):
   - **Step 1–4 run first** (from Spec 07): directory on either side -> `exists` (step 2); hidden occupant caller cannot `list` -> bare `exists` with zero data (step 3); occupant in `own` -> `invalid` (step 4). Never leak a hidden occupant's vid or existence through a precondition refusal!
   - **Step 5 (destination precondition):**
     - **No live occupant at `dest`:**
       - `dest_req == ABSENT` -> precondition satisfied; proceed as plain transfer.
       - `dest_req` is a concrete `Vid` -> `ErrorKind.not_found` at `dest` (passing through `classify_misses` so a visible deleted row carries the `vfs.trashed` hint).
     - **Visible live file occupant at `dest` (caller admitted at `needs.replaced`):**
       - `dest_req == ABSENT` -> `already_exists` at `dest` carrying occupant's `version`, `content_hash`, and `vid` (gated on caller `read` visibility — or if caller holds only `list`/replacement rights without `read`? Wait: for `move`, `needs.replaced` is `read_write` >= `read`, and for `copy`, `needs.replaced` is `contribute` >= `read`, and the owner floor grants read! So any admitted replacer holds `read` on the occupant!).
       - `dest_req` matches `vid_at(mint, occ_id, occ_version)` -> precondition satisfied; proceed to replacement (step 6).
       - `dest_req` differs from `vid_at(mint, occ_id, occ_version)` -> `stale_vid(dest, occ_version, occ_vid)` (`ErrorKind.conflict`, `retryable=False`).
   - **Unkeyed destination:** Replaced regardless of standing version (last writer wins), documented explicitly on `move` and `copy` docstrings.

4. **Rename-to-self (`dest == src`) interaction.**
   - By Decision 2, a path appearing as both `src` and `dest` in the same call is refused `invalid` if named in `if_vids`, so `move([(a, a)], replace=True, if_vids={a: v})` is cleanly refused `invalid` at the gate rather than being ambiguous between source guard and destination guard.
   - Single-form `move(a, a, replace=True, if_vid=v)` names only `src` and continues to verify `src`'s vid before returning `unchanged` (matching existing behavior).

## Cost

- **Zero extra SQL statements:** The occupant row is already fetched by `point_row(session, entry, str(dest), ...)` in the transfer ladder; checking `vid_at` is one in-memory HMAC digest only for destinations actually named in `if_vids`.
- **Zero extra locks or round trips.**

## Tests

- `tests/support/vid_contract.py` (runs across Memory, SQLite, and Postgres conformance legs):
  - `move(..., replace=True, if_vids={dest: v})` succeeds on matching vid, refuses `conflict` (`stale_vid` with standing `version` and `vid`) on stale vid, refuses `exists` (with `version`, `content_hash`, `vid`) on `ABSENT` over occupied file, refuses `not_found` (with `vfs.trashed` hint if tombstoned) on concrete vid over absent destination, and succeeds on `ABSENT` over absent destination.
  - Combined `if_vids={src: s_vid, dest: d_vid}` guards both ends independently (stale `src` -> conflict at `src`; stale `dest` -> conflict at `dest`).
  - `copy(..., replace=True, if_vids={dest: v})` covers all 5 table cells identically (matching vid, stale vid, `ABSENT` on occupied, concrete vid on absent, `ABSENT` on absent).
  - Hidden occupant at `dest` with `if_vids={dest: v}` or `if_vids={dest: ABSENT}` answers bare `exists` with zero data leak.
  - Directory occupant at `dest` with `if_vids={dest: v}` answers `exists` (step 2 before step 5).
- `tests/base/test_gates.py`, `tests/base/test_dispatch.py`, `tests/test_params.py`, `tests/base/test_authority.py`, `tests/test_sync.py`:
  - All ingress refusals (`copy` + `if_vids` without `replace=True`, `copy` + `if_vids` with `src`/`dest`, `move` dest key without `replace=True`, path as both source and destination in single or chained pairs, mount lacking `vid` trait) with zero storage calls.
  - Session signature parity (`if_vids` excluded from `AsyncSession`/`Session`).

## Scope

- **In:** `src/vfs/params.py`, `src/vfs/preconditions.py`, `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{backend,topology}.py`, and the tests above. Keep `base.py` and `backend.py` within `MODULE_LINE_BASELINE`.
- **Out:** Cross-mount `copy` forwarding of `if_vids` (Spec 09), session read-memory auto-filling of destination vids.

## One line

`move(..., replace=True)` and `copy(..., replace=True)` accept destination keys in `if_vids` to guard replaced files against concurrent modification without leaking hidden occupants.
