# A statistics pass on an in-memory store can wait for good after a close cut short

A draft, written on 2026-12-26 from a failure of `test (3.12)` on pull request 155, and rewritten the same day once [the re-read of the cheaper tests](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/reviews/2026-12-26-code-review-of-the-cheaper-tests.md) had reached the fault through public verbs. It is not reviewed, it serves no roadmap story, and nothing here is built. The fault is the product's and is older than the pull request.

## The outcome wanted

A close that its caller cut short leaves nothing running for good. On every kind of store a statistics pass that such a close found waiting ends, a later close returns, and a test holds both.

## Terms

- **Statistics pass**: the background task that gathers SQLite's planner statistics after a write that made them due.
- **Gate**: the storage's count of the sessions in hand. A close shuts it, and leaves the dispose of the engine to the last session in hand when the close is cut short.
- **Turn**: an in-memory store has one connection, so its sessions take it one after another.

## What happens

- EXECUTED: three `fs.write` calls of 100 files each are sent at once on a new `InMemoryStorage`, and `fs.close()` is called once the first ends. `close_timeout` is 0.02 s, which stands for a write that outlasts the default of 10 s. Nothing is planted and no work is delayed. The pass had not ended 2 s after the last write in 5 of 276 closes, over five runs that each stopped at their first hang, after 1 to 133 closes. The re-read counted 5 of 127 with a script of its own. A further run of 100 closes had none.
- EXECUTED: after each of the five hangs `storage.close()` had not returned within 2 s.
- EXECUTED: the process still ends. `asyncio.run` returned each time, since it cancels what is left.
- READ: an in-memory store serves tests and demos. The hang holds a task, the store's memory and any later close of that store.

The script is [`spikes/02/hung_pass.py`](spikes/02/hung_pass.py), run on 2026-12-26 over `ae8ef557f` with Python 3.13 and SQLite 3.55.0.

## What waits on what

- EXECUTED, from the stacks of the hung tasks: the pass waits at `src/vfs/storage/backends/database/engine.py:965`, for its connection. `_analysis_pass` loops at `engine.py:939` until the pass ends. READ: `stop_analysis` waits for `_analysis_pass`, and `close` waits for `stop_analysis`.
- READ: the loop interrupts a statement through the pass's driver, and the pass has no driver before it has its connection. So the interrupt reaches nothing.

## Why

- READ: a pass opens its session from the core's own factory (`_pass_sessions`, `engine.py:235`) and not from the gate, so the gate does not count it as in hand.
- READ: the last write in hand gives up its turn first and leaves the gate second (`closing.py:133`). The pass takes the turn in between. The gate then counts nobody, and runs the dispose the close left behind.
- The dispose closes the one connection beneath the pass, whose statement is then never answered. READ: the docstring of `close` names this of a session in hand: "a dispose beneath one leaves its connection open, or in memory a statement that never ends".

## A store in a file

EXECUTED at `c8ef8bd51`: the pass ends on its own about ten milliseconds after the dispose and closes the pool it was left with. The failure of `test_a_close_cut_short_leaves_the_dispose_to_the_last_session[in a file]` was the test counting connections before that. With the pass delayed by 1, 2 or 4 ms ([`spikes/01/trace_pass.py`](spikes/01/trace_pass.py)) it failed 12 of 12 times. The test now awaits the pass before its second write, so no test on an in-memory store holds a pass beside a close cut short.

## The choices this leaves

| Choice | EXECUTED in the script | What it costs |
|---|---|---|
| 1. The pass reads the gate before it opens its session | still hung: 3 of 107 closes, in three runs | little, and it closes nothing: the pass is already waiting for its turn when the close shuts the gate |
| 2. The pass reads the gate once it has its turn, and leaves if the storage is shut | 0 of 800 closes in four runs; the re-read had 0 in 800 too | one check for each pass; the table stays due, as after an interrupted pass. SQLAlchemy logged "Exception during reset" on a closed database a few times, 6 in the 800, so a pass can still be let in as the connection closes, and that has to be made quiet or ordered away |
| 3. The pass takes its session from the gate | not tried | the gate counts it, so the dispose waits for it; a pass that waits as the gate shuts is refused by the check the gate has already. A close then waits for a pass it now interrupts, so the order of `stop_analysis` and `emptied` has to be kept |
| 4. The close cancels a pass that has no connection yet | not tried | it ends the wait itself, and is right only while the pass has begun nothing; a cancel inside a statement is what `_analysis_pass` was written to avoid |
| 5. An in-memory store runs no background pass | not tried | the fault cannot arise; the statistics are gathered inside the write that made them due, which that write waits for, or not at all |

## What a fix must be seen by

- **A pass beside a close cut short, on both hosts.** A pass is made to wait for its turn behind a second write that holds its transaction, a close is cut short, and the write is let go. `settle_statistics()` then returns, no connection is open, and a second `storage.close()` returns. It hangs on the in-memory host today, so it carries a deadline of its own. It belongs beside `TestACloseBesideACall` in `tests/storage/database/test_closing.py`.
- `spikes/02/hung_pass.py as-built 5 200` with no hang. It is a check by hand and no test, since it needs a clock.
- The tests of the pass in `tests/storage/database/test_statistics.py`, which hold a close that interrupts a running pass on a store in a file.

## Scope

In scope: the statistics pass beside a close that was cut short. Out of scope: a close that runs to its end, which awaits the pass.
