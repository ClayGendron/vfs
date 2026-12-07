# A log written behind by many processes shows a reader what it lost through a row for each writer and a row for each loss, not through a column on every call

Decision 16 of [the spec](../spec.md), ruled on 2026-12-05, requires that a loss of rows from `vfs_calls` be recorded where a reader of the table can see it, and leaves the form of that record open. This memo studies how four systems that keep a lossy record tell their reader what was lost, and costs the forms that prior art implies against the reference deployment of [AGENTS.md](../../../AGENTS.md). It was done in one session on 2026-12-05. Four local clones were read, five public pages were read, and one probe was run on SQLite. No Postgres server was reached. The probe script and its output sit in the session's scratch directory and are not part of the repository; every figure it printed is quoted in section 6.

Labels: READ means read in code or documentation cited by path or URL. RUN means a command ran on this machine (an Apple M1 Pro, 10 cores, macOS) and the claim reports its output. INFERRED means reasoning from the two.

## Sources

- `apiserver`, the Kubernetes API server, commit `ceb5715` (2026-11-25), Apache-2.0 (`LICENSE`). Already at its upstream default branch `origin/master` when studied.
- `good_job`, commit `3985a92` (2026-12-02), MIT (`LICENSE.txt`). Upstream default `origin/main`.
- `postgres`, commit `a775ff711a` (2026-12-04), the PostgreSQL licence (`COPYRIGHT`). Upstream default `origin/master`.
- `linux`, commit `faeab1661` (2026-04-18), GPL-2.0 (`COPYING`), studied only. It was not refreshed: `git status` reports it dirty (modified files under `include/uapi/linux/netfilter/`, the pattern of header names that differ only in case on a case-insensitive file system). The audit code cited may differ from upstream today.
- RFC 5424, section 7.3: https://www.rfc-editor.org/rfc/rfc5424#section-7.3, read 2026-12-05.
- systemd, `systemd.journal-fields(7)`: https://www.freedesktop.org/software/systemd/man/latest/systemd.journal-fields.html, and `sd_journal_get_seqnum(3)`: https://www.freedesktop.org/software/systemd/man/latest/sd_journal_get_seqnum.html, read 2026-12-05.
- AWS CloudTrail, log file integrity validation: https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html, read 2026-12-05.
- vfs at the work branch's head, `b90a6c25`: `src/vfs/kernel_store/behind.py`, `src/vfs/kernel_store/store.py`, `src/vfs/models/kernel_rows.py`.

## The answer

