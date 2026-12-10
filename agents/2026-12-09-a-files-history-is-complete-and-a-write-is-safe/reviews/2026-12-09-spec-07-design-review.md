# Spec Design Review: `07-transfer-replace.md`

Reviewed [07-transfer-replace.md](../07-transfer-replace.md) against `src/vfs/ops.py`, `src/vfs/params.py`, `src/vfs/base.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{authorized,backend,rights,topology,trash,versions,serialized}.py`, `tests/lint/allowlist.py`, and `AGENTS.md`.

## Verdict

**Needs amendments** — 3 High, 3 Medium, 3 Low findings (all folded into `07-transfer-replace.md`).

## Findings

1. **H1. Replacing `copy` damaged/unhashed/missing source risks silent occupant loss, false `unchanged`, or `NOT NULL`/decode crashes in `versions.py`** (`READ`, `INFERRED`).
   - Reading `src` once (raw-octet SQLite `CAST`, guarded on `version` + `content_hash`), checking `occ` health AND byte equality with `src` before returning `unchanged`, comparing `occ` pre-image against `src`'s actual digest (never `src["content_hash"]`), and keeping `vfs_versions.content_hash` `NOT NULL` while preserving unlaundered `vfs_entries.content_hash` resolves all four failure modes.
2. **H2. Occupant ladder omitted explicit placement of `admit(judging(session, needs.replaced), [occupant])`** (`READ`, `INFERRED`).
   - Placed explicitly after Step 4 (`own`) and strictly before Step 6 (`if_vids`) / apparent no-op so hidden occupants never loop-redrive and mid-window arrivals never leak metadata or `unchanged`. `point_row` on `dest` projects `owner_id`, `everyone_level`, `content_hash`, `source`, `mime_type`, and `lines`.
3. **H3. `rights.py` (`_slot`/`_lowest`/`_decide`) and `topology.py` (`admit_created`/`destination_postures`) broke anonymous `copy(replace=True)`, owner-floor replacing `copy`, and lock discipline** (`READ`, `INFERRED`).
   - Pinned `_slot("replace") -> needs.create`, `_lowest` checking `key in seen` and `kind == "file"`, `_decide` using `needs.replaced` for visible files, and skipping `destination_postures` + `admit_created` on replacing `copy`.
4. **M1. `own` guard underspecified on healthy `unchanged` replacing `copy`** — add `occ_id` to `own` on the `unchanged` arm too.
5. **M2. `MODULE_LINE_BASELINE` headroom and missing Scope files** — added `src/vfs/mounts.py`, `src/vfs/storage/backends/database/serialized.py` (`PendingRow.status`), `tests/lint/allowlist.py`, and `tests/storage/database/test_replays.py` (`PINNED_FINGERPRINTS`).
6. **M3. `transfer_replace` trait check must pin value `"undoable"` and placement in `_route_two_path`** — specified `transfer_replace_refusal` in `src/vfs/mounts.py` beside `replay_refusal`.
7. **L1–L3.** Propagate `ResultError` from `tombstone_roots`/`claim` and place replacing checks after `seam("transfer:post-collect")`; update `move`/`copy`/`SupportsTraits`/`Needs` docstrings and run `scripts/docs.sh check`; add targeted tests for damaged/unhashed/missing/non-UTF-8 sources, owner-floor under `"none"`, anonymous under `"contribute"`/`"add"`, mid-window rival create under `add`, and `own` on identical-body copies.
