# Two tests pass or fail by the load on the machine

A draft, written on 2026-12-17 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `a6f3abc8`. It is not reviewed, and nothing is built. It records a fault the gate found: two tests that passed on the same tree when run alone failed in a whole run of `scripts/ci.sh` made while two other builds ran on the same four cores.

## The outcome wanted

A whole run of the suite gives the same answer on a loaded machine as on an idle one. No test decides by which of two things happens first on the clock.

## What was found

The gate was run on `900e6a0e` with a load average between 6 and 8.5 on four cores, and took 43 minutes 28 seconds where an idle run takes about 25. It ended with 15,615 passed, 2 failed and 20 skipped, and with total coverage at 99.97%. The log is not kept in the repository.

- `tests/shell/test_lookup.py::test_xargs_env_and_timeout_run_scripts_and_enforce_timeout` failed at line 1266, `assert read_hits == 1`, with 0. The line before it runs `timeout 0.05 ./hang.sh`, whose script reads a file through a storage whose read never returns. The test holds that the read was started inside the 50 milliseconds. On the loaded machine the 50 milliseconds passed before the read was started, so the command ended with 124 as expected and the count stayed 0.
- `tests/mcp_servers/test_call.py::test_deep_json_shared_dag_key_naming_and_unsent_prep_timeout_regression` failed at line 2282. A 30-level argument whose two keys share one value is expected to end with exit 137 and `vfs.budget_exhausted`; it ended with 124 and `vfs.timeout`. The walk of the argument runs on a tool thread under the call's deadline, and on the loaded machine the deadline came before the walk's budget ran out.
- The eleven lines the coverage report named as missed (`src/vfs/mcp_servers/call.py` 388, 591, 634; `src/vfs/shell/host_components.py` 498; `src/vfs/tool_input.py` 108-111, 131, 164-165) are the lines after the two failed assertions' code paths. A run of the two test files alone, with coverage, covers every one of them.
- Both tests passed when run alone on the same tree, in 15 seconds, and both passed in the whole run made on `423ac0c5` on an idle machine.

Neither test was changed by the three merges the run covered, and neither exercises code those merges changed.

## The problem

Each test holds an outcome that depends on which of two events the clock reaches first. The repository's rule for a performance pin is to count operations and never time; these two are not performance pins, but they fail the same way and for the same cause, a slow runner. A run of the gate beside other work can go red with the code unchanged.

## Decisions

None is taken. The choices are below.

## Scope

In: the two tests named. Out: any other test; a search of the suite for the same shape is its own piece of work and was not made.

## Not checked

- Whether either test fails on the CI runners; no pull request was opened for this branch.
- Whether other tests of the suite hold the same shape and passed this run by a wider margin.
- Which other assertions of the second test, after line 2282, depend on the deadline.

## Choices to confirm

1. **How the first test is made to hold on a loaded machine.** One side: the storage's slow read sets an event when it is entered, and the test's `timeout` is given a length the test never waits out because the read's entry, awaited first, is what lets the bound be reached; this needs a way to hold the clock of `timeout` in a test. The other side: the bound is raised from 0.05 seconds to one a loaded machine reaches the read inside, which makes the test slower by that length and leaves the race in place with a wider margin.
2. **How the second test is made to hold.** One side: the call is given a deadline long enough that the budget is always reached first, since the budget is a count of nodes walked and the deadline is not what the assertion is about. The other side: the walk's budget is checked before the deadline at each step, so a walk that has exhausted both answers `vfs.budget_exhausted`; this changes which refusal a caller is given and belongs to the spec of a tool's input.
3. **Whether the suite is searched for the same shape.** One side: a lint in `tests/lint/` that names a `timeout` below a floor in a test's command line. The other side: nothing until a third test fails so.

## One line

Two tests race the clock and lost on a loaded machine; the code is unchanged, and each needs its race removed or its margin stated.
