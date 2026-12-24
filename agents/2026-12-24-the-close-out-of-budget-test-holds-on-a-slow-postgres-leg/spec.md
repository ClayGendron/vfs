# The close-out-of-budget test holds on a slow Postgres leg

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It serves no roadmap story; it records one failure of a test on a pull request whose change does not touch the code the test covers.

## The outcome wanted

`test_a_close_out_of_budget_reads_lost_or_unknown_and_never_complete` passes or fails by what the code does, on every engine leg, however slowly the leg runs.

## Builds on

- The kernel's call log and its write-behind, built on `dev`: `src/vfs/kernel_store/`.
- The test, `tests/test_call_log_losses.py`, and its helper `turns_of_the_loop` in `tests/support/cancelled_callers.py`.
- It waits for nothing.

## Terms

- **Close budget**: the time a file system's `close` may spend writing what is still behind; the test sets it to four seconds on a stepped clock.
- **Gate**: a test seam that holds a task at a named point until the test opens it.

## What the test does today

- It writes one call so the writer's row exists, buffers more rows than one flush holds, and installs a gate at the seam before a flush.
- It starts `close` as a task, awaits `turns_of_the_loop()`, opens the gate, and awaits the close. A second seam, before the commit, steps the monotonic clock past the budget.
- It then asserts that the writer's row has no `ended_at`, and that a reader's query calls the unflushed range unknown.

## The facts

- EXECUTED by CI, once: on pull request 150, run 51624381591, job 159567885890, `conformance (postgres 18)`, commit `c5a2460d`, the test failed at `tests/test_call_log_losses.py:592`, `assert writers[0]["ended_at"] is None`, with `ended_at` at the stepped clock's 00:01:05. The captured log held the warning that the kernel store was closed with 3 records written behind that it could not write. The leg took 18 minutes 44 seconds, 1 failed and 1,738 passed.
- EXECUTED by CI: the same leg passed on `b1f501cd` before it and on `4ea0c8c1` after it. `4ea0c8c1` differs from `c5a2460d` by one review document and no code. The legs for Postgres 15, 16, 17 and 19 passed on `c5a2460d`.
- READ: the branch of that pull request changes no file under `src/vfs/kernel_store/` and no file of the call log.
- EXECUTED: 12 runs of the test against Postgres 19 on the development machine, one at a time, all passed.
- INFERRED: the test orders the close against the gate by a fixed number of turns of the loop. Where the close needs a round trip to the server before it reaches the seam, a fixed number of turns may not be enough on a slow leg, and the gate may open before the close waits on it. The row then written would be that of a close that did not meet the stepped budget where the test expects it. This was not shown.

## Choices this leaves

- **Whether the fault is in the test or in the close.** The warning in the log says the close gave up with 3 rows behind, and the row still got an `ended_at`. If a close out of budget can stamp `ended_at`, that is a fault of the code and not of the test's ordering. A run that records the order of the seams reached would say which.
- **How the test orders the close and the gate.** A wait on the gate's own arrival, which the gate can report, in place of a count of turns.
- **Whether other tests share the shape.** Every test that follows `turns_of_the_loop()` by opening a gate on a server engine.

## Tests

- The test itself, with the order of seams asserted, on every server leg.
- If the close is at fault: a test that a close which leaves rows behind writes no `ended_at`, by counts of rows and no clock.

## Not checked

- The cause. Only the one failure and its log were read.
- Whether the failure can be made to happen on demand, by a delay injected before the seam.
- Other tests of the same shape.

## One line

One test of the call log failed once on a slow Postgres leg, on code its pull request did not change, and why is not yet known.
