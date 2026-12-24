# Code review of A pass survives a file its grammar cannot parse

The reviewer is a fresh sub-agent of the author's session; not the author. The contract is [the spec](../spec.md), with [its spec review](2026-12-24-spec-review.md) beside it, and the spec's `## As built` was read as claims to check. The range is `58652417..477508a7`, 19 commits, restricted to `src/`, `crates/`, `tests/`, `.github/` and `documentation/`; the code is in the last six. The tree was clean at `477508a7`. The method is one reviewer, the lenses in order, each finding put through an attempt to refute it. The box was 60 minutes, since the diff touches the database backend and the Rust crate, and it was overrun by the mutant runs; all five lenses and the Security lens were finished. EXECUTED means the reviewer ran it; READ means the reviewer read the file cited; INFERRED means reasoning.

What was run, all on Linux with Python 3.13. `tests/test_grammar.py`, `tests/storage/database/test_grammar_pass.py` and `tests/storage/database/test_attempts.py` under `-n 4`: 149 passed, eleven runs of eleven, no hang and no worker left. The seven targets of the coverage run (those three, `tests/test_native.py`, `tests/models`, `test_code_shape.py`, `test_indexing.py`): 950 passed. A scratch copy of `test_grammar_pass.py` on Postgres 19: 20 passed. `cargo test -p vfs-core`: 193 and 2 passed. `ruff check`, `ruff format --check` and `ty check`: clean. 31 mutants and 7 more over the ledger's rows, in a scratch copy of the tree. The whole suite, `scripts/ci.sh` and `scripts/docs.sh check` were not run here, on purpose: pull request 151 runs them. Its `lint`, `Docs site` and all six Postgres legs were green, both `engines` legs were red, the `test (3.13)` leg was red with 2 failed and 17,194 passed, and the other four `test` legs were still running when this was written.

## Scope

- `8abe8b28` Parse a body in a worker process that may die, behind a pool nothing calls yet
- `ee130032` An index pass splits and links its files through the grammar workers
- `ccc92910` The extension offers no parse, and a lint holds it so
- `bce0eb92` A host with no grammar worker splits files plainly, says so, and leaves them for one that can
- `c7ef0d4c` Say what an index pass starts, and run the worker tests on macOS and Windows
- `477508a7` Record what was built and measured, and make a fork test read one write a word

The thirteen commits before them hold the spec, its studies and its reviews. The restricted diff is 34 files, 4,604 lines added and 1,012 removed. There is no drift.

## Acceptance criteria against evidence

- "No file ends, corrupts or exhausts the host process through a grammar", on Linux: met, EXECUTED. `test_a_pass_over_hostile_files_finishes[rebuild]` and `[refresh]` pin it. The 45 bodies of `spikes/04/hostile_set.py` went through the built pool on four lanes at the shipped bounds, each followed by an ordinary body: 14 `died`, 10 `memory`, 7 `deadline`, 2 `reads`, 12 with rows, 90 round trips, 32 starts, and all 45 ordinary answers equal.
- The same on macOS: not met, H1. CI's macOS run ended the host with signal 13.
- The same on Windows: met as far as CI shows, from its log: 109 passed, 3 skipped, 1 failed, and the failure is a wrong assumption of a test, M1.
- "A file that ends its worker, takes too much memory or does not finish is split by the plain splitter, and the pass goes on": met, EXECUTED at the shipped bounds with a file that stalls beside the rest: success, `rst:deadline` in the record, and every word found by `grep` and `search`.
- "Of 41,329 ordinary files measured, 41,327 are cut as they are today": not run again. The builder's 40,677-file comparison stands as the evidence, and the parity tests against the oracles and the unchanged `expected.json` pin it in part.
- "An operator sees how many parses failed, and sees when no parse was possible at all": met, EXECUTED, `test_a_pass_with_no_worker_splits_plainly_and_says_so`.
- Every parse runs in a worker (decision 1): met, EXECUTED and READ, `test_the_extension_offers_no_parse`, `test_the_worker_loop_refuses_a_host`, `test_only_the_worker_parses`, `test_the_parse_check_sees_each_way_past_the_worker`.
- An answer is checked against the body (decision 3): met, EXECUTED, `test_an_answer_that_does_not_cut_the_body_is_garbled` and the property run under Adversarial.
- Round trips are exactly the bodies and starts at most `min(w, n) + h` (decision 4): met, EXECUTED, `test_many_lanes_name_every_culprit`.
- Four bounds (decision 5): met, EXECUTED, `test_each_ending_names_its_body`, `test_a_stalled_worker_that_is_ended_names_its_body`, `test_a_deadline_ends_a_worker_that_never_answers`.
- A pool lives for one pass (decision 6): met, EXECUTED, `test_a_cancelled_pass_ends_its_workers`, on SQLite in the tree and on Postgres in the scratch copy. The interrupt of the thread that asks is not pinned, M3.
- The plain stamp and its repair (decision 7): met, EXECUTED on both engines, `test_an_able_host_repairs_plain_chunks_once`, `test_a_repair_that_dies_before_its_publish_is_finished_by_the_next`.
- Generation 3 (decision 9): met, EXECUTED, `test_a_file_of_generation_2_is_split_again_and_holds_all_its_text`.
- The bounded slice and the writer's turn (decision 10): met, EXECUTED, `test_a_slow_slice_is_cut_and_its_rest_carried`, `test_an_empty_slice_never_happens`, `test_an_ordinary_slice_gives_no_turn`.
- Every test the spec names by a function name exists: EXECUTED, a search for each name.

