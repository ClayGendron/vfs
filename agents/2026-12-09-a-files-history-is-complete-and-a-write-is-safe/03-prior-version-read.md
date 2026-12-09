# Any prior version of a file reads back whole through `read(path, *, version=N)` and passes its recorded hash

A draft, written on 2026-12-09 and checked against `dev` at `c6a16bb41`. It is not reviewed, and nothing of this spec is built. It is the third small spec of piece 1 in [this work directory](overview.md), serving [roadmap story K8](../../context/standards/roadmap.md) and updating [the 2026-11-25 prior-version read draft](../2026-11-25-any-prior-version-of-a-file-is-read-back-whole-and-verified-by-its-hash/spec.md) and decision 5 of [the rewind spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md) to today's typed answers (`#122`). It builds on [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md) and [02-versions-listing.md](02-versions-listing.md).

## The outcome wanted

After writing `"first"` at revision 1, moving the file at revision 2 and writing `"third"` at revision 3, `read(new_path, version=1)` returns a `Rows[EntryRow]` holding `"first"` with `version=1`, its minted `vid`, `content_hash`, `size_bytes`, `source="text"` and `created_at`. `read(new_path, version=2)` returns `vfs.not_found` (`no version 2`) because revision 2 was a move with no body change. `read(new_path, version=3)` returns `"third"`. Reading a historical binary version returns its raw bytes in `data`. A damaged historical body is confirmed across two fresh snapshots and returns a single non-retryable `vfs.unavailable.integrity` error with zero rows and zero body bytes. Under the hood, the same storage seam (`SupportsVersions.read_versions`) also serves Spec 4's future rewind and line-replay consumers, including floor-seek across metadata gaps and authorized tombstones.

## Builds on

- [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md) — body-start rows in `vfs_versions` with `source` and `body_is_live`.
- [02-versions-listing.md](02-versions-listing.md) — `versions` capability, `SupportsHistory` and rights/miss conventions.
- Landed on `dev`: `BodyCheck`, `Finding`, `REASON_DETAILS` and two-attempt confirmation in `src/vfs/storage/backends/database/integrity.py:50-120`, `ErrorKind.integrity` (`vfs.unavailable.integrity`), `read()` on all four faces (`src/vfs/base.py:872-905`), `TraitKey`/`TRAIT_VALUES` in `src/vfs/storage/protocol.py:100-131`.

## Terms

- **Public version read.** `read(path, *, version=N)` — addresses one live file at an exact body-start label (or at its current revision).
- **Private version target (`VersionTarget`).** Internal target used by `SupportsVersions.read_versions` for rewind and replay: `(path, version, vid, holding=None)`, admitting live rows and tombstones, checking `vid` against the entry at `version`, and seeking the greatest body-start label at or below `version`.
- **Public version target (`PublicVersionTarget`).** Internal target `(path, version, columns)` passed by `DatabaseStorage.read` into `read_versions`.

## What the code does today

- `read()` takes `path`, `paths`, `columns`, `authority` and `range` on all four faces and has no `version` parameter (`src/vfs/base.py:872-905`).
- `SupportsVersions`, `VersionTarget`, `PublicVersionTarget` and `read_versions` do not exist in `src/vfs/`.
- `TraitKey` has 13 keys and neither `"versions"` nor `"read_version"` (`src/vfs/storage/protocol.py:100-130`).

## The problem

Once `versions()` lists a file's history, callers still have no way to read back an earlier version's body to inspect, compare or recover it. Meanwhile Spec 4's rewind and Spec 3's replayed shell line both need a verified storage seam that fetches an entry's body at a given revision without exposing `entry_id`. Building both on one storage reader avoids duplicate verification and SQL paths.

At the reference deployment of `AGENTS.md`, historical reads are a small fraction of 150,000 daily verb calls, but a single call must never scan a file's full history or hold a writer lock.

## Decisions

1. **Add keyword-only `version: int | None = None` to `read` on all four faces and `StorageBackend.read`.**
   - Signature on `AsyncVirtualFileSystem.read`, `VirtualFileSystem.read`, `AsyncSession.read`, `Session.read` and `SupportsRead.read`:
     ```python
     async def read(
         self,
         path: str | None = None,
         paths: Sequence[str] | None = None,
         *,
         columns: frozenset[str] | None = None,
         authority: Authority | None = None,
         range: ByteRange | tuple[int, int] | list[int] | None = None,
         version: int | None = None,
     ) -> Rows[EntryRow]: ...
     ```
   - `PARAMS["read"]` adds `ParamSpec("version", "int", nullable=True, minimum=1, maximum=INT_CEILING, doc="read one file at an earlier body-start version")`. Booleans and values outside `1..INT_CEILING` are `vfs.invalid` at ingress.
   - `version` is valid only for a single-path whole-body read: `version` beside `paths` (including an empty batch) or beside `range` is `vfs.invalid` at ingress before touching storage.
   - When `version is None`, the router passes no `version` keyword to storage so third-party storages that never declare historical reads keep working unchanged.

