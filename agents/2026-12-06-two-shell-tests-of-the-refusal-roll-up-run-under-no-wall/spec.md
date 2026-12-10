# Two shell tests of the refusal roll-up run their line under no wall, so their outcome never depends on the machine's speed

A spec written on 2026-12-06. Built on 2026-12-09: the two tests run their line through `run_line(..., deadline=Deadline.never())` in place of `fs.cli`, with every assertion kept. The one-off check was run: with `host_module.DEADLINE_SECONDS` patched to 0.001, both tests failed before the change (the loop's errors were `[vfs.timeout]`) and both passed after it. Run: `uv run pytest tests/shell/test_host.py -k` on the two tests, 2 passed; `ruff check` and `ruff format --check` on the file, clean. It was checked against the tree at `657130ec` on branch `a-session-is-stored-named-and-forked`, whose `src/vfs/shell/` and `tests/shell/test_host.py` at the two tests named here equal `dev` at `57c61c88`. It serves no roadmap story: it is a defect in the test suite, found by the code review of the session handle (`agents/2026-11-22-a-session-is-stored-named-and-forked/reviews/2026-12-06-code-review.md`, "Standards checks"), which left it out of that change because that change does not touch what the two tests pin. It rests on the rule in `AGENTS.md`, "Performance tests", that a test never asserts on elapsed time.

## The outcome wanted

The two tests of the shell host's refusal roll-up pass or fail by what the host keeps and counts, and never by how fast the machine running them is. A parallel run of the suite on a loaded machine gives the same answer as a run on an idle one.

## Builds on

- **The shell host: built.** `run_line` (`src/vfs/shell/host.py:208-219`) takes a keyword `deadline: Deadline | None`, and gives a line `Deadline.after(DEADLINE_SECONDS)` when it is `None` (`:235`).
- **The deadline: built.** `Deadline.never()` (`src/vfs/deadline.py:61-64`) never expires and reads no clock; `Deadline.after` reads the monotonic clock once (`:56-59`).

## What the code does today

| Fact | How it is known |
|---|---|
| `DEADLINE_SECONDS` is 30.0, the wall a line runs under, from its start to its end. | READ, `src/vfs/shell/host.py:96-97`. |
| `fs.cli` reaches `run_cli` with no deadline, so every line through `fs.cli` runs under `Deadline.after(30.0)` on the monotonic clock. | READ, `src/vfs/base.py:1820`, `src/vfs/shell/host.py:235`, `src/vfs/deadline.py:56-59`. |
| `test_a_refusal_repeated_in_a_loop_is_kept_once` runs `for i in {1..300}; do cat /nope; done` through `fs.cli` and asserts the errors are `[vfs.not_found]`. | READ, `tests/shell/test_host.py:917-919`. |
| `test_the_facts_a_line_keeps_are_bounded_and_the_rest_counted` runs `3 * LINE_FACTS`, 300, failing `cat` calls through `fs.cli` and asserts `LINE_FACTS + 1` errors, the last a `vfs.truncated` roll-up counting 200. | READ, `tests/shell/test_host.py:922-930`; `LINE_FACTS` is 100 at `src/vfs/shell/host.py:141`. |
| Run alone on a machine at a load average of about 160, the two tests took 19.96 and 16.86 seconds. | EXECUTED by the code review of 2026-12-06. |
| With the wall set to 1 second, the same line's errors become `[vfs.timeout]` in place of `[vfs.not_found]`. | EXECUTED by the code review of 2026-12-06. |

## The problem

Each test's outcome depends on elapsed time. A line of 300 verb calls that takes longer than 30 seconds ends at the wall, and the two tests then fail with `vfs.timeout`, though the roll-up they pin is correct. Under load they already take more than half the wall, and a parallel run with other lanes on the machine can push them past it. A red run that no code change caused costs a pull request a rerun and teaches its readers to ignore red.

## Decisions

### 1. The two tests run their line through `run_line` with `deadline=Deadline.never()`

Each test calls `run_line(fs, line, ADA, deadline=Deadline.never())` in place of `fs.cli(line, authority=ADA)`, and keeps every assertion it has. `run_line` is already imported by the file (`tests/shell/test_host.py:26`) and used there with a `limits` argument.

Reason: the tests pin what the host keeps and counts, not the wall, and `Deadline.never()` reads no clock. The wall has tests of its own, which set a deadline on purpose (`tests/shell/test_host.py:633`).

### 2. No production constant changes

`DEADLINE_SECONDS` stays 30.0, and `fs.cli` keeps its wall.

Reason: the defect is in two tests, not in the wall a caller's line runs under.

## Tests

- `tests/shell/test_host.py::test_a_refusal_repeated_in_a_loop_is_kept_once`: 1 error, of the kind `vfs.not_found`, with the line run under `Deadline.never()`.
- `tests/shell/test_host.py::test_the_facts_a_line_keeps_are_bounded_and_the_rest_counted`: `LINE_FACTS + 1` errors, the last a roll-up counting `2 * LINE_FACTS`, with the line run under `Deadline.never()`.
- A check that each test no longer depends on the wall: with `DEADLINE_SECONDS` patched to 0.001 for the run, both pass; before the change both fail with `vfs.timeout`. The check is run once by the build and recorded in the spec, not kept as a test.

## Scope

In: the two tests of `tests/shell/test_host.py` named above. Out: every other test that runs a line through `fs.cli` under the default wall, which a sweep for the same defect would list; `src/` is not touched.

## Checked

- `Deadline.never()` through `run_line` reaches the machine as no wall: with the wall patched to 0.001 seconds, the two tests still pass.

## Not checked

- Whether other tests under `tests/shell/` run lines long enough to reach the wall under load. Only the two the review timed were read.

## Decisions taken

1. **How the tests escape the wall.** Decided 2026-12-09: `run_line` with `Deadline.never()`, which reads no clock. The other sides are a deadline far beyond any run, such as `Deadline.after(3600)`, which still reads a clock, or patching `DEADLINE_SECONDS` in the test, which ties the test to a module constant. Either can replace the side taken without changing what the tests assert.
2. **The fewer verb calls side.** Decided 2026-12-09, not taken: lowering the line to fewer calls would weaken the roll-up test, which needs more than `LINE_FACTS` refusals.

## One line

The two roll-up tests run their 300-call line with `Deadline.never()`, so they pin what the host keeps and counts and never the machine's speed.
