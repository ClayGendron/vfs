# Salvage reads (`read(..., verify=False)`) and Unix `EIO` shell errors

Built on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe`. This is the first small spec of piece 2 in [this work directory](overview.md), completing landing 2 of [the checked-read spec](../2026-11-25-a-read-refuses-a-body-that-fails-its-recorded-hash/spec.md) (`175-1`, roadmap story K3, rulings D8 and D59), extending salvage to historical versions from [03-prior-version-read.md](03-prior-version-read.md), and surfacing Unix `EIO` (`Input/output error`) in the shell when a read fails integrity verification.

## The outcome wanted

An operator or diagnostic caller with ordinary read permission can inspect what is actually stored in a corrupted file without dropping down to raw SQL:

```python
ans = await fs.read("/etl/orders.csv", verify=False)
# ans.success is True; ans.one().content holds the stored bytes/text;
# ans.errors == [ResultError(kind=ErrorKind.integrity, severity=Severity.warning, ...)]
```

The same opt-in works on an archived damaged version (`await fs.read("/etl/orders.csv", version=1, verify=False)`), so evidence preserved by Spec 05 can be inspected through vfs. A missing body or broken version chain still has no body to salvage and stays refused (`Severity.error`, no row). On a shell line, `cat /etl/orders.csv` over a damaged file prints `cat: /etl/orders.csv: Input/output error` (`EIO`) instead of `Invalid argument`, so an agent immediately recognizes a storage fault rather than a syntax error.

## Builds on

- [03-prior-version-read.md](03-prior-version-read.md) — `read(path, *, version=N)`, `PublicVersionTarget`, and `BodyCheck.check_items`/`confirm` in `src/vfs/storage/backends/database/integrity.py:74-195` and `src/vfs/storage/backends/database/version_reads.py:59-162`.
- Landed on `dev` (landing 1 of `175-1`): `BodyCheck`, `Finding`, `ErrorKind.integrity`, `"read_check": "content_hash"` trait on `DatabaseStorage`, and `point_reads.py:140-204`.
- Shell error wire mapping: `crates/vfs-shell/src/machine/mod.rs:251-274`, `crates/vfs-shell-wasm/src/wire.rs:158-169` and `:718-726`, `crates/vfs-core/src/shell_binding.rs:640-649`, and `src/vfs/shell/host.py:119-128`.

## What the code does today

- `read()` on `AsyncVirtualFileSystem` (`src/vfs/base.py:868`), `VirtualFileSystem`, `AsyncSession`, `Session`, `PARAMS["read"]`, and `SupportsRead.read` (`src/vfs/storage/protocol.py:248`) takes no `verify` keyword.
- `BodyCheck` always refuses every confirmed finding (`Severity.error`, no row) and every hash-matching undecodable UTF-8 text body.
- `src/vfs/shell/host.py:119-128` omits `ErrorKind.integrity` and `ErrorKind.unavailable` from `_HOST_ERROR`, so `cat /damaged.txt` falls back to `"invalid"` and prints `Invalid argument`.

## Decisions

1. **Add keyword-only `verify: bool = True` to `read` across all four Python faces, `PARAMS["read"]`, and `SupportsRead.read`.**
   - `PARAMS["read"]` gains `ParamSpec("verify", "bool", nullable=False, default=True, doc="check each served body against its recorded hash; False serves a damaged body with a warning")`. Non-boolean values (including `None` or integers) are rejected as `vfs.invalid` at ingress.
   - When `verify is True` (the default), the router passes no `verify` keyword to storage, keeping third-party `SupportsRead` implementations unchanged.
   - When `verify is False`, the router inspects the target mount's `traits()`:
     - If the storage declares `"read_check"` in `traits()`, the router passes `verify=False` to `storage.read(...)`.
     - If the storage does not declare `"read_check"`, the router sends a plain `read` with no `verify` keyword and returns the storage's unchecked answer with no warning (matching decision 24 of `175-1`).

2. **Salvage read on current bodies (`BodyCheck(executor, salvage=True)`).**
   - A salvage read runs the same rights screen, the same digest check, and the same two-attempt confirmation as a verified read.
   - A healthy body read with `verify=False` returns normally with zero warnings.
   - A confirmed `mismatch` or `unhashed` finding is served in its row (`success=True`) alongside one `ResultError(kind=ErrorKind.integrity, severity=Severity.warning, retryable=False, ...)` carrying the same six-key `data` record (`reason`, `expected_hash`, `actual_hash`, `body`, `version`, `vid`) and zero body bytes in the error.
   - A confirmed `missing` finding has no bytes to return and remains `Severity.error` with no row.
   - On SQLite (`profile.content_bytes=True`), a salvaged text body whose stored bytes are invalid UTF-8 is decoded with replacement (`body.decode("utf-8", errors="replace")`, producing `U+FFFD` so JSON/wire payloads never fail on surrogates):
     - If its hash mismatches (or is `unhashed`), serve the replacement text with the confirmed `integrity` warning.
     - If its hash matches (restamped invalid UTF-8), serve the replacement text with one non-retryable `vfs.unavailable` warning (`Severity.warning`, detail `"the stored text is not UTF-8"`), with no redrive.
   - A caller who lacks read permission on the target receives the same `not_found` / `permission_denied` refusal as on a verified read, with zero hashing and zero disclosure.

3. **Allow `read(path, *, version=N, verify=False)` to salvage archived damaged versions.**
   - Extend `PublicVersionTarget` with `verify: bool = True` (default `True` so existing callers are unaffected). `DatabaseStorage.read(..., version=N, verify=verify)` passes `PublicVersionTarget(path, version, columns, verify=verify)` into `read_versions`.
   - `read_version_rows` creates or passes `salvage=True` when salvaging a `PublicVersionTarget`:
     - Confirmed `mismatch` (or live-head `unhashed` / live-head `entry_hash != version_hash` disagreement where the live body is still fetched for salvage) serves the stored body with one `ErrorKind.integrity` warning (`Severity.warning`, `retryable=False`).
     - Confirmed `missing` (NULL body column) and `chain` (`is_snapshot=False`) have no whole body to serve and remain `Severity.error` with no row.
     - On SQLite, invalid UTF-8 text in an archived or live version under `verify=False` follows the same `U+FFFD` replacement decode rules as decision 2.
   - Private `VersionTarget` (rewind/replay) always verifies strictly (`verify=True`).

4. **Map `ErrorKind.integrity` and `ErrorKind.unavailable` to Unix `EIO` (`Input/output error`) in the shell.**
   - Add `HostError::Io` to `crates/vfs-shell/src/machine/mod.rs:251-274` with display message `"Input/output error"`.
   - Wire `"io" <-> HostError::Io` in `crates/vfs-shell-wasm/src/wire.rs` and `crates/vfs-core/src/shell_binding.rs`.
   - Map `ErrorKind.integrity: "io"` and `ErrorKind.unavailable: "io"` in `_HOST_ERROR` (`src/vfs/shell/host.py:119-128`).
   - Rebuild the Rust extension (`uv sync --offline --all-extras --group dev --reinstall-package vfs-py`) so the embedded WebAssembly shell includes `HostError::Io`.
   - Shell `cat` keeps `verify=True` (no salvage flag in the shell); on a damaged file, `cat /damaged.txt` exits `1` and writes `cat: /damaged.txt: Input/output error` to stderr.

5. **Update contract hints and docstrings.**
   - Update `ErrorKind.integrity`'s hint in `src/vfs/results/kinds.py` to include the salvage option (`"Overwrite the file from a trusted copy, or read it with verify=False to salvage what is stored."`).
   - Update `SupportsTraits` (`read_check`), `SupportsRead.read`, all four `read()` face docstrings, and `grep()`'s docstring (noting that a grep hit is not a verified read; `read` is).

## Cost

- **Per verb call:** Plain `read()` (`verify=True`) adds zero statements, zero trait checks, and zero extra allocations. Salvage `read(verify=False)` adds one in-memory `traits()` check per mount and the same hash/confirmation cost as a verified read.
- **Per write / index visit / lock:** Zero. No writer locks and no schema changes.
- **Shell `EIO`:** One enum variant in `HostError` and two dict entries in `_HOST_ERROR`; zero runtime overhead.

## Tests

Write before implementation:

- `IntegrityContract::test_the_salvage_read_serves_a_damaged_body_with_a_warning` (mismatch, unhashed, healthy no-warning, bytes `data`, batch with healthy sibling, trash view) on memory, SQLite, and Postgres conformance legs.
- `IntegrityContract::test_the_salvage_read_refuses_a_missing_body` (missing text and missing blob stay `Severity.error`, no row).
- `tests/storage/database/test_integrity.py`: non-UTF-8 SQLite salvage (mismatched invalid UTF-8 and restamped invalid UTF-8 both serve `U+FFFD` text with warning and zero leaked bytes in errors); unauthorized salvage leaks nothing.
- `tests/storage/database/test_version_reads.py`: `read(path, version=N, verify=False)` salvages a corrupted historical snapshot and corrupted live head with `Severity.warning`, decodes invalid UTF-8 with `U+FFFD`, and still refuses `missing` and `chain` as `Severity.error`.
- `tests/test_params.py`, `tests/base/test_authority.py`, `tests/base/test_history.py`, `tests/test_sync.py`: `verify` signature parity across all four faces, non-bool refusal, router dispatch sends `verify=False` only to `read_check` mounts and omits `verify` on plain reads and third-party storages; chained `grep` over a damaged file surfaces `integrity`.
- `crates/vfs-shell` / `crates/vfs-shell-wasm` unit test for `HostError::Io` wire round-trip and `"Input/output error"` text, plus Python shell test pinning `cat /damaged.txt` stderr (`"Input/output error"`) and exit code `1`.

## Scope

- **In:** `src/vfs/params.py`, `src/vfs/base.py`, `src/vfs/session.py`, `src/vfs/sync.py`, `src/vfs/sync_session.py`, `src/vfs/results/kinds.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{backend,integrity,point_reads,version_reads}.py`, `src/vfs/shell/host.py`, `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, and the tests above. Keep `base.py` and `backend.py` within `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py`).
- **Out:** Non-laundering writes (Spec 05), `accept_body` (Spec 06), ranged-read `range_verified` (Piece 5), and `grep` scan UTF-8 handling.

## One line

`read(..., verify=False)` salvages mismatched or unhashed current and historical bodies with a warning while refusing missing bodies and broken chains, and shell `cat` reports integrity faults as Unix `Input/output error`.
