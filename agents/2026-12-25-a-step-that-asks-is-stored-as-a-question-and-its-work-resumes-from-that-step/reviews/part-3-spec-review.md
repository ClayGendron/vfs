# Spec review: a job is a record in the root's database that one caller at a time may claim

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 3](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) whole, as an uncommitted draft over `0b0dbfda` whose SHA-256 begins `c2bbb5c8079e`, with [the plan](../plan.md) whole, [part 2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) at decisions 2, 3, 4, 6, 8, 13 and 19, [part 7](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md) where it speaks of what is stored, [the job source](../../2026-11-22-a-job-is-interrupted-and-resumed/spec.md) at decisions 4 to 7, 21, 23, 24, 26, 35 and 36, [the door spec](../../2026-11-25-a-bare-authority-constructor-is-closed-by-a-door-token/spec.md) at decisions 11 and 12, the prototype and the four saved outputs. No summary of the spec, no account of how it was written and no expected verdict was given. Two of the spec's probes, rivals and lists, were run again, and each showed what its saved output says; the count let through by the joined statement was 11 of 12 this time. Four throwaway probes were run, three of them on the spec's prototype and on both engines: what waits for a stop's lock on a session's row (Postgres 16 alone), the read of the orphaned pages over 20,000 jobs and 10,000 named pages, a finish made after the lapse, and the same call made while a job claimed near its lapse is still at work. The box was 45 minutes, and every step was reached. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **The hold of the session's row is enough, against each way a turn or a session ends.**
   - *A rewind* holds the row `FOR UPDATE` before it reads the cut (READ, `src/vfs/kernel_store/rewinds.py:101-103`). A stop that waits for it reads the turn afterwards and finds none (EXECUTED, lists, again). A stop that came first makes the rewind wait, and the cancel then sees its job. A turn's number is never given twice, since a rewind does not lower `turn_counter`, so number and life name one turn and the turn's id need not be compared (READ, `src/vfs/kernel_store/turns.py:127`, `:281`).
   - *The close of a removal*, which sets `removed_at` alone, did not wait for a held `FOR KEY SHARE`. The update that sets `id` to null did (EXECUTED, on the real `vfs_sessions` table). The second follows from the unique constraint on the owner id and the id, which has no predicate (READ, `src/vfs/models/kernel_rows.py:277`). So the paragraph at the end of decision 13 is right, and its INFERRED may become EXECUTED.
   - *The expiry pass and a removal left half done* both free the name through `_free`, by the same update (READ, `src/vfs/kernel_store/sessions.py:927-937`). A cancel sent after that update, in its commit, misses no job.
2. **The two orders meet only on a row that has lapsed, and the store's retry absorbs it.** The destroyer takes rows with `lapses_at <= now`. A claim, a cancel, and a stop without a claim ask for one that has not lapsed, so they never share a row with it. What can meet it is a stop that replaces a lapsed row, and a held finish, cancel or stop made after the lapse. The first is in the text and the others are not. Each is a `commit` or a `record_after` of its own, with four tries, and Postgres's 40P01 and 40001 are both retried (READ, `src/vfs/storage/backends/database/dialects.py:431`). `cancel_session_jobs` inside a rewind touches unlapsed jobs alone, so the rewind is never in that ring. It may wait for one claim's or one finish's commit, and neither of those takes a session's row (INFERRED).
3. **It matches no wrong row to any effect and misses none.** The update binds one value, both engines keep its microseconds, and the second statement sees the first's rows. Two cancels of one session take turns on the session's row. Where another cancel left the same moment, or where every time is the first moment of 9999, the statement writes again the value that is there. The one condition is that the moment is read once for both statements, which the text implies by "that very `lapses_at`".
4. **A pass is linear, one call of it is not bounded, and no page that a row will name can be removed inside a day.** On Postgres, with 20,000 jobs and statistics taken, the read was a walk of the index and one probe of the jobs' key for each page, and it stopped at the 16th orphan after 968 pages. The cursor's place was an index condition (EXECUTED). So the pass costs one probe a named page. But the last call of a pass, and any call between two groups of orphans, walks every named page it passes in one transaction. On SQLite that transaction holds the file's writer. This is L1. A write that names its pages after more than a day loses them, as the text says.
5. **The running job is missing from the person's list once the subject's row has passed, and so is a job in the last 300 seconds of any lifetime.** Four claimed jobs with a lifetime of 10 seconds, 200 seconds later and inside their lease, gave that person 0 rows (EXECUTED). `find_job` and the other two lists still give them. Nothing else reads the subject's time. The larger fault is beside it: H1.
6. **Nearly.** A second stop with and without a claim, a new kind, a journal added to or replaced, and a job put back on its question can all be said with the values given. `answers` as a whole list is right, since a claim has already added one. What is left to guess: a result over 64 KiB given to `cancel_job`, `replaces_journal` with no journal, and what a caller may do with the `PageSet` of `write_pages` (L2, L3).

