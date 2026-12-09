# System-only repair: `accept_body(path)` accepts a mismatched body as found

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe` at `5c680ba4`. This is the third small spec of piece 2 in [this work directory](overview.md), adapting [the 2026-11-25 `accept_body` draft](../2026-11-25-the-system-actor-accepts-a-damaged-body-as-found/spec.md) (`175-3`, roadmap story K3, ruling D58) to today's typed answers (`Rows[EntryRow]`), piece-1 body-start version rows (`01-body-start-attribution-and-diff-stats.md`, `02-versions-listing.md`), and the Plan 9 TSV `versions` shell format.

## The outcome wanted

After an out-of-band SQL job intentionally replaces a file's body (`vfs_content.content` or `vfs_blobs.data`), trusted host code calls:

```python
ans = await fs.accept_body("/feed/orders.csv", authority=Authority.system())
```

If `/feed/orders.csv` was at version 7, its stored bytes stay untouched, the live row advances to version 8 with its new `content_hash`, `size_bytes`, `lines`, and fresh `vid`, and the next verified `read` serves those bytes. The displaced version-7 row in `vfs_versions` keeps the old failed hash, the raw bytes, its original writer, and `accepted_as_version = 8`, while a new live-body version-8 row is minted under the `system` actor. Repeating `accept_body` on the now-healthy file returns `status="unchanged"` at version 8 with no new version and no warning. Any caller other than `Authority.system()` — including owners, `read_write` grants, anonymous callers, and `authority=None` at direct storage — receives pathless `vfs.permission_denied` disclosing nothing.

## Builds on

- [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md) & [02-versions-listing.md](02-versions-listing.md) — body-start rows completed in place on replace, `VersionRow`, `Versions`, and 5-column Plan 9 TSV `versions` shell output.
- [04-salvage-read.md](04-salvage-read.md) & [05-non-laundering-writes.md](05-non-laundering-writes.md) — `BodyCheck`, `Finding`, `offloaded_per_call`, and damaged pre-image completion/warnings.
- Existing system-only developer-plane precedent: `DEVELOPER_OPS` (`src/vfs/ops.py:124`) and membership gate (`src/vfs/storage/backends/database/rights.py`).

## What the code does today

- `accept_body` does not exist in `Op`, `MUTATING_OPS`, `DEVELOPER_OPS`, `PARAMS`, `Supports*` protocols, or any filesystem face.
- `vfs_versions` (`src/vfs/models/rows.py:555-580`, `SCHEMA_FORMAT_VERSION = 33`), `Version` (`src/vfs/models/version.py:97`), and `VersionRow` (`src/vfs/results/versions.py`) have no `accepted_as_version` column or field.

## Decisions

1. **Add one flat, single-file developer-plane verb `accept_body(path: str, *, authority: Authority | None = None) -> Rows[EntryRow]`.**
   - Expose on `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession` (`accept_body(path)`), and `Session` (`accept_body(path)`).
   - Register `"accept_body"` in `Op`, `MUTATING_OPS`, `DEVELOPER_OPS` (never exposed on MCP or the shell), `VERB_RUNGS` (`Needs("read_write")`, descriptive — the system-actor gate is decisive), `METHOD_ATOMICITY` (`"accept_body": "whole_batch"`), and `PARAMS["accept_body"]` (required `path`).
   - Add `@runtime_checkable class SupportsAcceptBody(Protocol)` with `async def accept_body(self, *, path: Path, authority: Authority | None = None) -> Rows[EntryRow]: ...` in `src/vfs/storage/protocol.py`, exported from `vfs.storage` and placed in `documentation/reference/python-api/storage.md`.
   - Define `ACCEPT_BODY_OPS: Final[frozenset[Op]] = frozenset({"accept_body"})` and exclude it from `SupportsMutation` in `_FAMILY_OPS` (`MUTATING_OPS - MODE_OPS - ACCEPT_BODY_OPS`), adding `(SupportsAcceptBody, ACCEPT_BODY_OPS)` beside `SupportsHistory`, so legacy mutation backends keep their existing capabilities unchanged.
   - `DatabaseStorage` advertises `"accept_body"` on SQLite and Postgres and withholds it on the `GENERIC` floor (unknown dialects cannot guarantee the byte-exact comparison and body-row lock).

2. **Enforce `who.is_system` at both router dispatch and direct storage before any I/O.**
   - Resolve explicit, session-bound, or kernel-default authority by normal rules; require `who.is_system`.
   - Any non-system caller (including `authority=None` passed directly to `DatabaseStorage.accept_body`, overriding the older trusted-default convenience) receives `Rows[EntryRow](ops=("accept_body",), errors=[classified(ErrorKind.permission_denied, detail="accept_body is reserved to the system actor")])` with zero path, data, SQL, or worker calls.
   - System calls still pass normal point-mutation gates: `vfs.unsupported` on masked/incapable mounts, `vfs.read_only` on read-only paths, and `vfs.invalid` on root or reserved/trash mutation paths, with standard mount path rebasing on responses and warnings.

3. **Prepare one observation outside the writer lock, then lock and commit only for those exact bytes.**
   - **Prepare phase (plain read snapshot, no writer lock):** Look up live entry at `path` (`entry_id`, `kind`, `version`, `source`, `content_hash`) and fetch only its authoritative body (`vfs_content.content` cast to `LargeBinary` on SQLite for `source == "text"`, `vfs_blobs.data` for `source == "bytes"`).
     - Absent or tombstoned -> `ErrorKind.not_found` (never revives tombstones).
     - Directory -> `wrong_kind("directory")`.
     - Measure the body via `offloaded_per_call(offload_pool(), ...)` (respecting `MEASURE_OFFLOAD_BYTES`).
     - Healthy (body present, `content_hash` non-null, digest matches, valid UTF-8 for text) -> return `Rows[EntryRow]` with one observation (`status="unchanged"`, `version`, `vid`, `content_hash`, `size_bytes`), zero writer transactions, and zero warnings.
     - Missing body or `content_hash is None` -> confirm across two snapshots via `BodyCheck.confirm`; return non-retryable `ErrorKind.integrity` (`reason="missing"` or `"unhashed"`), zero mutation.
     - Text body failing strict UTF-8 decoding: if its hash disagrees (or is `None`), confirm and return `ErrorKind.integrity` (`reason="mismatch"` / `"unhashed"`); if its hash matches the invalid UTF-8, return non-retryable `ErrorKind.unavailable` (`detail="the stored text is not UTF-8"`). Never restamp invalid UTF-8 as valid text.
     - Eligible mismatch (body present, `content_hash` non-null, digest differs, valid UTF-8 for text): retain the exact prepared tuple `(entry_id, path, version, source, old_hash, raw_bytes, measured_metrics)` for the commit phase.
   - **Commit phase (fresh writer transaction):**
     - Lock the entry row by `entry_id` using `lock_rows` (`src/vfs/storage/backends/database/dialects.py:658`), verifying live `deleted_at IS NULL`, `path`, `version`, `source`, and `content_hash == old_hash`.
     - Lock the authoritative body row by `entry_id` with exact byte equality against `raw_bytes`: direct blob equality for `vfs_blobs.data`, `CAST(content AS BLOB) == :raw` on SQLite text, and `convert_to(content, 'UTF8') == :raw` on Postgres text. Select only `entry_id` in the locking query.
     - If either guard misses (a rival changed the body or entry between prepare and commit), roll back and return path-local `ErrorKind.conflict` instructing the caller to inspect again, with zero mutation.
     - Database serialization retries redrive only with the original prepared tuple, never re-preparing a different body.

4. **Record durable acceptance evidence with `accepted_as_version` and bump `SCHEMA_FORMAT_VERSION` to `34`.**
   - Add nullable `Column("accepted_as_version", Integer)` to `vfs_versions` (`src/vfs/models/rows.py:555-580`), `accepted_as_version: int | None = None` to `Version` (`src/vfs/models/version.py:97`), and `accepted_as_version: int | None = None` to `VersionRow` (`src/vfs/results/versions.py`, populated only when non-null so unmarked version rows keep their exact existing projection).
   - Bump `SCHEMA_FORMAT_VERSION` from `33` to `34` (`src/vfs/models/rows.py:143`) under the existing first-touch format mismatch policy.
   - Inside the commit transaction (version `n -> n + 1`):
     - Complete the displaced body-start row in `vfs_versions` (keeping its original `actor`, `provenance`, `source_identity`, `created_at`, and subjects) with `body_is_live=False`, `is_snapshot=True`, `content_hash=old_hash`, raw payload as found, `size_bytes`, `lines`, and `accepted_as_version = n + 1`. (If no live body-start row exists, insert the fallback completed snapshot at version `n` with `accepted_as_version = n + 1`.)
     - Insert the new live-body row at version `n + 1` with `body_is_live=True`, `is_snapshot=True`, `content_hash=new_hash`, `size_bytes`, `lines`, `source`, `actor="system"`, `provenance="system"`, `grant_revision`, `lines_added=0` / `lines_removed=0` for text (bytes identical before and after; `None` for bytes files), `accepted_as_version=None`, and zero subject rows.
   - Keep the Plan 9 TSV `versions` shell builtin (`src/vfs/shell/programs.py`) at its fixed 5 columns (`v<N>\t<ISO>\t<actor>\t<diff>\t<size>B`) so agent shell pipelines (`awk`/`cut`) never break on a sporadic extra column.

5. **Update live material, invalidate derived state, and return the result after commit.**
   - Update `vfs_entries` (`version = n + 1`, `content_hash = new_hash`, `size_bytes`, `lines`, `updated_at`, clearing `indexed_epoch` and, for bytes, resetting render state to `pending` and deleting any stale `vfs_content` rendering row). Never rewrite the authoritative body row, bump parent versions, or rebuild indexes synchronously.
   - Return `Rows[EntryRow](ops=("accept_body",), rows=(obs,), errors=[warning])` where `obs` carries `path`, `kind="file"`, `status="updated"`, `version=n + 1`, `vid=mint(entry_id, n + 1)`, `content_hash=new_hash`, `size_bytes`, and `warning` is the old finding (`ErrorKind.integrity`, `Severity.warning`, `retryable=False`, old `version=n`, old `vid`, `expected_hash=old_hash`, `actual_hash=new_hash`).

## Cost

- **Ordinary reads, writes, index passes, and rebuilds:** Zero overhead.
- **Per `accept_body` call:** One point read outside the writer lock, one digest pass (inline under `MEASURE_OFFLOAD_BYTES`, one worker hop at or above), and in the writer transaction: two PK locks (entry + authoritative body), one `vfs_meta` grant-revision read, one `vfs_versions` completion update + one live-head insert, one `vfs_entries` update, and at most one stale rendering delete. Unchanged healthy calls take zero writer transactions; non-system refusals issue zero SQL statements.
- **Locks:** Entry and body row locks (and SQLite's `BEGIN IMMEDIATE` writer slot) are held only for the single-file byte-exact comparison and commit. Snapshot readers never wait on `accept_body`.

## Tests

Write before implementation:

- `IntegrityContract::test_accept_body_keeps_both_hashes_and_marks_only_acceptance`: multibyte text, empty body, and raw bytes beside a stale rendering; verifies untouched authoritative bytes, new SHA-256, `version + 1`, fresh `vid`, healthy verified read, `status="updated"` + old-version warning, displaced snapshot with `accepted_as_version = n + 1` and original writer, new live-body row under `system`, invalidated render/index state, `unchanged` repeat, survival of marker across subsequent overwrite, and `accepted_as_version is None` on an ordinary system overwrite with identical bytes.
- `IntegrityContract::test_accept_body_classifies_unusable_targets_without_mutation`: absent, directory, tombstoned, missing body, unhashed, and missing blob beside rendering leave tables untouched; SQLite test for invalid UTF-8 text (both mismatched and restamped) confirms refusal with unchanged hex.
- `tests/base/test_authority.py::test_accept_body_discloses_nothing_to_other_actors`: owner, `read_write` grant, delegated actor, anonymous, omitted public authority, session-bound caller, and direct storage with `authority=None` all receive identical pathless `permission_denied` with zero SQL and zero worker calls; system default and bound system session succeed.
- `tests/base/test_gates.py`, `tests/storage/test_protocol.py`, `tests/test_ops.py`: mount capability mask, read-only path, root/reserved/trash paths, path rebasing across sync/async faces, `SupportsAcceptBody` independence from `SupportsMutation`, generic withholding, and zero exposure on agent surfaces / shell.
- `IntegrityContract::test_accept_body_never_substitutes_a_rivals_bytes`: deterministic seam between prepare and commit (`accept_body:before-commit`) testing raw body-only rival edit, VFS move/delete/recreate rival, forced failure/cancellation after history write before commit, and concurrent snapshot reader completing while commit is held open.
- `tests/storage/database/test_integrity.py`, `tests/storage/database/test_history.py`, `tests/storage/database/test_engine.py`: one-file query/offload counts, `versions()` populating `accepted_as_version` only on marked rows (including across a metadata-only label gap) while keeping the 5-column TSV CLI unchanged, and `SCHEMA_FORMAT_VERSION == 34` first-touch refusal on prior format.

## Scope

- **In:** `src/vfs/ops.py`, `src/vfs/params.py`, `src/vfs/base.py`, `src/vfs/session.py`, `src/vfs/sync.py`, `src/vfs/sync_session.py`, `src/vfs/models/{rows,version}.py`, `src/vfs/results/versions.py`, `src/vfs/storage/{__init__,protocol}.py`, `src/vfs/storage/backends/database/{backend,drivers,history,acceptance}.py` (new `acceptance.py`), `documentation/reference/python-api/storage.md`, and the tests above. Keep `base.py` and `backend.py` within `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py`).
- **Out:** Corpus scans / `lint`, bulk `accept_body`, shell commands, and restoring from a prior version.

## One line

Only `Authority.system()` can accept a mismatched file body as found, advancing its version under a byte-exact lock, invalidating derived state, and linking the displaced history row via `accepted_as_version`.