## Findings, most severe first

**H1. High, Adversarial (blocker), Security confirmed. On macOS a write to a dead worker ends the host whose SIGPIPE is at its default.** `src/vfs/grammar.py:596`. The lane's thread blocks SIGPIPE with `pthread_sigmask`, which protects the host only where the signal goes to the thread that wrote. READ: XNU's write path, `bsd/kern/sys_generic.c:601` at `main` and at the two release tags 10063.101.15 and 11417.101.15, answers `EPIPE` with `psignal(vfs_context_proc(ctx), SIGPIPE)`, a signal to the process, and `get_signalthread` in `kern_sig.c:1940` gives it to any thread that does not block it. EXECUTED by CI on macOS: `test_a_dead_worker_raises_no_sigpipe` (`tests/test_grammar.py:807`) ended with -13. EXECUTED on Linux: the same delivery, made with `os.kill(os.getpid(), SIGPIPE)` while the lane's mask is set, ended the host with status 141. The failure: a body larger than the pipe, whose worker is killed or dies before it has read it all, ends an application that embeds Python or that resets SIGPIPE, as command-line programs do. A Python host that keeps the interpreter's own SIG_IGN is safe. Closes it: on Darwin, `fcntl(child.stdin, F_SETNOSIGPIPE, 1)` right after `Popen` and before the first write, with the mask kept for Linux. The command is 73 (READ, `bsd/sys/fcntl.h:337`) and takes effect on a pipe (READ, `kern_descrip.c:2944`). The `fcntl` module does not exist on Windows, so its import at the top needs a platform guard, and it may not name the constant, so the number is stated. A branch that only Darwin reaches needs a pragma that names the platform, or a test that sets `sys.platform`, or the coverage gate turns red. No other line of the diff relies on a thread's signal mask: READ, this is the only one.

**M1. Medium, Tests (medium). The stack test states a size that no CI runner overflows, so it is red on Linux, macOS and Windows.** `tests/test_grammar.py:519`. EXECUTED by CI: 30,720 nested OCaml comments parse on a stack of 2 MiB on macOS arm64 and on Windows x64, where the test wants `died`, and on CI's own Linux x86-64 in `test (3.13)`. EXECUTED here: a level costs 80 bytes in the extension this machine built, so 2 MiB holds 26,120 levels and 8 MiB holds 104,776; the three CI builds spend under 68. The frame is therefore a fact of the compiler as well as of the platform (INFERRED: which part of the build differs was not traced). The bound itself is not at fault: the first half of the test, that the body parses on the stated 8 MiB, passes on all of them. The spec's proof is three green checks, so the platform criterion is not evidenced while this stands. Closes it: the second pool takes `Bounds(stack=256 << 10)`, which 30,720 levels pass at any frame over 8 bytes, with an ordinary OCaml body asked first and answered, so the fault is the nesting's and not the small stack's. EXECUTED on Linux at 128, 256 and 512 KiB: rows, `died`, rows. The docstring's "one of 2 MiB, which a platform may give" goes with it. The other tests that rest on a frame are sound: `[overflow]` needs over 8 bytes a level and the hostile pass over 16, and both passed on both platforms.

