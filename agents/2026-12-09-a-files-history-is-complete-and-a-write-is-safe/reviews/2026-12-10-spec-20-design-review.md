# Design Review: Spec 20 (`20-named-transfer-preconditions.md`)

**Verdict: Revise before implementation.** The public surface direction matches Ruling 3 (S-2), and the separation of source (`if_vid` / `if_vids`) and destination (`if_dest_vid` / `if_dest_vids`) preconditions removes the hidden `source_only` flag and overlap ambiguity cleanly. However, the spec contains a runtime crash (`KeyError`) and an authorization bypass on self-transfers, a router-vs-storage divergence on empty `if_dest_vids={}`, an inaccurate retryability verdict on mid-copy drift, and multiple omitted test/contract files that will fail immediately upon implementation.

---

## High-Severity Findings

### H-1. Self-transfer (`dest == src`) with `replace=True` + `if_dest_vid=ABSENT` crashes with `KeyError` on non-system callers, and `copy(a, a, replace=True)` bypasses `needs.replaced` authorization

- **Locations:** Spec 20 §3; `src/vfs/storage/backends/database/topology.py:131,208,231-236`; `src/vfs/storage/backends/database/staging.py:558-569`; `src/vfs/storage/backends/database/authorized.py:486-490`.
- **Issue:** `_SOURCE_COLUMNS` omits `"owner_id"` and `"everyone_level"`, so `occupant_exists(dest, src_row, ...)` raises `KeyError: 'owner_id'` for non-system callers. In addition, `gate_transfer` skips destination authorization whenever `pair.dest == pair.src`, allowing a caller with only `read` or non-owner `add` to bypass `needs.replaced` (`contribute`) on `copy("/a", "/a", replace=True)`. Directory self-transfer with `replace=True` + `if_dest_vid` is also unspecified.
- **Fix:** Add `"owner_id"` and `"everyone_level"` to `_SOURCE_COLUMNS`; authorize `pair.dest` under `dest_mode="replace"` in `gate_transfer` even when `pair.dest == pair.src` (`if replace or pair.dest != pair.src`); rule directory self-transfer explicitly.

### H-2. `if_dest_vids={}` with `replace=False` diverges between router (`params.py`) and direct storage (`_execute_transfer`)

- **Locations:** Spec 20 §1 vs §3; `src/vfs/params.py:917-920`; `src/vfs/storage/backends/database/backend.py:1699-1725`.
- **Issue:** `Requires` checks `is not None` (refusing `if_dest_vids={}` when `replace=False`), whereas `_execute_transfer` used truthiness and placed the check after `self._keyed(...)`.
- **Fix:** Check `if not replace and if_dest_vids is not None:` before `self._keyed(...)` and before opening any transaction.

### H-3. Omitted breaking callers, contract tests, and misnamed protocol symbol

- **Locations:** `src/vfs/storage/protocol.py:311,379-395,750`; `tests/base/test_authority.py:340`; `tests/support/vid_contract.py:541-760`; `tests/storage/database/test_replays.py:274-286,353-368,1948-1953`; `tests/storage/database/test_topology.py:851,882,1011-1095`; `tests/base/test_dispatch.py:333-395,1502-1522`; `tests/base/test_copy_across_mounts.py:211,399-445`; `tests/test_params.py:199-210,321-324,565-580`; `tests/test_sync.py:236-269`.
- **Fix:** Use `SupportsMutation` (not `Storage`), update `withheld` in `test_authority.py`, migrate all 16 `vid_contract.py` destination sites and add `storage.copy` source `if_vids` coverage, update `PINNED_FINGERPRINTS` and variant tables in `test_replays.py`, and update `test_topology.py`, `test_params.py`, `test_sync.py`, `test_dispatch.py`, `test_copy_across_mounts.py`.

---

## Medium-Severity Findings

### M-1. Cross-mount `copy` mid-copy drift on a guarded source returns `retryable=True` instead of non-retryable `stale_vid`

- **Locations:** Spec 20 §4; `src/vfs/pairs.py:302-358`; `src/vfs/results/envelope.py:109-119`.
- **Fix:** Pass `src_vids` into `_read_page_bodies` so drift on a guarded source emits `stale_vid` (`retryable=False`). Collect post-`_size_group` stale errors in a dedicated list so non-fatal `_size_group` warnings do not abort the copy.

### M-2. Chained batches can leak rolled-back mid-batch vids in `stale_vid`, and sequential semantics are unspecified

- **Locations:** Spec 20 §3; `src/vfs/storage/backends/database/topology.py:193-267`.
- **Fix:** Track `mutated_own: set[str]` (excluding unchanged self-transfers) and refuse `ErrorKind.invalid` when a later pair's source is in `mutated_own` and has a `src_req`; document sequential pair evaluation (`[("/b", "/c"), ("/a", "/b")]` succeeds; `[("/a", "/b"), ("/b", "/c")]` with `if_vids={"/b": vb}` refuses `invalid`).

### M-3. Precedence of `invalid` vs `unsupported` in `_route_pairs` when routing both `if_vids` and `if_dest_vids`

- **Locations:** Spec 20 §2; `src/vfs/preconditions.py:95-103`; `src/vfs/base.py:2804-2812`.
- **Fix:** Run `required_by_mount` on both `src_required` and `dest_required` before running `vids_unissued` on either.

### M-4. Unspecified cross-mount vs in-mount edge-case behaviors for `copy`

- **Fix:** Explicitly state: `_size_group` `cross_mount`/`not_found` runs before `src_vids` check; missing source with `if_vid=ABSENT` returns `not_found`; deduplicate duplicate stale source errors in both in-mount and cross-mount `copy`; note single-form `if_dest_vid` write-delegation semantics on cross-mount `copy`.

### M-5. `params.py` parameter ordering, shape-rule message wording, and `**cast("Any", kw)` hazard

- **Fix:** Place `if_vid`, `if_vids`, `if_dest_vid`, `if_dest_vids` immediately before `request_key` and `authority`; add separate `ShapeRule` pairs naming `if_dest_vid`/`if_dest_vids`; remove `**cast("Any", kw)` on `transfer_rows` in `backend.py`.

---

## Low-Severity Findings

- **L-1:** `vfs.pairs` and `vfs.preconditions` share layer rung 13 and must not import each other (`vfs.pairs` imports `stale_vid` from `vfs.results`).
- **L-2:** Also update `src/vfs/ops.py:255-257`, `src/vfs/storage/protocol.py:750`, `src/vfs/preconditions.py:1-21`, `documentation/reference/planned-api/sessions-and-turns.md:70`, and `tests/base/test_dispatch.py:1502-1522` (`SINGLE`/`BATCH`/`NOUNS`).
- **L-3:** Canonicalize `isinstance(value, Mapping)` (or normalize `if_vids`/`if_dest_vids` to `dict`) in `replays.py`.
