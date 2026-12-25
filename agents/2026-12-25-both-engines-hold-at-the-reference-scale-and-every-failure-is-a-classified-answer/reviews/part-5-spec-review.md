# Spec review: a call cancelled, closed or carried across a fork leaves nothing half done

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 5](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md) as an uncommitted draft over `0b0dbfda`, whole, with [the plan](../plan.md) whole, parts [2](../part-2-an-error-line-and-its-flag-agree-about-a-retry-and-a-time-carries-its-zone.md), [6](../part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md) and [8](../part-8-a-topology-verb-waits-only-for-a-verb-on-the-same-subtree.md) where they meet it, [the fork source](../../2026-12-22-a-file-system-carried-across-a-fork-is-refused-and-never-hangs/spec.md), and the tree. The other sources were not read; what the part says of them is not judged. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes and every step was reached inside it. Throwaway probes were run on SQLite and Postgres 16.16. A flush that hops while it holds SQLite's writer waited for every job queued in the pool. Two cancellers, on Python 3.11, 3.12 and 3.13, were each told except around a task group on 3.11 and 3.12. A cancel in the turns around a connection's return cost no connection. A claim whose commit was in doubt left its lease. A flush in doubt was counted once. `warm_confirm` opened a connection and asked for no session. A pass over three files opened one slice transaction. The saved outputs of the part's own probes were read, and none was run again. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Decision 1: no spurious delivery was found, and one loss was.** EXECUTED on 3.11.18, 3.12.3 and 3.13.18 with asyncio's own cancellers: two time limits, a limit and a plain cancel, and a task group with each, in both orders. The function never delivered to a caller whose canceller had been served, because each served canceller lowers `cancelling()` first. INFERRED: a wrong delivery needs two new requests between the raise and the next turn of the loop. The same comparison withholds a cancellation that is still owed around a task group on 3.11 and 3.12 (M2). 3.14 and 3.15 are not installed here and were not run.
2. **Decision 5: yes, for an attempt that is marked while it waits.** EXECUTED: 24 cancels, twelve in the same turn as the start of the connection's return and one at each of 0 to 11 turns after it, gave 24 cancelled callers, no connection checked out after, one connection ever opened and none invalidated. An attempt that is already marked when it reaches the queue is another case. There `ended_with_the_caller` calls `cancel` at once, a queue that holds a connection returns without a suspension, and the cancel lands in the checkout. EXECUTED: the connection was invalidated. No caller of today reaches it, since a session is refused first (L1).
3. **Decision 12: yes, and for longer than the Cost section says.** EXECUTED on a pool of one worker with 20 jobs queued: the flush took the writer, was compiled after all 20 jobs, and a write of the mount was answered after all 20. The wait is for the queue of the whole process and not for one split (H1).
4. **Decision 15: yes, and the retry carries it.** READ: a batch's material updates are a `VALUES` join with no row order (`writes.py:895`), and part 8 orders the parents and not those rows. Part 8 records as EXECUTED that such an update takes rows in the order of a scan. So a slice in path order and a batch over the same files can meet head on. A moved path adds a second way: the lock step takes rows in the order of the paths it first read. INFERRED for both. Postgres stops one with `40P01`, which is in the retryable set (`dialects.py:431`), and the slice then keeps its split. It is no worse than today, whose flips have no order. The text claims an order that not every verb follows (L6).
5. **Decision 11: the account stays true.** EXECUTED on asyncpg and psycopg: after a flush that landed and lost its reply, `vfs_call_writers` read put 2, written 2, dropped 0, over 2 rows, and read the same after the rows were sent again. READ: `rows_written` is an absolute figure built for each flush, a call id is counted once when its flush is known to have landed, and the insert does nothing on a conflict (`call_log.py:380-465`, `calls.py:91`). `complete_through` never moves back. One gap is at close (L3).
6. **Decision 18: yes.** The cause is labelled as inferred and stays so. The pair of plain connections shows that closes at one moment can leave the files, the cost is one lock at a close, a cancelled wait disposes all the same, and the change is one function to remove. The 200 paired closes that left one file each are evidence against the cause as much as for it, and the text says so.

