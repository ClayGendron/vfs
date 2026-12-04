# Code review of The hang guard's backstop follows the deadline by a grace the run names

Reviewed by a fresh reviewer that wrote no line of the change, its spec, its tests or its commit message, given the range and the spec and no account of how the change was built. Spec: [The hang guard's backstop follows the deadline by a grace the run names](../../agents/2026-12-04-the-hang-guards-backstop-follows-the-deadline-by-a-grace-the-run-names/spec.md); no spec review exists for it, as it is a work-directory spec for a test-infrastructure fix. Range `bd9bc4d1..0f45995e`, one commit, on branch `the-hang-guards-backstop-waits-a-grace-the-run-can-name`, to land on `dev`; the tree was clean at `0f45995e`. Re-ran: `tests/test_suite_guards.py` with `-n 2` at the tip (11 passed); `ruff check`, `ruff format --check` and `ty check` on the two touched files (all at zero); one mutant of the backstop line; the hanging child's test three times at the tip and three times with the old one-second grace, under eight busy loops on four cores; the swallowing and no-hang children's tests three times under the same load; edge values of the variable against `faulthandler` and in a child run. `scripts/ci.sh` and the full suite were not run, by the brief. Method: one reviewer, lenses in order. Box: 20 minutes; every lens was finished inside it. EXECUTED means run in this review; READ means the file cited was read; INFERRED means reasoning from what was read.

## Scope

- `0f45995e` The hang guard's backstop follows the deadline by a grace the run names
- `git diff --stat bd9bc4d1..0f45995e`: 3 files, 91 insertions, 10 deletions: `tests/conftest.py` (+16/-4), `tests/test_suite_guards.py` (+30/-6), and the new spec under `agents/`.
- No drift: `git status --porcelain` was empty at `0f45995e`, and every mutation made in this review was restored by `cp` from a scratchpad copy and confirmed with `cmp` and an empty `git status --porcelain` (EXECUTED).

## Acceptance criteria against evidence

- "`tests/test_suite_guards.py::test_a_hung_test_fails_alone_and_leaves_every_stack_in_a_file` passes on a machine of any load." Met, EXECUTED: under eight busy loops it passed 3 of 3 at the tip; with `_run_child`'s default grace mutated to 1 second, the old span, it failed 2 of 3 with `ValueError: too many values to unpack (expected 1)` at `[log] = sorted(...)`, the failure the spec reports from CI. "Any load" is evidenced at one load, not proven for all.
- "A run of the suite behaves as before." Met, EXECUTED and READ: with `VFS_TEST_HANG_GRACE` unset, `hang_grace(600)` is 300, so the backstop is armed at 900 seconds, as `600 * 1.5` was; `grep -rn VFS_TEST_HANG` over the tree finds the variable set only in `_run_child`'s child environment (`tests/test_suite_guards.py:363`) and by `monkeypatch` in the new unit test, and in no workflow, script or `pyproject.toml`.
- "the swallowing test, amended: grace 2, `Timeout (0:00:04)!`; seen failing before the guard read the variable, with `Timeout (0:00:03)!`." Met, EXECUTED: with the backstop line mutated back to `settings.timeout * 1.5` and `hang_grace` kept, `::test_a_test_that_swallows_its_deadline_is_ended_with_its_worker` failed with `Timeout (0:00:03)!` in the file; restored, it passes. It passed 3 of 3 under load.
- "the new test: 300 for a deadline of 600 with the variable unset, 7 with it set to 7." Met, EXECUTED: `::test_the_backstop_follows_the_deadline_by_half_of_it_unless_the_run_names_a_grace` passes.
- "four child runs under eight busy loops with the change in place, each leaving one file." Met in substance, EXECUTED: three runs of the hanging child's test under eight busy loops each passed, and that test asserts exactly one file.

## Findings, most severe first

- L1 (adversarial, gap; minor) `hang_grace` takes a zero or negative grace without complaint, `tests/conftest.py:291`: `VFS_TEST_HANG_GRACE=0` arms the backstop at the deadline's own instant, so the C watchdog and `SIGALRM` race and a hung test may end its worker instead of failing alone, and `-1` arms it before the deadline, so every hang ends its worker. EXECUTED: `faulthandler.dump_traceback_later(2 + g)` accepts `g` of 0 and -1. A non-numeric value stops the run with `INTERNALERROR> ValueError: could not convert string to float: 'abc'` and exit 3 (EXECUTED), and `inf` and `nan` raise `OverflowError` and `ValueError` from `faulthandler` (EXECUTED), so only zero and negative values pass silently. The variable is set only by this suite's own child runs, so nothing reaches it today. Fix text, if wanted: in `hang_grace`, refuse a value that is not finite and above zero with `pytest.UsageError(f"{HANG_GRACE_VAR} must be a number of seconds above zero, not {raw!r}")`; or leave it as is and say in the `HANG_GRACE_VAR` docstring that it must be above zero.
- L2 (tests, gap; minor) A regression that stops the deadline from failing a hung test is now reported by the outer `subprocess` timeout after 300 seconds, not by the test's own assertions within seconds, `tests/test_suite_guards.py:350` with `:200`: the hanging child holds four hung tests, each would now run to its backstop at 2 + 120 = 122 seconds, and 4 × 122 = 488 exceeds `RUN_BACKSTOP_SECONDS`, 300, so `subprocess.run` raises `TimeoutExpired`. INFERRED, not run, as it costs five minutes. The test still goes red, so the guard stays pinned; what changes is the time to red and the message. Before the change the same regression showed as worker crashes in about 12 seconds. Fix text, if wanted: one sentence in the `RUN_BACKSTOP_SECONDS` docstring, "With the hanging child's grace, a deadline that no longer fails its test is reported here, as the run's timeout."; or a hanging-child grace of 60, which keeps 4 × 62 = 248 under 300.

## Lenses

### Contract

Register: the spec's outcome, five decisions and Tests section; the commit message; the docstrings of `HANG_GRACE_VAR`, `hang_grace` and `pytest_timeout_set_timer` in `tests/conftest.py`, and of `SWALLOW_GRACE_SECONDS`, `HANG_DEADLINE_SECONDS` and `_run_child` in `tests/test_suite_guards.py`.

Checked and clean: decision 1, the span is `hang_grace(deadline)`, the variable's seconds or half the deadline, and an empty value falls to the default through `or` (READ, and EXECUTED for `abc`); decision 2, `_run_child` takes `grace` with a default of `QUIET_DEADLINE_SECONDS` and puts it in the child's environment only (READ `:350`, `:363`); decision 3, the swallowing child names 2 and the dump reads `Timeout (0:00:04)!`, a line `faulthandler` prints from the timeout it was armed with, never from elapsed time, which the mutant showed by printing `0:00:03` for the old arming (EXECUTED); the rewritten hook docstring matches the code; the commit message's claims (the old span of one second, a run of the suite as it was, 120 for the child runs and 2 for the one that must fire) match the code (READ). The spec's line citations (`tests/conftest.py:288`, `:302-305`, `:314`, `:315`) are to `bd9bc4d1`, as the spec says it was checked there; at the tip the hook sits at `:294`.

Diagnosis: a hang file is named `<worker>-<pid>.txt` (`tests/conftest.py`, `_HangLog.of`), so any worker that ends mid-run and is replaced starts a second file; the backstop at one second after a two-second deadline is such an end, and the load reproduction above confirms it is the one seen. Other ends that would also leave a second file are a worker killed from outside (the outer `subprocess` timeout, which the test then reports as a timeout rather than as two files), and a deadline's `pytest.Fail` delivered inside xdist's own reporting code, which would crash the worker; the second was neither seen nor reproduced in six loaded runs, and the change neither opens nor closes it.

Not reached: nothing in the register.

### Scale

The diff touches nothing under `src/`, no storage, builder or dialect profile; the statement-growth and engine-cap audits have nothing to judge. Checked and clean: the suite's per-test cost is unchanged, as the backstop is still one `faulthandler` arming per test. Not reached: nothing.

### Tests

Traced each spec Tests bullet to its node (above). Mutants, each applied to a backed-up file and restored by `cp` and `cmp`: (1) the backstop line back to `settings.timeout * 1.5`: the swallowing test goes red with `Timeout (0:00:03)!` (EXECUTED); (2) `_run_child`'s default grace set to 1: the hanging child's test goes red 2 of 3 under load and stays green unloaded, so the 120-second default is pinned only under load, which is the nature of the fault it guards against (EXECUTED). The unit test pins the unset and the set value and not the empty one; the empty value's fall to the default is READ only, and it is a branch of one `or`. No test asserts elapsed time: the `Timeout (0:00:04)!` line is the configured timeout (EXECUTED by mutant 1), and the `slow` markers are kept on every child-run test (READ).

Not reached: L2's regression was reasoned, not run.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; `tests/conftest.py` 463 to 473 and `tests/test_suite_guards.py` 351 to 367; allowlist unchanged.

`git diff bd9bc4d1..0f45995e -- tests/lint/test_code_shape.py tests/lint/allowlist.py` printed nothing (EXECUTED). Concerns: the span is owned by `hang_grace` beside the hook that arms it, the name of the variable by `HANG_GRACE_VAR` beside `HANG_DIR_VAR`, and the child's choice of grace by `_run_child` beside its choice of deadline; the test file imports the name and the function rather than spelling the string, so there is one owner for each. Checked and clean: no duplicated literal of the variable's name; no second computation of the span.

Not reached: nothing.

### Adversarial

Charters, each EXECUTED: the old and new span under eight busy loops on four cores (results above); the swallowing child and the no-hang child under the same load, 3 of 3 green, which also shows that the trivial tests `test_the_worker_runs_on` and `test_the_run_goes_on` passed their two-second deadline at that load; the variable at `abc`, `0`, `-1`, `inf`, `nan` and `1e30` (L1); a child run with `abc` (exit 3, `INTERNALERROR`). After each loaded run, `pgrep` found no busy loop left (EXECUTED).

Residual measure, recorded and not ranked, as the spec names it under "Not checked": every trivial test in the hanging, swallowing and no-hang children still runs under the two-second deadline, so a machine slow enough to take two seconds over an empty test would change the counts those tests assert; the change neither widens nor narrows that, and no loaded run here came near it.

Not reached: Python 3.11, 3.12 and 3.14; a load heavier than eight busy loops.

## Security

Method: the vendored skill at `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder, no artifacts. Boundaries the diff touches: none; the change is test infrastructure under `tests/`, it ships in no wheel, and its one input, `VFS_TEST_HANG_GRACE`, is read from the environment of the person or job running the suite, who already runs arbitrary code in it. Blocks read: "Obvious things" and "Resource and file handling" of `ATTACK-CLASSES.md`, for the environment read and the hang file. Records: (1) `rejected`: an environment value turned into a timer length cannot cross a trust boundary, as the same principal controls the code under test; a bad value fails loudly or, at zero and below, shortens the run's own bound (L1).

## Standards checks

- *Tests first*: reproduced the red of the amended swallowing test by mutating the backstop line back to its old arming in a backed-up `tests/conftest.py`: `Timeout (0:00:03)!`, then restored by `cp`, checked by `cmp`, and `git status --porcelain` was empty again.
- *The constitution* (`context/standards/constitution.md`): no article is touched; the diff changes no primitive and nothing under `src/`.
- *The production posture*: not applicable beyond this: nothing assumes an engine, no statement is built, no budget or scale cap is added, no numpy.
- *The patterns standard*: a named module constant with a docstring for the variable's name, as `HANG_DIR_VAR` beside it; a performance or liveness pin counts and never times, held, as no test asserts elapsed time.
- *Tooling*: `ruff check`, `ruff format --check` and `ty check` at zero on both files (EXECUTED); no `assert` added to `src/`; imports at the top, the new names added to the existing `from tests.conftest import` line; no comment added; no spec, ADR or story number in a docstring.

## Disposition

- L1: fixed in `62e19492`: `hang_grace` raises `pytest.UsageError` naming the variable for a value that is not a finite number above zero, a word that is no number included; an unset or empty variable is the default. `test_a_grace_that_is_not_a_number_of_seconds_above_zero_is_a_usage_error` holds `0`, `-1`, `inf`, `nan` and `soon`.
- L2: fixed in `62e19492`: a child's default grace is `QUIET_GRACE_SECONDS`, 60, so four hung tests end in 248 seconds, inside `RUN_BACKSTOP_SECONDS`; the spec's decision 2 gives the arithmetic.

## Verdict

Lands: the diagnosis reproduces under load at the old span and not at the new one, the amended test goes red without the fix, a run of the suite keeps its 900-second backstop, and nothing High or Medium stands; L1 and L2 are write-ins.
