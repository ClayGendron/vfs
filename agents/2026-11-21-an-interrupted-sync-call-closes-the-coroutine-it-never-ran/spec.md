# An interrupted sync call closes the coroutine it never ran

Written on 2026-11-21 from a warning in one gate run of the bounded-waits work. Reviewed on 2026-12-04, see `reviews/2026-12-04-spec-review.md`, and amended there.

## The outcome wanted

A `VirtualFileSystem` call interrupted before its loop has started it leaves no coroutine unawaited. No `RuntimeWarning: coroutine ... was never awaited` follows a Ctrl-C that lands once the call is submitted. An interrupt that lands inside the submit itself, a window a few bytecodes wide that this work did not open, can still strand the tracking coroutine; that window is left as it was.

## The problem

Seen once, in a `scripts/ci.sh` run of 6,043 tests.

- **The warning.** The run's warnings summary named `tests/test_sync.py::test_an_interrupt_in_the_waiting_thread_cancels_the_call` with "RuntimeWarning: coroutine 'AsyncVirtualFileSystem.read' was never awaited", raised from `asyncio/base_events.py`. The earlier gate run on the same tree did not show it.
- **The path.** `VirtualFileSystem._submit` in `src/vfs/sync.py` passes `self._tracked(coroutine)` to `asyncio.run_coroutine_threadsafe`, with the verb's coroutine already built on the caller's thread. When the wait raises, it calls `future.cancel()`.
  - If the cancel lands before the loop has run the submit callback, the callback still builds the task and chains it to the cancelled future. The chain's done callback runs at once, on the loop thread, and cancels the task before its first step.
  - The task's first step then throws `CancelledError` into `_tracked` before its body starts, so nothing in `_tracked` runs, a `finally` included.
  - The verb's coroutine is then collected unstarted, and Python warns.
  - This holds from Python 3.13. On 3.11 and 3.12 `_chain_future` schedules the cancel behind the task's first step, so the coroutine is started and no warning follows. The test pins the fix on the 3.13 and 3.14 legs and passes by construction on 3.11 and 3.12.
- **It stays a warning.** The suite makes `ResourceWarning` and the unraisable and thread warnings errors, not `RuntimeWarning`. So the warning does not fail the test, and the call is still cancelled as the test asserts.

## Decisions

### 1. The verb's coroutine is built on the loop, inside the task, never on the caller's thread.

`_result`, `_line` and `_await` hand `_submit` a zero-argument factory, `functools.partial(call, *args, **kwargs)`, and `_tracked` calls it as its first act on the loop. A task cancelled before its first step has then built no coroutine, so none is left unawaited. Not taken: `_tracked` closing its coroutine in a `finally`, because a task cancelled before its first step never enters `_tracked`'s body, so that `finally` never runs. Not taken either: `_submit` closing the coroutine from the caller's thread after the cancel, because the loop may be running that coroutine at the same moment.

### 2. A caller sees what it saw before.

The interrupted call is still cancelled and the interrupt is raised unchanged; every other call returns or raises what it did. Every `call` the hops pass is a coroutine function, whose call builds a coroutine and runs no code, so moving that call onto the loop moves no work. The context a verb sees is still the caller's, copied at submit time, because `call_soon_threadsafe` copies it and the task runs in that copy. An argument error the coroutine function's call would raise now raises on the loop and reaches the caller through the future, as the same type.

### 3. A test pins it.

A test holds the loop thread so the cancel lands before the task's first step, and asserts that no warning is recorded.

## Tests

In `tests/test_sync.py`:

- `test_a_call_cancelled_before_its_loop_ran_it_leaves_no_coroutine_unawaited`: block the loop thread on an event, interrupt the wait through the `_wait` seam, release the loop, serve one more call so the cancelled task's step has run, collect, and assert that no "was never awaited" warning is recorded and the future is cancelled. Every wait is bounded and no sleep is used. It must record the warning on the tree before the fix.
- `test_an_interrupt_in_the_waiting_thread_cancels_the_call` keeps passing unchanged.

## Scope

- In: `VirtualFileSystem._submit`, `_tracked`, and the three hops that call `_submit` in `src/vfs/sync.py`.
- The session twin: `src/vfs/sync_session.py` has no submit path of its own. Its verbs go through the facade's `_result` and its `cli` through the facade's `_line`, so decision 1 covers it with no change there.
- Out: the close and drain paths, which have their own tests. A task cancelled there before its first step also builds no coroutine after decision 1; no test is added for it.

## One line

A call cancelled before it started never built what it would have run.