## Decisions, one line each

- 1, the second cancellation: holds against a spurious delivery; its promise is too wide (M2).
- 2, the shielded wait: holds (READ, the saved output: 1,001 to 1).
- 3, one function for the wait: holds; its new module needs a rung (L8).
- 4, `gather_settled`: holds.
- 5, the wait in a queue: holds; L1. The confirm engine passes its own `poolclass` and so keeps the plain wait, and its gate means that nobody queues there (READ, `store.py:727`).
- 6, the claim inside the block: holds for a claim that raises, and misses one that answers (M1).
- 7, the end as one step: holds.
- 8, one guarded commit: holds. `StaleSnapshot` passes the guard, so `test_forks.py:385` stands.
- 9, a kernel commit in doubt: holds, and agrees with part 2's treatment of a claim in doubt.
- 10, `record_after`: holds.
- 11, a flush in doubt: holds; the close's loop is not named (L3).
- 12, the compile on a worker: does not hold (H1).
- 13, the fork: holds and matches the source's nine decisions; one connection escapes the rule (L2).
- 14, three steps: holds; the shape of the read step's answer is left to a guess (L5), and one fact is too wide (L7).
- 15, what the write step writes: holds; two things of today are not listed (L4), and L6.
- 16, the turn goes away: holds (READ, the saved output: slice 3 against slice 10).
- 17, connections counted first: holds.
- 18, disposals in turn: holds.
- 19, the close test on one clock: holds.

## Acceptance criteria, countable as written

- 1 to 5, cancellation: countable. The case of M2 is missing.
- 6 and 7, cancellation on Postgres, through the sync face and under uvloop: countable; the first may pass before, and says so.
- 8 to 10, the lease: countable. The claim in doubt is missing (M1).
- 11 to 15 and 17, the kernel store: countable. 14 names a kind of each sort, which is needed because no kind of today is keyless.
- 16, the thread of the compile: countable, and it goes away or changes with H1.
- 18, the fork: countable; `signal.alarm` ends a hang and measures nothing.
- 19 to 21, the slice: countable by rows, flags, calls and statements.
- 22 to 24, the closes: countable. 22 and 23 pass before and say so.
- None reads a clock as its assertion.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, as the plan cuts it, with a commit for each group. It is wide, and the groups share few files, so each commit can be green on its own.
- Dependencies: part 2, drafted and not built, and named so. Part 3 lands after, for the reason both pages give. Parts 6 and 8 wait on nothing here.

## Scale and the production posture

- The slice is bounded as today: 256 entries, `CHUNK_SLICE_BYTES`, one membership chunk for the locking read. The 43,000 transactions and 43,000 statements a day follow from 11,000,000 visits.
- No read waits on anything added. The locking read holds its rows for the slice's statements, as the flips do today.
- The flush of decision 12 holds SQLite's one writer while it waits for a pool that every grep, write check, render and split of the process shares. That is a lock held past a commit, with no bound (H1).
- A batch of 10,000 files meets a slice only by the rows they share (L6).

## Constitution and AGENTS.md checks

The part changes how entries are indexed and how calls end, and adds no primitive. It adds no numpy, no designed cap, no fallback in Python for a hot path, no assertion that validates and no clock in a test. `anyio` is a dependency already (READ, `pyproject.toml:98`).

## Premortem

1. On a small SQLite host, several greps and a rebuild fill the pool, a flush of stamps takes the writer and queues behind them, and every write waits. H1.
2. A connection drops at the claim of a refresh, and each index run for one TTL is refused, which is what this part set out to end. M1.
3. A host on Python 3.12 puts a time limit around a task group, both fire in one wait, and the limit is never raised. M2.

## Findings, most severe first

