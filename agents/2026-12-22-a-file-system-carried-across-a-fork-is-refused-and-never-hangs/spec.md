# A file system carried across a fork is refused, and never hangs

A draft, written on 2026-12-22. It is not reviewed, and nothing is built. It was checked against `b062809f`, on the branch `claude/bold-franklin-fj76za` and not on `dev`. The branch's base, `origin/spec-5-side-specs`, shows the hang too, by the recorded run named under "What the code does today". It takes up a line left under "Not checked" of [part 6 of the programs plan](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md). EXECUTED marks a fact that was run, by the source named beside it; READ marks one read in the cited file.

## The outcome wanted

A server that makes a call of vfs and then forks its workers is told of its mistake at the first call in a worker. The call is answered `vfs.unavailable.backend`, and the words say to make the first call after the fork. Today the call never answers. A server that forks first and calls afterwards works as it does today.

## Builds on

- The refusal of a closed storage, built: `StorageClosed` and the gate every storage session comes through (`src/vfs/storage/backends/database/closing.py:37`, `:91`).
- `EngineCore`, built, which the root's storage and the kernel's store both use (`src/vfs/storage/backends/database/core.py:133`, `src/vfs/kernel_store/store.py:713`).
- Decision 15 of part 6, built on the branch: a program in a process forked after the start answers 126 (`src/vfs/base.py:4241`, `:4362`).

## Terms

- **A fork**: `os.fork()`, which copies the process and only the thread that called it. A server with prefork workers does this. It is not `Session.fork`, which makes a new session in one process.
- **The parent** and **the child**: the process that forked, and its copy.
- **An opened engine**: an `EngineCore` that has been asked for at least one session.

## What the code does today

- `ls /bin | grep -c .` in a child, over a SQLite file, does not answer within 20 seconds when the parent had run a line, a listing or a program, or had written and drained its records (EXECUTED, [the probe](probes/what_a_process_forked_after_a_call_answers.txt)). The same holds in memory, and with the call log off.
- It answers where the parent only made the file system (EXECUTED, the probe). It also answers where the parent's event loop ended while its connections were in use, since their pool then held none at the fork.
- The cause is a thread that is not in the child. aiosqlite runs every statement of a connection on that connection's own thread (`_connection_worker_thread`, `aiosqlite/core.py`, 0.22.1). SQLAlchemy keeps the connection in its pool, made at `src/vfs/storage/backends/database/core.py:153`, and the fork copies the pool. The child takes the connection, and its first statement is put on a queue that no thread reads. The attempt waits at `src/vfs/storage/backends/database/attempts.py:146`, and the call waits for the attempt.
- The stacks of the child show that wait, and list no thread for the connection it took (EXECUTED, the probe).
- A pool that keeps no connection, `NullPool`, hung in one run of seven. Two new connections were stopped inside `sqlite3.connect` (EXECUTED, the probe). The likely cause is a lock of the SQLite library that a thread of the parent held at the fork, which was not proved.
- A new file system made in the child over the same file answered in four runs of four (EXECUTED, the probe, one of them kept).
- `Session.fork` has no part in it. 55 cases answered: a file and memory, the async and the sync session, five first calls, both orders and both at once, and a file whose writer another connection held for a second (EXECUTED, [the probe](probes/a_forked_session_answers_its_first_line.txt)). Three of the last kind answered that `/bin` is not there, since its first store waited for that writer and a call waits one second for it (`src/vfs/base.py:372`).
- The hang is older than the programs. It was first recorded in `8bcebbe5`, whose `src/` and `crates/` are those of `origin/spec-5-side-specs` (EXECUTED, [the recorded run](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/release-0.1.0/what_a_forked_worker_answers_for_a_word.txt)). `src/vfs/storage/` and `src/vfs/kernel_store/` are the same there and at `b062809f` (READ, `git diff --stat`).
- Four parts of vfs already reset themselves in a child: the offload pools (`src/vfs/offload.py:861`), the call ids (`src/vfs/call_ids.py:76`), the call log (`src/vfs/call_log.py:1416`) and the Python image (`src/vfs/programs/image.py:181`). The engine has no such care.

## The problem

A worker that hangs says nothing. No answer comes, no log line is written, and every request sent to that worker waits. The production page tells a host to make no call before the fork, and says that a late worker answers 126 for a program and logs one `ERROR` (`documentation/how-to/take-vfs-to-production.md:231`). Over a SQLite database neither happens, because the storage hangs before the program is reached.

## Decisions