**M2. Medium, Tests (medium). A standing test of the suite refuses the pool's threads, so the gate is red.** `tests/test_sync.py:1022`. EXECUTED here alone and by CI in `test (3.13)`: `test_the_facade_is_the_only_thread_hop_in_the_package` lists the files that write `threading.Thread(`, and `src/vfs/grammar.py:548` is not among them. The tree must stay green, and this fails on every platform and version. The threads themselves are the spec's decision 4 and are joined before `ask` returns, so the list is what is out of date. Closes it: `src/vfs/grammar.py` added first in that list, and the `test` legs green.

**M3. Medium, Tests (survived mutant, downgraded from High). The interrupt test does not test an interrupt while a body is in flight.** `tests/test_grammar.py:727`, for `src/vfs/grammar.py:560`. The replaced `_wait` raises at the pool's first wait, which is the one for the first worker's hello, and that thread ends by itself. EXECUTED: with `self.stop()` removed from the `except BaseException` of `_run`, all 242 tests of the four files pass. EXECUTED: with the same mutant and a body in flight, the thread that asks was still joined after 15 seconds, past the 10-second deadline, since nobody keeps the deadline any more; the shipped code returned at once. It is downgraded because the shipped code is right and the index pass asks from an offload thread, which no KeyboardInterrupt enters. Closes it: call `pool.able()` before `_wait` is replaced, and assert that `round_trips` is 1.

**L1. Low, Adversarial (minor). A lane that raises in the middle of a frame leaves the rest of it for the next body.** `src/vfs/grammar.py:606`. EXECUTED: a `MemoryError` made to rise at the read of an answer's head, and the same pool asked again, gave the reference `n word` for the body `plain words, no link`, the answer of the body before it. No shipped caller asks a pool again after such an error: the index pass ends its pool. Fix text: in `_guarded`, after `self._broken = error`, call `self._reap(lane)`.

**L2. Low, Tests (survived mutant, downgraded). Nothing pins that an answer which came as its deadline passed is dropped.** `src/vfs/grammar.py:647`. EXECUTED: with `and not lane.late` removed, 242 tests pass. The window is between the last byte of the answer and the lock two lines on, and the harm would be the next body called `died` where the killed worker is not yet seen to have ended. Fix text: a test whose `_exchange` marks the lane late before it returns a sound answer, and which reads `deadline` and one more start.

**L3. Low, Contract (decay). `MAX_BODY_BYTES` is stated and never read.** `src/vfs/grammar.py:120`. EXECUTED: a search of `src`, `tests` and `crates` finds the definition alone. Its docstring says "The most text one request may carry", and nothing refuses more. A part of 4 GiB raises `struct.error` out of `ask`, where the function it replaces fell back to the plain splitter (INFERRED, not run at that size). An indexable body is at most 2 MiB, so no pass meets it. Fix text: delete the constant, or have `_cell` in `chunking.py` and `plan_links` ask no parse for a body over it.

**L4. Low, Tests (low). Nothing pins that a death leaves no core file.** `src/vfs/grammar.py:130`. EXECUTED: with the `setrlimit` call removed, 242 tests pass. INFERRED: each death would then leave a core file, of the worker's size and in the extension's directory, where a host allows cores. Fix text: a POSIX test that starts `pool._command` through the pool and reads the worker's limit with `resource.prlimit` on Linux, or that raises its own limit in a child and finds no core file after the YAML body.

**L5. Low, Contract (decay). Two rows of the mutant ledger name what this change removed.** `context/standards/mutant-ledger.md:56` and `:57`. P20's first direction and P21's first constant are the split batcher and `_SPLIT_BATCH_BYTES`, which left with `test_the_split_batcher_actually_slices`. Fix text: in P20 mark the split direction, and in P21 `_SPLIT_BATCH_BYTES`, "retired 2026-12-24 (stale): a slice is already smaller than the batch was".

**L6. Low, Adversarial (question). A fork by another thread of the host, between the start of a worker and the lane's record of it, leaves copies of its pipes in the child.** `src/vfs/grammar.py:666`. INFERRED from the order of lines 666 to 673: `_let_go` closes the pipes of the workers the lanes name, and this one is named a moment later. Its worker would then outlive a host that is killed, until the forked child ends. The spec accepts the same for a fork made by C code. Fix text: add the case to that sentence of decision 6.

