# Spec Design Review: `09-cross-mount-copy-and-shell-transfers.md`

Reviewed [09-cross-mount-copy-and-shell-transfers.md](../09-cross-mount-copy-and-shell-transfers.md) against `src/vfs/{base,batching,mounts,listing,result_errors,offload}.py`, `src/vfs/results/render.py`, `src/vfs/shell/host.py`, `crates/vfs-shell/src/{machine/mod.rs,host/memory.rs,programs/files.rs}`, `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `tests/lint/{allowlist,test_code_shape}.py`, and `AGENTS.md`.

## Verdict

**Needs amendments** — 4 High, 5 Medium, 4 Low findings (all folded into `09-cross-mount-copy-and-shell-transfers.md`).

## Findings

1. **H1. `replace=True` with `exe=None` silently stripped `+x` on newly created cross-mount files, breaking shell `cp`** (`READ`, `INFERRED`).
   - When `sizing_row.executable is True` and `"chmod" in dest_mount.caps`: set `exe=True` under `replace=False` or `ABSENT`; under `replace=True` on un-marked paths, issue one bodiless `stat` on `dest_mount` for *only* the `+x` destinations in the page (0 extra calls when none are executable), setting `exe=True` for absent paths and `exe=None` for present paths.
2. **H2. Reusing `_gate_entry(src_mount, "read", ...)` skipped `check_target_path` and allowed `/.vfs/trash/...` to copy across mounts** (`READ`, `INFERRED`).
   - Check `"read" in src_mount.caps` and explicitly call `check_target_path(src_terminal.rel, verb="copy")`.
3. **H3. Uncaught `pydantic.ValidationError` on reserved `/.agents` destinations / NUL text + inline 8 MiB hashing stalling the event loop** (`READ`, `INFERRED`).
   - Measure and build page `Entry` objects off the event loop via `offloaded_per_call` + `MEASURED_BODY` at `>= MEASURE_OFFLOAD_BYTES`, catching `ValidationError` as `ErrorKind.invalid`.
4. **H4. Behavioral deltas between in-mount `copy(replace=True)` and cross-mount `copy(replace=True)` via `write`** (`READ`, `INFERRED`).
   - Aligned duplicate-destination refusal (`invalid` under `replace=True`, bare `exists` under `replace=False`) and explicitly documented destination `write` delegation (`wrong_kind("directory")` / `stale_vid` / `unchanged` / `ADDITIVE_WRITE`).
5. **M1. Missing files in Scope (`crates/vfs-shell/src/host/memory.rs`, `tests/lint/allowlist.py`) and `cargo test -p vfs-shell`.**
6. **M2. Non-DB source backend edge cases (`source=None`, directory row in `sizing.rows`, missing body / `None` body, `version=None` drift).**
7. **M3. Duplicate sources in one group, multi-destination directory refusal, and caller-order preservation on mixed text+bytes pages.**
8. **M4. Gate group abort on `not result.success` and preserve non-fatal warnings and partial `row`-atomic rows across pages.**
9. **M5. Handle `-f`/`--force` overriding `-n` in `files.rs`, use `args.get("replace", False)` in `host.py`, and note non-`transfer_replace` mount behavior.**
10. **L1–L4.** Exact destination gate predicate (`"write" in dest_mount.caps and "copy" not in dest_mount.deny_ops`, `subtree=False`); omit redundant `"vfs.target"` from `data`; `vfs.pairs` import-ladder rule; rival file→directory drift handling; mid-copy `fs.close()` test; `scripts/docs.sh check`.