1. **An engine opened in one process serves no other process.** `EngineCore` keeps `_opened_in`, the process id at its first session, and `None` before that. A session asked for in another process is refused before anything is opened, awaited or locked. Reason: a connection belongs to the process that opened it, by its thread, its file locks or its socket.
2. **The refusal is raised, and the engine is not made again in the child.** Reason: a storage in memory would come back empty, and the child would answer from an empty tree. Over a file, the SQLite library in the child still holds the parent's account of its locks, and SQLite's own guidance is not to carry an open connection across a fork. A refusal loses nothing, and what it asks of the host is what the production page already asks.
3. **The error is `StorageOpenedElsewhere`, a subclass of `StorageClosed` in `closing.py`.** Its words are "the storage was opened before this process was forked; make the first call of the file system in the worker, after the fork". Reason: every place that answers a closed storage then answers this one, `classify_failure` among them (`src/vfs/storage/backends/database/core.py:253`). The kind is `vfs.unavailable.backend` and `retryable` is false, since no retry in that process can succeed.
4. **The check stands at three places.** It is in a wrapper that `EngineCore.__init__` puts outermost around `session_factory`; at the head of `EngineHost.ensure_ready` (`src/vfs/storage/backends/database/engine.py:316`), which returns the classified error; and at the head of `KernelStore._first_touch` (`src/vfs/kernel_store/store.py:946`), which raises it as `KernelStoreUnavailable`. Reason for the last two: each takes an `asyncio.Lock`, which another task may have held at the fork. All three ask one property, `EngineCore.opened_elsewhere`.
5. **A close in another process disposes nothing and waits for nothing of the parent's.** `EngineCore.close` returns at once. `EngineHost.close` shuts its gate and returns. `KernelStore.close` skips its wait for transactions in flight. Reason: disposing puts a statement on the same dead queue, and a session in hand at the fork never leaves in the child. The child's exit frees what it copied.
6. **The child's rows of the call log are lost, and the two warnings the store already writes say so.** One comes at the first flush and one at the close, with the count (EXECUTED, [the prototype](probes/a_storage_opened_by_another_process_refuses.txt)). No log line is added. Reason: the first warning carries the words of decision 3.
7. **The rule is the same on both engines.** Reason: a socket to Postgres read by two processes mixes their answers, and one rule needs no page of exceptions.
8. **A process id is compared, and no fork hook is added.** Reason: the check needs no list of live engines. It is also how the programs do it (`src/vfs/base.py:4241`).
9. **Part 6's answer of 126 stays.** It is met over a storage that opens no engine.

## Cost

One read of the process id for each session, which rides on every verb call and file write. No statement, no lock and no structure is added.

## Tests

In a new file, `tests/storage/database/test_opened_elsewhere.py`, written first. The tests that fork run in a fresh interpreter, as `tests/programs/test_two_engines.py` does, with `signal.alarm` in the child. The alarm ends a hang and measures nothing.

- `test_a_child_forked_after_a_call_is_refused[file]` and `[memory]`: the parent runs one line and forks. The child's `ls /bin | grep -c .`, `ls` and `write` each hold one error, `vfs.unavailable.backend`, not retryable. The child closes the file system and ends with 0. The parent's next line answers as its first did. This is the test that fails today, by the alarm.
- `test_a_child_forked_before_the_first_call_serves`: the line answers in the child and in the parent.
- `test_a_storage_opened_elsewhere_opens_no_connection`: `_opened_in` is set to another process's id, a read is refused, and `Connections` (`tests/support/kernel_store.py:223`) counts none opened. It runs on SQLite and on the Postgres leg.
- `test_a_first_touch_held_at_the_fork_is_refused_and_not_waited_for`: the lock of the storage, and then the store's, is held by a task, and each call is refused.
- `test_a_close_elsewhere_disposes_nothing_and_leaves_a_session_in_hand`: with one session in hand, both closes return and `Connections` counts none closed.
- `test_a_start_elsewhere_is_refused`: `first_touch()` on a closed storage of another process returns the same refusal.

## Scope

In: `closing.py`, `core.py` and `engine.py` under `src/vfs/storage/backends/database/`, `src/vfs/kernel_store/store.py`, the test file above, and the pages below.

Out: a new file system made in the child after the parent used the same SQLite file, which the rule cannot see and which the page warns of. Out too: wasiverse's engine and the shell's, which have their own rules, and `Session.fork`.

## What the docs must say

- `documentation/how-to/take-vfs-to-production.md:231`: in a worker forked too late, every call answers `vfs.unavailable.backend`, a program among them, and the log has a `WARNING` that says why. A new file system made in such a worker over the same SQLite file is not safe either.
- `documentation/reference/python-api/storage.md:24`: a storage opened before a fork is refused in the child as a closed one is, and starting it again there does not help.

## Not checked

- Postgres, before or after the change. That a child there fails, and how, is not known by a run.
- SQLite's page on forks was not reached on 2026-12-22. Decision 2 states its advice from general knowledge.
- The prototype replaces names from outside. It has the check in the session factory, `ensure_ready` and `EngineCore.close`, and not the rest of decisions 4 and 5. Its words differ from decision 3's.
- A fork while a call is running, a server such as gunicorn, and macOS.
- The base was not run again. The Rust crate differs there by one setting of the shell's engine, in `crates/vfs-core/src/shell_binding.rs`, so its extension would have had to be built.

## Choices to confirm

1. **Whether a child is refused or opens an engine of its own.** The side taken: refused. A new engine would let a late worker serve over Postgres, and SQLAlchemy offers `dispose(close=False)` for it. It can be added later for that engine alone, and no caller can rely on a refusal. Over SQLite it risks the file, and in memory it loses the tree without a word.
2. **Whether the kind is `vfs.unavailable.backend` or `vfs.unsupported`.** The side taken: the first, as for a closed storage. The second is what a program answers in a late worker today. A host that watches for a storage that is down would miss it.

## One line

An engine opened in one process refuses every session asked for in another, so a worker forked after the first call is told so at once where today it waits for ever.