## Decisions, one line each

- 1, three tables and the next format number: holds (READ, `src/vfs/models/kernel_rows.py:46`, `:96-110`).
- 2, one row a job: holds. The two added columns are named with their reason. How an answer's bytes stand in the JSON is not said (L4).
- 3, pages, subjects and indexes: holds. Both departures from the plan are named, and the one on the person's index is shown by a probe.
- 4, the row names its pages: holds.
- 5, the frozen values: holds, but for L3. Part 2's `Job`, `Interrupt`, `Answerer` and `JobPage` have the shapes relied on (READ, part 2, decisions 2, 3, 8 and 13).
- 6, the join digest: holds (READ, `src/vfs/authority.py:653-677`).
- 7, the read, the pages, the insert: holds (EXECUTED, rivals, again). Step 4 deletes a lapsed row that is `running`, which is right only when H1 is fixed.
- 8, two statements under a session: holds; question 1.
- 9, one conditional update: holds; question 2.
- 10, the claim: does not hold near the lapse (H1).
- 11, `stop_again`: holds, but for L3.
- 12, the finish: holds. "A second claim came" is one of several reasons for a lost update (L5).
- 13, the two cancels: holds; questions 1 and 3, and L2.
- 14, pages in groups: holds; L2.
- 15, the lapse: holds for a stop and an end. H1 for a claim.
- 16, two destroyers: holds; L1.
- 17, the lists: holds; L6 for two keys.
- 18, the authority through a private door: holds with decisions 11 and 12 of the door spec; L7 for the one field no invariant reads.
- 19, one exception for an unreadable row: holds.
- 20, `job_lifetime`: holds, and a refusal of `None` can be lifted later.
- 21, no job where the root names no place: holds (READ, `src/vfs/kernel_store/store.py:1118-1121`).

## Acceptance criteria, countable as written

- `tests/kernel_store/test_jobs.py`: countable. Each names statements, commits, rows or words, and none reads a clock.
- `test_a_claim_keeps_a_job_from_lapsing_inside_its_lease` is countable and pins the wrong bound: it passes while H1 stands.
- `test_a_persons_list_seeks_past_what_has_lapsed`: countable, by the plan and its row count.
- `tests/jobs/test_records.py`, `tests/test_authority.py`, `tests/models/test_kernel_rows.py`, `tests/base/test_job_lifetime.py`: countable.
- Each would fail before its code, since none of the names exists.
- The existing tests that change are named at the right lines (READ, `tests/models/test_kernel_rows.py:60`, `:74`; `tests/kernel_store/test_store.py:680`, `:1594`, `:1611`; `tests/test_call_log_lifetime.py:263`, `:528`, `:941`).

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end. It adds names nothing calls, and one argument.
- Dependencies: the kernel's store, the destroy pass and the rebuild doors, built. Part 2, not built and named so. Part 4 of the second half of spec 9, named with what changes when it lands first.

## Scale and the production posture

- **The multiplier** is the stop: 1,500 a day by the plan's assumption and 37,500 at its ceiling. The arithmetic of the Cost table is right for the design as written. H1's fix adds one statement a resume.
- **A batch of 10,000 files** is bounded: 16 MiB a commit, fixed binds, and no list of ids in any statement.
- **Memory** is the part as one value, which is said plainly.
- **Locks** are held for a commit, and no read verb meets them.
- **The pages' destroyer** is the one place where one transaction grows with what stands (L1).

## Constitution and AGENTS.md checks

- A job is a record of the kernel and no sixth primitive. No file shows it.
- No numpy, no fallback in Python for a hot path, no designed cap on scale, no clock in a test, no `assert` that validates.
- Statements about a job are in `vfs.kernel_store`, and `base.py` imports two makers and no SQLAlchemy.
- No comment or docstring is told to name a document.

