# Code review: landing 3, a shell line ends by its deadline, and a stop in any part ends the whole line

Reviewed on 2026-12-09: `git diff 0f5a92e2..a2c8af56` on `wt/termination`, four commits, against `agents/2026-11-22-shell-runtime-termination/spec.md`, the wire-lifecycle spec's status line, the scope spec of this directory and `AGENTS.md`. Time box 35 minutes, 08:37 to 09:12 New York time; the review was written at 08:52 with every lens run and every finding put through a refutation attempt.

## Verdict

Does not land yet: one new test fails every time it is the first shell line of its process, so the suite goes red whenever an xdist worker draws it first. The product code holds every contract claimed; the fix is to the test alone, plus one sentence of documentation.

## Findings

### Medium: the real-clock deadline test fails on a cold runtime (EXECUTED)

`test_a_verb_awaited_past_the_deadline_is_cancelled_and_ends_the_line` in `tests/shell/test_host.py` gives the line `Deadline.after(0.05)` and asserts `result.stdout == "hi\n"`. The 50 ms covers the module's first compile in the process, which takes longer than that, so the deadline passes before the first slice and the line answers 124 with empty output.

Reproduction, three runs, three failures: `timeout 120 uv run --no-sync pytest -p no:cacheprovider -n 0 tests/shell/test_host.py -q -k test_a_verb_awaited_past_the_deadline` gives `AssertionError: what the line printed before the stop is kept`, `assert '' == 'hi\n'`. Run inside the larger selection, after other lines have warmed the runtime, it passes. Under `-n auto --dist worksteal` the outcome therefore depends on which test a worker draws first, and on a loaded runner even a warm start can exceed 50 ms.

The test asserts no elapsed time, so it keeps the letter of "Count operations, never wall-clock time", but its outcome still depends on how fast the runner is, which is the failure that rule exists to prevent.

Smallest fix: run one line, such as `await run_line(fs, "true", ADA)`, before the line under test so the runtime is compiled, and build the deadline only after it. A better fix removes the race: start the deadline's clock from inside `stalled`, for example by having `stalled` wait on an event that a test-owned `asyncio.timeout` cannot reach, or by giving the line a deadline of several seconds and having `stalled` cancel nothing until the first slice has been seen.

### Low: "nothing is left running in the background" overstates the slice case (EXECUTED)

`documentation/maintainers/cancellation.md`, the new section, says no work is left running after the deadline. When the deadline passes during a slice, `_within` cancels the `asyncio.wrap_future` wait, `run_line` calls `machine.cancel()` and returns, and the slice keeps its pool thread until the next epoch tick.

Probe: a `while :; do :; done` line with `slice` and `fuel_slice` at 10**15 and `Deadline.after(0.3)` returned 124. The worker finished its slice 15 ms after `run_line` returned. No verb and no storage lock is involved, so the lock rule of `AGENTS.md` is not touched. `run_line`'s own docstring already says a cancelled slice "ends within one tick of the runtime's clock".

Smallest fix: one sentence in the new section saying a slice running at the deadline ends within one tick of the runtime's clock, after the call has returned.

### Note: a verb that raises while being cancelled escapes the line (EXECUTED)

A stand-in `answer` that turns the deadline's `CancelledError` into `RuntimeError("cleanup failed")` makes `run_line` raise that `RuntimeError`, and `machine.cancel()` is not called; the machine is dropped with the frame. This is not new: a verb that raised anything before this change escaped the same way. What is new is that the deadline can now be the cause. `documentation/maintainers/cancellation.md` says the storages settle a cancel rather than raise, so no reachable case was found.

### Note: the fork-during-start test does not pin the fork inside the compile (READ)

`test_a_child_forked_while_the_runtime_starts_makes_its_own` starts a thread that compiles and forks at once. The first finding shows a cold compile outlasts 50 ms, so the fork lands inside the compile almost every time, but nothing forces it to. Both orders pass, so the test holds the outcome, not the timing.

## Contract checks that held

