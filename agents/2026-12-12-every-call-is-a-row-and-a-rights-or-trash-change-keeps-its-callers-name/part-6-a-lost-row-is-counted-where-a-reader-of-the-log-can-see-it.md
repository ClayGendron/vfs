# A lost row is counted where a reader of the log can see it

A draft, written on 2026-12-12. It holds no open choice: one was asked and ruled that day, and every other is decided below with its reason. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 6 of [the plan for spec 2](plan.md), and it is built after [part 5](part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md). It is written out from decision 16 of [the action log's spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), which was rewritten once after a review and whose mechanism is kept here, read against the tree as it stands now. Its own measurements are [one probe](probes/part_6_how_long_a_new_writer_goes_unseen.py) and [what it printed](probes/part_6_output.md).

## The outcome wanted

The call log may lose rows. That was ruled: no call waits for its row, so a full buffer, a database that cannot be written, or a crash each lose some. This part makes the log say so.

An operator who reads a week of `vfs_calls` runs one more query. It answers one of three things for the window asked:

- **Complete.** Every call that began in the window is in the table.
- **Lost.** This writer lost this many rows between these two times, for this reason.
- **Unknown.** This writer stopped without saying so; its record cannot be trusted after this time.

Two small tables hold what the query reads. `vfs_call_writers` has one row for each process that writes the log. `vfs_call_losses` has one row for each episode of loss.

No call is failed, delayed or changed by any of it. Every write this part adds rides a flush that already runs behind the calls.

## Builds on

- **Part 5.** It makes `vfs_calls`, the kind `CALLS`, its flush and the wrapper that puts one record behind for each call (part 5, decisions 13 and 15). Until this part lands, a lost row is counted only in `KernelStore.dropped` and the process's log.
- **The kernel store's writer.** One buffer and one task for each store; a flush takes at most 1,024 rows, and the buffer holds 16,384 (`src/vfs/kernel_store/behind.py:44-47`).
- **[The study of 2026-12-05](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/research/2026-12-05-how-a-log-written-behind-by-many-processes-shows-a-reader-what-it-lost.md).** It compared how other systems show a reader what a lossy log lost, and recommends a row for each writer and a row for each loss.
- **Part 8, not written.** It removes old rows of these two tables with the calls.

## Terms

- **Writer.** One call log of one file system, for one life: from when the file system is made until its close. A forked child is a new writer. It is named by an id made with it.
- **Record.** One call's row with its subject rows, as part 5 puts it behind. A record is kept or lost whole.
- **Episode.** One run of losses for one reason, by one writer. It has a count and the first and last start times of the calls lost.
- **`complete_through`.** A time a writer stores at each flush. Every call of that writer that began before it is in the table or counted in an episode.
- **Account.** The object in the call log that the store's writer tells what became of each record: stored, or dropped and why.
- **Held, lost, refused.** What the store says of a flush that did not land: held for a retry; lost, because one kind's rows can never land; refused, because the store is of another format (`behind.py:80-89`).

## What the code does today

Each fact was read at `e1a5c77f`, and the counts were run ([the output](probes/part_6_output.md)).

- **A row can be dropped on six roads.** A put after the close (`behind.py:175-177`). The bound: past 16,384 waiting rows the oldest is dropped (`:182-187`). A flush whose kind can never land, a flush refused for a store of another format, and a flush held at close, each settled as lost (`:492-505`). The buffer dropped at close (`:529-536`).
- **Every drop is counted in one number.** `KernelStore.dropped` (`src/vfs/kernel_store/store.py:209-211`). Run: 20,000 rows put in one step against the bound dropped 3,616, and two rows put after the close dropped two more.
- **Most drops are said in the process's log.** A `WARNING` when a flush is first held, an `INFO` with the count when it is written again, an `ERROR` when a flush can never land, and a `WARNING` with the count at close (`behind.py:487`, `:497`, `:499`, `:540`). A drop by the bound alone, with no failed flush, is counted and said nowhere.
- **Nothing is said in SQL.** No table holds a count of lost rows, the time they were lost, or which process lost them.
- **The store's close flushes what waits, within a budget.** It sets `_closing`, tells the task to close, and then cuts it short, which drops what is left (`store.py:511-542`). Once the close has begun, every transaction is refused but the close's own flush (`:564-567`, `:623-631`).
- **A kind's write can run more than once.** The store retries a transaction, tries a failed flush again a kind at a time, and sends a held flush again later (`store.py:651-676`, `behind.py:512-527`). A kind is never told whether its transaction committed.
- **The store has no timer.** The task flushes when rows wait and then waits to be woken by a put, a drain, a destroy pass or the close (`behind.py:419-436`).
- **A new store's first flush takes several milliseconds.** Run: from the first row put to the end of the flush that carries it, 7.5 ms on SQLite and 12.7 ms on Postgres on a place whose kernel tables exist, and 14 and 21 ms on a place that has none. A later flush on a warm store took about 1 ms.

## The problem

A reader of a log that may lose rows cannot tell a quiet hour from a lost one. A count in a process's memory and a line in a process's log do not reach the person who reads the table, and a process that crashed took its count with it.

## Decisions

### 1. A loss is recorded in SQL, in two kernel tables, and not in the process's log alone

Ruled on 2026-12-05. `vfs_call_writers` and `vfs_call_losses` are kernel tables under part 5's prefix, and `KERNEL_FORMAT_VERSION` rises by one. `vfs_calls` gains no column.

Reason for a row for each writer: a process that crashes cannot record its own death, so its gap is shown only by a record it wrote while it lived. Reason for a table of losses beside it: a running total says how many and never when.

### 2. A writer is one call log of one file system, for one life

Its id is a ULID made with it, stored as a `ULIDKey`. This rules the action log's choice 15 as it was taken: a writer for each kernel store, since the buffer and its drops are the store's. A host that makes a file system for each request makes a writer row for each; the reference page says to keep one file system for a process.

### 3. The two tables

`vfs_call_writers`, one row for each writer:

| Column | Type | What it holds |
|---|---|---|
| `writer` | `ULIDKey`, key | The writer's id. |
| `host` | `String(255)` | The host's name, as the process reads it. |
| `pid` | `Integer` | The process id. |
| `started_at` | `DateTime(timezone=True)`, not null | When the writer was made. |
| `written_at` | `DateTime(timezone=True)`, not null | The store's time at the last flush that wrote this row. |
| `complete_through` | `DateTime(timezone=True)`, not null | Decision 6. |
| `ended_at` | `DateTime(timezone=True)` | Null until a clean close. |
| `rows_put`, `rows_written`, `rows_dropped` | `BigInteger`, not null | Totals for the writer's life. |

`vfs_call_losses`, one row for each episode:

| Column | Type | What it holds |
|---|---|---|
| `writer` | `ULIDKey`, key | The writer that lost the rows. |
| `episode` | `Integer`, key | The episode's number, from 1, for that writer. |
| `reason` | `String(16)`, not null | `bound`, `never_lands`, `refused`, `close` or `failed`. |
| `rows` | `Integer`, not null | How many records were lost. |
| `first_started_at`, `last_started_at` | `DateTime(timezone=True)`, not null | The earliest and latest start of the calls lost. |
| `recorded_at` | `DateTime(timezone=True)`, not null | The store's time when the row was last written. |

The reasons:

- **`bound`.** The buffer was full and the oldest record was dropped.
- **`never_lands`.** A flush failed in a way no retry clears, as a value no column holds.
- **`refused`.** The store is of another format. The episode is written if a store of this format is made again, and otherwise never.
- **`close`.** The close ran out of budget, a flush at close failed, or a record was put after the close.
- **`failed`.** The call log's own code raised while it built or put the record. This reason is new here: the action log counted it in the process alone, where a reader of the table could not see it.

Neither table has an index beyond its key. Both are small: a writer row for each process's life, and a loss row for each episode.

### 4. Neither record waits in the buffer

A record of a loss that waited in the buffer could be dropped by the overflow it reports. Both tables are written by the kind's own `write`, from values the call log holds outside the buffer.

### 5. The account: how the call log learns what became of its records

`BehindKind` gains one optional field, `account`. Only `CALLS` sets one. The store's writer calls four methods on it, each a plain function on the loop's thread that sends nothing:

- **`dropped(rows, reason)`**, on each of the six roads that count a drop today.
- **`landed(rows)`**, from `_settle` (`behind.py:481`), with the kind's rows of a flush that committed for that kind.
- **`owes()`**, whether the kind has something to write when none of its rows waits.
- **`closing()`**, once, from `BehindWriter.close`, before the task is told to close.

This rules the action log's choice 27 as it was taken. Reason for four and not two: the last write at close and a flush that carries no rows each need the writer to ask the kind.

The account holds, for this writer: the start time of each record put and neither landed nor dropped, by call id; the start of each call still running; the three totals; at most one open episode for each reason; and what its last `write` sent. All of it is bounded by the records waiting and the calls running. A call is entered as running when it begins, and its record is put before it leaves the running set, with no await between, so no call is ever in neither.

Each method catches its own failure, counts it in `CallLog.failed`, and logs one `ERROR` with the traceback the first time. A defect in the account never stops the store's writer. Such a failure is the one loss SQL does not show.

### 6. What each flush writes, and what `complete_through` promises

After part 5's two inserts, the kind's `write` sends one upsert of the writer's row and one upsert of each open episode, keyed `(writer, episode)`, in the same transaction.

**Every value is absolute.** Each total and each episode's count is written as it stands, never as an increment. So a `write` run again, on a retry, under a savepoint, on a held flush sent later, or after a commit that landed without saying so, writes the same rows or later values and counts nothing twice. What `write` sent becomes confirmed when `landed` is called for that flush.

**`complete_through`** is written at each flush as the earliest of three times: the start of each of this writer's records still waiting, other than the ones this flush carries; the start of each of this writer's calls still running; and the store's time when `write` runs.

**The promise:** every call of this writer that began before `complete_through` is in `vfs_calls`, or is counted in a row of `vfs_call_losses` committed with that value or before it.

Why it holds. A record waiting when `write` runs began at or after that time. A call running then began at or after it. A call that begins later begins at or after the store's time. And every drop made before `write` runs is counted in an episode this same flush writes. So any record lost later, in flight or in a crash, began at or after `complete_through`.

### 7. A call's start is never stamped below what the writer has promised

A host can step its clock backwards. A call that began after `complete_through` was written could then carry an earlier start, and if its record were lost in a crash the window would read complete.

So the call log stamps `started_at` as the later of the store's time and the last `complete_through` it sent. This rules the action log's choice 22 with its second option. Reason: the promise then holds under a stepped clock, at no cost. What it changes: after a backwards step, calls read as starting at the promised time until the clock passes it, which is off by at most the size of the step.

### 8. An episode is written while it is open, and ends when a flush confirms it

An episode is open from its first drop. Each flush writes it at its count as it stands. When `landed` confirms a flush that carried the episode at the count it has now, the episode is ended, and the next drop for that reason opens a new one. An episode that grew while its flush was in flight stays open and is written again.

So there are at most five open episodes, one for each reason, and a long run of drops under load is one row.

This rules the action log's choice 25 as it was taken. Reason: `complete_through` can pass a drop as soon as the flush that counts it lands. The other form, an episode inserted once when it has ended, holds `complete_through` back for as long as an episode stays open.

### 9. A flush is made with no call rows when the account owes one

`owes()` is true in three cases: an open episode's count is past what was last confirmed; the writer's own row has never been confirmed; and after `closing()`, until the last write lands. When the buffer is empty and the account owes, the task makes one flush whose group for `CALLS` holds no rows. Its statements are the writer's upsert and the episodes', and no insert.

The task makes at most one such flush each time it is woken. So an account whose write keeps failing cannot spin the task.

**The writer's own row is started when its first call begins.** The call log wakes the task as that call begins, and the account owes its first row, so the row is on its way before the first call has ended.

### 10. A writer that dies before its first flush lands is not seen, and the page says so

Ruled on 2026-12-12, for the action log's choice 20: the gap is accepted, and no call waits to close it.

A process killed before its first flush lands, and a process whose every flush fails from its start until it dies, leave no row in either table. A window that holds their calls reads complete. Measured: with decision 9, that window is about 7 to 13 ms after the first call begins on a database that is already in use, and 14 to 21 ms on a new one. It is unbounded only when the store cannot be written from the writer's start; the store's own `WARNING` says so in the process's log.

Not taken: the first call of each writer waiting for the writer's row to be stored. Measured: 6 to 13 ms added to that one call, more on SQLite when a batch holds the file's writer, and the gap would remain when the store cannot be written. It would be the one statement a call waits for.

### 11. A clean close ends the writer, in the task's own last flush

`BehindWriter.close` tells the account `closing()`, starts the task when rows wait or the account owes, and tells it to close. The task at close:

1. Flushes what waits, one try a flush, as today.
2. Drops what is left, with the reason `close`, when the budget is spent or a flush failed. Today `cut_short` drops them after the last transaction; here they are dropped before the last write, so the last write can count them.
3. Makes one last flush with no call rows, one try, when the account still owes, the budget is not spent and no flush at close was held.

A `write` after `closing()` sets `ended_at` when no record of this writer waits but this flush's own and no call of it is running. `ended_at` and `complete_through` are then one value.

This rules the action log's choice 26 as it was taken: the last write is the task's, on the road the store already keeps for its close (`store.py:623-631`). `KernelStore.close` is unchanged. Reason: the other form, a final transaction in `close`, needs a new admission for one more transaction during the close.

A close that cannot finish, with its budget spent, a flush held or a call still running, leaves no `ended_at`. The writer then reads as unknown after its last `complete_through`, which is the safe side.

### 12. A call that begins after the close has begun leaves no row

The file system refuses it as closed; it reads nothing and changes nothing. The call log makes no record for it. This rules the action log's choice 21 with its third option, and it is the one exception to part 5's "a refused call is a row": the log covers every call of an open file system.

Reason: once the writer's last write is made, no record of a later call can be written anywhere. A rule that such a call sometimes leaves a row and sometimes cannot is worse than a rule that it never does.

### 13. A crash, and a fork

- **A crash.** The writer's row keeps a null `ended_at`, and `complete_through` and `written_at` stop. The reader learns that this writer's record is unknown after `complete_through`. How many rows the crash lost is not known and is not claimed.
- **A fork.** `src/vfs/call_log.py` registers one hook with `os.register_at_fork(after_in_child=…)`, as `src/vfs/offload.py:369-370` does. In the child each call log becomes a new writer with a new id, the child's pid and an empty account. Records the child inherited in the buffer are the parent's: the parent writes them, and the child's account ignores them by their call ids. A copy the child also sends adds nothing, by part 5's `DO NOTHING`.

### 14. The reader's query

```sql
SELECT 'lost' AS state, l.writer, w.host, w.pid, w.written_at,
       l.first_started_at AS since, l.last_started_at AS until, l.rows, l.reason
  FROM vfs_call_losses AS l
  LEFT JOIN vfs_call_writers AS w ON w.writer = l.writer
 WHERE l.last_started_at >= :a AND l.first_started_at < :b
UNION ALL
SELECT 'unknown', writer, host, pid, written_at, complete_through, ended_at, NULL, NULL
  FROM vfs_call_writers
 WHERE complete_through < :b
   AND (ended_at IS NULL OR (ended_at > complete_through AND ended_at > :a));
```

An empty answer means: every writer that landed a flush stored or counted every call of the window that it began.

A window that ends after a live writer's last flush names that writer, which is true: an idle writer sends nothing, since the store has no timer, so its `complete_through` stays at its last flush. `host`, `pid` and `written_at` let an operator tell a live writer from a stopped one.

A writer that stopped without an `ended_at` is named for every window from its `complete_through` on. An operator who knows the process is gone ends it by hand, and the reference page gives the statement: `UPDATE vfs_call_writers SET ended_at = :gone WHERE writer = :w AND ended_at IS NULL`. The span up to `:gone` is still named, which is true.

### 15. What each failure reads as

| Case | The query's answer | Correct |
|---|---|---|
| Killed between two flushes | unknown from the last `complete_through` | yes |
| Killed before its first flush landed | complete | no: decision 10 |
| Every flush held from the start, then killed | complete | no: decision 10 |
| A store of another format | complete | no: decision 10; loud in the process's log |
| A flush lost for a defect in a row | lost, `never_lands` | yes |
| Dropped by the bound, killed before the count landed | unknown from a time at or before each lost call | yes |
| Dropped by the bound, count landed | lost, `bound` | yes |
| The call log's own code raised for one call | lost, `failed` | yes |
| A retry, or a resend after a commit that landed unsaid | as without it | yes; at close it can say lost where a row exists, never the reverse |
| Clean close, buffer empty or flushed in budget | complete | yes |
| Clean close, budget spent or a flush failed | lost, `close`, or unknown | yes |
| Clean close with a call still running | unknown from that call's start | yes |
| A call begun after the close began | complete | yes: decision 12, it leaves no row |
| A host clock stepped backwards | as without the step | yes: decision 7 |
| Two hosts whose clocks disagree | each row judged against its own writer's times | yes, by the times as stored |
| A defect inside the account itself | complete | no: counted in `CallLog.failed` and logged |

Two kinds of case read complete while calls were lost: a writer that never landed a flush, and a defect in the account's own code. Both are said on the reference page.

### 16. One gap in the process's log is closed

A record dropped by the bound alone is said by no log line today. `BehindWriter.put` gains one `WARNING` the first time the bound drops a row while no flush is held, saying that the store is written more slowly than records arrive, and one `INFO` with the count when the buffer is next emptied. One pair for each episode.

### 17. Where the code lives

- **`src/vfs/models/kernel_rows.py`.** The two tables and the format.
- **`src/vfs/kernel_store/behind.py`.** `BehindKind.account` and its protocol; a call of `dropped` on each of the six roads; a call of `landed` from `_settle`; the flush with no rows; the order at close; the log pair of decision 16.
- **`src/vfs/kernel_store/calls.py`.** The writer's upsert and the episodes' upserts, after part 5's inserts.
- **`src/vfs/call_log.py`.** The account, the writer's id, the running calls, the clamp of decision 7, the wake at the first call, the fork hook, and `CallLog.failed`.
- **`src/vfs/kernel_store/store.py`.** Unchanged but for passing a kind with no rows to its `write` when its account owes.

## Cost

| What | Per | Figure |
|---|---|---|
| A statement before a call returns | verb call | None. |
| Work in the call | verb call | Two set operations in memory: the call enters the running set and leaves it. Not measured here. |
| Statements in a flush | flush | One upsert of ten values, and one for each open episode, at most five. No statement grows with the flush. |
| A flush with no call rows | drop that empties the buffer, first call, close | One transaction of one to six small statements. About 1 ms on a warm store on both engines, as the probe's later flush measured. |
| Rows standing | process life | One writer row. An episode row for each run of losses. |
| The writer's row rewritten at every flush | flush | On Postgres every update stays on the row's own page unless a long transaction holds a snapshot; then the table grew about 133 bytes a flush until the snapshot ended, and the space was reused (the action log's run on Postgres 19, not run again). |
| A lock | everyone | None new. Each writer writes its own rows, so no two writers contend. |

The reader's query, as the action log first wrote it and ran it: 1.3 ms on SQLite and 0.85 ms on Postgres with 10,000 writers and 200 losses. The form above adds a join and one column and was not run.

## Left as it is

- **`KernelStore.dropped` and the store's log lines.** They stay; the tables are beside them.
- **The bound and the flush size.** 16,384 and 1,024.
- **A writer and a running number on every call row.** Not taken, as in the action log: it shows a hole between two rows and cannot show what a crash lost at the end, at about 33 bytes a row and a third index.
- **A timer.** An idle writer writes nothing, and a window past its last flush names it.

## Tests

Each is written and seen failing before the code that passes it. A flush is made to fail through the store's own seams, and no test reads a clock but the replaced ones.

In `tests/kernel_store/test_behind.py`:

- `test_each_road_that_drops_tells_the_account_with_its_reason`, over the six roads.
- `test_landed_is_told_only_of_a_flush_that_committed_for_the_kind`.
- `test_a_kind_that_owes_is_flushed_with_no_rows_once_each_wake`.
- `test_the_rows_left_at_close_are_dropped_before_the_last_write`.
- `test_a_drop_by_the_bound_alone_is_said_once_and_counted_when_the_buffer_empties`.

In `tests/test_call_log_losses.py`, on SQLite and, where its URL is set, on Postgres, one test for each line of decision 15's table that reads "yes":

- `test_a_clean_close_reads_complete`, with an empty buffer and with rows waiting.
- `test_a_writer_killed_between_flushes_reads_unknown_from_its_last_promise`.
- `test_rows_dropped_by_the_bound_read_lost_with_their_count_and_times`, at 20,000 records.
- `test_a_flush_that_can_never_land_reads_lost`.
- `test_a_row_the_log_could_not_build_reads_lost_as_failed`.
- `test_a_write_run_twice_counts_nothing_twice`, for a retry, a savepoint and a held flush sent again.
- `test_a_close_out_of_budget_reads_lost_or_unknown_and_never_complete`.
- `test_a_close_with_a_call_running_reads_unknown_from_its_start`.
- `test_a_call_after_the_close_began_leaves_no_row_and_no_loss`.
- `test_a_clock_stepped_back_stamps_no_start_below_the_promise`.
- `test_a_forked_child_is_a_new_writer_and_ignores_the_parents_records`.
- `test_the_writers_row_is_on_its_way_before_the_first_call_ends`.
- `test_no_call_waits_for_a_statement_of_this_part`, by count.
- `test_a_defect_in_the_account_is_counted_and_stops_no_flush`.

And for a line that reads "no", so the page cannot drift from the code: `test_a_writer_that_never_landed_a_flush_is_not_seen`.

## Scope

- `src/vfs/models/kernel_rows.py`, `src/vfs/kernel_store/behind.py`, `src/vfs/kernel_store/calls.py`, `src/vfs/kernel_store/store.py`, `src/vfs/call_log.py`.
- The tests above.

Not in scope:

- **Removing old writer and loss rows.** Part 8.
- **Shedding text when rows wait.** Part 7, which reads the count of waiting rows through this part's account.
- **A method that reads the two tables.** They are read with plain SQL.

## What the docs must say

- The reference page gains the two tables with every column and the five reasons.
- It gives the reader's query, what each of its three answers means, and the `UPDATE` that ends a writer known to be gone.
- It says the two cases that read complete while calls were lost: a writer that never landed a flush, with the measured size of that window, and a defect in the log's own account.
- It says the log covers the calls of an open file system.

## Earlier decisions this reverses

- **Part 5, decision 1:** a refused call is a row. A call refused because the file system is closed leaves none (decision 12).
- **The action log's decision 16, in three places:** a loss by the log's own code is recorded in SQL as `failed`, not in the process alone; a call's start is clamped to the writer's promise; and the writer's first row is started when its first call begins, not when it ends.

## Not checked

- **Nothing of the mechanism was run.** The probe timed the store's first flush and counted today's drops. No account, no episode and no `complete_through` exists to run.
- **The reader's query in its form here,** and either form past 10,000 writers.
- **The writer's row under Postgres versions other than 19,** where the action log ran it, and under psycopg.
- **A fork.** How the kernel store's own engine and task fare in a forked child is the store's, and was not run.
- **The probe's Postgres was version 16,** on the same machine as the probe.
- **This draft has had no review by a second reader.**

## One line

Each process that writes the log keeps one row saying how far its record is complete and one row for each run of losses, written with the flushes that already run, so a reader's second query answers complete, lost or unknown for any window, and the two cases it cannot see are said on the page.