## Lenses

### Contract

The register held the spec's twelve decisions, the module docstrings of `grammar.py`, `chunking.py`, `links.py`, `offload.py`, `attempts.py`, `worker.rs` and `cuts.rs`, the six commit messages, and the two documentation pages. Each promise was read before its code.

Checked and clean. The extension offers 55 public names, compared with a written list; the one that parses is `grammar_worker`, which raises `RuntimeError` where `vfs` is loaded before it touches a stream. `supported_grammars` reads a constant list. `python.rs` takes `GRAMMAR_NAMES` and `serve` alone of the parsers' files, and `lib.rs` the same two. `tree_sitter` is a dependency of `vfs-core` alone, so neither `vfs-shell` nor the WebAssembly module holds a grammar, and no test helper that parses ships.

Checked and clean. The departures under `## As built` are each as stated: `cut_spans` takes a list, 77 and 70 are the two statuses, the first worker starts alone, a blank body and an unknown grammar ask nothing, the two records cannot meet, `request_seconds`, and a steady rebuild sends 40 statements, which a test counts. The two pragmas are the only ones added.

Checked and clean. Both documentation pages read true: the four processes a pass, the two records and their keys, the repair by a rebuild, and the file cut plainly under load that no rebuild mends. The `reason` holds no path.

Not reached: the four-hour estimate at ten million files, and the builder's 40,677-file comparison, neither run again.

### Scale

Statements, EXECUTED: a refresh of 10,000 files of 4 KB sent 357 statements for its slices of at most 1 MiB, made 10,000 round trips and started 4 workers, in one connected run. A slice sends at most four flips where it sent two, and none of them grows past its declared budget; no list in the diff is built outside `chunked` or `membership_budget`. A steady rebuild sends one read more. The host's peak rose by 161 MB over that refresh, the whole pass and its index build included; a slice's bodies are bounded at 1 MiB or one entry, frames are built one at a time, and an answer is capped before it is read.

`_unpublished_probe`, EXECUTED over 200,000 rows on both engines. Postgres 19 reads it as a parallel sequential scan, 35 ms with the pages in memory, the same plan and time as the probe for stale stamps that each rebuild makes already. SQLite seeks `ix_vfs_entries_index_pending` on its four equalities and then reads each row for `indexed_epoch`, 31 ms, against a full scan in 44 ms for the stale probe. At ten million rows that is about two seconds of memory-bound work on either, and longer where the entries are read from disk. It takes no lock a caller waits on, it runs once a rebuild, and only where the three reads before it found nothing, which at the reference deployment is never the nightly case. An index for it would cost every write. No finding.

The mark has no false reader, EXECUTED: after a move, a copy, a delete and a restore of indexed files, a refresh and a rebuild, two more rebuilds built no epoch.

Locks: a lane's lock is held for a few assignments and never across a system call that waits; `stop` takes it on the loop and does not block. A cut slice commits and then sleeps with no transaction open. The hold on SQLite's writer is as the spec states and was not measured again.

Not reached: ten million rows, a machine with more than four cores, and two versions of the code on one database.

### Tests

Mutants, EXECUTED in a scratch copy of the tree against the four files that own the surface. 25 of 31 died: the SIGPIPE mask, the kill at the deadline, the exact instant, the reap after a fault, a reap after `reads`, the cap, the hello, the stop met at a start, the look at an idle worker, the reap at close, `first`, the fork hook, the ignored signals, the defect told to the caller, the working directory, the cursor of a cut slice, the unpublished probe, the kept plain stamp, `done`, the sum of faults, the writer's turn, the close, the end told to the pool, the mark removed, and the one warning. So the tests of `grammar.py`, though written just after its first draft, fail against a broken module.

Six survived. Two are findings, M3 and L2, and one is L4. Three change nothing a caller sees: a deadline left on an idle lane after an answer or a hello, which the next body replaces, and a `/tmp` row stamped one slice early.

The ledger's rows P1, P2, P7, P14, P18 and P19 were replayed on the changed files, and each was killed. The order of a slice's flips is unpinned and matters to nobody, since one pass runs at a time.