**H1. A flush holds SQLite's writer while it waits for the process's whole worker queue** ([decision 12](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#12-upsert_rows-compiles-off-the-event-loop), and "The hop inside a flush" under Cost). The Cost section says that the wait "can happen on a machine of one core, where a flush can wait for one split, at most about `SLICE_SECONDS` and a body". EXECUTED: with one worker and 20 jobs queued, the flush was compiled after all 20, and a write of the mount was answered after all 20. The pool serves its queue in order, and about 60 call sites share it, so the wait grows with what every other caller has queued. It needs all workers busy and not one core. `AGENTS.md` asks that a lock other callers need is held for the length of a commit. The design should send no hop while a transaction is open. A shape for it exists in the tree: `insert_new_rows` sends a one-row statement by the driver's `executemany` (`store.py:442`). EXECUTED, 1,024 rows of 24 fields upserted that way: every row was stored as sent, with about 2,500 Python calls on the loop on SQLite and asyncpg and about 21,000 on psycopg, where the hop leaves 75,000 to 99,000. Its row count is -1 on both Postgres drivers. `write_stamps` is the only caller that sends a wide upsert, and it does not read the count (READ, `stamps.py:164`; the others send one row or the call log's few episodes). Fix, in place of decision 12: "`KernelStore` gains `upsert_many(transaction, table, rows, *, key, update) -> None`. It sorts the rows by key and refuses two rows of one key, as `upsert_rows` does, and sends one single-row `ON CONFLICT DO UPDATE` by the driver's `executemany`, as `insert_new_rows` does. `write_stamps` calls it. `upsert_rows` is unchanged, and still counts what it wrote. Nothing is compiled wide, so nothing leaves the loop and no transaction waits for a worker. This departs from the plan's word that `upsert_rows` compiles off the event loop, and keeps its end." Test 16 becomes: "`tests/kernel_store/test_stamps.py::test_a_wide_flush_of_stamps_compiles_one_row`: the statement sent has the binds of one row for 1,024 rows, on both engines." `COMPILED_INLINE_ROWS`, choice 5, the Cost row and the paragraph on the hop go away. The other sound shape, a compile that ends before the transaction begins, needs the kinds to give their rows first, and is the larger change.

**M1. A claim whose commit is in doubt leaves its lease** ([decision 6](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#6-the-claim-is-made-inside-the-block-that-releases-it)). The release runs "when the claim raises anything". A claim in doubt does not raise: `_mutate` catches `CommitInDoubt` and returns a refused answer (`backend.py:2536`). EXECUTED on SQLite and asyncpg: the rebuild answered `vfs.unavailable.in_doubt`, the lease was held, and the next run answered `vfs.conflict`. The part's own model yields the refusal and releases nothing. So a run that ends leaves a lease for one TTL. It is closed by this sentence and its test. Fix: "When the claim raises anything, or answers `vfs.unavailable.in_doubt`, the release for this token runs, and the error is then raised or the answer returned. Any other refused claim wrote nothing, and sends no release." Test: "`tests/storage/database/test_indexing.py::test_a_claim_in_doubt_leaves_no_lease[rebuild|refresh]`, both engines: the claim's commit lands and its reply is lost; `lease_holder` is null and the next run succeeds."

**M2. Around a task group on Python 3.11 and 3.12 the second canceller is never told** ([The outcome wanted](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#the-outcome-wanted) and decision 1). The outcome says "A caller with two cancellers is told by both", and the four exceptions named all concern a scope. EXECUTED: a call waits inside a `TaskGroup` inside `asyncio.timeout`. A child of the group fails and the limit fires in the same wait. On 3.11.18 and 3.12.3 the group's error is raised, the limit is not, and the caller goes on. A plain cancel from outside is lost the same way, with `cancelling()` left at 1. A plain `await` tells the caller of both when the group is first. On 3.13.18 the group itself passes the second on. Today's wait loses it too, so nothing gets worse. The cause is that the group takes one request back, the count falls below `count`, and the function does nothing. A looser comparison would bring back the spurious delivery that it prevents. It is closed by saying so and pinning it. Fix, in the outcome: "It is raised the first cancellation when its call has ended, and the second at its next `await`, but for the cases that decision 1 names." Fix, at the end of decision 1: "On Python 3.11 and 3.12 a task group that is cancelled by its own child in the same wait takes its request back, and a second canceller outside it is then not told, as today. From 3.13 the group passes it on. The count cannot tell the two requests apart, and a wrong delivery is worse than a missed one." Test: "`test_a_limit_around_a_failed_task_group_raises_its_timeout`, on 3.13 and later by a marker."

**L1. An attempt that is already marked can be cancelled inside its checkout** ([decision 5](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#5-a-wait-in-a-queue-ends-at-the-cancellation)). The text says "so the cancel cannot land in a checkout". EXECUTED: a marked attempt that checked a connection out with no session, from a full pool with an idle connection, had that connection invalidated. In memory the same order did no harm. Fix: "The blocking `get` calls `refuse_a_marked_attempt()` before it enters the block, since a `get` that finds a connection does not suspend, and a cancel asked for at the entry would land in the checkout. Every storage session is refused before that already; the call covers a checkout made without one."

**L2. A connection opened by `warm_confirm` does not set `_opened_in`** ([decision 13](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#13-a-file-system-opened-before-a-fork-is-refused-in-the-child), items 1 and 5). It uses `confirm.engine.connect()` and no session (`store.py:358`). EXECUTED: no session was asked of that core, and its pool held one connection. After a fork at that point, the child's close would dispose the parent's connection. Fix, in item 5: "`KernelStore.close` judges by its main core, which first touch has always used, and in the child it disposes neither core. `warm_confirm` opens its connection through `confirm.session_factory`, so that the confirm core is marked too."

**L3. What the close's loop does with a doubt is not said** ([decision 11](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#11-a-flush-in-doubt-keeps-its-keyed-rows-and-counts-the-others-as-lost)). READ: `_flush_at_close` stops, and skips the last owed flush, only for `held` and `refused` (`behind.py:517-539`). If a doubt did neither, the last flush would write a lower `rows_written` over rows that had landed. Fix: "`_flush_at_close` treats a doubt as it treats a held flush: it stops, and sends no last flush of the accounts, since that flush would count as lost rows that may stand. Outside a close, a flush in doubt waits for the next put, drain or destroy pass, as a held one does."

**L4. Two things a slice does today are not in the list of what the write step does** ([decision 15](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#15-the-write-step-writes-for-the-entries-that-still-stand-as-they-were-read)). The model leaves both out too. Fix, after "the stamps of the rows beneath `/tmp`": "On a refresh, `reclaim_encoded` for those rows, as today. A unique violation in the insert of chunk rows still raises `StaleSnapshot`."

**L5. The read step cannot return a `_ReadSlice`** ([decision 14](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#14-a-slice-is-three-steps-and-only-the-last-is-a-writer)). `context.execute` runs a function that answers an `Outcome` (READ, `results/__init__.py:84`, `maintenance.py:_Runner`). Fix, in the table: "It fills the `_ReadSlice` it is handed and answers `Maintenance`. Each run of it sets every field, so a retry leaves nothing of the run before."

**L6. Not every verb takes entries in path order** (decision 15). Fix, in place of "The order is the one that part 8 gives to every verb that locks entries": "The order is the one that part 8 gives to the locking reads of the topology verbs and to the parents of a write. The update of a batch's own files has no order, and a path can change while its lock is awaited, so Postgres may still stop a slice or a write with `40P01`. `with_retry` then runs that one again, and a slice keeps its split."

**L7. A pass does not always end with a slice that writes nothing** (decision 14 and test 21). EXECUTED: a pass over three pending files opened one slice transaction, and a pass over none opened one. The empty one comes only when the last full read takes exactly what it asked for, as in the probe's 2,560 files. Fix, in place of "Today each pass ends with one that writes nothing": "Today a pass with nothing pending opens one that writes nothing, and so does a pass whose last read found exactly as many as it asked for."

**L8. Two places the build must touch are not named** (Scope and the docs). Fix, in Scope: "`tests/lint/test_code_shape.py`: `LAYERS` gains `vfs.cancellation` on the rung of `vfs.deadline`, and `IMPORTS_NO_VFS_MODULE` gains it." Fix, in the docs: "The docstring of `src/vfs/offload.py`: 'A forked child may write' becomes 'A forked child may write through a file system that was first used after the fork'."

## Checked and found clean

- The facts that decisions rest on hold in the tree: the claim before the block and the swallowed cancellation (`maintenance.py:169-173`, `340-347`), the bare commit (`store.py:813`), the gather that makes its own error (`listing.py:93-113`), a move that bumps no version below it (`writes.py:917`), the text for a late fork (`take-vfs-to-production.md:300`).
- Every relative link in the part resolves.
- The guard also raises `CommitInDoubt` for a commit refused with an unknown code on a live connection. The answer is then "may or may not", which is true.
- No test found forks after a first call of a file system and then expects the child to be served.
- A pool wait inside a commit exists elsewhere, in the epoch and delta builds, and the part names them as left. That does not excuse a new one on the path of every read's stamps.
- Note: a storage used and closed before a fork is refused in the child though nothing is open. It is the source's rule, loses nothing, and the docs line says it.
- Part 8's order and part 6's move of `gather_settled` agree with what this part says of them.

## Disposition

2026-12-25, after round 1.

**H1**: taken in decisions 12 and 20, Cost, tests 16, Scope, the docs and choice 5. Decision 12 is withdrawn and keeps its number and heading, and decision 20 holds `upsert_many`, so nothing hops while a transaction is open. Run again in [a saved probe](../probes/part-5/after-review/what_an_upsert_sent_one_row_at_a_time_writes_output.md): the hop waits for all 20 queued jobs, and the one-row statement for none. The calls on the loop were about 8,500, 7,900 and 26,500, more than the review's figures and far under today's. Added to the fix text: a test of `upsert_many` itself, a private helper that it shares with `upsert_rows`, and the word "few" in the docstring of `upsert_rows`.

**M1**: taken in decision 6 and test 10, with the fix text. Run on the three drivers for both verbs in [a saved probe](../probes/part-5/after-review/what_a_claim_in_doubt_leaves_output.md): the lease is held today and free under the decision. Added: the two cases that are left to the TTL.

**M2**: taken in the outcome, decision 1 and test 1, with the fix text. Run on 3.11, 3.12 and 3.13 in [a saved probe](../probes/part-5/after-review/what_a_limit_around_a_failed_task_group_sees_output.md). The rule of delivery does not change, for the reason the finding gives.

**L1**: taken in decision 5 and test 4. [A saved probe](../probes/part-5/after-review/what_a_marked_attempt_does_to_the_pool_output.md) counts one connection invalidated without the call and none with it.

**L2**: taken in decision 13, items 4 and 5, Scope and test 18. The session of `warm_confirm` stands in item 4, beside the check it serves, and not in item 5.

**L3**: taken in decision 11, Scope and test 15.

**L4**: taken in decision 15.

**L5**: taken in the table of decision 14.

**L6**: taken in decision 15. The sentence on `40P01` is a bullet of its own.

**L7**: taken in decision 14 and test 21.

**L8**: taken in Scope and the docs.

## Round 2

Dated 2026-12-25, the last round, by a fresh reader. The amended text (SHA-256 beginning `caf5ae410ed8`) was read whole from the working tree against round 1, its Disposition, the plan, the code it names, and the saved outputs of the four new probes. Three of those probes were run again and agree with their outputs: the claim in doubt, the marked attempt and the one-row statements. The fourth, on the task group, was read and not run. Models of `upsert_many` and of the new `warm_confirm` were patched over the tree for single test nodes, and one throwaway probe counted the calls of a whole flush of stamps. The box was 45 minutes and every step was reached. The labels are those of the first paragraph.

**The findings of round 1.**

- **H1: closed.** EXECUTED: with `upsert_many`, a flush begun behind 20 queued jobs ended with none of them done, and a write of the mount was answered. The text sends no hop from inside a flush.
- **M1: closed.** EXECUTED on the three drivers, for both verbs: a claim in doubt sends one release, the lease is free and the next run runs. A claim refused for a rival sends none, and the rival keeps its lease. Test 10 pins it. The two cases left to the TTL are named.
- **M2: closed.** READ: the outcome points at decision 1, which states the case, the versions and the reason, in agreement with the saved output on 3.11, 3.12 and 3.13. Test 1 pins the side that works. What the pages say of it is L9.
- **L1: closed.** EXECUTED: one connection invalidated without the call, none with it.
- **L2: closed.** EXECUTED: with `warm_confirm` over a session, four runs of its three tests in `tests/kernel_store/test_store.py` pass, on SQLite and asyncpg. One connection is opened and is given back.
- **L3 to L8: closed.** READ: each fix text stands in the place that the Disposition names. `vfs.deadline` stands on the lowest rung but one of `LAYERS`, so `vfs.cancellation` beside it can be imported by both of its callers.

**The departures, judged.**

- **Decision 12 is withdrawn and keeps its number: sound.** The numbering has no gap, and decision 20 names the commit it belongs to. The departure from the plan's word is stated in the decision and in choice 5.
- **Decision 20 holds for the whole flush and not only for its last statement.** EXECUTED, `write_stamps` with 1,024 stamps on the three drivers: the longest stretch between two turns of the loop was about 12,000 Python calls. A flush of one turn made 19,000 to 62,000 in all. A flush with a different turn for each row made about a million, and its 1,024 deletes are sent today too, each giving the loop its turn. So the outcome's "for few calls" is true of any one stretch, which is what holds the loop.
- **The order of the locks is kept.** EXECUTED: the test of two overlapping flushes passes on asyncpg and psycopg with the model.
- **The session of `warm_confirm` in item 4 and not in item 5: sound.** It stands beside the check that needs it.

**The questions, where the amendment changes the answer.**

1. Decision 1: unchanged. No spurious delivery is known on 3.11 to 3.13. 3.14 and 3.15 are not installed here, and the text says that they were not run.
2. Decision 5: yes, and now for an attempt that is already marked too.
3. Decision 12: the hop is gone, so the wait is gone.
4. Decision 15: a deadlock is still possible, and the text now says so and says what carries it: Postgres stops one side with `40P01`, and that side runs again.
5. Decision 11: the account stays true, and the close now sends no last flush after a doubt.
6. Decision 18: yes, as in round 1. The cause is inferred, and the step is right for the pair of closes that was seen to leave the files.

**L9 (new, Low, made by the amendment). The pages would promise a delivery that decision 1 now limits** ([What the docs must say](../part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md#what-the-docs-must-say)). The line for `cancellation.md` says only that "the second cancellation is delivered", and the docstring of `run_out_of_reach` is listed with no content. A host on Python 3.12 would then read the wider promise. Fix text, in place of that sentence: "'How an attempt runs out of reach': the second cancellation is delivered at the caller's next `await`, with the two exceptions of decision 1: a scope cancelled before another canceller, and, on Python 3.11 and 3.12, a canceller outside a task group whose own child failed in the same wait. The docstring of `run_out_of_reach` says the same."

Not reached: nothing of the amendment. The parts of the text that round 1 found clean were read again and not probed again.

Disposition of round 2, on 2026-12-25: **L9** is taken in "What the docs must say", for the page, the docstrings of `run_out_of_reach` and `wait_out`, and the module docstring of `attempts.py`, with one departure from the fix text: a scope cancelled before an outer canceller is not described as a missed delivery, because [the saved output](../probes/part-5/outputs/what_two_cancellers_each_see_output.md) shows the outer canceller served at once and only the code between the two skipped; decision 1 now says so too, and counts three such cases where it said four; no other finding was open, and no third round is held.

## Verdict

**Not yet: H1, M1 and M2.** 2026-12-25, on the uncommitted draft over `0b0dbfda`.

**Fit to build.** 2026-12-25, round 2, on the amended draft (SHA-256 beginning `caf5ae410ed8`): the High, both Mediums and the eight Lows of round 1 are closed, and L9 stands with its fix text.
