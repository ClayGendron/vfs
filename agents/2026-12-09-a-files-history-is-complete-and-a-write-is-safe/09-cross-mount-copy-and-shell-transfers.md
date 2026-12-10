# Cross-mount file `copy` and Unix/Plan 9 shell transfers (`EXDEV` & overwrite)

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe` at `f57a2e4a`, amended after [spec design review](reviews/2026-12-09-spec-09-design-review.md). This is the third small spec of piece 3 in [this work directory](overview.md), adapting [the 2026-11-25 cross-mount copy draft](../2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md) (`160-1`) to today's tree (`replace=True`, `if_vids`, `request_key`, `executable`, Piece 1/2 integrity) and bundling the Rust/WASM shell transfer updates (`HostError::CrossDevice` and `mv`/`cp` overwrite behavior) into one wheel rebuild.

## The outcome wanted

1. **Cross-mount file `copy`:** Calling `copy("/course/rubric.pdf", "/mine/rubric.pdf")` across two mounts (even when `/course` is read-only) copies the file as a bounded, byte-paged `read` on the source mount and `write` on the destination mount, returning `ops=("copy",)` and **one** `INFO cross_mount` record per `(source_mount, dest_mount)` pair declaring that the copy crossed mounts and was not atomic. `move` across mounts and `copy` of a directory across mounts remain refused with `vfs.cross_mount`.
2. **Unix/Plan 9 shell transfers:** In `fs.cli`:
   - `cp /a/file.txt /b/file.txt` succeeds across mounts (preserving `+x` on newly created files and keeping an existing destination's `+x` on overwrite).
   - `mv /a/file.txt /b/file.txt` and `cp -r /a/dir /b/dir` fail with exit 1 and `Invalid cross-device link` (`EXDEV`) instead of `Invalid argument`.
   - `mv a b` and `cp a b` overwrite an existing destination file `b` by default (unless `-n` is passed; for `mv`, the last of `-n`/`-f` wins, while for `cp`, `-n` keeps the destination even with `-f`, matching GNU coreutils), matching Unix and Plan 9 shell ergonomics while keeping every replaced file restorable in VFS trash (`mv`) or version history (`cp`).

## Builds on

- [07-transfer-replace.md](07-transfer-replace.md) & [08-transfer-destination-vids.md](08-transfer-destination-vids.md) — `replace=True`, `if_vids` on `copy`, and `transfer_replace` trait.
- Landed `byte_chunked` (`src/vfs/batching.py`), `offloaded_per_call` / `MEASURED_BODY` (`src/vfs/offload.py`), `write(if_absent=...)`, `read` with `read_check` verification, `executable` bit, and shell wire codecs (`crates/vfs-shell`, `crates/vfs-shell-wasm`, `crates/vfs-core`, `src/vfs/shell/host.py`).

## What the code does today

- `_route_two_path` (`src/vfs/base.py:2681-2682`) refuses every cross-mount pair for both `move` and `copy` with `ErrorKind.cross_mount` and no detail.
- `ErrorKind.cross_mount`'s hint (`src/vfs/result_errors.py:283`) reads `"Move within one mount, or copy then delete across mounts."`
- `_HOST_ERROR` (`src/vfs/shell/host.py:119`) has no `ErrorKind.cross_mount` mapping (falls back to `"invalid"` -> `"Invalid argument"`), and `Request::Move` / `Request::Copy` (`crates/vfs-shell/src/programs/files.rs:606-615`, `crates/vfs-shell/src/host/memory.rs:474,507`, `src/vfs/shell/host.py:605-608`) carry no `replace` boolean.

## Decisions

1. **Extract `src/vfs/pairs.py` so `base.py` stays within `MODULE_LINE_BASELINE`.**
   - Move pair coercion (`_coerce_two_path`) and cross-mount copy orchestration into private module `src/vfs/pairs.py`, placed on the same import-ladder rung as `vfs.listing`, `vfs.cursor`, `vfs.shell`, and `vfs.preconditions` (`tests/lint/test_code_shape.py`). Because `vfs.pairs` cannot import same-rung `vfs.listing` or `vfs.preconditions`, `_route_two_path` in `base.py` owns `routed_pair_vids` and `gather_settled` and passes pre-localized destination vids into `pairs.copy_across_mounts`. Lower `MODULE_LINE_BASELINE["src/vfs/base.py"]` in `tests/lint/allowlist.py` to its new count.
   - Define `TRANSFER_PAGE_BYTES: Final = 8 * 1024 * 1024` (matching `BLOB_PAGE_BYTES` without importing backend internals).

2. **Up-front routing, gating, and validation for cross-mount `copy` pairs.**
   In `_route_two_path`, before any storage is called:
   - **`move` across mounts:** Refused `ErrorKind.cross_mount` at `src` (target `dest`, detail `"a move stays within one mount; copy each file, then delete the source"`). Never turned into copy+delete.
   - **Keyed cross-mount `copy`:** If `request_key is not None` and any `copy` pair crosses mounts, refuse the whole call `ErrorKind.cross_mount` at `src` (target `dest`, detail `"a keyed copy stays within one mount; send the pair without request_key"`) before reading any mount's `replay` trait or calling any storage.
   - **Duplicate destination across mounts:** If two pairs in one `copy` call name the same normalized destination path and at least one crosses mounts, refuse whole before dispatch:
     - When `replace=False`: bare `ErrorKind.exists` at `dest` (target = later pair's `src`, no `data`).
     - When `replace=True`: `ErrorKind.invalid` at `dest` (`detail="duplicate destination in copy batch"`), aligning with Spec 07's `own` guard.
   - **Endpoint gates for cross-mount `copy`:**
     - **Source:** Check `"read" in src_mount.caps` (`unsupported` at `src_mount.path` otherwise), then explicitly call `check_target_path(src_terminal.rel, verb="copy")` (`invalid` at `src_full` otherwise — never delegate to `_gate_entry(..., "read", ...)`, which skips reserved/trash checks because `"read"` is not in `MUTATING_OPS`). Source mount's `"copy"` mask and permission maps are not consulted.
     - **Destination:** Check `"write" in dest_mount.caps and "copy" not in dest_mount.deny_ops` (`unsupported` at `dest_mount.path` otherwise), check `check_target_path(dest_terminal.rel, verb="copy")` and `_busy_guard(dest_full, subtree=True)`, and run `check_writable_composed` at `dest` with `subtree=False` (`read_only` otherwise).
     - `transfer_replace` trait is **not** checked on destination mounts for cross-mount pairs (even with `replace=True`), because the destination storage receives `write`, never `copy(replace=True)`.
     - Destination `if_vids` keys on cross-mount `copy(..., replace=True)` require the destination mount to declare `"vid"` (`unsupported` otherwise).
   - One refused pair in the up-front loop refuses the whole call with zero storage calls.

3. **Group by `(src_mount, dest_mount)`, size once, and stream in `TRANSFER_PAGE_BYTES` pages.**
   - Cross-mount pairs group by `(src_mount.path, dest_mount.path)` in first-seen order. One coroutine runs the cross-mount groups sequentially (bounding peak body memory across the entire call to one page), running under `gather_settled` beside any in-mount groups of the same call (mixed in-mount + cross-mount pairs run concurrently with no cross-mount ordering dependency, as with all multi-mount batches).
   - **Sizing read (one per group):** Call source mount `read` (via `_dispatch_entry`) over all deduplicated sources in the group with `columns=frozenset({"kind", "source", "size_bytes", "mime_type", "version", "executable"})` (bodiless, judged at `read` rung).
     - Accumulate all non-fatal warnings from `sizing.errors`; fail the whole group with nothing written only when `not sizing.success` (fatal failure) or when a directory/missing source is found:
     - Translate both `wrong_kind` errors with `(error.data or {}).get("kind") == "directory"` (leaving parent-is-a-file `wrong_kind("file")` untouched) **and** any `sizing.rows` entry with `kind == "directory"` to one `ErrorKind.cross_mount` per pair referencing that source (at that source, target = pair's destination, detail `"a directory does not cross a mount boundary; copy its files"`).
     - A source returning neither a row nor an error is refused `ErrorKind.not_found`.
   - **Byte-paged reads and writes:** Partition the group's pairs (preserving caller order) via `byte_chunked` using each source's `size_bytes` (absent `size_bytes` counts as `TRANSFER_PAGE_BYTES`, riding alone) under `TRANSFER_PAGE_BYTES`:
     - Classify `sizing_row.source == "bytes"` as bytes and anything else (`"text"` or `None`) as text.
     - **Body reads:** Deduplicate paths per read (`list(dict.fromkeys(...))`) and index returned rows by `src_full` (supporting duplicate sources copied to multiple destinations). Issue at most two verified `read` calls per page on the source mount — one for text sources (`columns={"content", "source", "mime_type", "version"}`) and one for bytes sources (`columns={"data", "source", "mime_type", "version"}`). Never pass `verify=False`: a damaged source on a `read_check` storage is refused `vfs.unavailable.integrity` and never laundered across mounts.
     - **Body-read validation & drift guard:** Accumulate non-fatal warnings. If `not body_res.success`, translate any `wrong_kind("directory")` (rival replaced source file with directory between reads) to retryable `ErrorKind.conflict` at that source, stop the group, and send no write. A source returning neither a row nor an error is refused `ErrorKind.not_found`; a row whose expected body (`data` for bytes, `content` for text) is `None` is refused `ErrorKind.unavailable` (never written as `""`). If any source's `version` or body source changed since sizing, refuse the page with retryable `ErrorKind.conflict` at that source (`data={"version": current_version}` when `current_version is not None` else `None`, `retryable=True`) and stop before writing.
     - **`executable` rule:** When `sizing_row.executable is True` and `"chmod" in dest_mount.caps`:
       - If `replace=False` or `page_dest_vids.get(dest_rel) == ABSENT`, set `exe = True`.
       - If `replace=True` and the destination is not marked `ABSENT`: when `"stat" in dest_mount.caps`, issue one bodiless `stat` on `dest_mount` for *only* the `+x` un-marked destinations in the page (zero extra calls when no source in the page is executable); set `exe = True` for destinations reported absent and `exe = None` for destinations reported present (preserving existing files' mode bits while keeping `+x` on newly created files, including default shell `cp`). When `"stat"` is absent from `dest_mount.caps`, set `exe = None`.
       - Otherwise set `exe = None`.
     - **Offloaded `Entry` construction & destination write:** Assemble `page_entries` in the page's original caller pair order (even when body reads split text and bytes). Measure and validate entries off the event loop via `offloaded_per_call` + `MEASURED_BODY` when total page bytes `>= MEASURE_OFFLOAD_BYTES` (avoiding event-loop hash stalls). Catch `pydantic.ValidationError` (e.g., reserved `/.agents` directory destination or NUL byte from a non-DB source) and refuse the page with `classified(ErrorKind.invalid, dest_full, detail=validation_message(exc))`, stopping the group before writing.
     - Call destination mount `write` with `entries=page_entries`, `if_absent=not replace`, `parents=False`, and `if_vids=page_dest_vids` (when `replace=True` and any destination in the page was keyed). Accumulate all rows returned (even partial rows on a `row`-atomic destination failure) and all errors/warnings; if `not write_res.success`, stop the group.
     - **Explicit `write`-delegation semantics under `replace=True`:** Cross-mount `copy(..., replace=True)` delegates site/precondition adjudication to destination `write`: a live directory at `dest` answers `wrong_kind("directory")` without `if_vids` (matching Unix `cp` `EISDIR`) or `conflict` (`stale_vid`) with a concrete `Vid`; an identical-body destination with a stale `if_vids` answers `unchanged` (matching `write`'s idempotent resend contract); and an all-`ABSENT` page runs under `ADDITIVE_WRITE` (`add`).
     - `external_id`, edges, render stamps, and media dimensions do not cross mounts; bytes files start `render_status="pending"` on the destination mount.
   - **Failure, `close()`, and cancellation:** A failed page (or `fs.close()` landing between pages) stops its group; earlier committed pages stay written and emit their `INFO cross_mount` record with `copied = len(landed_rows)`. Cancellation keeps committed pages, stops sending further calls, and propagates `CancelledError`.

4. **Result shape, one `INFO cross_mount` record per landed group, and updated hint/details.**
   - Rebuild each group's result under `ops=("copy",)` from its landed rows (in caller order) plus all accumulated errors/warnings.
   - When a group landed `N >= 1` of its `M` pairs, append **one** `ResultError` via `classified(ErrorKind.cross_mount, dest_mount.path, target=src_mount.path, source=dest_mount.path, severity=Severity.info, detail=f"{N} of {M} pairs copied, each as a read of the source mount and a write of this one", data={"copied": N, "pairs": M})` (`classified` automatically stamps `data["vfs.target"] = str(src_mount.path)`, and outer mount hops rebase `path`, `source`, and `vfs.target`).
   - Update `ErrorKind.cross_mount`'s hint in `src/vfs/result_errors.py` to:
     `"Only a file copy crosses a mount boundary, as a read and a write that are not one atomic step."`

5. **Shell `EXDEV` (`HostError::CrossDevice`) and Unix/Plan 9 `mv`/`cp` overwrite behavior.**
   - Add `HostError::CrossDevice` (`"Invalid cross-device link"`) across:
     - `crates/vfs-shell/src/machine/mod.rs`
     - `crates/vfs-shell-wasm/src/wire.rs`
     - `crates/vfs-core/src/shell_binding.rs`
     - `src/vfs/shell/host.py` (`_HOST_ERROR[ErrorKind.cross_mount] = "cross_device"`)
   - Add `replace: bool` to `Request::Move` and `Request::Copy` in `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-shell/src/host/memory.rs` (returning `Err(HostError::Exists)` when `!replace` and target exists), `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, and `src/vfs/shell/host.py`:
     - In `crates/vfs-shell/src/programs/files.rs`: for `mv`, `'f'` / `"--force"` sets `no_clobber = false` (last of `-n`/`-f` wins); for `cp`, `-n` keeps the destination even when `-f` / `"--force"` is also passed (matching GNU `cp`); both pass `replace: !no_clobber` on `Request::Move` and `Request::Copy`.
     - In `src/vfs/shell/host.py::_mutate`: forward `replace=bool(args.get("replace", False))` to `fs.move(...)` and `fs.copy(...)`. *(Mounts lacking `transfer_replace` refuse in-mount shell `mv`/`cp` unless `-n` is passed.)*
   - Rebuild the native/WASM extension via `uv sync --offline --all-extras --group dev --reinstall-package vfs-py` and verify `cargo test -p vfs-core`, `cargo test -p vfs-shell-wasm --test wire_roundtrip`, and `cargo test -p vfs-shell --lib` / targeted tests.