Prior art splits into three ways of telling a reader about loss. A counter of what was dropped (Linux audit's `lost`, Kubernetes' `apiserver_audit_error_total`, `pg_stat_statements_info.dealloc`) is cheap and says how much, but not when, and dies with its process. A sequence number on every record (RFC 5424's `sequenceId`, journald's `__SEQNUM` with `__SEQNUM_ID`) lets a reader find a hole between two records, but cannot see records lost after the last one that arrived: a crash's tail. A record of each producer's life (GoodJob's `good_job_processes`, auditd's `DAEMON_START` and `DAEMON_END`) is what makes a dead producer visible, by its missing clean end. No system studied makes a crash's loss countable without a synchronous write, and vfs may not add one. The recommended form for vfs is two small kernel tables written in the flush's own transaction and never from the droppable buffer: one row for each writer (each kernel store's buffer), upserted as it flushes, carrying how far its record is complete and whether it closed cleanly; and one row for each loss episode, carrying the writer, the reason, the count and the range of `started_at` of the rows lost. `vfs_calls` gains no column. A reader asks one `UNION ALL` of two indexed lookups whether a window is complete. INFERRED, from sections 1 to 6.

## 1. Kubernetes API server: a per-process counter beside the stream, and nothing in the stream

- **What is recorded about loss.** The buffered audit backend puts each event on a Go channel without blocking. When the channel is full, the event and every later event of the same call are refused, and `HandlePluginError` is called with them (`plugin/pkg/audit/buffered/buffered.go:272-284`, `:263-269`). That function adds the number of events to the counter `apiserver_audit_error_total`, labelled by plugin, and writes every impacted event to the process's error log (`pkg/audit/metrics.go:49-58`, `:100-111`). The webhook and file backends call the same function when a send or a write fails (`plugin/pkg/audit/webhook/webhook.go:117-122`, `plugin/pkg/audit/log/backend.go:78`, `:83`, `:88`). A second counter, `apiserver_audit_event_total`, counts every event generated (`metrics.go:42-48`). READ.
- **Which end is dropped.** The newest: a full channel refuses the incoming event (`buffered.go:278-282`). vfs drops the oldest (`src/vfs/kernel_store/behind.py:182-185`). READ.
- **Where a reader sees it.** Only in the metrics endpoint and the process's own log. The audit stream itself holds no marker of a gap. Each event has an `AuditID`, a UID per request (`pkg/apis/audit/types.go:86`), and no sequence number and no field naming the API server that produced it. READ.
- **The producer.** Identified only outside the record: a metric is scraped from one process, so the scraper's target names it. INFERRED; the code names no instance.
- **A producer that dies.** Its counters are in memory and vanish; nothing in the audit stream says the process ended. INFERRED from the counters being process globals (`metrics.go:41-78`).
- **Cost per record.** One counter increment per event generated; one more per event lost. READ.
- **The alternative it offers.** A blocking mode makes the request wait for its event, and a strict blocking mode refuses the request when the event at its start cannot be stored (`pkg/server/options/audit.go:82-89`, `:397-405`; `pkg/endpoints/filters/audit.go:61-64`, counted in `apiserver_audit_requests_rejected_total`, `metrics.go:69-77`). The webhook defaults to the batch mode with a 10,000-event buffer, the file backend to the blocking mode (`options/audit.go:49-54`, `:148-165`). vfs ruled out the blocking side in decision 3. READ.

## 2. GoodJob: one row for each process, refreshed, and a dead one told by age or by a lost lock

- **The record of a producer.** Each worker process writes one row to `good_job_processes`: a UUID made once per process (`lib/good_job/capsule_tracker.rb:33`), timestamps, and a JSON `state` holding the host name, the pid, memory, the scheduler statistics and the totals of executions that succeeded and failed (`app/models/good_job/process.rb:114-131`; the table, `lib/generators/good_job/templates/install/migrations/create_good_jobs.rb.erb:69-73`). The row is made lazily, the first time the process needs it (`capsule_tracker.rb:44-56`). READ.
- **How it is refreshed.** A scheduled task refreshes the row every 30 seconds plus up to 10% jitter (`process.rb:12`, `capsule_tracker.rb:176-182`, `:184-200`). A refresh that finds its row deleted makes it again (`process.rb:133-143`). A forked child notices that its pid changed and takes a new identity (`capsule_tracker.rb:69`, `:226-228`). READ.
- **How a dead process is told from a live one.** Two ways. A row whose `updated_at` is older than five minutes is expired (`process.rb:14`, `:163-165`). On Postgres a process may also hold a session advisory lock keyed by its row; the server releases it when the connection dies, and a join to `pg_locks` finds rows whose lock is gone (`process.rb:57-71`; `app/models/concerns/good_job/advisory_lockable.rb:271-279`, `:296`). READ.
- **What happens at the end.** A clean stop deletes the row (`capsule_tracker.rb:131-137`). A dead process's row is deleted by `cleanup`, which any live process runs, after its jobs are released (`process.rb:74-80`). So the table shows who is alive now and keeps no history. READ.
- **Cost.** One row per live process, one `UPDATE` per process every 30 seconds, never per job. READ, from the interval.
- **What transfers to vfs and what does not.** A row per producer with its own id, its host and pid, and a moment it was last heard from, transfers. A timer does not: the kernel store has no timer and the lint refuses a second clock in it (spec, "What the code does today"), so a vfs writer can refresh its row only when it flushes. The advisory lock does not: SQLite has none, and holding one costs a connection per process. Deleting the row at a clean stop does not: a reader asking about last month needs the row of a writer that stopped last month. INFERRED.

## 3. PostgreSQL: a counter of evictions with the moment it began counting, and a crash shown as a reset

- **`pg_stat_statements_info`.** The bounded store of statement statistics keeps two global values: `dealloc`, the number of times entries were evicted, and `stats_reset`, when the counting began (`contrib/pg_stat_statements/pg_stat_statements.c:220-224`). Each eviction removes the least-used 5%, at least ten entries, and adds one to `dealloc` (`:2236-2249`). So `dealloc` counts episodes, not entries lost. The view is readable by every role (`pg_stat_statements--1.8--1.9.sql:6-18`), and the documentation defines `dealloc` as the number of times entries "were deallocated because more distinct statements than `pg_stat_statements.max` were observed" (`doc/src/sgml/pgstatstatements.sgml:794-801`). Each entry also carries `stats_since`, when it was made (`pg_stat_statements.c:240`). READ.
- **A crash.** The statistics are written to a file only at a clean shutdown; a crash skips the write (`pg_stat_statements.c:752-763`). At the next start the store begins empty with `stats_reset` set to the start time (`:577-578`). The cumulative statistics system does the same for every statistic: after a crash, recovery calls `pgstat_discard_stats`, which removes the saved file and sets every fixed statistic's reset time to now (`src/backend/access/transam/xlog.c:6393-6396`; `src/backend/utils/activity/pgstat.c:12-16`, `:553-595`, `:2247-2266`). A reader learns of the crash only by a reset time later than expected. READ.
- **The producer.** One server; there is no second producer to tell apart. READ.
- **Cost.** One increment per eviction episode; nothing per statement. READ.
- **What transfers.** A count by episode, not by entry, when the entries are cheap to lose; and an epoch, a moment from which the counts are valid, so that a reader knows the counters began again. In vfs a writer's id with its `started_at` is that epoch. INFERRED.

## 4. Linux audit: a lost counter outside the stream, a serial that is not a gap detector, and lifecycle records inside it

- **The counter.** `audit_lost` counts every record lost, for five named reasons: allocation failures, the rate limit and the backlog limit (`kernel/audit.c:140-147`). `audit_log_lost` always increments it, and at most once a second prints a warning with the count to the kernel log (`:385-421`). User space reads it in the status reply, field `lost` (`:1279-1289`; `include/uapi/linux/audit.h:479`). A privileged caller may reset it to zero, and the kernel then writes a configuration-change record into the audit stream with the old value (`audit.c:1390-1394`). READ.
- **The backlog.** The queue to the audit daemon is bounded by `audit_backlog_limit`, 64 by default (`audit.c:131`). Past it a caller waits up to a set time, then the record is lost (`:1931-1955`). Records that cannot be sent to the daemon go to a retry queue or a hold queue, each bounded by the same limit, and past that are printed to the kernel log as a last effort and lost (`:633-675`). READ.
- **The serial.** Every record carries a timestamp and a serial from one global counter (`audit.c:1877-1881`). Its comment states its purpose: to let user space join the pieces of one record (`:1861-1876`). A record refused by the backlog is refused before its serial is taken (`:1931-1955` precede `:1965`), and a system call's serial is taken once for all its records (`kernel/auditsc.c:2470-2471`). So a gap in serials is not a reliable sign of loss, and the commonest loss leaves no gap. READ for the order; INFERRED for the consequence.
- **The producer's life.** The audit daemon writes `DAEMON_START`, `DAEMON_END` ("normal stop") and `DAEMON_ABORT` ("error stop") records (`include/uapi/linux/audit.h:82-84`). A start with no end before it is how a reader sees that the daemon died. READ for the types; the reading of a start with no end is INFERRED.
- **Cost.** One atomic increment per record lost. READ.

## 5. Other systems with many producers

- **RFC 5424.** The `meta` structured data element's `sequenceId` "tracks the sequence in which the originator submits messages", starts at 1 when the syslog function starts, and wraps from 2147483647 to 1. The RFC does not itself say that a receiver uses it to find lost messages. A restart resets it to 1 with nothing naming the new epoch. READ.
- **journald.** Each entry has `__SEQNUM` and `__SEQNUM_ID`. The id is random, made once when a journal instance starts, and every file of that instance carries it, so two instances' numbers never mix. The manual says sequence numbers "may be used to order entries" and "to detect lost entries". READ. This is the per-producer sequence in its cleanest form: an epoch id plus a counter. Like every sequence, it cannot show entries lost after the last one written. INFERRED.
- **CloudTrail.** Every hour CloudTrail delivers a digest that names the log files delivered in that hour with a hash of each, and a digest is delivered even for an hour with no activity. Validation can "assert positively that no log files were delivered" in a period, and that none was deleted or changed. READ. This is a summary record per producer per interval, the shape that lets a reader prove a window complete rather than merely fail to find a hole. INFERRED.

## 6. What vfs has, and what the probe measured

- **The writer.** One `BehindWriter` per kernel store, so one buffer per file system, not per process (`src/vfs/kernel_store/store.py:182-187`). A process with two file systems on one root is two writers. It counts every drop in one integer, `dropped`, for every reason: the bound (`behind.py:172-190`), a flush that can never land (`:494-505`), and close (`:529-541`). Kinds flush together in one transaction of the store's (`store.py:651-656`), and a kind that can never land is retried alone under a savepoint so the others land (`:668-691`). A keyed kind's waiting row is replaced in place by a later row of the same key (`behind.py:291-297`). READ.
- **What a drop knows.** A dropped row is a whole row dictionary, so its `started_at` is in hand at the moment it is dropped. READ (`behind.py:183`, `:529-536`, `:501`).
- **What vfs cannot do.** The writer has no timer: it flushes when rows wait and sleeps otherwise (`behind.py:11-13`, `:419-436`). A row put in the buffer can itself be dropped by the bound. So a record of loss put through `put_behind` could be dropped by the very overflow it reports. READ for the mechanism; INFERRED for the consequence.
- **The probe.** SQLite 3.50.4 under Python 3.13.11, a stand-in `vfs_calls` of 12 columns with the time index, one day of 152,000 calls from 8 writers. One writer lost 500 calls at 10:00, a second lost 2,000 at 14:00, and a third lost its last 40 calls in a crash at about 16:00 and wrote nothing after. 143,127 rows were stored. RUN.
- **A sequence on every row.** Adding `writer` (26 characters) and `writer_seq` (an integer) cost 32.6 bytes a row. An index on the two cost 38.1 bytes a row more. A gap query using `LAG` over one day, through the time index alone, found 2 gaps and 2,500 missing rows in 139.1 ms; its plan sorted the day's rows in a temporary B-tree. It did not find the crash's 40 rows. RUN.
- **A writer table and a loss table.** The same day, with one row for each writer and one row for each loss episode, answered the window 09:00 to 12:00 with the one episode inside it, the whole day with both episodes and the crashed writer's "unknown after 15:56:58", and 03:00 to 04:00 with nothing, each in under 0.1 ms. The count shown beside the crashed writer was the probe's own invented value and measures nothing. RUN.

## 7. The design space

Each option below is costed at the reference deployment: about 150,000 calls a day, at most one flush per call and so at most about 150,000 flushes a day, 20 a second at peak, and 55 to 73 million call rows standing at a year (spec, Cost). "N writers" means N kernel stores, in any number of processes, on one database. INFERRED throughout, from sections 1 to 6, except where a figure is marked RUN.

### Option A: marker rows in `vfs_calls`

- **Form.** A loss is a row of `vfs_calls` with a reserved `verb` or `status`, its count in `rows` and its range in `started_at`.
- **The reader's SQL.** `SELECT * FROM vfs_calls WHERE status = 'lost' AND started_at < :b …`, and every other query adds `AND status <> 'lost'`.
- **Cost.** Nothing per call; one row per episode.
- **N writers, both engines.** No contention: each writer writes its own markers.
- **A crash.** Not shown: a dead writer writes no marker. Like Kubernetes' stream, the table says nothing of a producer's death.
- **What it cannot show.** A crash, a writer that never reached the database, and how far each writer's record is complete. It also breaks decision 2's "one row for each call", gives `rows` and `started_at` a second meaning in a table whose meanings decision 20 freezes, and makes every count by verb or actor wrong unless the reader remembers the filter.

### Option B: a writer id and a sequence number on every row

- **Form.** Two columns, `writer` and `writer_seq`, the journald shape. The sequence is taken when the row is put, so a row dropped by the bound or by a failed flush leaves a hole.
- **The reader's SQL.** The `LAG` query of section 6, per writer within the window.
- **Cost.** One integer increment per call. 32.6 bytes a row (RUN), about 1.8 to 2.4 GB at a year. 139 ms per day queried on SQLite with no further index (RUN); with an index on `(writer, writer_seq)` another 38.1 bytes a row (RUN), about 2.1 to 2.8 GB more, and a third index paid 150,000 times a day, against decision 15's two.
- **N writers, both engines.** No contention; each writer numbers its own rows.
- **A crash.** Not shown: the lost tail has no later row to make a hole (RUN, the 40 rows). A writer that lost everything since its start leaves no row at all.
- **What it cannot show.** A tail loss of any kind, which is exactly the crash and the close cut short. The destroy pass removes the oldest rows, so a query that reaches past the lifetime finds false holes at the edge. Holes show that rows are missing but not their `started_at`, only the times of their neighbours.

### Option C: one row for each writer, upserted at its flushes

- **Form.** A table with one row per kernel store's life: an id made when the store is built and made again after a fork (GoodJob's rule), the host, the pid, the place's label, the vfs version, `started_at`, `complete_through`, `ended_at`, and cumulative counts put, written and dropped. The row is upserted inside the flush's own transaction, as one more single-row statement; it is never put in the buffer. `ended_at` is set only by a flush at close that leaves the buffer empty.
- **`complete_through`.** The earliest `started_at` among the calls that have not yet been written: rows still waiting and calls still running, or the flush's time when there are none. Every call of this writer that began before it is in the table or counted as dropped. A call still running counts, because a ten-minute batch that began before the last flush is lost in a crash too.
- **The reader's SQL.** `SELECT * FROM vfs_call_writers WHERE started_at < :b AND ended_at IS NULL AND complete_through < :b`: the writers whose record is not known to be complete through the end of the window.
- **Cost.** Nothing per call in the call. One single-row upsert per flush, at most 150,000 a day, inside a transaction the flush opens anyway. Each writer updates only its own row, so there is no hot row shared by processes. On Postgres an update that changes no indexed column can be a heap-only tuple (`src/backend/access/heap/README.HOT:6-9`, `:113`), not measured here. The statement count can be cut by writing the row only when its last write is older than a few seconds by the store's clock, or when a loss or a close is pending; a later write is conservative, since it can only make `complete_through` older than the truth. Rows standing: one per writer's life.
- **N writers, both engines.** On SQLite the upsert rides the flush's `BEGIN IMMEDIATE`, so it takes no lock the flush does not. On Postgres it takes a row lock on its own row only. A reader waits on neither.
- **A crash.** Shown: `ended_at` is null and `complete_through` stops. The reader learns "this writer's record is unknown after T", and the count waiting at the last flush is a lower bound of what was lost.
- **What it cannot show.** An idle live writer and a dead one look alike until the live one next flushes or closes; without a timer that cannot be told apart, and it does not matter for completeness, since an idle writer has nothing waiting. A writer that never once reached the database leaves no row. Alone, cumulative counts do not say when within a long life the drops happened.

