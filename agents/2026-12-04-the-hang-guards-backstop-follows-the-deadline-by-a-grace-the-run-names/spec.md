# The hang guard's backstop follows the deadline by a grace the run names

Built on 2026-12-04, with its tests, on the branch `the-hang-guards-backstop-waits-a-grace-the-run-can-name`. Checked against `dev` at `bd9bc4d1`. It serves no roadmap story: it removes a clock from a test of the suite's own guard, which failed a continuous-integration leg on an unrelated change. It rests on the hang guard in `tests/conftest.py` as landed.

## The outcome wanted

`tests/test_suite_guards.py::test_a_hung_test_fails_alone_and_leaves_every_stack_in_a_file` passes on a machine of any load. A run of the suite behaves as before.

## Builds on

- The hang guard, built on `dev`: `pytest_timeout_set_timer` at `tests/conftest.py:288` arms a deadline that fails the test and a backstop that ends the worker.
- [No test depends on the clock or on luck](../2026-11-21-no-test-depends-on-the-clock-or-on-luck/spec.md), built on `dev`, which introduced the guard and its three child-run tests.

## What the code does today

- The deadline is `signal.setitimer(ITIMER_REAL, settings.timeout)`; its handler writes every stack and fails the test (`tests/conftest.py:302-305`, `:314`).
- The backstop is `faulthandler.dump_traceback_later(settings.timeout * 1.5, exit=True, ...)` (`tests/conftest.py:315`). It is cancelled when the test's protocol ends.
- The suite's deadline is 600 seconds (`pyproject.toml:156`), so its backstop follows by 300 seconds.
- The child runs of `tests/test_suite_guards.py` use a deadline of 2 seconds (`HANG_DEADLINE_SECONDS`, `:194`), so their backstop follows by 1 second.

## The problem

The 1 second between a child test's deadline and its backstop is a measure of the machine. Inside it the handler must be delivered, the stacks written, the failure reported and the teardown run. On a slow machine that takes longer, the backstop ends the worker, pytest-xdist starts another, and the next hung test writes a second file.

Seen on 2026-12-04: the Python 3.14 leg failed on a change that touches neither file, with `ValueError: too many values to unpack (expected 1, got 2)` at `[log] = sorted((tmp_path / "hangs").iterdir())`; that job took 18 minutes. Reproduced on a 4-core machine under eight busy loops: the third child run left four files, `gw0` to `gw3`, with "worker 'gw0' crashed while running" in its output and the counts unchanged at "4 failed, 1 passed, 1 error".

The suite's own standard is that a performance or liveness pin never asserts on elapsed time.

## Decisions

1. **The span from deadline to backstop is a named quantity, `hang_grace(deadline)` in `tests/conftest.py`.** It is the seconds the environment variable `VFS_TEST_HANG_GRACE` names, else half the deadline; an unset or empty variable is the default. Reason: the span is a liveness bound for a run of the suite and a thing a child run must set, and one function is where both read it. The default keeps every existing run as it is: 300 seconds.
2. **A child run names its grace, and the default is `QUIET_GRACE_SECONDS`, 60.** `_run_child` gains `grace`, passed in the child's environment. Reason: a child whose backstop must not fire gets a liveness bound, sixty times the second that was overrun. It is 60 and not the 120 of `QUIET_DEADLINE_SECONDS` so that the hanging child still ends inside `RUN_BACKSTOP_SECONDS` should a regression stop the deadline from failing a hung test: four hung tests at 2 + 60 seconds are 248 seconds, under 300, and the test then fails by its own assertions; at 120 they are 488, and the run would end by the outer timeout.
2a. **A named grace that is not a finite number above zero is a `pytest.UsageError`.** Reason: at zero the backstop fires with the deadline, and below zero before it, so a hung test would end its worker instead of failing alone; a word that is no number would otherwise stop the run as an internal error.
3. **The child whose backstop must fire names 2 seconds, `SWALLOW_GRACE_SECONDS`.** Reason: that test waits for the backstop, so a long grace is its running time. A short one is safe there in both directions: on a slow machine the backstop fires as the test expects. The dump's own line then reads `Timeout (0:00:04)!`, which the test holds, and which shows the named grace was used and not half the deadline.
4. **Rejected: a floor on the grace for every run.** It would make the swallowing child wait the floor, about 30 seconds of a test tier that costs about eleven. **Rejected: reading several hang files in the test.** That gives up the claim the test is named for, that the worker runs on.
5. **Rejected: arming the backstop again from the handler.** It removes the handler's delivery from the span and leaves the failure report and the teardown in it, so the span stays a measure.

## Tests

- `tests/test_suite_guards.py::test_a_test_that_swallows_its_deadline_is_ended_with_its_worker`, amended: grace 2, `Timeout (0:00:04)!`. Seen failing before the guard read the variable, with `Timeout (0:00:03)!` in the file.
- `tests/test_suite_guards.py::test_the_backstop_follows_the_deadline_by_half_of_it_unless_the_run_names_a_grace`, new: 300 for a deadline of 600 with the variable unset or empty, 7 with it set to 7.
- `tests/test_suite_guards.py::test_a_grace_that_is_not_a_number_of_seconds_above_zero_is_a_usage_error`, new: `0`, `-1`, `inf`, `nan` and `soon`.
- `tests/test_suite_guards.py::test_a_hung_test_fails_alone_and_leaves_every_stack_in_a_file`, unchanged in what it asserts, now run with a grace of 60.
- Run, not a test: the reproduction above, four child runs under eight busy loops with the change in place, each leaving one file.

## Scope

In: `tests/conftest.py`, `tests/test_suite_guards.py`. Out: the continuous-integration workflows, which set nothing; `src/`.

## Not checked

- Python 3.11, 3.12 and 3.14 locally; continuous integration runs them.
- Whether a trivial child test can pass its own 2-second deadline on a machine slower than any seen. Nothing observed suggests it.

## One line

The gap between "fail the hung test" and "end the worker" is now a bound a run can name, so the guard's own tests no longer measure the machine.
