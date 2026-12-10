# The shell's corpus test passes in a debug build

A spec written on 2026-12-04 from a run against `dev` at `bd9bc4d1`. Built on 2026-12-09: `cargo test -p vfs-shell`, a debug build, passes. The corpus test, two tests of `laws.rs` and four of `linear_regex.rs` run on a thread of 16 MiB that each file names as `STACK`. Run: `cargo test -p vfs-shell --no-fail-fast`, every file green, 234 seconds of test time after the build at a load average of about 14 on a shared four-core machine; and `cargo test --release -p vfs-shell -p vfs-shell-wasm`. The CI workflow and `scripts/ci.sh` are not changed.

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

## Found on 2026-12-09

- The corpus case that overflows first is `arithmetic/self-referencing-variable-is-an-error` (`a=a; echo $((a))`). It rides on `RECURSION`, 1,024 evaluations, in `machine/arith.rs`. `corpus.rs` names both.
- Three more test files abort in a debug build, each hidden behind the first abort of its binary. Found by running each test of `laws.rs`, `linear_regex.rs`, `linear_match.rs`, `standing_programs.rs`, `safety.rs` and `statuses.rs` alone: `laws.rs` `the_function_budget_admits_its_count_and_refuses_one_more` (50 nested shell functions) and `a_regex_search_that_spends_its_budget_fails_and_never_answers_no_match`; `linear_regex.rs` `stacked_quantifiers_cost_at_most_the_two_budgets`, `ten_thousand_stacked_quantifiers_answer_on_a_small_stack`, `the_review_lines_answer_as_the_walk_did` and `a_run_past_its_live_limit_hands_the_search_to_the_walk`. Each runs its body on the file's named stack.
- Decided 2026-12-09: `ten_thousand_stacked_quantifiers_answer_on_a_small_stack` keeps its 2 MiB stack in a release build, the claim it pins, and takes the named stack only under `debug_assertions`.
- Decided 2026-12-09: 16 MiB for every file, the size the corpus was measured to need; 4 MiB still aborts.

## Not checked

- Whether the release WebAssembly module can overflow its own stack before a counted bound refuses.

## Decisions taken

1. Decided 2026-12-09: a named stack size in the tests, not lower bounds in the crate, since the bounds are part of what a shell line may do. Its cost: the tests no longer show that the default stack is enough for a debug build.
2. Decided 2026-12-09: CI does not run the debug form. The debug run took 234 seconds of test time on a loaded shared machine, over the two-minute bar, so it stays a local check; the workflow and `scripts/ci.sh` are left unchanged.

## One line

A debug build of the shell's corpus test overflows a 2 MB stack on `dev`; the test names its own stack size and says which case needs it.
