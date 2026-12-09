# A shell line that reads a damaged file prints `Input/output error`, never `Invalid argument`

Built on 2026-12-09 with [the unavailable-write spec](../2026-12-03-a-shell-line-whose-write-is-unavailable-prints-a-word-of-its-own/spec.md) as one change: `cat /f.md` over a damaged file prints `cat: /f.md: Input/output error` and status 1, and keeps the integrity warning. The end-to-end pin on a SQLite file is not built; a replaced `read` stands in for it. A draft, written on 2026-12-04 on the branch `a-read-refuses-a-body-that-fails-its-recorded-hash` at `455fdcf0`, which is `dev` at `bd9bc4d1` with the read check of [the hash-check-on-read spec](../2026-11-25-a-read-refuses-a-body-that-fails-its-recorded-hash/spec.md). That spec names the missing row in its Scope and says it owes a spec of its own. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

`cat /f.md; echo status=$?` over a file whose read is refused as `vfs.unavailable.integrity` prints `cat: /f.md: Input/output error` on standard error and `status=1`, as bash prints for a read that fails with `EIO`, and the line's result keeps the integrity fact as a warning as it does today.

## The problem

- **The line says the argument was wrong.** (RUN, [the probe beside this spec](probe-a-damaged-file-reads-as-invalid-argument-on-a-shell-line.py).) On a SQLite file, `/f.md` written by vfs and its body rewritten by a raw `UPDATE`, a named caller's `read` is refused as `vfs.unavailable.integrity` with `retryable=False`. Through `cli` as the same caller, `cat /f.md; echo status=$?` prints `cat: /f.md: Invalid argument` on standard error and `status=1`, and `LineResult.errors` holds the integrity fact at `Severity.warning`. The same line over a missing file prints `No such file or directory`.
- **The table has no row for the family.** (READ.) `_HOST_ERROR` in `src/vfs/shell/host.py:94-102` maps seven kinds, none of the `unavailable` family. `_refusal` at `:495-505` looks a refused verb's first failure up by its exact kind and falls back to `"invalid"`.
- **The guest has no word for it.** (READ.) `HostError` in `crates/vfs-shell/src/machine/mod.rs:233-242` has eight variants and no input/output error; `message` at `:244-257` gives each its Unix text, `Invalid` as `Invalid argument`. The host's names cross the boundary by string in `crates/vfs-core/src/shell_binding.rs:620` and `crates/vfs-shell-wasm/src/wire.rs:163` and `:695`.
- **The text bash would print.** (RUN.) `os.strerror(errno.EIO)` is `Input/output error`, errno 5, here on Linux.
- **Other specs add rows to the same table.** (READ.) [The busy-mount spec](../2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md)'s decision 6 adds `ErrorKind.busy` and a `Busy` variant; [the cross-mount copy spec](../2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md) adds `ErrorKind.cross_mount` and `CrossDevice`; [the in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md) leaves a write in doubt at `Invalid argument` by its decision 27. None adds a row for `vfs.unavailable.integrity`.

## Decisions

1. **Which kinds read as an input/output error.** Decided 2026-12-09: the wider option, every kind of the `unavailable` family by its family, taken with the unavailable-write spec, whose decision 2 reads the table by family. The in-doubt spec's decision 27 kept `Invalid argument` only until a row existed; its test now expects `Input/output error`.
2. **The variant.** Decided 2026-12-09: `HostError::Io`, wire name `io`, message `Input/output error`, status 1.
3. **The order against the busy and cross-mount specs.** Decided 2026-12-09: the busy variant landed in the same change; the cross-mount row stays with its own spec.

## Tests

- Built as `tests/shell/test_refusal_words.py::test_a_read_the_store_could_not_make_prints_an_input_output_error`: a router whose `read` of `/f.md` answers `vfs.unavailable.integrity`, run as a named caller through `run_line` with `cat /f.md; echo status=$?`, gives standard error `cat: /f.md: Input/output error\n`, standard output `status=1\n` and one integrity warning; seen failing first with `Invalid argument`.
- A Rust unit test in `crates/vfs-shell` that `HostError::Io.message()` is `Input/output error`, and the wire round trip of `"io"` in both crates.
- On a SQLite file, the probe's line through `AsyncVirtualFileSystem.cli`, as an end-to-end pin: not built.

## Scope

In: `src/vfs/shell/host.py` (`_HOST_ERROR`), `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-core/src/shell_binding.rs`, `crates/vfs-shell-wasm/src/wire.rs`, and the tests above. Out: the MCP adapter's `isError` and the guest's `EIO`, which the hash-check spec gives to specs 171 and 172; the read check itself.

## Not checked

- Programs other than `cat` over a damaged file: `head`, `wc`, a redirect from it, and the shell's `grep`.
- Whether macOS's bash prints the same text; only Linux's `strerror` was run.
- Whether any test pins `Invalid argument` for a kind of the `unavailable` family today.

## One line

A shell line that reads a file whose body fails its hash prints `Input/output error`, as bash prints for `EIO`, where it printed `Invalid argument`.