Coverage, EXECUTED: every line the diff adds under `src/vfs` is reached by the touched test files. `grammar.py`, `chunking.py`, `chunk.py`, `models/links.py` and `attempts.py` stand at 100%; the lines those files leave uncovered in `indexing.py` and `maintenance.py` are older. No added line here should turn the 100% gate red.

No test reads a clock to assert or sleeps to wait. The fork test that hung before did not in eleven runs. No CI test runs the two new flips and the mark on Postgres by name; the scratch run of 20 did, and passed.

Would the two files run on Windows: they import and collect there, EXECUTED by CI. No name that Windows lacks is used at module level, the three POSIX tests are skipped by marker, `/proc` is not read, and a host killed through a virtual environment's launcher ends with it. The one failure is M1.

Not reached: the whole suite, and Python 3.11, 3.12, 3.14 and 3.15.

### Ownership

Layer map: `vfs.grammar` on rung 3, new; `vfs.native` on 1, `vfs.models` on 6, `vfs.offload` on 9, the database backend on 13; adds `vfs.native` and `vfs.deadline` to rung 3, `vfs.grammar` to rung 6, and `vfs.grammar`, `vfs.deadline` and its own `attempts` to rung 13; ladder changed: `LAYERS` gains `vfs.grammar` on a rung of its own between `vfs.deadline` and `vfs.result_errors`, and no two older names change order.

Size: `grammar.py` 0 to 787, `native.py` 176 to 111, `offload.py` 933 to 936, `chunk.py` 119 to 126, `chunking.py` 514 to 620, `models/links.py` 124 to 147, `attempts.py` 245 to 276, `engine.py` 1,043 to 1,056, `database/links.py` 169 to 161, `maintenance.py` 937 to 971, `indexing.py` 1,004 to 1,178; allowlist unchanged.

Checked and clean. The form of an answer has one home for both of its ends, `cuts.rs`, and the rule of what is blank is one function that the worker and the host share. What a body asks is in the models, what a pass does with a refusal is in the backend, and the pool knows neither. `ended_with_the_caller` belongs beside the mark it reads. `ChunkCursor` now carries seven `next_*` values that `adopt` copies one by one; it is a shape to watch and not a misplacement.

### Adversarial

The answer check, EXECUTED: 300,000 random bodies and answers were judged by `cut_spans` and `cut_references` and by a plain Python reference, with no difference; 27,448 sets of spans and 97,921 lists of references were taken and the rest refused. 300,000 random byte strings given to the three functions raised nothing. Two million spans of one byte are refused at the second, a count of 4,294,967,295 rows in 0.05 s, and a statement of four million empty paths in 0.09 s. The heaviest answer that is taken, two million one-byte references, costs 0.4 s.

No sound answer is refused, EXECUTED: 183,600 bodies built of tokens that break grammars, over all 58 grammars and four chunk sizes, for spans, references and imports, gave no `garbled`, no `died` and two `deadline`.

The pool, EXECUTED under `-X dev` with resource warnings as errors: six callers of one pool, two pools at once, 150 stops at random moments, two stops and two closes, a worker that dies in the head of a frame, one that dies in its body, one that closes its stdout and lives, and one that prints a line of its own. Each gave the fault it should, and no child, zombie or thread was left. Bodies of 2 MB went to workers and came back named. A host whose main thread ended in the middle of a parse exited with status 0, and no worker lived on.

Shortage, EXECUTED: the slice is tried once and not driven again, and the pass answers one retryable `unavailable`.

`ended_with_the_caller`: it removes its entry in a `finally`, calls `end` again at a second cancellation, which `stop` allows, and is entered by the chunk pass alone. An attempt that names nothing behaves as before. On Postgres the cancellation enters the block itself, and the pool's own `finally` ends the workers, EXECUTED.

The worker, READ: the count of the heap is taken before the block is made and the process ends inside the hook by `_exit`, so nothing is entered twice; a panic ends the process through the drop of `EndProcess`. On Windows no mode of the streams needs setting, because Rust reads and writes the handles and not the C library's descriptors, and the hello and every answer passed there in CI.

Not reached: a frozen application, a real embedding application, the free-threaded build, and a crash dialog on a desktop Windows.

## Security