2. **Gate historical `read` on capability `"versions"` and trait `read_version: verified`.**
   - Add `"versions"` (`frozenset({"kept"})`) and `"read_version"` (`frozenset({"verified"})`) to `TraitKey` and `TRAIT_VALUES` (`src/vfs/storage/protocol.py:100-130`). `DatabaseStorage` declares both on SQLite and Postgres.
   - When `version is not None`, the router requires `"versions"` in the mount's effective capabilities (respecting mount denial masks) AND `traits.get("read_version") == "verified"`. Missing either returns `vfs.unsupported` with zero storage calls, even if `version` happens to equal the current revision. Ordinary `read` (`version=None`) never checks these.

3. **Define one private seam `SupportsVersions.read_versions` for both public `read(version=N)` and future rewind/replay.**
   - In `src/vfs/storage/protocol.py`, add `VersionTarget(NamedTuple)` (`path: Path`, `version: int`, `vid: Vid`, `holding: str | None = None`), `PublicVersionTarget(NamedTuple)` (`path: Path`, `version: int`, `columns: frozenset[str] | None = None`), and `@runtime_checkable class SupportsVersions(Protocol)` with:
     ```python
     async def read_versions(
         self,
         *,
         targets: Sequence[VersionTarget | PublicVersionTarget],
         authority: Authority | None = None,
     ) -> Rows[EntryRow]: ...
     ```
   - Neither `read_versions` nor `SupportsVersions` is a routed `Op`.
   - Implement the storage logic in a new module `src/vfs/storage/backends/database/version_reads.py`. `DatabaseStorage.read` delegates to `read_versions(targets=[PublicVersionTarget(path, version, columns)], authority=authority)` when `version is not None`.

4. **Distinguish public exact-label semantics from private floor-seek semantics.**
   - **Public (`PublicVersionTarget`):** Admit the current live file at `read` (same rights, miss, directory and trash-path refusal rules as `versions()`). Reject `version > entry.version` as `vfs.not_found` with detail `f"no version {version}"`.
     - If `version == entry.version`: resolve to the entry's `body_is_live=True` row and verify against the live body, so a caller passing `stat().one().version` after a move or metadata update still receives the current body.
     - If `version < entry.version`: require an exact `vfs_versions.version_number == version` row, returning `vfs.not_found` with detail `f"no version {version}"` on a metadata gap. In the write-1 / move-2 / write-3 sequence, `entry.version` is 3: `version=1` reads row 1, `version=2` misses (`no version 2`), and `version=3` reads the live-body head at 3.
   - **Private (`VersionTarget`):** Resolve the row at `path` on either side of the tombstone (live or newest deleted matching `vid`), check `vid_of(mint, entry_key, target.version) == target.vid`, check `read` rights, and seek the greatest `vfs_versions.version_number <= target.version` on the primary key `(entry_id, version_number)`. When `target.holding` matches the selected row's `content_hash`, skip fetching the body and return a metadata-only row without body bytes. Page batch payloads under `BLOB_PAGE_BYTES` (serving at least one target per page).

5. **Return `Rows[EntryRow]` verified against the recorded hash via `BodyCheck`.**
   - Decided 2026-12-09: `read(path, *, version=N)` returns `Rows[EntryRow]` (consistent with `ANSWERS["read"] = Rows[EntryRow]`).
   - With `columns=None`, the row's populated fields are `path`, `kind` (`"file"`), `version` (the requested version), `vid` (`vid_of(mint, entry_key, version)`), `content_hash`, `size_bytes`, `source`, `created_at` (the version row's timestamp), and exactly one body field: `content` for `source == "text"` or `data` for `source == "bytes"`. Unlike unversioned `read`, a historical read of a bytes file returns its raw original `data` by default so the caller recovers the stored bytes rather than a current rendering.
   - Column projection keeps `path`, `kind`, `version`, `vid` and intersects requested columns with the available historical fields; the full body is always fetched and hash-verified first even on a metadata-only projection.
   - For a `body_is_live=True` row, fetch the body from `vfs_content` or `vfs_blobs` and verify against the version row's `content_hash` (and if the live entry's `content_hash` disagrees with the version row's `content_hash`, report an integrity fault).
   - For a completed `body_is_live=False` row with `is_snapshot=True`, fetch `content` or `data` from `vfs_versions` and verify against `vfs_versions.content_hash`.
   - Encountering `is_snapshot=False` (not written in 0.1.0) returns `vfs.unavailable.integrity` with `reason="chain"` (`detail="the stored version chain is invalid"`) on public reads, and `not_found` (`this version is not stored whole`) on private reads until a pack writer exists.
   - Verification reuses `content_digest`, `offloaded_per_call` (`MEASURE_OFFLOAD_BYTES = 100_000`), and two-attempt `StaleSnapshot` confirmation in `integrity.py`: a stable mismatch or missing payload returns one non-retryable `vfs.unavailable.integrity` error carrying `reason`, `expected_hash`, `actual_hash`, `body`, `version` and `vid`, with zero rows and zero body bytes.