### Option D: one row for each loss episode

- **Form.** A table with one row per episode: the writer's id, a number, the reason (`bound`, `never_lands`, `close`), the count, the first and last `started_at` of the rows lost, and when it was recorded. The writer keeps the open episode's tally in memory outside the buffer, a constant few values per reason, and the next flush that lands writes it in its own transaction. An episode closes when the buffer next empties, the moment decision 16's `INFO` record names.
- **The reader's SQL.** `SELECT * FROM vfs_call_losses WHERE last_started_at >= :a AND first_started_at < :b`.
- **Cost.** Nothing per call. Two comparisons and an increment per row dropped. Nothing per flush unless an episode is pending. Rows standing: one per episode, a handful a year in a healthy deployment, and at the very worst one per flush.
- **N writers, both engines.** Each writer inserts its own episodes; no contention.
- **A crash.** Not shown, and an episode not yet written dies with the process. It answers "what was lost, from whom, roughly when" exactly for every loss the writer lived to report.
- **What it cannot show.** A crash, and the open episode of a store that never comes back before its process ends.

### Option E: a counter shared by every writer

The literal form of `pg_stat_statements_info`: one row holding `dropped` and `since`. With N writers every flush that dropped anything updates one row, a serialization point on Postgres and a lost-update hazard on both engines without a row lock. It holds no time and no writer. Rejected.

