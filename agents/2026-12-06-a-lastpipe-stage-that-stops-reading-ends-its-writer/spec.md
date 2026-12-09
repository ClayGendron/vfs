# A lastpipe stage that stops reading ends its writer

A short spec, written on 2026-12-06. Built on 2026-12-09: the `lastpipe` arm of `run_stages` in `crates/vfs-shell/src/machine/exec.rs` polls the other stages while the last stage runs, restores descriptor 0 as soon as the last stage is done, and only then waits for the other stages. The law `a_lastpipe_stage_that_stops_reading_ends_its_writer` in `crates/vfs-shell/tests/laws.rs` pins the four lines below with bash 5.3.15's answers from the pinned image, which match bash 5.2.21's; before the change three of them ended with `Internal("the line waits on nothing")`. Run: `cargo test --release -p vfs-shell -p vfs-shell-wasm`, the corpus's `lastpipe` cases unchanged.

## The outcome wanted

With `shopt -s lastpipe` set, a pipeline whose last stage stops reading before its writer has finished ends as it does without the option: the writer ends with status 141, the last stage's status is the pipeline's, and the line goes on.

```bash
shopt -s lastpipe; seq 1 200000 | head -1; echo ${PIPESTATUS[@]}
```

prints `1` and then `141 0`, as bash does.

## What the code does today

EXECUTED on 2026-12-06 through `cli` on the Python host.

- `seq 1 200000 | true; echo ${PIPESTATUS[@]}` prints `141 0`, status 0.
- `shopt -s lastpipe; seq 1 200000 | true; echo ${PIPESTATUS[@]}` prints nothing. The call fails with `vfs.internal`, `Internal("the line waits on nothing")`, exit 1.
- `shopt -s lastpipe; seq 1 200000 | head -1; echo ${PIPESTATUS[@]}` prints `1` and then fails the same way.
- `shopt -s lastpipe; seq 1 10 | true; echo ${PIPESTATUS[@]}` prints `0 0`: a writer that fits the pipe's buffer finishes.

READ: with `lastpipe`, `run_stages` runs the last stage in the line's own shell, and puts the pipe's read end on that shell's descriptor 0 (`crates/vfs-shell/src/machine/exec.rs`, the `lastpipe` arm of `run_stages`). The descriptor is put back only after the last stage and every other stage have finished. Without the option the last stage is a child shell, and its descriptors are dropped when it ends, which closes the read end and ends the writer with 141. With the option the read end stays open after the last stage ends, so a writer past the pipe's buffer of 64 KiB waits on a reader that will never read, and the machine reports that nothing can run.

## The problem

A line that sets `lastpipe` and pipes more than 64 KiB into a stage that stops early fails as an internal error, and every command after the pipeline is lost. `head`, `read` and any program that does not read its input are such stages; the shell's `grep -q` reads to the end of its input, a separate divergence, specified in [grep stops reading at its answer](../2026-12-09-grep-stops-reading-at-its-answer/spec.md). The failure is a classified `internal`, not a hang, so no caller waits; but it is the wrong answer, and it is reported as a fault of vfs.

## Decisions

1. **The read end is dropped when the last stage ends.** The `lastpipe` arm restores the shell's descriptor 0 as soon as the last stage's future is done, before it waits for the other stages. Reason: this is what ends the writer with 141 in the child-shell arm; the order of the two waits is the only difference.
2. **The pipeline's statuses are unchanged.** `PIPESTATUS` holds the writer's 141 and the last stage's status, and `pipefail` reads them as it does today.

## Tests

- `crates/vfs-shell/tests/laws.rs` or a file beside it: the three failing lines above, each with the output and the statuses bash gives; and `shopt -s lastpipe; seq 1 200000 | while read l; do :; done; echo ${PIPESTATUS[@]}`, which reads to the end and prints `0 0`.
- The conformance corpus's `lastpipe` cases pass unchanged.

## Scope

In: the `lastpipe` arm of `run_stages`. Out: every other path of a pipeline.

## Checked

- A variable set by the last stage survives the early restore: `shopt -s lastpipe; seq 1 200000 | { read a; x=$a; }; echo ${PIPESTATUS[@]} $x` prints `141 0 1`, as bash does, and the law pins it.

## One line

With `lastpipe`, the last stage's read end is closed when that stage ends, so a writer that has more to write ends with 141 and the line goes on.
