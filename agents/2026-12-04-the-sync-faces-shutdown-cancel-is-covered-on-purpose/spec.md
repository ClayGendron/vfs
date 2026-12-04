# The sync face's shutdown cancel is covered by a test that leaves a task pending on purpose

A draft, written on 2026-12-04 from one failed check on pull request 67. It is not reviewed, and nothing is built.

## The outcome wanted

The coverage gate gives the same answer on every run of the same tree. The line in `_serve` that cancels the tasks still pending when the loop stops, `src/vfs/sync.py:717`, is run by a test written to run it, not by whichever test happens to stop the loop while a task is still alive.

## The problem

Seen once, in GitHub Actions run 47264651225 on commit `712bea9a` of the bulk-insert-by-driver branch: job `test (3.13)`, every test passed, and the gate failed with "Required test coverage of 100% not reached. Total coverage: 99.99%". The one missing line was `src/vfs/sync.py:717`, the `task.cancel()` inside the loop over `asyncio.all_tasks(loop)` in `_serve`.

The failure is not that change's own. The branch does not touch `src/vfs/sync.py` or `tests/test_sync.py`, and the commit under test added only a review file under `context/reviews/`. The same job passed on the branch's commit before it and on every other open pull request's head that day.

Read, not run: the line runs only when a task is still pending at the moment `loop.run_forever()` returns. `close()` first drains the calls the facade launched (`_drain_and_close` cancels and awaits them on the loop), so by the time the loop stops there is normally nothing left, and the line is reached only when some other task, a background statistics pass or a task a call spawned and did not await, is still alive at that instant. Which test leaves one is a matter of timing on the runner.

## Decisions

1. **The test that covers the line is found first.** A coverage run with contexts (`--cov-context=test`) on `tests/test_sync.py` names every test that reaches line 717, and thirty repeats count how often each does.
2. **One test leaves a task pending on purpose.** It starts a task on the facade's loop that the facade did not launch and that waits on an event nobody sets, closes the facade, and asserts the task was cancelled and the loop thread ended. The line is then covered on every run by that test alone.
3. **No `# pragma: no cover`.** The line is real shutdown behaviour and has an observable result, so it is pinned, not excused.

## Tests

1. The new test passes thirty of thirty runs, and with the `task.cancel()` line deleted it fails or hangs to its deadline; the test carries its own deadline and never asserts on elapsed time.
2. `scripts/ci.sh` reports 100% with every other test in `tests/test_sync.py` deselected except the new one for that line.

## Scope

In: one test in `tests/test_sync.py`. Out: any change to `src/vfs/sync.py`, unless decision 1 shows a task the facade itself should have drained, which is a finding of its own.

## Not checked

- The failure was seen once and not reproduced locally; no local coverage run was made.
- Which test covers the line today, and how often.
- Whether the same shape (a line covered only by timing) exists elsewhere; a coverage run with contexts over the whole suite, repeated, would show every line whose covering tests vary from run to run.

## One line

A shutdown line that only timing covers gets a test that leaves a task pending on purpose, so the coverage gate stops depending on the runner.