### Option F: a summary per writer per interval

The CloudTrail form: each writer writes, per interval, how many calls it put, and a reader compares that with the rows stored. A comparison needs the writer on every call row, so it carries option B's cost, and an interval needs a clock-driven cadence the store does not have. Options C and D give the same answer without the per-row column. Not taken.

## 8. Recommendation

Options C and D together, as two kernel tables, with no new column on `vfs_calls`. INFERRED.

- **Why two tables.** C is the only form that shows a crash, and D is the only one that places a loss in time without a per-row column. Together they answer the reader's question in one query, and neither costs a call anything. The reader's query is:

```sql
SELECT 'lost' AS state, writer, first_started_at AS since, last_started_at AS until, rows
  FROM vfs_call_losses
 WHERE last_started_at >= :a AND first_started_at < :b
UNION ALL
SELECT 'unknown after', writer, complete_through, NULL, NULL
  FROM vfs_call_writers
 WHERE started_at < :b AND ended_at IS NULL AND complete_through < :b;
```

- **What an empty answer means.** Every writer that lived during the window either closed cleanly or wrote everything begun before the window ended, and none reported a loss inside it. A window that ends a few seconds ago always names the live writers as "unknown after": that is the truth about rows still in memory.
- **Why not in the buffer.** A loss record put through `put_behind` can be dropped by the overflow it reports. Both rows are written by the store's flush itself, in its own transaction, as Linux keeps `lost` outside the queue it counts.
- **Why not a sequence column.** It costs 1.8 to 2.4 GB a year and a third index to find, and it misses the one loss a writer can never report, its own crash (RUN). It can be added later: decision 20 lets columns be added.
- **Why a row per writer and not per process.** The buffer, the drops and the flush are per kernel store. Host and pid on the row name the process.
- **The rows are kept as long as the calls.** A writer's row and its episodes leave with the same lifetime: an episode when its `last_started_at` has expired, a writer when its `ended_at`, or its `complete_through` if it never ended, has. A row is never deleted at a clean close, unlike GoodJob's, because a reader of last month needs it.
- **A wider name may be right.** Every kind written behind may be dropped (the kernel store's decision 14), not only calls. A `kind` column on the loss table, and names under the existing prefix `vfs_kernel_` (`src/vfs/models/kernel_rows.py:30`), would serve the sessions' and jobs' rows written behind too. The spec decides the names.

What would change this recommendation:

- **A file system built for each request.** If deployments build a new file system per request, writers are as many as calls, and the writer table grows as fast as `vfs_calls`. Then the writer's identity should be per process, or option B becomes the cheaper form. How deployments build file systems was not checked.
- **A demand to prove a particular call missing.** Only a per-row sequence shows a hole between two named rows. If the reader must point at the gap between two calls, option B is added beside C.
- **A measured cost on Postgres.** If the writer row's update per flush bloats or contends on Postgres, it is written at most every few seconds by the store's clock, as section 7 describes.
- **A ruling that a crash's loss be counted.** No studied system does that without a synchronous write before the work, which decision 3 forbids. Such a ruling would reopen decision 3, not this choice.

## 9. Not verified

- **Postgres.** No server was reached. The upsert's cost, heap-only updates of the writer row, and the reader's plan on Postgres are unmeasured.
- **The probe's stand-in.** Twelve columns of made-up values, not the spec's 26; SQLite 3.50.4, not the 3.53.1 of the spec's probes. Bytes a row will differ with real values. The writer and loss rows were written by the probe, not by a writer.
- **The `complete_through` rule.** That the call log can tell the store the earliest `started_at` of calls still running needs a set of open calls in `src/vfs/call_log.py`, which is not built. Its cost was not measured.
- **The linux clone.** Not refreshed; the cited lines are of a checkout from 2026-04-18.
- **Kubernetes' producer identity.** That a metric's producer is named only by the scraper's target is inferred from the code naming none, not read in documentation.
- **The spec's later rulings.** While this memo was written, choice 3 of the spec was ruled so that a row keeps its call's arguments, a line's text and an error's message. Rows grow wider, so option B's 32.6 bytes is a smaller share of a row, and a full buffer holds more memory, which may make drops more frequent. Neither changes which form shows a crash; the byte figures above are for the narrow stand-in.
- **journald's own loss records.** journald is believed to write a record when it suppresses messages; this was not read and is not relied on.

## What this memo does not settle

- **How deployments build file systems.** The experiment: read the production guide's and the examples' construction pattern, and count writers per process in the reference deployment's shape; it decides between a writer per store and one per process.
- **The writer row on Postgres.** The experiment: a Postgres 15 and a 19 server, 20 flushes a second for an hour each with the writer upsert and without, counting dead tuples, heap-only updates and statements; it decides whether the row is written at every flush or throttled by the store's clock.
- **Names and the `kind` column.** A choice for the spec: `vfs_call_writers` and `vfs_call_losses`, or kernel-wide tables under `vfs_kernel_` with a `kind`.

## One line

Counters say how much was lost but not when, a sequence on every row misses a crash's tail for about 2 GB a year, and a producer's own row is what shows its death; so vfs should record losses as one row for each writer, upserted in its flushes with how far its record is complete and whether it closed, and one row for each loss episode with its writer, reason, count and time range, both written by the flush itself and never from the droppable buffer, and add nothing to `vfs_calls`.
