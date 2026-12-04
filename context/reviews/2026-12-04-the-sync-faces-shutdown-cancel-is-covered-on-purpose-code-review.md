# Code review of the sync face's shutdown cancel is covered by a test that leaves a task pending on purpose

Reviewer: Claude Opus 5.5, a fresh sub-agent of the author's session; not the author. The declared contract is [The sync face's shutdown cancel is covered by a test that leaves a task pending on purpose](../../agents/2026-12-04-the-sync-faces-shutdown-cancel-is-covered-on-purpose/spec.md); it has no spec review beside it. The range is `bb8fdeb4..bc006503`, 2 commits, on branch `the-sync-faces-shutdown-cancel-is-covered-on-purpose` to land on `dev`; the tree was clean at `bc006503`. Re-ran: the new test alone under coverage (`--cov=vfs.sync`, xdist off) three times with the default collector and three times with `gc.set_threshold(1)` loaded as a scratch plugin, line 717 run in six of six; the new test ten more times under `gc.set_threshold(1)`, ten of ten passed; a scratch copy of the test with five forced `gc.collect()` calls between the task's birth and `close()`, under coverage, passed with line 717 run; `tests/test_sync.py` whole with `-n 2`, 173 passed; three hand mutants of `src/vfs/sync.py`, each restored from a backup copy with `git diff src/` empty afterwards; `ruff check`, `ruff format --check` and `ty check` on `tests/test_sync.py`, all clean; `tests/lint` with `-n 2` on this file. `scripts/ci.sh` and the whole suite were not run, by instruction. Method: one reviewer, lenses in order. The box was 20 minutes and 4 mutants; the review finished inside it with 3 mutants used. EXECUTED means I ran it; READ means I read the file cited; INFERRED means my reasoning.

## Scope

- `143d1642` A test holds a task pending past the sync face's drain so the runner's cancel is always covered
- `bc006503` agents: the sync face's shutdown-cancel spec records what was measured and is marked built

The diff touches `tests/test_sync.py` (18 lines added, one test at line 484) and the spec (38 lines changed). No file under `src/` is touched. No drift: the working tree was clean at the tip.

## Acceptance criteria against evidence

- Decision 1, "The test that covers the line is found first": met, READ. The spec's measurement names `test_the_runner_sweeps_a_task_born_during_shutdown` as the only test reaching line 717 at the base; the per-test-context runs were not repeated here.
- Decision 2, "One test leaves a task pending on purpose, and holds it ... The line is then covered on every run by that test alone": met, EXECUTED. `tests/test_sync.py::test_the_runner_cancels_a_task_still_pending_when_the_loop_stops` run alone under coverage listed line 717 as run in six of six runs, three with the default collector and three with `gc.set_threshold(1)`; a scratch copy forcing five full collections between the task's birth and `close()` still ran line 717. The test holds `task` in a local, so the weak set `asyncio.all_tasks` reads cannot lose it.
- Decision 3, "No `# pragma: no cover`": met, READ. `src/vfs/sync.py:717` carries no pragma and the diff adds none.
- Tests 1, "passes twenty of twenty separate runs. With the `task.cancel()` line replaced by `pass` it hangs in `thread.join` until its `pytest.mark.timeout(60)` deadline and fails": met, EXECUTED. Sixteen separate runs here passed (six under coverage, ten under `gc.set_threshold(1)`), plus the whole-file run; mutant 1 (`task.cancel()` to `pass` at `src/vfs/sync.py:717`) failed with `Failed: Timeout >60.0s` at `self._thread.join()`.
- Tests 2, "A coverage run selecting only that test lists line 717 as run, under that test's context alone": met, EXECUTED for the line; with one test selected the context is that test's by construction (INFERRED), and contexts were not switched on here.

## Findings, most severe first

- L1 (contract, decay) The spec says the measurement ran with "branch coverage, as `pyproject.toml` configures it" (`agents/2026-12-04-the-sync-faces-shutdown-cancel-is-covered-on-purpose/spec.md`, What was measured), but `[tool.coverage.run]` in `pyproject.toml:173` sets `source`, `core`, `concurrency` and `omit` and no `branch`, and `scripts/ci.sh:77` passes no `--cov-branch`; the gate measures lines only. READ. Fix text: replace "coverage 7.13.3 with the `sysmon` core, `concurrency = thread` and branch coverage, as `pyproject.toml` configures it," with "coverage 7.13.3 with the `sysmon` core and `concurrency = thread`, as `pyproject.toml` configures it (the gate measures lines; no branch coverage is configured),".
- L2 (tests, gap; pre-existing, on a line the change does not claim) The runner's gather at `src/vfs/sync.py:718` is pinned by no test in `tests/test_sync.py`: mutant 2 (the gather replaced by `pass`) passed the new test and all 173 tests of the file, because the later `run_until_complete(loop.shutdown_asyncgens())` gives the cancelled task the one loop step it needs. A task whose cancellation takes more steps would be left pending at `loop.close()`. EXECUTED. It is ranked Low and not High because the spec promises only the cancel at line 717, which mutant 1 shows is pinned; the gap predates the change. The new test closes it cheaply: a scratch variant whose held task lingers on cancellation passed unmutated and failed under mutant 3 (the same gather removal) with `assert task.cancelled()` false on a `Task cancelling`. Fix text: in `test_the_runner_cancels_a_task_still_pending_when_the_loop_stops`, replace the `spawn` body with a task that takes many loop steps to finish its cancellation, and extend the docstring:

