# The shell's corpus test passes in a debug build

A draft, written on 2026-12-04 from a run against `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built.

## The outcome wanted

`cargo test -p vfs-shell` passes without `--release`, so a contributor who runs the crate's tests the ordinary way sees a result and not an abort.

## Builds on

The shell crate, `crates/vfs-shell`, and its corpus test, `crates/vfs-shell/tests/corpus.rs`, both on `dev`.

## What the code does today

- `cargo test -p vfs-shell --test corpus`, a debug build, aborts on `dev`: `thread 'the_corpus_matches_the_known_failures_list' has overflowed its stack`, then `fatal runtime error: stack overflow, aborting`. The other test in the file, `the_deltas_list_is_exhaustive`, passes.
- The same command with `RUST_MIN_STACK=4194304` aborts the same way. With `RUST_MIN_STACK=16777216` both tests pass, in 56 seconds.
- `cargo test --release -p vfs-shell -p vfs-shell-wasm` passes. The `shell` job in `.github/workflows/test.yml` and `scripts/ci.sh` both run the release form only, so no gate is red.
- The crate bounds its own recursion by count, not by stack: `FUNCTION_DEPTH` is 256 in `machine/mod.rs`, `PARSE_DEPTH` is 1,024 in `machine/arith.rs`, and `MATCH_DEPTH` is 2,000 in `machine/pattern.rs`.

## The problem

A test thread's default stack is 2 MB. In a debug build one or more corpus cases recurse deeper than that stack holds before any counted bound refuses them. The bounds are counts chosen against release frames, and a debug frame is several times larger. The abort ends the whole test binary, so every case after it is unreported.

The shipped module is the release WebAssembly build, which the Python suite under `tests/shell` runs and which passes. Whether a counted bound can be reached inside the module's own stack is a separate fact, not measured here.

## Decisions

1. **The corpus test runs its cases on a thread whose stack size the test names,** large enough for a debug build, so the result does not depend on the build profile.
2. **The case that overflows is found and named in the test's comment,** with the bound it rides on, so a later change to a bound is checked against it.

## Tests

`cargo test -p vfs-shell` without `--release` passes. It is added to the `shell` job beside the release run only if its time is under two minutes on the runner; otherwise it stays a local check and the reason is said in `scripts/ci.sh`.

## Scope

`crates/vfs-shell/tests/corpus.rs`, and one line of `.github/workflows/test.yml` and `scripts/ci.sh` if the debug run is added.

## Not checked

- Which corpus case overflows, and which bound it rides on.
- Whether the release WebAssembly module can overflow its own stack before a counted bound refuses.
- Whether `cargo test -p vfs-core` has the same shape; its debug run passes.

## Choices to confirm

1. **A named stack size in the test, or lower bounds in the crate?** Side taken: the stack size, since the bounds are part of what a shell line may do and lowering them changes what callers see. Its cost: the test no longer shows that the default stack is enough for a debug build.
2. **Does CI run the debug form too?** Side taken: only if it is under two minutes. Its cost when added: the `shell` job grows by one build of the crate.

## One line

A debug build of the shell's corpus test overflows a 2 MB stack on `dev`; the test names its own stack size and says which case needs it.