## Premortem

1. A person approves a deploy tool on the seventh day, a few minutes before the question lapses. The tool takes seven minutes. At the fifth the job reads as none, the agent sends the call again, a new question is asked and approved, and the tool runs twice at once. H1.
2. A process dies in a resume near the lapse. The person asks what happened and is told there is no such job, where the plan promises "in doubt". H1.
3. The nightly pass on a SQLite root with several stopped batches walks every named page while it holds the writer, and a stop made meanwhile is refused. L1.

## Findings, most severe first

1. **H1. A job claimed near its lapse stops existing while its work still runs, and the same call then runs beside it** (decisions 10 and 15). A claim raises `lapses_at` only to the lease's end. Decision 10 allows work longer than the lease. Past that moment the row reads as none, though it is `running`. A job claimed 60 seconds before its lapse answered the same call `running` at 299 seconds. At 301 seconds the call was stored as another job, which could be claimed, and the first run's finish found no row (EXECUTED, both engines). Once its work outlasts the lease, every job of a host whose `job_lifetime` is under 300 seconds is in this state, and with the default so is one claimed in its last 300 seconds. Three more things follow. A second resume finds no job, where the plan says a line, a tool or a program ends as `vfs.unavailable.in_doubt`. The person's list drops the running job even inside its lease (question 5). And a destroy pass may remove the subjects of such a job in one chunk and leave the job for the next, so that a finish between the two gives a finished job that is in nobody's list: 4 finished jobs with 0 subject rows (EXECUTED, both engines); by the same road a held `stop_again` would leave a question that nobody is shown (INFERRED). Consequence if built: the outcome "one caller at a time" fails at the end of a lifetime, and a change or a service call may be made twice under two approvals. The source's decision 21 renewed the whole lifetime at a claim, and the draft reverses it without weighing this.
   - Fix text, decision 10: "`async def claim_job(store, job, *, answer: RecordedAnswer | None, lifetime: timedelta) -> StoredJob | None`. It is one commit of two statements: the update of the job, and, when that won, the `lapses_at` of its subjects' rows. It sets `state`, `revision`, `claims + 1`, `lease_ends_at` to now and `JOB_LEASE_SECONDS`, 300, and `lapses_at` to the lease's end and `lifetime`. So a claimed job is found, listed and joined as running for a whole lifetime after its lease, and a resume that comes after a lost process is told what is in doubt. The honest limit: work that outlasts the lease and the lifetime together loses its record, and a claimer that renews its lease is the direction."
   - Fix text, decision 15: "`lapses_at` is set to now and the lifetime at a stop, a finish and a cancel, and to the lease's end and the lifetime at a claim." The example passes `lifetime=week` to `claim_job`; the row `lapses_at` of the table of `vfs_job_subjects` reads "the job's `lapses_at`, moved with it at every change"; the Cost row of a resume is "find 1, claim 2, finish 2", 7,500 a day and 187,500 at the ceiling; and the line on decision 21 under "Earlier decisions this reverses" goes.
   - Fix text, Tests, in place of the test of the lease: "`test_a_claimed_job_outlives_its_lease_by_a_lifetime`: a lifetime of 10 seconds; at 305 seconds the same call answers `running`, `find_job` and the person's list give the job, a second claim wins, and a finish by its holder is stored; a job claimed 60 seconds before a lapse of 7 days is still found a day later; each claim is 2 statements, and a lost one is 1."

2. **L1. One call of the pages' destroyer may walk every page that stands, and the text says only that a pass is linear** (decision 16, Cost). The last call finds nothing by passing every named page past the cursor, in one transaction. On SQLite that is about 21 steps of its machine a page (EXECUTED), with the file's writer held, since a destroyer runs in a `commit`. The plan's rule for a suboptimal profile is to name it with its direction. Fix text, after the bullet on the cursor: "The honest limit: a call stops at its 16th orphan, so between two orphans, and at the end of a pass, one transaction walks every named page in its way, one probe of a job's key for each. That is once a day and for each page once. On Postgres nobody waits for it. On SQLite it holds the file's writer for that walk. The direction is a call that stops after a fixed count of pages visited, which needs a pass that goes on when a chunk removed nothing and staged a place. The docstring says so." In the Cost row of a destroy pass: "and one probe of a job's key for each page a job names".

