# A call's row is kept a year and removed by `destroy`, and a host may keep no log

A draft, written on 2026-12-12. It holds no open choice: four were asked and ruled that day, and every other is decided below with its reason. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 8 of [the plan for spec 2](plan.md), and it is built after [part 5](part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md), [part 6](part-6-a-lost-row-is-counted-where-a-reader-of-the-log-can-see-it.md) and [part 7](part-7-a-row-holds-what-its-call-was-asked-and-what-it-printed-and-never-a-body.md). It is written out from decisions 17, 18 and 19 of [the action log's spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), and it reverses two of them.

## The outcome wanted

Parts 5 to 7 make the log. This part says how long a row lives, who removes it, and how a host keeps no log at all.

- A row is kept for `log_lifetime`, a year unless the host says otherwise.
- A row past its lifetime is removed when the host calls `destroy` on the root's trash, and by nothing else.
- A pass removes rows 5,000 calls at a time, each chunk in a transaction of its own. No reader waits for a chunk.
- `log=False` keeps no log: no row is written and nothing of the log's is opened.
- Every call still has an id, log or no log. A version row, a trash change and a rights change name their call either way.
- The log is kept wherever the kernel store keeps its records. A root in memory keeps its log in memory.

The key idea, said twice. **The lifetime is a floor, and `destroy` is the only thing that removes.** A row lives at least `log_lifetime`. It goes at the first `destroy` of the root's trash after that. A host that never calls `destroy` keeps every row.

## Builds on

- **Part 5.** It makes `vfs_calls` and `vfs_call_subjects`, the wrapper around every call, and the id of a call (part 5, decisions 3, 10 and 12).
- **Part 6.** It makes `vfs_call_writers` and `vfs_call_losses`, which this part removes rows from (part 6, decision 3).
- **Part 7.** It makes `log_text`, which this part's switch sits beside (part 7, decision 10).
- **Part 4.** It keeps the trash history for `history_days`, a value of the mount (part 4, decision 9).
- **The kernel store's destroy pass.** A table that expires registers a destroyer, and a pass calls each one a chunk at a time, each chunk a commit of its own, with the store's flush let through between two chunks (`src/vfs/kernel_store/destroy.py:34-41`, `:101-131`; `src/vfs/kernel_store/store.py:460-484`).
- **The public `destroy`.** A `destroy` of the root's trash runs the mount's retention pass and then the kernel store's destroy pass (`src/vfs/base.py:1648-1655`).

## Terms

- **Lifetime.** How long a row is kept before a pass may remove it: `log_lifetime`.
- **Cutoff.** The store's time when a pass begins, less the lifetime. A call that began before it has expired.
- **Pass.** One run of the kernel store's destroy pass, from one `destroy` call.
- **Chunk.** One transaction of a pass: at most 5,000 calls and their subject rows.
- **Floor id.** The smallest id a call that began at a given millisecond can have: that millisecond and eighty zero bits.

## What the code does today

Run and read at `dev` `e1a5c77f`.

- **No destroyer is registered.** `register_destroyer` is called nowhere under `src/vfs` but in a docstring's example (`destroy.py:13`). `destroy_expired` returns 0 when none is registered (`store.py:476-477`).
- **Only one call starts a pass.** `destroy` of the root's trash, once its retention has succeeded (`base.py:1648-1650`). A failure of the pass becomes one warning on the result (`base.py:1651-1655`).
- **A rebuild empties a mount's trash and reaches no kernel store.** `rebuild` is a method of a storage, with no file system in reach, and it runs the sliced retention pass (`src/vfs/storage/backends/database/backend.py:1489`, `:1531-1540`).
- **The store's ready-made destroyer removes dependents first.** `expiry_destroyer` deletes the rows of other tables that name an expired parent, then the parents that have none left (`destroy.py:54-91`).
- **A kernel store in memory is a private SQLite database.** It ends with the process and no other process sees it (`src/vfs/storage/protocol.py:956-959`). It warns once, at a write, when a mount beneath the root is a database (`store.py:130-134`, `:860-866`).
- **The production guide says not to put a database beneath a memory root** (`documentation/how-to/take-vfs-to-production.md:42-53`).
- **The constructor has no `log`, `log_text` or `log_lifetime`** (`base.py:347-363`).

## The problem

1. **Nothing removes a row.** At 150,000 calls a day the log gains about 55,000,000 rows a year, 60 to 150 GB with text (part 7, "Cost").
2. **The store's ready-made destroyer fits the log badly.** Measured below: it is the slowest of three shapes on both engines, it takes twice the chunks, and it removes every subject row of a day before it removes one call, so a reader in between sees calls with no subject.
3. **A host cannot keep no log.** Parts 5 to 7 turn the log on wherever the kernel store is durable.
4. **Two earlier decisions made a change lose its call's id where there is no log.** The action log's decision 17 has `current_call()` return nothing with the log off, and part 5's decision 16 has the wrapper do nothing where the store is not durable. A 10,000-file write made there could not be found by one id.

## Decisions

### 1. `log=False` keeps no log

`AsyncVirtualFileSystem` and `VirtualFileSystem` gain `log: bool = True`. With `log=False`:

- No row is written to `vfs_calls`, `vfs_call_subjects`, `vfs_call_writers` or `vfs_call_losses`.
- No kind is registered with the kernel store for the log, and no destroyer.
- The kernel store's engine is never opened on the log's account.
- `log_text` is ignored. `log_lifetime` is still checked, so a wrong value fails whether or not the log is on.
- Rows that an earlier run left are not removed by such a file system. One with the log on removes them, or the operator's own `DELETE`.

Reason: the log is on by default by the plan's ruling 15, and a host that turns it off is saying it will not pay for it. A `destroy` of the trash must not open a store that nothing else uses.

### 2. Every call has an id, log or no log

Ruled on 2026-12-12. The wrapper of part 5 gives every call an id and makes it the current call, whether or not a row will be written. So `current_call()` and `current_call_id()` answer inside every verb call, shell line and mount change. A version row, a trash history row and a rights history row carry `call_id` with the log off as they do with it on.

With the log off the wrapper does three things and no more: it reads the clock, makes the id from that time, and sets and resets the current call. It builds no row, reads no argument and takes no path. Measured with a stand-in: 3.4 µs a call.

What an id with no row means. With the log off, a `call_id` on a version row names no row of `vfs_calls`. The files one call changed are still found by that id; who called and what was asked are not. The reference page lists the three reasons an id can have no row: the log was off, the row was lost (part 6 says which window), or the row was older than the lifetime and has been removed.

This reverses one sentence of the action log's decision 17, "`current_call()` then returns `None`". Reason: the certain record must not depend on the cheap one. The plan's ruling that a version row names its call was made so that a 10,000-file write is found by one id, and that holds for a host that keeps no log.

A storage used with no file system has no wrapper and no call; its rows carry a null `call_id`, as part 5's decision 12 says.

### 3. The log is kept where the kernel store keeps its records, in memory too

Ruled on 2026-12-12. The log's four tables are the kernel store's, and they are made and written wherever the store is: in the root's database, or in the store's private SQLite database in memory when the root names none. A root in memory keeps its log in memory.

- **One path.** The wrapper, the row, the flush, the loss account and the removal are the same in memory as in a database. No code asks whether the store is durable.
- **Who can read it.** The process that wrote it, through the kernel store's own `query` (`store.py:231`). No SQL client can open a private database in memory, and no reader verb is added. The reference page says a log that is to be read with SQL needs a root on a database.
- **When it ends.** With the process. Nothing is written to disk.
- **The warning.** A root in memory with a database mounted beneath it gets the store's one warning, as today. Its words become "keeps its sessions, jobs and call log in memory". The warning is given at a write, and the first flush of a call's row is one (`store.py:658`), so it now comes at the first call. A file system wholly in memory gets no warning.
- **What it costs.** Measured: the first touch of a store in memory takes 9 ms, behind the first call and not in it. A flush of one call takes 2 ms. A call with no text takes 549 bytes, so 100,000 calls take 56 MB.
- **It grows until `destroy` is called.** Only decision 5's pass removes a row, and only one past its lifetime. A process on a memory root that makes 150,000 calls a day gains about 82 MB a day with no text, and more with it. The constructor's docstring says so and names the three ways out: a root on a database, `log=False`, or a short `log_lifetime` with `destroy` called on a schedule.

This reverses part 5's decision 16 and the action log's decision 18, under which a place that is not durable kept no log. It restores roadmap rule (iv), "a root without the `replay` trait logs in process only" (`context/standards/roadmap.md:304`). Reason: every file system then runs the same code, and a test or a demo exercises the log on every call it makes.

The suite pays for it. `tests/` holds 6,449 tests and constructs a file system in 974 places. Each file system that makes a call now opens its store. The estimate, not measured: 6,449 first touches at 9 ms is about a minute of processor time, spread over the suite's workers. The build measures the suite before and after and reports both figures. The suite keeps the default; a test is not given `log=False` to save time.

### 4. `log_lifetime`, a year by default

Both constructors gain `log_lifetime: timedelta | None = timedelta(days=365)`. The default is the constant `LOG_LIFETIME` in `src/vfs/call_log.py`.

- `None` keeps every row until the operator removes it. No destroyer is registered.
- A lifetime that is not above zero raises `ValueError` when the file system is made.
- It is a `timedelta`, not a count of days. This takes the action log's choice 8 as it was taken. Reason: a log in memory wants a lifetime of minutes or hours, a test wants seconds, and a production host wants ninety days or a year; one type says all of them.
- It is the process's value and is stored nowhere. Two processes on one database with different lifetimes each remove by their own, so the shorter one wins. The reference page says to give every process the same.

### 5. Only `destroy` of the root's trash removes a row

Ruled on 2026-12-12. A row past its lifetime is removed by the kernel store's destroy pass, and the pass is started only by the public `destroy` of the root's trash, once the mount's retention has succeeded (`base.py:1648-1650`). The log's writer writes and never removes.

- **Nothing is removed until a host calls it.** The production guide says to call `destroy()` once a day, as the system actor, beside the rebuild.
- **A rebuild removes nothing of the log.** A rebuild runs on a storage and has no kernel store in reach. It empties the mount's trash and the trash history; it does not touch a call's row.
- **The lifetime is a floor.** A row is kept at least `log_lifetime`, and then until the next pass. A host that must not keep a row longer than a period calls `destroy` at least that often.
- **A root that cannot destroy.** A root whose `deny_ops` masks `destroy` runs no pass. The reference page gives the four `DELETE` statements, in the order of decision 7.
- **A failure is a warning.** A pass that fails has kept every chunk it committed, the `destroy` answers with the trash's own outcome and one warning, and the next pass goes on (`base.py:1651-1655`, `destroy.py:118-131`).

This answers the plan's question for part 8: old rows are not removed by the trash's retention pass, though a rebuild now runs it. Reason for the ruling: one rule for every record of the kernel, and no row of any table is removed for good except by `destroy`. What it leaves: a host that never calls `destroy` has a log that grows without end. The guide and the constructor's docstring both say so.

What others do, read in clones refreshed on 2026-12-12. An operator's command: django-auditlog's `auditlogflush --before-date` (`django-auditlog/auditlog/management/commands/auditlogflush.py:25-54`), and Iceberg's snapshot expiry, with its removal of old metadata on commit off by default (`iceberg/docs/docs/configuration.md:89`, `:137`). The system's own timer: Nextcloud's activity app, once a day (`nextcloud-activity/lib/BackgroundJob/ExpireActivities.php:28-36`); Delta's writer, when it writes a checkpoint (`delta/spark/src/main/scala/org/apache/spark/sql/delta/MetadataCleanup.scala:67-80`); JuiceFS's clients, taking turns every five minutes (`juicefs/pkg/meta/base.go:1160-1180`). The ruling is the first kind.

### 6. A chunk removes the 5,000 oldest expired calls and their subjects, by key

The log registers a destroyer named `calls`. One call of it is one chunk, in the transaction the pass hands it:

1. It makes the floor id of the cutoff.
2. It reads the oldest standing call id below the floor. After the pass's first chunk the read starts past the place the previous committed chunk reached, which the pass keeps on the destroyer's own cursor. When the read past the place finds nothing, it reads once more from the start of the key, so a call flushed late with an older id is still removed. When no id is below the floor it removes nothing, and the pass moves on.
3. It reads the 5,000th call id from the oldest, below the floor, in key order.
4. It deletes the rows of `vfs_call_subjects` whose `call_id` is from the oldest id up to and including the 5,000th.
5. It deletes the rows of `vfs_calls` in the same range, answers how many calls went, and stages the 5,000th id as the place the next chunk starts past. The place holds only once the chunk commits; a chunk that is retried stages it again.

When fewer than 5,000 calls are below the floor, the range ends just below the floor instead, and the place is cleared, so the next chunk reads from the start. A chunk is four statements of at most four binds each, at any size. The first read binds the floor and the limit, and after the pass's first chunk the place; SQLite adds a zero offset. The second read binds the oldest id, the floor, the limit and the offset. Each delete binds its two ends. A chunk whose read past the place finds nothing sends a fifth statement, the read from the start, of at most three binds. The chunk that ends a pass sends that one read, or the two, and no delete.

- **Why the key can stand for the time.** A call's id is a ULID made from its `started_at` (part 5, decision 10), so ids sort by start and a call began before the cutoff exactly when its id is below the floor id. This part adds the requirement that the id is made from the stamped `started_at`, after the clamp of part 6's decision 7, and a test holds the two equal to the millisecond. Both engines compare the 16 bytes in order.
- **Why a call and its subjects go together.** A reader between two chunks never sees a call without its subjects, or a subject without its call. A flush writes both in one transaction (part 5, decision 13), and a chunk removes both in one.
- **Why the range starts at the oldest standing id.** With a range that has no lower end, Postgres plans by how much of the table its statistics say lies below the bound, and the statistics still count rows that earlier passes removed. Measured: with 40% of the table removed and the statistics not refreshed, the subject delete was planned as a scan of the whole table, 50 ms at 1,000,000 rows and growing with the table. From the oldest standing id it was an index scan of 3 ms. The lower end makes the plan independent of the statistics.
- **Why the read starts past the place the last chunk reached.** Rows a chunk removed stay in the index until the engine reclaims them, and on Postgres an older snapshot held open keeps them there. A read from the start walks every one of them in each chunk of a long pass. Measured on Postgres 16.15 after 200,000 calls were removed with an older snapshot held open: 76 buffers read from the place, 2,903 from the start.
- **Why not the store's ready-made destroyer.** Measured below. It is the slowest of the three, it counts subject rows against the chunk and so takes twice the chunks, and it removes a day's subjects before a day's calls.
- **Why not the time index.** Measured below: slower on both engines, and the oldest 5,000 are chosen twice, once for each delete. `ix_vfs_calls_started_at` stays, for a reader's query that names a time; the removal does not use it.

Measured at 1,000,000 standing calls, one subject a call, removing one day of 142,857:

| Shape | SQLite, a chunk | SQLite, the day | Postgres, a chunk | Postgres, the day | Chunks |
|---|---|---|---|---|---|
| The store's destroyer, dependents first | 114 ms | 6.6 s | 227 ms | 14.0 s | 58 |
| By time, through the time index | 88 ms | 2.5 s | 101 ms | 2.8 s | 29 |
| By key, as decided | 78 ms | 2.2 s | 49 ms | 1.4 s | 29 |

The chunk measured had three statements; the read of the oldest standing id was measured apart, as the range it gives the two deletes.

### 7. Writers and losses go after their calls

The log registers a second destroyer, named `call_writers`, after `calls`. A pass runs destroyers in the order registered, so a standing call always has its writer's rows. One call of it:

1. It deletes rows of `vfs_call_losses` whose `writer` is below the floor id and whose `last_started_at` is before the cutoff, with the store's `delete_where`, up to the chunk's limit (`store.py:353-375`).
2. It deletes rows of `vfs_call_writers` whose `writer` is below the floor id, whose `ended_at` is before the cutoff, or whose `written_at` is where it never ended, and which have no loss row left, oldest first, up to what is left of the limit.

A writer's id is a ULID made with its start (part 6, decision 2), so `writer` below the floor id reads only writers that started before the cutoff, through the key. Those are few: writers still running after a lifetime, and writers with a loss still inside it.

- **A writer still running is kept.** Every flush writes its `written_at` (part 6, decision 6), so it is not before the cutoff.
- **A writer that was idle for a lifetime and then writes again** has had its row removed. Its next flush writes the row whole, because part 6 writes absolute values.
- **A dead writer is forgotten a lifetime after its last write, and its doubt with it.** While its row stands, the reader's query answers "unknown" for the time after its last promise. Once the row is gone that time reads as other writers left it. By then every call that began before the cutoff is gone too. A writer whose flushes failed for long, and which then died, could have lost calls that began after the cutoff; the page names this as the one doubt a pass can remove.

### 8. A pass is bounded by its clock, and has no row cap

- **One reading of the clock.** A pass reads the store's time once (`destroy.py:120`). It removes what had expired when it began and does not chase what expires while it runs.
- **A chunk is one transaction.** A pass that is cancelled or fails has removed whole chunks. The store's own flush goes between two chunks (`store.py:478-484`), so a row written behind waits for a chunk and not for a pass.
- **No row cap.** This takes the action log's choice 11 as it was taken. Reason: a cap would be a ceiling on the calls a day that a daily pass keeps up with. A first pass after a year without one removes 55,000,000 calls in 11,000 chunks, about nine minutes on Postgres at the chunk measured, inside the `destroy` call that started it.
- **Two passes at once.** Measured on Postgres over one expired day: both ended, every expired call was removed, and neither failed. One removed 29 chunks and the other none. On SQLite the store takes the file's one writer before each chunk (`store.py:21`, `:243`), so two passes go in turn.

### 9. `log_lifetime` does not set a mount's `history_days`

Ruled on 2026-12-12. The call log's lifetime is the file system's, and the trash history's is each mount's own stored value (part 4, decision 9). Both are a year unless set. A file system given `log_lifetime` writes nothing to a mount.

Reason: a mount can be mounted by two file systems, and a rebuild runs on a mount with no file system in reach, so the mount's stored value is not rewritten from outside it. A host that shortens one sets the other with `set_history_days`, and the reference page and both docstrings say so. No warning is given when the two differ.

The rights history is kept for the life of the mount (part 3, decision 9), and no lifetime of this part touches it.

### 10. Where the code lives

- **`src/vfs/call_log.py`.** `LOG_LIFETIME`; the check of `log_lifetime`; the two destroyers and the floor id; and the choice, made once when the file system is built, to register the log's kinds and destroyers or none.
- **`src/vfs/call_ids.py`.** No change. With the log off the wrapper still sets the current call.
- **`src/vfs/base.py` and `src/vfs/sync.py`.** The `log` and `log_lifetime` arguments, beside part 7's `log_text`, and their docstring lines; the sentence in `destroy`'s docstring that names calls among the kernel's expired records.
- **`src/vfs/kernel_store/store.py`.** The words of the memory warning. Nothing else: the pass, `delete_where` and `register_destroyer` are used as they are.

## What waits behind a chunk

Costed by the lock rules of the reference deployment. A chunk deletes rows; it takes no table lock.

| Who | Postgres | SQLite |
|---|---|---|
| A reader of the log | Does not wait. Measured: one caller's day read in 21 ms beside an open chunk. | Does not wait. Measured: 11 ms beside an open chunk. |
| A reader or a writer of a mount on another database | Does not wait. | Does not wait. |
| The log's own flush | Does not wait. Measured: a flush of 1,024 calls returned in 62 ms beside an open chunk. | Waits for the chunk, 40 to 80 ms measured, never for the pass. |
| A write to a mount in the same SQLite file | Not this engine. | Waits for the chunk, as it waits for any record of the kernel. |
| A call's caller | Never. A call puts its row and returns (part 5, decision 15). | Never. |

A reader beside an open chunk still sees the rows the chunk is removing, until it commits.

## Cost

| What | Multiplier | Cost |
|---|---|---|
| A call with the log on | per verb call, 150,000 a day | No change by this part. |
| A call with the log off | per verb call | 3.4 µs: the clock, the id, the current call set and reset. No statement. |
| A day's removal | per day, in one `destroy` | 150,000 calls in 30 chunks: about 1.5 s on Postgres and 2.3 s on SQLite, by the chunk measured at 1,000,000 standing. |
| A chunk | per 5,000 calls | Four statements, at most four binds each; a fifth read of at most three binds when the read past the place finds nothing. 49 ms on Postgres, 78 ms on SQLite, measured with the three-statement form. |
| A pass that finds nothing | per `destroy` | The reads of step 2 and no delete. Measured with the three-statement form: 2 ms on SQLite, 10 ms on Postgres. |
| The standing log | corpus | About a lifetime of rows, plus what arrived since the last pass. Removed rows give their space back to the table, not to the disk. |
| A log in memory | per call | 549 bytes with no text, kept until a pass removes it or the process ends. |

## Left as it is

- **The destroy pass.** Its order, its chunk of 5,000, its one clock and its warning are the store's and are not changed.
- **`ix_vfs_calls_started_at`.** Kept for a reader's query by time.
- **The mount's retention pass.** It gains nothing from this part.
- **Part 7's text.** `log_text=False` leaves the text out of a row whose lifetime this part sets.

## Tests

In `tests/test_call_log_lifetime.py`, on SQLite and on each server engine unless named, with the store's clock stepped and never read:

- `::test_log_false_writes_no_row_and_opens_no_store`: after a read, a write and a `cli` line, the store's engine was never made and the four tables hold nothing.
- `::test_log_false_still_names_the_call_on_every_change`: a write's version rows, a delete's trash history row and a grant's rights history row carry one non-null `call_id` for each call, and a 100-entry write's version rows carry the same one.
- `::test_log_false_ignores_log_text_and_still_checks_the_lifetime`.
- `::test_a_root_in_memory_keeps_its_log_in_memory`: the store's `query` reads one row for each call made.
- `::test_a_database_beneath_a_memory_root_is_warned_of_once_at_the_first_call`: one record under `vfs.kernel_store`, naming the call log.
- `::test_a_lifetime_not_above_zero_is_refused`, and `::test_no_lifetime_registers_no_destroyer`.
- `::test_a_calls_id_holds_its_started_at_to_the_millisecond`: for calls made under a clock stepped backwards, the id's time equals the row's `started_at`.
- `::test_destroy_of_the_roots_trash_removes_calls_past_the_lifetime_with_their_subjects`, and `::test_a_call_inside_the_lifetime_is_kept`.
- `::test_a_chunk_is_four_statements_and_removes_at_most_its_limit`: statements and binds counted on the engine, with 12,000 expired calls and three subjects on some.
- `::test_no_subject_row_stands_without_its_call_between_two_chunks`: read after each chunk.
- `::test_a_pass_removes_what_had_expired_when_it_began`: a call that expires while the pass runs is kept.
- `::test_losses_and_writers_go_after_their_calls`, `::test_a_writer_still_writing_is_kept_past_the_lifetime`, and `::test_a_writer_removed_while_idle_writes_its_row_again`.
- `::test_a_rebuild_removes_no_call`, `::test_a_destroy_beneath_the_trash_head_removes_no_call`, and `::test_a_root_that_masks_destroy_removes_no_call`.
- `::test_a_failed_pass_keeps_its_chunks_and_warns`: a fault at the third chunk leaves two chunks removed and one warning on the result.
- `::test_a_read_and_a_flush_return_while_a_chunk_is_open`, on each server engine: a chunk's transaction is held open at a seam, and a read of the log and a flush both return.
- `::test_log_lifetime_writes_nothing_to_a_mount`: `history_days` reads as it was seeded.

In `tests/kernel_store/test_store.py`: `::test_the_memory_warning_names_the_call_log`.

## Scope

In: the two constructor arguments; the id of a call with the log off; the log in memory and the warning's words; the two destroyers; the docstrings and the guide's lines.

Out:

- **A reader verb for a log in memory.** None is added. The plan's ruling keeps the log read with SQL.
- **Removal by the log's own writer, on a timer.** Ruled out on 2026-12-12.
- **A stored lifetime, one for every process of a database.** Not made; decision 4 says why two processes may differ.
- **Partitions, or a table for each month.** Not made. A chunked delete by key is bounded on both engines.
- **The reference page.** Part 9, with what this part says the page must hold.

## What the docs must say

- **The constructors' docstrings.** What `log`, `log_text` and `log_lifetime` do; that only `destroy` of the root's trash removes a row, so the lifetime is a floor; that a root in memory keeps its log in memory, that it grows until `destroy` is called, and the three ways out; that `log_lifetime` does not change a mount's `history_days`.
- **`destroy`'s docstring.** Calls past `log_lifetime` are among the kernel's expired records it removes.
- **The production guide.** Call `destroy()` once a day as the system actor, beside the rebuild. Set `log_lifetime` and each mount's `history_days` together. A log that is read with SQL needs a root on a database.
- **The reference page, in part 9.** The three reasons an id has no row. The four `DELETE` statements for a root that masks `destroy`. That two processes with different lifetimes remove by the shorter. That a dead writer is forgotten a lifetime after its last write. That Postgres's autovacuum gives the removed space back to the table.

## Earlier decisions this reverses

- **Part 5's decision 16**, "where there is no durable kernel store, there is no log". The log follows the store, in memory too (decision 3). Part 5 is corrected in place.
- **The action log's decision 18** and its choice 7, a place that is not durable keeps no log. Reversed by the same ruling. The store's warning stays private; its words change.
- **One sentence of the action log's decision 17**, that `current_call()` returns nothing with the log off (decision 2).
- **The action log's decision 19, in two places.** The removal goes by key and not by `started_at`, and it does not use the store's `delete_where` for calls; and the subject rows, which that spec did not have, go in the call's own chunk.

## Not checked

- No test of the tree was run; nothing under `src/` or `tests/` was changed.
- The probes use stand-in tables with part 5's columns, not the tables of the tree, which are not built.
- The chunk was timed at 1,000,000 standing calls and not at 55,000,000. The plan is by key, so the chunk reads the same number of index entries at any size; the depth of the index and the cache were not measured there.
- The four-statement chunk was not timed whole: the range from the oldest standing id was planned and run on Postgres apart from the pass.
- The suite's added time under decision 3 is an estimate from one measured first touch.
- A deadlock between two passes was not seen in one run; that is not proof there is none. One would fail a chunk, which the next pass removes.
- Postgres versions other than 16 were not run.
- The figures for a call's id with the log off are of a stand-in, not of the wrapper.

Every figure is in [the probes' output](probes/part_8_output.md), from [the removal probe](probes/part_8_what_removing_a_days_expired_calls_costs.py), [the plan probe](probes/part_8_which_plan_postgres_picks_when_its_statistics_are_stale.py) and [the memory probe](probes/part_8_what_a_log_in_memory_costs.py).

## One line

A call's row lives at least `log_lifetime` and goes at the next `destroy` of the root's trash, 5,000 calls a transaction by key; `log=False` writes no row but every call still has an id; and the log is kept wherever the kernel store is, in memory too.
