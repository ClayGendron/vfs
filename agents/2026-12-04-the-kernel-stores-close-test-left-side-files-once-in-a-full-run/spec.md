# The kernel store's close test left side files once in a full run

A draft, written on 2026-12-04 from one failure in a run of `scripts/ci.sh`. The facts were run on `dev` at `cfd698dc` with the deletes changes applied. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

`test_close_leaves_one_file_and_no_side_file` passes on every run, or the close it guards is shown to leave a side file under a named condition and that is fixed.

## Builds on

- [The kernel keeps records of its own](../2026-11-22-the-kernel-keeps-records-of-its-own/spec.md), which puts a second engine on the mount's SQLite file and promises that the directory holds the file and no side file once both engines are closed, in either order and together.

## What the code does today

- `tests/kernel_store/test_store.py::test_close_leaves_one_file_and_no_side_file` writes one file, commits three probe rows through the store, closes in one of three orders, and asserts the directory holds `knowledge.db` alone.
- Run on 2026-12-04: in one full parallel run of the gate, the `[together]` case failed, with `knowledge.db-shm` and `knowledge.db-wal` left beside the file.
- Run alone it passed three times of three, and in six parallel reruns of the suite it passed each time.
- The changes applied in that run rename a verb in the store's module and change nothing in its close.

## The problem

One failure in about ten runs of this test, not reproduced. SQLite removes the `-wal` and `-shm` files when the last connection on the file closes cleanly. A side file left behind means a connection was still open, or was closed without its checkpoint, when the test read the directory. The `[together]` order is `fs.close()`, which closes both engines in one call. The cause is not known.

## Decisions to make

1. **Whether the fault is the close or the test.** A close that returns before the last connection of either engine is closed is a defect in the promise the spec makes. A test that reads the directory before a worker thread has finished the driver's close is a defect in the test.
2. **How it is found.** A counted reproduction: the connections each engine holds at the moment `fs.close()` returns, read from each pool, over many runs under load, rather than more reruns of the test as it is.
3. **What is done meanwhile.** Nothing deselects the test; it stays as it is and a second failure is a second fact.

## Tests

The reproduction is the test. If the fault is in the close, the fix's test holds a connection of one engine open across the other's close and asserts on the directory after both.

## Scope

In: the close of a mount and its kernel store on one SQLite file. Out: Postgres, where there is no side file, and the store's commits.

## Not checked

- Whether the failure needs the suite's load, a particular worker count, or a neighbouring test on the same worker.
- Whether [a storage closed under a call holds no connection after close](../2026-12-04-a-storage-closed-under-a-call-holds-no-connection-after-close/spec.md) describes the same cause.
- The `[store first]` and `[mount first]` orders, which did not fail.

## One line

One run in about ten left SQLite's side files after a close that promises none, and nobody yet knows whether the close or the test is at fault.
