# The sync face's shutdown cancel is covered by a test that leaves a task pending on purpose

Built on 2026-12-04 on branch `the-sync-faces-shutdown-cancel-is-covered-on-purpose`, cut from `bb8fdeb4`; written as a draft the same day from one failed check on pull request 67. It is not reviewed. The build is one test in `tests/test_sync.py`; `src/vfs/sync.py` is unchanged.

## The outcome wanted

The coverage gate gives the same answer on every run of the same tree. The line in `_serve` that cancels the tasks still pending when the loop stops, `src/vfs/sync.py:717`, is run by a test written to run it, not by whichever test happens to stop the loop while a task is still alive.

## The problem

Seen once, in GitHub Actions run 47264651225 on commit `712bea9a` of the bulk-insert-by-driver branch: job `test (3.13)`, every test passed, and the gate failed with "Required test coverage of 100% not reached. Total coverage: 99.99%". The one missing line was `src/vfs/sync.py:717`, the `task.cancel()` inside the loop over `asyncio.all_tasks(loop)` in `_serve`.

The failure is not that change's own. The branch does not touch `src/vfs/sync.py` or `tests/test_sync.py`, and the commit under test added only a review file under `context/reviews/`. The same job passed on the branch's commit before it and on every other open pull request's head that day.

The line runs only when a task is still pending at the moment `loop.run_forever()` returns. `close()` first drains the calls the facade launched (`_drain_and_close` cancels and awaits them on the loop), so by the time the loop stops there is normally nothing left. The measurement below shows which test leaves a task alive at that instant, and why that test does so only most of the time.

## What was measured

All runs on Python 3.13.18, coverage 7.13.3 with the `sysmon` core and `concurrency = thread`, as `pyproject.toml` configures it (the gate measures lines; no branch coverage is configured), with per-test contexts (`dynamic_context = test_function`, xdist off, since pytest-cov 7 accepts that setting only without xdist).

1. Run: ten coverage runs of `tests/test_sync.py`. Line 717 was covered in ten of ten, every time by `tests/test_sync.py::test_the_runner_sweeps_a_task_born_during_shutdown` alone. No other test reached it in any run.
2. The pending task is an orphan: `RespawningReadStorage.read`, cancelled by the drain, creates in its `finally` a task waiting on an `asyncio.Event` nobody sets, and keeps no reference to it. The facade did not launch it and does not track it, so the drain is right to leave it; the runner's cancel at line 717 exists for exactly this task. It is not a finding against `src/vfs/sync.py`.
3. Run: asyncio holds its tasks in a weak set, and the orphan's only other references form a cycle with its own frame. A garbage collection between its birth and the loop's stop destroys it, Python prints "Task was destroyed but it is pending!", and `asyncio.all_tasks(loop)` at line 715 returns nothing to cancel. A probe counting the tasks pending at line 715 over twenty shutdowns of that storage saw none in one of twenty with the default thresholds, and none in nine of twenty with `gc.set_threshold(1)`. Under CI's `-n auto --dist worksteal` the collector's timing differs per worker, which is how the line went uncovered once.
4. Run: across the ten runs, no line of `src/vfs/sync.py` changed its set of covering tests, and none went uncovered. No other line of the same shape was found in that file.
5. The existing test's docstring says that without the runner's sweep the join hangs; by finding 3 that holds only when the orphan survives garbage collection. The docstring is left as it is.

## Decisions

1. **The test that covers the line is found first.** A coverage run with per-test contexts on `tests/test_sync.py` names every test that reaches line 717, and repeats count how often each does. Ten repeats were run rather than thirty; all ten agreed.
2. **One test leaves a task pending on purpose, and holds it.** It starts a task on the facade's loop that the facade did not launch and that waits on an event nobody sets, closes the facade, and asserts the task was cancelled and the loop thread ended. The test keeps its own reference to the task, so garbage collection cannot remove it before the loop stops. The line is then covered on every run by that test alone.
3. **No `# pragma: no cover`.** The line is real shutdown behaviour and has an observable result, so it is pinned, not excused.

## Tests

1. `tests/test_sync.py::test_the_runner_cancels_a_task_still_pending_when_the_loop_stops` passes twenty of twenty separate runs. With the `task.cancel()` line replaced by `pass` it hangs in `thread.join` until its `pytest.mark.timeout(60)` deadline and fails. It never asserts on elapsed time.
2. A coverage run selecting only that test lists line 717 as run, under that test's context alone.

## Scope

In: one test in `tests/test_sync.py`. Out: any change to `src/vfs/sync.py`, which the measurement showed is not needed, and the docstring of `test_the_runner_sweeps_a_task_born_during_shutdown`.

## As built

- `tests/test_sync.py:484`, `test_the_runner_cancels_a_task_still_pending_when_the_loop_stops`: a facade over `InMemoryStorage`, a task created on `fs._loop` through `asyncio.run_coroutine_threadsafe` and returned to the test, `fs.close()`, then `task.cancelled()` and no thread named `LOOP_THREAD_NAME` left. It carries `pytest.mark.timeout(60)` as its neighbours do.
- Run: the mutant without `task.cancel()` failed at the 60-second deadline; the source was restored from a backup copy and shows no diff.
- Run: twenty of twenty passes; `tests/test_sync.py` whole, 173 passed with `-n 2`; `ruff check`, `ruff format --check` and `ty check` clean on the touched test file; `tests/lint` passed.

## Not checked

- `scripts/ci.sh` and the whole suite were not run; the coverage claim rests on the single-test coverage run and the ten runs of `tests/test_sync.py`.
- The CI failure itself was not reproduced; the mechanism was shown by the probe, not on a CI runner.
- Lines outside `src/vfs/sync.py` whose covering tests vary between runs were not looked for.

## One line

A shutdown line that only a garbage-collection race covered gets a test that holds its pending task on purpose, so the coverage gate stops depending on the runner.