1. Deadline over the whole call. Already past: `_within` raises before any hop (`test_a_deadline_already_past_starts_nothing`), and the native constructor refuses with `timeout` before it makes an instance. Queue time: `_started` reads `deadline.remaining()` on the worker. Each slice and each request goes through `_within`, and `draw` checks `expired()` before every verb a host program calls. `Deadline.never()` gives `asyncio.timeout(None)`; the line `echo hi` returned 0 and `hi` (EXECUTED). A verb's own `TimeoutError` passes through, because `scope.expired()` is false for it.
2. A verb that swallows the cancel and returns a reply: the reply is dropped, the next `_within` finds the deadline passed, and the line ends 124 at the deadline (EXECUTED, 0.3 s). The caller cancelling during a verb raises `CancelledError` to the caller, not 124 (EXECUTED). `asyncio.timeout` counts uncancels, so the caller's own cancel is not mistaken for the deadline.
3. A fatal stop in a job: `run_item` latches the first `Flow::Fatal` on the hub, and `Machine::step` checks the latch after every poll, before the foreground's own outcome. `subshell_status` returns `Err` only for `Fatal`, so every other job flow keeps its old status. The new Rust tests pass: `cargo test --release -p vfs-shell --test line_wide_stops` runs 7 tests, all ok (EXECUTED). Reverting `exec.rs` would fail `a_spent_budget_in_a_job_ends_the_line_and_nothing_after_it_runs`, and reverting `io.rs` would fail `the_slice_is_kept_beside_a_host_probe_that_never_says_spent` (`with_probe` would be 0) (READ).
4. The slice limit: with default limits, the number of pool hops is unchanged. `for i in {1..20000}; do :; done` took 61 hops at the default `slice` of 10,000 and 61 at 10**15, and a 3,000-step arithmetic loop took 32 and 32 (EXECUTED). With defaults the fuel slice is spent first, so the three tests that gained `"slice": 10**15` hide nothing a caller with default limits would see. They needed it only because they raise `fuel_slice` to 10**15, which leaves the operation count as the first limit hit.
5. `fuel` is validated before any hop: the six refused values are tested and so is the largest count (`2**64 - 1`).
6. Count options: `_count` strips zeros and compares digit counts before converting, so a 5,000-digit word costs time in proportion to its length. Its parametrized cases pass (EXECUTED, 7 cases).
7. Startup fuel stays status 2 `budget_exhausted`. The reference page ("one spent before it starts ... fails it with status 2"), spec decision 5, `_FAILURE_KIND` and `tests/shell/test_budgets.py` (53 passed, EXECUTED) all agree.
8. Fork safety (READ, line by line).
   - Every `ProcessRuntime` comes from `Box::leak`. Each is published by `compare_exchange` with `AcqRel` and read with `Acquire`, so its fields are visible before its pointer is, and no pointer is ever freed. Both `unsafe` blocks state that invariant.
   - When two first callers race, the loser leaks one small cell that is never initialised, so it starts no ticker thread.
   - A child reads its parent's cell through `OnceLock::get`, an atomic load. A compile the parent had running at the fork is never waited on, and the child compiles on one thread without the parent's rayon pool.
   - One epoch thread starts per cell, inside `get_or_init`. `run_step` refuses a machine made in another pid before it touches the mutex, so a child never steps or locks its parent's machine (`test_a_forked_child_never_steps_its_parents_line` passed, EXECUTED).
   - One risk is left, and this change did not create it: a child that inherits its parent's `Engine` and `Module`, or drops an inherited machine, can enter a wasmtime-global lock that a parent thread held at the fork. The spec names disposal of inherited machines as not built.
9. The lock rule of `AGENTS.md`: nothing new waits on a lock or a worker. The deadline only shortens waits, and a cancelled SQLite write is waited for as `documentation/maintainers/cancellation.md` already describes.
10. Style: `ruff check` and `ruff format --check` are clean over `src/vfs/shell` and `tests/shell` (EXECUTED). Imports are at the top and comments are at most two lines.

## Security lens (guidance mode)

The change narrows what a line can do: no hop past the deadline, `fuel` and count words validated before any conversion, and no stepping across a fork. It adds no new input path and no new privilege. No finding.

## What ran and what was not reached

Ran:
- the new and touched host tests (26 passed);
- the cold-start reproduction, three runs;
- the new count-option cases;
- `tests/shell/test_budgets.py`;
- `line_wide_stops`;
- throwaway probes in the session scratchpad for a swallowed cancel, a raising cancel, a caller cancel, `Deadline.never()`, slice overrun after return, and hop counts at default limits.

Not reached:
- the whole Python suite and `scripts/ci.sh`, left out on the shared machine;
- the Postgres leg of a verb cancelled by the deadline;
- a forced fork inside a wasmtime-global lock;
- `ty check`.

## Disposition

Finding 1 is fixed in `94a22beb`: the test builds its deadline an hour away on the test's clock and moves the clock to a hundredth of a second before the deadline at the line's first step, so the start and the slices never race the deadline and only the stalled verb can meet it.

Finding 2 is fixed in the same commit: `documentation/maintainers/cancellation.md` says no verb is left running, and that a slice running at the deadline ends on its worker within one tick of the runtime's clock, after the call has returned.

Finding 3 is recorded and not changed: an exception a verb raises while it is cancelled escapes the line as any exception of a verb does, and no storage was found that raises one. It is left for the spec that makes a verb's own exception a classified answer of the line.

Finding 4 is recorded and not changed: the fork test relies on a cold compile outlasting the fork, as the termination spec's decisions already state.