## Cost

- **Per verb call:** One healthy `read(path, version=N)` issues 1 live-entry lookup, 1 primary-key seek on `vfs_versions` (or combined body fetch for completed rows), and for a live-body row 1 body fetch from `vfs_content`/`vfs_blobs` — 2 to 3 statements past the rights gate. A confirmed integrity fault repeats one fresh attempt.
- **Memory & offload:** One body in flight per public call; hashing offloads off the event loop when body bytes >= `MEASURE_OFFLOAD_BYTES`. Private batches page payloads by `BLOB_PAGE_BYTES` and `membership_budget`.
- **Per lock:** Read-only transaction; waits on no writer and no rights change.

## Left as it is

- Forward-diff chain reconstruction (`is_snapshot=False`) ships with the 0.2 pack writer; no diff rows are emitted in 0.1.0.
- `read(path, verify=False)` salvage read lives in piece 2, and remains mutually exclusive with `version=N` (`vfs.invalid`).

## Tests

Write these tests before implementation, running the contract across memory, SQLite file and Postgres legs:

- `tests/test_params.py::test_read_version_param_validation` — omission, `None`, bounds (`0`, `-1`, `INT_CEILING + 1`), bool, string, `version` beside `paths` (including `[]`), `version` beside `range` — all refused `vfs.invalid` with zero storage calls.
- `tests/base/test_history.py::test_read_version_routes_and_gates_capabilities_and_traits` — all four faces, nested mount path rebasing, mount masking `"versions"`, backend without `read_version: verified` trait returns `vfs.unsupported`, ordinary `read` unaffected.
- `tests/support/history_contract.py::HistoryContract::test_read_version_returns_exact_body_across_moves_and_source_switches` — write `"first"` (v1), move (v2), write `"third"` (v3), move (v4), write bytes `b"\x00\xff"` (v5): `read(version=1)` returns `"first"`, `read(version=2)` misses (`no version 2`), `read(version=3)` returns `"third"`, `read(version=4)` misses, `read(version=5)` returns raw `data=b"\x00\xff"`, empty text and empty bytes work, and `read(version=99)` misses (`no version 99`).
- `tests/support/history_contract.py::HistoryContract::test_read_version_rights_isolation` — hidden vs absent identical `not_found`, list-only `permission_denied`, anonymous `unauthenticated`, directory `wrong_kind`, trash path `not_found`, revoked rights refuse previously valid version numbers, zero version/body work on denied paths.
- `tests/support/history_contract.py::HistoryContract::test_read_version_confirms_integrity_faults_without_leaking_bytes` — out-of-band SQL corruption of `vfs_versions.content`, `vfs_versions.data`, live head body, and missing payload each confirm over two attempts and return non-retryable `vfs.unavailable.integrity` with zero rows and zero leaked bytes, even when projecting metadata-only `columns={"version"}`.
- `tests/storage/database/test_version_reads.py::test_private_read_versions_seam_supports_gaps_tombstones_holding_and_paging` — `VersionTarget` floor-seeks across move gaps, reads an authorized tombstone, skips body fetch when `holding` matches hash, refuses foreign `vid` as `not_found`, and respects `BLOB_PAGE_BYTES` paging.

## Scope

In: `src/vfs/{base,session,sync,sync_session,params}.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{backend,integrity,version_reads}.py`, and tests above.

Out: `read(verify=False)` (piece 2), pack writer and diff chains (0.2), rewind caller (Spec 4).

## Not checked

Postgres leg execution and full `scripts/ci.sh` await implementation and CI.

## One line

`read(path, *, version=N)` and the shared `read_versions` seam return any stored version's verified body under the caller's current rights.