The method is the installed skill at `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder. The blocks read in `ATTACK-CLASSES.md` were Resource and file handling, Business logic, and Chained vulnerabilities and trust boundaries.

- Boundary: a caller who may write a file, whose text a grammar's C code reads. The control is the worker process. The sink is the host's memory and life. `confirmed`, medium: H1, on macOS alone and only where the host's SIGPIPE is at its default. On Linux `rejected`: 45 hostile bodies and 183,600 random ones ended no host. On Windows `rejected` on CI's run of the two hostile passes and the named endings.
- Boundary: a worker whose memory a body has damaged, and its answer. The control is `cuts.rs`. `rejected`: no answer out of 600,000 gave text the body does not hold or work past the answer's length. A damaged worker can still name true places wrongly, which the spec accepts.
- Boundary: the command that starts the worker. `rejected`: the program is a file named as a plain Python, `-I` and `-S` leave out the environment and site packages, the extension is loaded by its file, and no part of the command comes from a caller's text.
- Boundary: a hostile file's cost to others. `rejected` as a new exposure: a stalling file holds a lane for ten seconds, which the spec costs and accepts. Memory a scanner takes past the parser's hook is bounded by time alone, which the spec also states.
- Boundary: what an error tells. `rejected`: the refusal's reason is one of the pool's own sentences and holds no path, and the record of faults names no file.

## Standards checks

- *Tests first*: not reproduced as a red run. The builder states that the pool's tests followed a first draft of it; the 25 dead mutants show that they fail against a broken module.
- *The constitution* (`context/standards/constitution.md`): articles 1 and 4 are touched and hold. The change composes Entry and Mount, adds no first-class thing, and both engines keep one contract.
- *The production posture* (`AGENTS.md`): holds. Nothing assumes SQLite, no statement grows with the batch, budgets come from the profile, four lanes is a ceiling on processes and not on a corpus, and there is no numpy.
- *The patterns standard* (`context/standards/how-we-code.md`): the diff uses the deadline type, the offload hop, the seam and the counted test as the standard names them.
- *Tooling*: the suite is not green, M1 and M2; `ruff check`, `ruff format --check` and `ty` at zero; each `assert` narrows; imports stand at the top; no spec number stands in a comment or a docstring.

## Dispositions

Written on 2026-12-24, after the fixes. Nothing here changes the verdict below, which is of the code at `477508a7`.

- **H1, accepted.** Closed in `_raise_no_sigpipe`, called after the start and before the first write, with the mask kept for Linux. `fcntl` is imported at the top under `if sys.platform != "win32":`, which the lints and `ty` take for each platform. Closed by `test_a_darwin_pipe_is_told_to_raise_no_sigpipe`, which runs both branches on Linux, and to be proved by `test_a_dead_worker_raises_no_sigpipe` on the macOS leg.
- **M1, accepted.** Closed in `test_the_stack_is_the_stated_one`: 256 KiB, with an ordinary OCaml body answered on it first.
- **M2, accepted.** Closed in `tests/test_sync.py`. The other tests that read the package's files were run as well, and none keeps a list this change is missing from.
- **M3, accepted.** Closed in `test_an_interrupted_wait_stops_the_pool_and_joins_its_threads`, which now has a body in flight and fails on the mutant.
- **L1, accepted.** Closed in `_guarded`, which clears the lane's deadline and then ends its worker, and by `test_a_lane_that_fails_in_mid_answer_starts_the_next_body_afresh`.
- **L2, accepted.** Closed by `test_an_answer_that_comes_as_its_deadline_passes_is_dropped`, which fails on the mutant.
- **L3, accepted, by another mechanism.** The constant is kept and made the check it names, in `_drive`: a longer body is answered `reads` and never sent, and each caller then falls back as for any fault. Closed by `test_a_body_longer_than_a_frame_can_hold_is_never_sent`.
- **L4, accepted.** Closed by `test_a_worker_leaves_no_core_file`, which fails on the mutant wherever the machine's own hard limit is not zero already.
- **L5, accepted.** Closed in rows P20 and P21 of the ledger.
- **L6, accepted as a limit.** Closed in decision 6 and under "Accepted limits" of the spec, with the reason a lock was not taken.

## Verdict

Does not land yet: H1, a write to a dead worker ends a macOS host whose SIGPIPE is at its default; M1, closed by a stack size that every build overflows; M2, closed by the pool's file in the list of files that start threads; and M3, closed by an interrupt test that has a body in flight. The `test` and `engines` legs of pull request 151 are to be green after them.

## Re-read

Lands, once the legs still running at `986261a0` are green. The re-read is of `f0790bd7..986261a0`, by the same reviewer, on 2026-12-24; every High and Medium is closed, and nothing new was found that holds the change back.

What was run on Linux with Python 3.13. `tests/test_grammar.py`, `tests/storage/database/test_grammar_pass.py`, `tests/storage/database/test_attempts.py` and `tests/test_sync.py` under `-n 4`: 399 passed, five runs of five. Sixteen mutants in a scratch copy: the six survivors of the first round and ten of the new lines. `ruff check`, `ruff format --check` and `ty check`: clean, and `ty` on `grammar.py` also as macOS and as Windows. On CI at `986261a0`, both `engines` legs, `lint`, `check` and `shell` were green, and the Postgres and `test` legs were still running.

- **H1, closed.** EXECUTED by CI: the macOS leg passes, with `test_a_dead_worker_raises_no_sigpipe` in the files it runs, the test that ended with -13 before. READ: the call stands between the start and the hello, before any byte is written, and names `child.stdin`, the one pipe the host writes to. EXECUTED: `test_a_darwin_pipe_is_told_to_raise_no_sigpipe`, run on Linux, fails where the call is removed, made on the read end, made with 0, made with another command, or made only after the first body. Where the call is made on every platform, the suite fails too.
- **H1, the import.** EXECUTED: the module's source, run with `sys.platform` set to `win32` and `fcntl` and `resource` made impossible to import, loads and binds no `fcntl`. Its one use is under the Darwin test, so Windows never reaches the missing name.
- **M1, closed.** EXECUTED: 400 ordinary lines of OCaml parse on a parsing thread of 16 KiB here, and the nested body ends the worker at every size from 16 to 256 KiB. That leaves 16 times the need for a wider frame on macOS or Windows. The worker's main thread only reads requests and has the system's own stack, so `Bounds.stack` does not touch it. The nested body cannot fit either: `[overflow]` shows more than 8 bytes a level on each platform CI ran, a frame on x86-64 and arm64 is a multiple of 16 (INFERRED, from their calling conventions), and 30,720 levels of 16 bytes are 480 KiB. The macOS and Windows legs confirm it by execution.
- **M2, closed.** EXECUTED: `tests/test_sync.py` passes with the pool's file in the list.
- **M3, closed.** EXECUTED: with `self.stop()` taken out of `_run`, `test_an_interrupted_wait_stops_the_pool_and_joins_its_threads` fails. The test gives an endless deadline, so on that mutant it hangs until the time limit of the runner and does not fail at once.
- **L1, closed.** EXECUTED: the first repro now gives the next two bodies their own answers from a second worker, and the new test fails with the reap removed. With the deadline left set before that reap, 248 tests pass; the harm would be an `AssertionError` in place of the lane's own error where the deadline passes within the reap, so it is noted and is no finding.
- **L2, closed.** EXECUTED: the mutant fails `test_an_answer_that_comes_as_its_deadline_passes_is_dropped`.
- **L3, closed.** `reads` is the right word: a parse may make 524,288 reads of 1 KB, which is 512 MiB of text, so no parse could read a body over 2 GiB whole. The caller falls back as for any fault, and the operator reads a count that says the text was too much. READ: the check stands before the frame is built, so nothing is copied. EXECUTED: the test lowers the limit to 100 bytes and allocates nothing large; it fails with the check removed, and with only the first part counted.
- **L4, closed.** EXECUTED: the mutant fails `test_a_worker_leaves_no_core_file`. The test says nothing on a machine whose hard limit is already zero, as its disposition states.
- **L5, closed.** READ: rows P20 and P21 name what stands and what was retired.
- **L6, accepted, and the reason holds.** The moment lies between the return of `Popen` and one assignment. The harm needs a fork by another thread inside it and a host that is killed later, and it is one idle worker until the forked child ends. A lock across a start would make every fork of the host wait on a lock the host does not know of, which is the worse trade.

Three survivors of the first round survive still and change nothing a caller sees: the deadline left on an idle lane after an answer or a hello, and a `/tmp` row stamped one slice early. The fixes broke nothing that was looked at, and no new finding is made.