## Cost

- **Single-file cross-mount copy:** 3 storage calls (1 sizing read + 1 body read + 1 write; +1 bodiless `stat` only when `replace=True` and source is `+x`).
- **10,000-file batch:** 1 sizing read + `ceil(bytes / 8 MiB)` pages (1–2 reads + 1 write per page), with `Entry` hashing offloaded off the event loop. Peak body memory stays bounded at `max(TRANSFER_PAGE_BYTES, largest_file)`.
- **Result size:** Exactly 1 `INFO` record per `(src_mount, dest_mount)` pair regardless of batch size (1 line for 10,000 files instead of 10,000 lines).
- **Locks:** Source is never locked; destination write lock is held for at most one 8 MiB page commit at a time.

## Tests

- `tests/base/test_copy_across_mounts.py`:
  - Text and bytes cross-mount copy (byte-equal, `render_status="pending"`, `external_id`/edges left behind, `executable=True` preserved on new files under both `replace=False` and `replace=True` when dest has `chmod`, kept on existing dest under `replace=True`, and omitted when dest lacks `chmod`).
  - Read-only source mount & `copy`-masked source mount succeed; read-only dest, `write`-masked dest, `copy`-masked dest, and `/.vfs/trash/...` source refuse before any storage call.
  - Occupied dest refuses `exists` (`replace=False`); tombstoned dest creates new file leaving tombstone restorable; `replace=True` updates occupant keeping `entry_id`/owner/`executable`, preserves damaged-occupant integrity warnings, forwards destination `if_vids`, needs no `transfer_replace` trait on dest mount, and documents/verifies `wrong_kind("directory")` / `stale_vid` / `unchanged` `write`-delegation behavior.
  - Directory source (single and multi-destination duplicate) refuses `cross_mount` with zero writes; `move` across mounts refuses `cross_mount`; keyed cross-mount `copy` refuses `cross_mount` before reading `replay` trait; duplicate dest across mounts refuses bare `exists` (`replace=False`) or `invalid` (`replace=True`) up front; duplicate source in one group reads once and writes both destinations; reserved `/.agents` destination returns `invalid` (no `ValidationError` crash).
  - Non-DB source backend edge cases (`source=None`, directory row in `sizing.rows`, missing body row, `None` body, `version=None` drift).
  - Paging under patched `TRANSFER_PAGE_BYTES` (mixed text + bytes preserving caller row order, failed page or mid-copy `fs.close()` stops group keeping earlier pages and emitting `INFO` record with exact `copied`/`pairs`, 1 record per mount pair); version/source/directory drift between sizing and body read returns retryable `conflict`; damaged source on `read_check` mount fails with `integrity` and writes nothing; cancellation keeps committed pages and stops; 36-level rights-parity matrix (`none..read_write` × `none..read_write` for named and anonymous callers).