```python
    async def linger() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            for _ in range(100):
                await asyncio.sleep(0)

    async def spawn() -> asyncio.Task[Any]:
        return asyncio.get_running_loop().create_task(linger())
```

and the docstring's first line: "A task the facade never launched outlives the drain; without the runner's cancel the join hangs, and without its gather the task is still cancelling when the loop closes."

## Lenses

### Contract

Method: every factual sentence of the spec's changed text was checked against the tree at `bc006503`. Line 717 is `task.cancel()` inside `_serve` (`src/vfs/sync.py:707` to `:722`), READ. `close()` drains through `_drain_and_close`, which cancels and gathers only `self._calls`, READ, so a task created through `run_coroutine_threadsafe` outside `_tracked` is left to the runner, as the spec says. `RespawningReadStorage.read` creates an unreferenced task in its `finally` (`tests/test_sync.py:112` to `:118`), READ. The new test sits at `tests/test_sync.py:484` and carries `pytest.mark.timeout(60)`, READ. Python 3.13.18, coverage 7.13.3 and pytest-cov 7.0.0 are the installed versions, EXECUTED. `tests/test_sync.py` whole is 173 tests, EXECUTED. Ledger: clean apart from L1; the twenty-run probe counts in finding 3 (one of twenty, nine of twenty) and the claim that pytest-cov 7 accepts `dynamic_context` only without xdist were not reproduced and are not findings. The spec is in the house shape: one line per paragraph, an impersonal voice (no name, no "I", "we" or "you", no person, developer or agent named, checked by search), and no open question.

### Scale

Method: the change is one test and a spec; no statement, builder, batch loop or storage path is touched. Ledger: nothing at scale to review; clean.

### Tests

Method: three mutants of `src/vfs/sync.py`, each restored from `review-sync/sync.py.bak` in the session scratchpad, `git diff src/` empty after each. Mutant 1, `task.cancel()` to `pass` at line 717: killed by the new test at its 60-second deadline. Mutant 2, the gather at line 718 to `pass`: survived the new test and the whole file (L2). Mutant 3, mutant 2 against the scratch lingering variant: killed. The collector question was tested directly: the test's coverage of line 717 held under `gc.set_threshold(1)` (plugin load confirmed by a teardown hook reading `gc.get_threshold()` as `(1, 10, 10)`) and under forced `gc.collect()` between birth and close. Ledger: the new test pins the cancel on every run whatever the collector does; it asserts no elapsed time; L2 is the one gap.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; `tests/test_sync.py` 913 to 931; allowlist unchanged.

Method: the test reaches the private `fs._loop`, the only such use in the file. It is judged right: placing a task on the facade's loop that the facade did not launch is the point of the test, and the alternative, a storage holding a strong reference to the orphan it spawns, would hide the same reach inside a fixture. Ledger: the test lives beside its sibling `test_the_runner_sweeps_a_task_born_during_shutdown` and reuses `_loop_threads`; no duplication; clean.

### Adversarial

Method: the hang and flake paths were attacked. `run_coroutine_threadsafe(...).result(timeout=60)` returns once `spawn` has created the task; whether the task has taken its first step before the loop stops does not matter, as a cancel on an unstarted task ends it cancelled (INFERRED, and the sixteen passing runs agree, EXECUTED). If `close()` hangs, `pytest-timeout` with `timeout_method = "signal"` (`pyproject.toml:157`) interrupts `thread.join` on the main thread and the run fails at 60 seconds rather than blocking, EXECUTED by mutant 1; the stack dump lands in `test-hangs/`, which `.gitignore:13` ignores, READ. `task.cancelled()` is read after the loop is closed, which asyncio allows. `_loop_threads() == []` holds because `close()` joins the thread before returning, READ (`src/vfs/sync.py:178`). The held task is cancelled before the test ends, so no "Task was destroyed but it is pending!" is printed at teardown. Ledger: no hang or flake path found beyond the deadline that already guards one.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode; no run folder, no output directory, no `findings.json`. Boundaries the diff touches: none; the change is one test and a spec, with no input, path, query, permission, secret or resource budget on the product's side. No block of `ATTACK-CLASSES.md` applies, so none was read. Records: none.

## Standards checks

- Tests first: the change adds a pin for behaviour that already exists, so the test passes at the base by design; mutant 1 stands in as its red run, EXECUTED.
- The constitution (`context/standards/constitution.md`): no article is engaged by a test-only change; the decision not to excuse the line with a pragma keeps shutdown behaviour observable.
- The production posture (`AGENTS.md`): no statement, dialect budget, scale cap or numpy is involved.
- The patterns standard (`context/standards/how-we-code.md`): the test counts nothing by the clock, carries its own deadline and asserts outcomes (`task.cancelled()`, no loop thread left).
- Tooling: `ruff check`, `ruff format --check` and `ty check` clean on `tests/test_sync.py`, EXECUTED; imports unchanged and at the top; no spec or story number in the new docstring.

## Disposition

- L1: fixed as written. The spec says the gate measures lines and that no branch coverage is configured.
- L2: fixed as written. The new test's task takes a hundred loop steps to finish cancelling, so the test fails when the runner's gather is removed as well as when its cancel is; the docstring says so.

## Verdict

Lands, with two Lows to write in: L1 corrects the spec's claim that `pyproject.toml` configures branch coverage, and L2 lets the new test pin the runner's gather as well as its cancel.