3. **L2. What `cancel_job` does with a large result is not said** (decisions 13 and 14). It takes `result: bytes | None`, decision 14 lists the helper's users without it, and decision 13 calls it "a `commit`". Part 8 hands it a line's output, which may pass 64 KiB. Fix text, decision 13, in place of "It is a `commit`": "A result is a part like the others: in the row to 64 KiB, in pages beyond, with every group but the last in a commit of its own and the last in the commit of the update. A failure of the store is raised, since nothing has been carried out." In decision 14: "`store_job`, `stop_again`, `finish_job` and `cancel_job` share its helper."

4. **L3. Two inputs of a stop have no stated meaning** (decisions 5, 11 and 14). `replaces_journal=True` with `journal=None` could drop the journal or be a fault. And the `PageSet` that `write_pages` returns can be handed to nothing, since `JobWork` takes bytes alone. Fix text, decision 5, under the table: "`replaces_journal` with no `journal` is a `ValueError`: a journal is replaced by another and never by none." Decision 14, in place of "It is there for a kind that must store before it stops, and has no caller in this part but its test": "It is the public form of that helper. No value of this part takes its `PageSet` yet: the part that first stores before it stops adds that field to `JobWork`, and until then its pages are orphans after a day."

5. **L4. How an answer's bytes stand in the `answers` column is left to the build** (decision 2). `RecordedAnswer.value` is `bytes`, and the column is JSON text. Fix text: "An item of `answers` is an object with the fields of `RecordedAnswer` by name: `value` is the text of its UTF-8 bytes, `who` is part 2's record without its `reason`, and `answered_at` is ISO 8601 in UTC. A path in `preview` is its text."

6. **L5. A finish is lost for more reasons than a second claim** (decision 12). After the lease the job may also have been cancelled, or have lapsed and been destroyed, and then no other result stands. Fix text: "A lost update is `stored=False` with no warning: the job was claimed again or cancelled after the lease, or it lapsed. The caller reads the job again to learn which, and its own result is still the true answer of the work it did."

7. **L6. Two keys of a list are open to the wrong reading** (decision 17). In a person's list "of `lapses_at`" may be read as the job's, and a page whose last row cannot be decoded has no `Job` to take the key from. Fix text: "`next_after` is made from the last row read for the page, decoded or not: its job id, and in a person's list the `lapses_at` of its `vfs_job_subjects` row."

8. **L7. The rebuild door lets a session folder through that no door would build** (decision 18). `__post_init__` checks every field but `session_folder`; only `in_session` does (READ, `src/vfs/authority.py:300-326`, `:375`). A folder is a right to all beneath it. Fix text: "A `session_folder` that `_is_session_folder` refuses is a `ValueError` here, since the constructor does not check it." In the test of the record: "a folder outside `/tmp` is refused".

## Checked and found clean