- `tests/base/test_copy_across_mounts_at_scale.py` (`@pytest.mark.slow`): 10,000-file cross-mount copy verifying exact page call counts, offloaded hashing, and 1 `INFO` record.
- `tests/shell/test_host.py` & `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`:
  - `cp /a/f.txt /b/f.txt` (including executable script preserving `+x`) succeeds across mounts; `mv /a/f.txt /b/f.txt` and `cp -r /a/d /b/d` exit 1 with `Invalid cross-device link`; `mv a b`, `cp a b`, `mv -n -f a b`, and `cp --force a b` overwrite existing file `b` (restorable in trash / version history) while `mv -n a b` and `cp -n a b` do not clobber; `HostError::CrossDevice` round-trips cleanly.
- `tests/results/test_render.py`, `tests/base/test_dispatch.py`, `tests/lint/test_code_shape.py`, and `scripts/docs.sh check`.

## Scope

- **In:** `src/vfs/pairs.py` (new), `src/vfs/base.py`, `src/vfs/result_errors.py`, `src/vfs/shell/host.py`, `crates/vfs-shell/src/{machine/mod.rs,host/memory.rs,programs/files.rs}`, `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `documentation/reference/{access-levels,shell}.md`, `README.md`, `tests/lint/{allowlist,test_code_shape}.py`, and the tests above.
- **Out:** Cross-mount `move`, recursive cross-mount directory copy in kernel or shell (`cp -r` across mounts stays `EXDEV`), and `REPLAY` table (Piece 4).

## One line

File `copy` crosses mount boundaries as a bounded, offloaded, paged verified read + write reported once per mount pair, while the shell maps `cross_mount` to `Invalid cross-device link` (`EXDEV`) and makes `mv`/`cp` overwrite files by default unless `-n`.
