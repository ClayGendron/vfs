# A statistics pass left by a close cut short ends on an in-memory store

Drafted on 2026-12-26 from a failure of `test (3.12)` on pull request 155. It serves no roadmap story. Nothing here is built; the test that failed was made deterministic in the same change that adds this draft, and the product is as it was.

## The outcome wanted

A close that its caller cut short leaves nothing running for good. A statistics pass that the close found waiting ends on its own on every kind of store, closes its own connection, and a test holds that on both hosts.

## What was found

Each fact is marked EXECUTED where it was run on 2026-12-26 at `c8ef8bd51`, SQLite 3.55, Python 3.13, and READ where it was read.

- **The failure.** EXECUTED in CI: `tests/storage/database/test_closing.py::TestACloseBesideACall::test_a_close_cut_short_leaves_the_dispose_to_the_last_session[in a file]` failed with `assert (1, ['vfs.sqlite-shm', 'vfs.sqlite-wal']) == (0, [])`. An earlier study recorded the same test failing once in 800 runs on the unchanged tree.
- **The cause of that failure is the order of two tasks.** EXECUTED: with the start of `EngineHost._analysis_transaction` delayed by 1, 2 or 4 ms (`spikes/01/trace_pass.py`, `LATE=0.002`), the test failed 12 of 12 runs at each delay with that message. The first write of the test asks for a statistics pass; the pass asks for its connection after the second write holds its transaction; the close is cut short; the second write ends and disposes the engine; the test counts the open connections; the pass ends about ten milliseconds later and disposes the pool it was left with.
- **On a store in a file the pass ends on its own.** EXECUTED: in the trace the last session disposed at 14 ms after the close, the pass's transaction ended at 25 ms and its pool was disposed at 30 ms. `close` says so (READ, `src/vfs/storage/backends/database/engine.py`, the docstring of `close`: "A pass a close cut short leaves running closes its own connection").
- **On a store in memory the pass did not end.** EXECUTED: with the same 2 ms delay and the in-memory host, the pass's transaction printed no end in 20 seconds, and a test that awaited `settle_statistics()` after the write never returned. The test as it was reported one open connection there too.
- **The test now leaves the pass out.** `_write_in_hand` awaits `settle_statistics()` after its first write, so a close meets the write in hand and no pass. EXECUTED: the file's 13 tests pass at delays of 0, 1, 2, 4 and 20 ms, six runs each; a gate that never leaves the dispose to the last session fails the test on both hosts, and a gate that disposes beneath the write fails it in a file and hangs it in memory, as before the change (`spikes/01/close_faults.py`).

## What is not known

- Whether the in-memory pass hangs without a planted delay. The delay moves the pass's start past the second write's begin, which the 1-in-800 failure shows can happen by itself in a file; on the in-memory host it was not seen without the delay.
- What the in-memory pass waits on. The stack dump of the hung run was empty; the wait is in a task, not a thread.
- Whether a router's bounded close reaches this state in use. An in-memory store serves tests and demos.

## The choices this leaves

1. **The pass reads the gate before it opens its session.** A pass that finds the storage shut asks for nothing. It closes the window on both hosts and leaves the table due, as an interrupted pass does today.
2. **A close cut short ends the pass's inner task on an in-memory store.** The interrupt reaches nothing there while the pass waits for the one connection, so the wait itself is cancelled.
3. **An in-memory store runs no background pass.** Its statistics are reloaded at each write already; the pass would be taken inside the write.

Each choice needs one test: a pass made to start after a second write holds its transaction, a close cut short, the write let go, and then `settle_statistics()` returning with no connection open, on both hosts.

## Scope

In scope: the statistics pass beside a close that was cut short. Out of scope: the close that runs to its end, which awaits the pass and is held by `tests/storage/database/test_statistics.py`.