- The facts under "What the code does today" that were checked are true at `0b0dbfda`: the eleven tables and format 8, the reserved prefix, the retried states, a root that names no place, the one place where expired rows leave, and the rewind's hold (READ).
- The ladder: `vfs.jobs.records` on the rung of `vfs.session_records` may import `vfs.storage.request_keys` and part 2's values, which sit below it (READ, `tests/lint/test_code_shape.py:74-120`).
- The count of the door's token in `tests/base/test_authority.py:479` follows `_REBUILD_DOORS`, so the new door needs no change there (READ).
- The destroy pass commits at `REPEATABLE READ` on Postgres, so a job changed after a chunk's snapshot makes that chunk run again and is not removed on an old reading (READ, `src/vfs/kernel_store/destroy.py`, `destroy_pass`).
- The partial index over both live states, the claim, and the second claim behaved as stated for twenty rivals on three drivers (EXECUTED).
- The four entries under "Choices to confirm" each take the side that can be changed later.
- [The kernel's store](../../../documentation/maintainers/kernel-store.md) says two destroyers where there are three, as the draft says (READ, line 276).
- Note: `cancel_session_jobs` drops no part, so a stopped batch's bodies stay for one more lifetime after a rewind, where `cancel_job` lets a `call`'s go at once. It is stated, and the bound is the lifetime.
- Note: `owner_key` counts neither a principal's kind nor the narrowing, besides the scopes the draft names. The step's rights are proved before a policy may ask, so a join gives no right.

## Disposition

2026-12-25, after round 1.

- **H1**: taken in decisions 3, 9, 10, 12, 13, 15 and 20, the example, Cost, Tests and "Earlier decisions this reverses": `claim_job` takes `lifetime`, is two statements, and sets `lapses_at` to the lease's end and the lifetime. Two departures from the fix text, both additions. The people's rows are moved by an upsert and not an update, at a claim, a stop, a finish and a cancel, because a held change made after the lapse still met a half-done pass, and an update left its job in nobody's list. The docstring of `job_lifetime` says that the lifetime should be longer than the longest work. Run on both engines by a new probe, [lapse](../probes/part-3/a_claim_near_the_lapse_and_a_pass_that_is_half_done.py) ([output](../probes/part-3/a_claim_near_the_lapse_and_a_pass_that_is_half_done_output.md)).
- **L1**: taken in decision 16 and Cost, as written. "Not checked" adds that the length of the hold on SQLite was not measured.
- **L2**: taken in decisions 13 and 14, as written, and in the test of a cancel.
- **L3**: taken in decisions 5 and 14, as written. The `ValueError` is raised when the `JobWork` is made, and a test holds it.
- **L4**: taken in decision 2, as written, with a test.
- **L5**: taken in decision 12. One departure: "it lapsed" reads "it lapsed and its row was removed or replaced", since a held finish is stored where the lapsed row still stands.
- **L6**: taken in decision 17, as written, with a case in the test of paging.
- **L7**: taken in decision 18 and in the test of the record, as written.
- **Questions 1 and 2**: the INFERRED at the end of decision 13 is now EXECUTED by the same probe, and decision 9 names the held changes that can meet the pass.

## Round 2

Dated 2026-12-25, the last round, by a fresh reader that wrote neither the spec nor round 1. The amended draft, whose SHA-256 begins `64ea964ec387`, was read whole from the working tree against round 1 and its Disposition, with the plan whole, part 2 where it is quoted, part 7 where it speaks of what is stored, the prototype and the saved output of the lapse probe. `src/` and `tests/` do not differ from `0b0dbfda` (EXECUTED, `git diff`). The lapse probe was run again on both engines and showed what its saved output says; only the split of stored and lost finishes on SQLite, and the number of tries on Postgres, differed. One throwaway probe was run on the amended prototype, on SQLite and on Postgres 16: a person's list paged while a running job ends, a lapsed row replaced while its holder finishes, and an authority that names one person twice. The box was 45 minutes, and every step was reached. The labels are those of the first paragraph.

**The questions, on the amended text.**

1. **Yes, the hold is enough.** Round 1's answer stands. A rewind and the freeing of a removed session's name waited for a stop's hold, and the close did not (EXECUTED, lapse, again). The expiry pass frees the name by the same update, so a cancel placed after that update misses no job (READ, `src/vfs/kernel_store/sessions.py`, `_free`).
2. **Yes, the two orders meet only on a lapsed row, and the retry absorbs it.** A rewind's cancel asks for jobs that have not lapsed, so it is not in that ring. The upsert that the amendment adds keeps the order, the job first and its people second, and only after its update has won. 180 finishes against 6 chunks all committed, with 5 more tries of a finish and 9 of a chunk on Postgres (EXECUTED, lapse, again).
3. **It misses none, and a wrong match has no effect.** The longer lapse of a claimed job changes nothing here, since the second statement asks for the state `cancelled`. An update is enough there, since a job that has not lapsed has not lost its people.
4. **A pass is linear, and one call of it is not bounded, as the text now says.** If one in a hundred of the 262,500 standing jobs were a batch of 40 pages, the last call would make about 105,000 probes of a job's key in one transaction, once a day (INFERRED). A row about to be committed loses a page only when its write has taken more than a day, which the text states.
5. **The question no longer holds of the text.** A claim moves the people's rows with the job's, and a job with a lifetime of 10 seconds was in its person's list at 305 seconds (EXECUTED, lapse, again). What the move does to a list being paged is L8.
6. **All but one.** A second stop with and without a claim, a journal added to and replaced, and a job put back on its question can be said. What a second stop cannot say is that a policy of the session judged this time: H2.

**The findings of round 1.**

- **H1: closed.** `claim_job` takes `lifetime` and sets the lapse to the lease's end and the lifetime, in decisions 10 and 15, the example, Cost and Tests (READ), and it behaved so on both engines (EXECUTED).
- **L1: closed.** The limit, who waits for it and the direction are in decision 16, and the probe of a key is in Cost (READ).
- **L2: closed.** Decisions 13 and 14 and the test of a cancel say it (READ).
- **L3: closed.** Decisions 5 and 14 and a test say it (READ).
- **L4: closed.** Decision 2 and a test say it (READ).
- **L5: closed.** Decision 12 gives every reason, and a test holds three of them (READ).
- **L6: closed.** Decision 17 and the test of paging say it (READ).
- **L7: closed.** Decision 18 and the test of the record say it (READ).

**The departures, judged.**

- **The people's rows are moved by an upsert: sound, and better than the fix text.** A chunk that removed 4 jobs' people and left the jobs was followed by 4 finishes, and no job was left without its people (EXECUTED, lapse, again). It is sent only when the job's update won, so it makes no people for a job that is gone. It needs each id once: L10.
- **The docstring of `job_lifetime` asks for a lifetime longer than the longest work: sound.** It names the limit that is left.
- **L5's wording, "it lapsed and its row was removed or replaced": right.** It rests on a replacement that does not remove a row whose holder has just finished: L9.

**H2 (new, High, missed by round 1). A session's policy that judges only at a later stop is not recorded, so the job may be answered without it** ([decision 11](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md#11-stop_again-puts-a-job-back-to-wait-with-or-without-a-claim)). `JobSession` holds `policies`, the names of the session's policies that judged, and decision 11 says that "the session" never changes. So `stop_again` drops the names its `stop.session` brings. A line makes this ordinary. Its first command is asked about by a policy of the file system, and the job is stored with `[]`. Its second command is asked about by a policy of the session, and the job still says `[]`. The plan has `fs.resume` refuse a job that a session's own policy judged, and its choice 11 gives the reason: a policy the answer was given under must be asked again. With `[]` stored, `fs.resume` accepts the job, and the policy is not asked (READ, the plan, "Part 6" and choice 11; the outcome INFERRED). Consequence if built: parts 6 and 8 let a review that a session added be passed by, and by the outcome wanted no part but this one writes a statement about a job. Nothing is exposed until part 6 fills a session.

- Fix text, decision 11, in place of "The authority, the owner, the join digest, the session and `created_at` never change.": "The authority, the owner, the join digest, `created_at`, and the session's owner id, id, life and turn never change. `session_policies` grows: it becomes the names it held and then those of `stop.session.policies` that are not among them, in order. Reason: a line may be judged by a policy of its session at its second question and not at its first, and a job that any of them judged is resumed only through a handle that carries them. A `stop.session` of `None` adds no name. One whose owner id, id, life or turn number is not the job's is a `ValueError`."
- Fix text, decision 2, the row `session_policies`: "JSON list of the names of the session's policies that judged at any stop; `[]`".
- Fix text, Tests, added to `test_a_job_that_stops_again_keeps_its_work_or_takes_new_work`: "a job stored with no policy of its session and stopped again with one names it, a third stop with another names both, and one with none names both still; a stop of another life or turn is a `ValueError`".

**L8 (new, Low, made by the amendment). A job may be missed while a person's list is paged** (decision 17 and choice 2). A claim now sets a lapse 300 seconds later than a stop or a finish at the same moment does. So a running job that finishes, is cancelled or stops again inside its lease moves back in the order, by 300 seconds at most, and may pass behind the key of a page already given. Two jobs were claimed 10 seconds apart, the first page of one row gave the first, the second then finished, and the second page was empty (EXECUTED, both engines). A job that waits again is missed in the same way (INFERRED). The next walk shows it. Fix text, decision 17, in place of "In it a job that is claimed or stops again moves to the end, so it may be shown twice and is not missed.": "In it a job that is claimed moves toward the end, so one walk may show it twice. A job that finishes, is cancelled or stops again inside its lease moves back by at most `JOB_LEASE_SECONDS`, so one walk may miss it, and the next one shows it." Choice 2, in place of "and misses nothing while it is paged": "and a job that only waits is never missed while it is paged".

**L9 (new, Low, made by the amendment). The removal of a lapsed row at a lost insert must be guarded by the revision that was read** (decision 7, step 4). Decision 15 now stores a held change made after the lapse. On Postgres such a finish can commit between the read of the lapsed row and its delete. With a delete by the id alone the finish was answered as stored and its row was then removed; with the revision in the guard the delete removed nothing and the finished job stood (EXECUTED, Postgres). The prototype has the guard and the text does not. Fix text, step 4, in place of "When that row has lapsed, it deletes it, then its subjects, and inserts again.": "When that row has lapsed, it deletes it by its id and the revision it read, then, only when that removed the row, its subjects, and inserts again either way: a holder's finish or stop may have landed since the read." Added to `test_twenty_equal_stops_from_two_stores_leave_one_job`: "on Postgres, a held finish made between the read of a lapsed row and its delete is stored and stays".

**L10 (new, Low, made by the amendment for the upsert). One person named twice in an authority breaks the insert and the upsert** (decisions 3 and 5). `Authority.on_behalf_of` takes two principals of one id with different scopes, and "the sorted ids of the authority's subjects of kind `user`" then holds the id twice. The insert of a stop failed as `KernelStoreUnavailable` on both engines, and the upsert of a claim raised `ValueError` (EXECUTED; `src/vfs/kernel_store/store.py`, `upsert_rows`). Fix text, decision 5: "with `asked_for` the distinct ids, sorted, of the authority's subjects of kind `user`: one person may stand in an authority twice, with different scopes." In decision 3, the row `principal_id`: "one id of `Interrupt.asked_for`, which holds each id once". Added to `test_a_stored_job_is_a_public_job`: "a person named twice with different scopes is one id". Added to `test_a_stop_is_one_read_and_one_commit_and_reads_back_whole`: "an authority that names one person twice is stored with one row of people, and is claimed".

**What was checked again and found clean.** The Cost rows add up at five statements a resume, 7,500 a day and 187,500 at the ceiling, and the departure from the plan's three is named. Each quotation of part 2 agrees with its text today: decisions 2, 3, 8 and 13. Nothing the amendment adds grows with a batch, reads a clock in a test, or holds a lock past a commit.

Note: a job whose process died in a resume now answers the same call `running`, and so a retryable refusal, for up to the lifetime after its lease. Until an answer is given again and part 5 ends the job in doubt, a caller that only retries is refused. That is the plan's rule and the safe side. Part 5's words for it should say that the job waits to be resumed, and not only that the call may be sent again.

Disposition of round 2, on 2026-12-25: H2 is taken in decisions 2 and 11 and in the test of a job that stops again, as written, with one addition: a session given for a job that has none is a `ValueError` too. L8 is taken in decision 17, choice 2 and the test of paging, as written, with the words "where one lifetime is in use", since two processes may use two. L9 is taken in decision 7 and the test of twenty stops, as written. L10 is taken in decisions 3 and 5 and in both tests, as written. L8, L9 and L10 were run again and saved as [last](../probes/part-3/a_last_round_of_rivals_and_names.py) ([output](../probes/part-3/a_last_round_of_rivals_and_names_output.md)), which also ran a held finish against a chunk of the pass, now in decision 9. Added beside H2: decision 7 says that a join adds no policy's name, which is choice 5. The note on a job whose process died is for part 5; no third round is held.

## Verdict

Not yet: H1. The tables, the join, the hold of a session's row, the pages and the two cancels are sound and were seen to work; a claim must keep its job for a lifetime past its lease. On the draft whose SHA-256 begins `c2bbb5c8079e`.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda` whose SHA-256 begins `64ea964ec387`: Not yet: H2. H1 and L1 to L7 are closed, and L8, L9 and L10 are write-ins. The fix text of H2 closes it as it stands.

2026-12-25, after round 2, with no review held of it: `JobWork.replaces_journal`, its `ValueError` and its test were taken out of decisions 5 and 11 and of Tests. Part 3 gave as its reason that part 7 replaces a finished script's stored entries. Part 7's decision 10, as amended, gives the encoding a cut of its own, and part 8's decision 5 says the flag is never used, so `stop_again` only adds to a journal. A second sentence handed over by this part, that the words for a call whose job is `running` should say the job waits to be resumed, was not written into part 4: an agent reads those words, and the plan forbids text that invites an agent to resume.
