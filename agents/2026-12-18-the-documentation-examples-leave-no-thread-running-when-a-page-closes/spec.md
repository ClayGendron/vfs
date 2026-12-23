# The documentation's examples leave no thread running when a page closes

Written on 2026-12-18 against `dev` at `29591618`, and built on 2026-12-18 on the branch `claude/vigilant-lamport-y4x8v4`. It is a failure of the pull request gate seen twice on the open branch `perf/arch-2-recursive-cte-traverse`, on code that does not touch what failed.

## The outcome wanted

The step of the gate that runs the documentation's examples passes or fails on what the examples do, and never on the timing of a thread a page left behind.

How it is seen: `uv run pytest docs README.md` passes on every run of the gate, and a counted test shows that no database worker thread is alive when a page's teardown returns.

## What the code does today

READ on `dev` at `29591618`; `conftest.py` and `docs/` are the same on the branch above.

- `conftest.py` runs every `python` fence of a page in one namespace, on one event loop made in `_setup`. `_teardown` closes each `AsyncVirtualFileSystem` and each `VirtualFileSystem` it finds in the namespace, then closes the loop.
- The teardown finds a kernel only by the names still bound in the namespace. A fence that binds a name again (`docs/how-to/run-calls-as-a-principal.md:51` binds `fs` to a second kernel over the same storage) leaves the first object out of the teardown's reach.
- The teardown asserts that no thread named as the sync face's loop thread remains. It asserts nothing about the database driver's worker threads.

EXECUTED by the pull request gate, the `test (3.13)` leg, the only leg that runs the examples:

| Head | The examples step |
|---|---|
| `828dd075` | passed (the run is green) |
| `c68d0057` | 1 failed, 47 passed |
| `f8658684` | 48 passed |
| `5402f88e` | 1 failed, 47 passed |

- Both failures are the same: `docs/how-to/share-a-folder-with-grants.md`, the fence at line 16, the first of its page, fails with `PytestUnhandledThreadExceptionWarning`. The thread is aiosqlite's `_connection_worker_thread`, and its error is `RuntimeError: Event loop is closed`, raised when the thread hands a result to a loop that has been closed.
- `f8658684` and `5402f88e` hold the same `src/`, `tests/`, `docs/` and `conftest.py`; they differ in files under `agents/` only. The suite itself passed on all three heads, 14,933 tests on the last, at 100% coverage.
- Six runs of the same command on a development machine at `c68d0057`: 48 passed each time.
- No run of the gate on the three other open branches of the stack shows the failure, in the 7 green runs of their `Tests` workflow since 2026-12-16.

## The problem

A pull request whose change is right went red on two of its last three runs on this branch, and the only remedy is to run the job again. The failure is reported at the first example of the next page, so it names a page that did nothing wrong. The gate's worth is that red means a fault in the change; a red that means a thread's timing teaches readers to run it again without reading it.

## Decisions

1. **The thread is traced to the page and the object that made it.** The worker threads alive at each page's teardown are listed, by page, with the object each belongs to. Reason: the failing example is the first of its page, so the thread is the previous page's or its own, and the two have different remedies.
2. **A page's teardown waits for what the page opened.** Every storage and kernel a page made is closed before the loop is, whether or not its name is still bound. Whether that is done by tracking what `_setup` and the fences construct, or by closing the engine and joining its threads, follows from decision 1.
3. **The teardown asserts it.** After a page closes, no database worker thread the page started is alive. Reason: the assertion that exists covers one kind of thread only.
4. **No warning filter.** The thread's exception is not silenced, in `pytest.ini_options` or in the harness. Reason: it reports a real object left open.

## Tests

Written first, each seen failing:

- A test of the harness: a page whose fence binds `fs` a second time ends with no worker thread alive after teardown. The count of threads is the assertion; nothing is timed.
- The examples step run 20 times in a row on the gate's Python reports no failure. This is a check of the build, not a test in `tests/`.

## Scope

In: `conftest.py` at the repository root; a page under `docs/` only where the trace finds a fence that must close what it opens. Out: the driver; the sync face's loop thread, which is already asserted.

## Not checked

- Why the failure shows on one branch of the stack and not the others. The examples and the harness are the same on all of them; the count of runs is small (2 of 4 against 0 of 7).
- Python versions other than 3.13, which no leg runs the examples on.

## What the trace found, and what was built

- EXECUTED at `29591618`, the threads alive after each page's teardown, by page: three aiosqlite worker threads appear after `docs/how-to/run-calls-as-a-principal.md` and stay alive through every later page. The next page in the run is `docs/how-to/share-a-folder-with-grants.md`, the page the gate reported. The fence at line 48 of the first page binds `fs` to a second kernel, so the first kernel, and the connections of its own store of records, were never closed.
- `conftest.py` now keeps every kernel and sync face bound to a name after each fence, one that failed included, and closes all of them at teardown. Its teardown takes the threads alive before the page's first example and refuses any thread the page started that is still running once the page has closed, waiting at most 10 seconds for them to end. A step of the teardown that fails stops no other: every kernel, every face and the loop are closed, the threads are checked, and the working directory is restored; then a lone failure is raised as itself, and several are raised as one group. The process-wide pools named `vfs-offload` and `vfs-shell` are left out, since they are made once for the process.
- `tests/test_doc_examples_harness.py` holds the tests: a page that binds `fs` again leaves no thread running (seen failing with one aiosqlite worker thread left; its second example binds again a name its first example bound), a sync face whose name is bound again is closed, and so is one bound by an example that fails; the teardown, run on a page that starts a thread and leaves it, refuses the thread; and a close that fails leaves no other step of the teardown undone.
- After the change, the examples step passed 20 runs in a row on Python 3.13, and no thread but the offload pool's is alive after any page.
- A kernel made and dropped inside one fence, never bound to a name, is not closed. That page then fails at its own teardown, through the assertion or through the thread's unhandled exception, as the garbage collector's timing falls.
- The independent review ran the examples step 10 times in a row (10 passed), and killed three parts of the change with a mutant each: the registry of opened kernels, the condition inside the assertion, and the registry's update after each example. A later review found that no test failed when the teardown did not make the assertion, or when the registry left out sync faces; the tests above now fail for both.

## One line

The examples step of the gate failed twice on a database worker thread that outlived its page's event loop, on code that passed the same step in between, and the harness does not yet close or assert what a page leaves open.
