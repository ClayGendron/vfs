# Spec review of An interrupted sync call closes the coroutine it never ran

A light review, following `.claude/skills/spec_review/SKILL.md` in short form, of the draft at `bd9bc4d1` on branch `an-interrupted-sync-call-closes-the-coroutine-it-never-ran`. The box was 15 minutes, shared with one other spec. EXECUTED means run; READ means the file cited was read; INFERRED means reasoned. The findings were amended into the spec in the same pass; the Disposition says how.

## Claims against the tree

- `_submit` passes `self._tracked(coroutine)` to `asyncio.run_coroutine_threadsafe` and calls `future.cancel()` when the wait raises: holds, READ, `src/vfs/sync.py:764-771`.
- The verb's coroutine is built on the caller's thread before the submit: holds, READ, `call(*args, **kwargs)` in `_result`, `_line` and `_await`, `src/vfs/sync.py:723-747`.
- A cancel that lands before the task's first step leaves the coroutine unstarted: holds, READ, `asyncio/tasks.py:993-1013` and `asyncio/futures.py:362-403` of CPython 3.13; the submit callback chains the new task to the already-cancelled future, whose done callback cancels the task synchronously on the loop thread, before the step the task scheduled. Reproduced on purpose by the test the spec now names, EXECUTED at build.
- The warning does not fail the suite: holds, READ, `filterwarnings` in `pyproject.toml` errors only `ResourceWarning` and the unraisable and thread warnings.
- The "Not checked" item, the session twin's submit path: settled, READ, `src/vfs/sync_session.py:357-395`; the twin has no submit path, and its verbs and `cli` forward to the facade's `_result` and `_line`.

## Findings

- **H1** Choice 1's first option cannot work. A task cancelled before its first step throws `CancelledError` into `_tracked` before its body starts, so a `finally` in `_tracked` never runs and closes nothing. INFERRED from the asyncio source above. Amended: decision 1 builds the coroutine on the loop through a factory, and records why the `finally` and a close from the caller's thread were not taken.
- **M1** The spec held two open choices and an unchecked item. Amended: both choices are decided, decisions 1 and 3, and the session twin is settled under Scope.
- **M2** No test was named, and what a caller sees was not stated. Amended: the test is named with its steps, and decision 2 states that the cancel, the raised interrupt and the caller's context are unchanged.
- **L1** The close and drain paths gain the same protection as a side effect. Amended: stated under Scope, with no test claimed for it.

## Disposition

H1, M1, M2 and L1 are amended into the spec as described.

## Verdict

Fit to build.
