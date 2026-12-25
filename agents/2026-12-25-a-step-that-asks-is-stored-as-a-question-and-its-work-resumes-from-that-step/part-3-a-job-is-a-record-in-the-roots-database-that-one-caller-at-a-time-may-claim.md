# A job is a record in the root's database that one caller at a time may claim

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was [reviewed](reviews/part-3-spec-review.md) twice on 2026-12-25; every finding is answered in the text, and nothing is built. It is part 3 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain B and story H4, "the durable run", of [the roadmap](../../context/standards/roadmap.md). It is converted from decisions 1 to 7, 21, 23, 24, 26 and 36, and from the function of decision 35, of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md). It rests on the kernel's store, which is on `dev`, and on [part 2](part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md), which is not built.

EXECUTED names one of six probes, each on SQLite and on Postgres 16 with asyncpg: [rivals](probes/part-3/rivals_at_the_join_and_at_the_claim.py) ([output](probes/part-3/rivals_at_the_join_and_at_the_claim_output.md)), also on psycopg 3; [pages](probes/part-3/what_pages_cost_and_which_are_destroyed.py) ([output](probes/part-3/what_pages_cost_and_which_are_destroyed_output.md)); [lists](probes/part-3/what_a_list_and_a_cancel_visit.py) ([output](probes/part-3/what_a_list_and_a_cancel_visit_output.md)); [rows](probes/part-3/what_a_row_must_carry.py) ([output](probes/part-3/what_a_row_must_carry_output.md)); [lapse](probes/part-3/a_claim_near_the_lapse_and_a_pass_that_is_half_done.py) ([output](probes/part-3/a_claim_near_the_lapse_and_a_pass_that_is_half_done_output.md)); and [last](probes/part-3/a_last_round_of_rivals_and_names.py) ([output](probes/part-3/a_last_round_of_rivals_and_names_output.md)). They run [a prototype](probes/part-3/job_store_prototype.py) of the statements below through the real `KernelStore`. The claim and the finish as decided below are those of lapse and last; the other four ran them as first drafted, with a claim that wrote no row of the people. READ was read at the place named. INFERRED follows from the others.

## The outcome wanted

A job is stored, joined, claimed by one caller at a time, finished, cancelled, and destroyed when it lapses, on both engines. No public call stores one yet.

- **Parts 4 to 9** call the functions of one module, `src/vfs/kernel_store/jobs.py`, and write no statement of their own about a job.
- **Two processes** that carry on one job at one moment find that one of them holds it. The other is told so and has changed nothing.
- **The same call made twice** while the first waits is one job.
- **A host** may write `VirtualFileSystem(job_lifetime=timedelta(days=30))`. Its scheduled `fs.destroy()` removes what has lapsed.

```python
stored = await store_job(store, stop, join=digest, lifetime=week)   # stored.word == "stored"
job = await find_job(store, stored.job.id)
held = await claim_job(store, job, answer=answer, lifetime=week)    # None for every rival
await finish_job(store, held, payload, lifetime=week)
```

## Builds on

- **`KernelStore`**: `query`, `commit`, `record_after`, `upsert`, `insert_rows`, `upsert_rows`, `delete_where`, `register_destroyer` (READ, `src/vfs/kernel_store/store.py:369`, `:435`, `:451`, `:460`, `:621`). Built.
- **The destroy pass**, `expiry_destroyer` and `PassCursor` (READ, `src/vfs/kernel_store/destroy.py`). Built.
- **`locking`**, which holds a session's row on Postgres (READ, `src/vfs/kernel_store/sessions.py:212`). Built.
- **The rebuild doors of an authority**, `_REBUILD_DOORS` (READ, `src/vfs/authority.py:250`), and the rule for one, decisions 11 and 12 of [the door spec](../2026-11-25-a-bare-authority-constructor-is-closed-by-a-door-token/spec.md). Built.
- **Part 2**, built before this part. Decision 2: the fields of `Job`, whose `turn` is a turn's id. Decision 3: the fields of `Interrupt`, and `asked_for`, "the ids of the people who may answer, sorted". Decision 4: a checked answer is JSON bytes. Decision 6: `StepPreview`. Decision 8: `JobPage(rows, next_after)`. Decision 13: `Answerer`, made by `answerer_of(authority)`, and the record of who answered. Decision 17: a saved call is `bytes`. Decision 15: no fact carries a job's id in its data. Decision 19: `call_digest`, 64 hexadecimal characters, is for the join, and `step_digest`, as long, is what a question and a recorded answer hold.

## Terms

The plan's terms hold. Six more are used here.

- **Stop**: here, the value a caller of the store hands it to store a question.
- **Part of a job**: `saved`, `journal` or `result`, each bytes that may be large.
- **Write**: one storing of one part. It has a **write id**, 32 random hexadecimal characters.
- **Held**: said of the value `claim_job` returned. Only its holder may finish the job.
- **Lost**: the answer of a conditional update that changed no row, because the job had moved.
- **Orphaned page**: a page that no job's row names.

## What the code does today

- **The kernel's tables are eleven, at format 8, and none is a job's.** `vfs_job` is a reserved prefix (READ, `src/vfs/models/kernel_rows.py:46-49`).
- **`commit` runs its function again** when the engine asks for a retry, a deadlock among the reasons (READ, `src/vfs/storage/backends/database/dialects.py:431`). `record_after` never raises for a failure of the store and runs out of its caller's reach (READ, `store.py:451`).
- **A root that names no place keeps its records in memory.** `_record_place_of` turns `None` into `RecordPlace.in_memory()` (READ, `store.py:1118`). A root in memory names that place itself. The generic floor, an odd memory URI and a storage without `record_place` name none (READ, `src/vfs/storage/backends/database/drivers.py:224`). After the turn the two cannot be told apart.
- **Expired rows leave only at `destroy` of the root's trash** (READ, `src/vfs/base.py:2831-2838`), whose docstring already names "jobs past `job_lifetime`" (READ, `:2806`). No such argument exists.
- **A rewind holds its session's row `FOR UPDATE` and does not change it** (READ, `src/vfs/kernel_store/rewinds.py`, `rewind_turns`).

## The problem

A stopped call has nowhere to be kept. Four things go wrong if it is kept without care.

- **Two resumes both run.** The change lands twice, or a tool calls its service twice.
- **The same call asked about twice leaves two jobs**, and an answer to one does nothing for the other.
- **A job waits under a turn that a rewind removed.** This is easy to get wrong. On Postgres one statement that held the session's row and also looked for the turn let 9 of 12 stops through after the rewind had committed (EXECUTED, lists; the count varies by run). Decision 8 is the cure.
- **A stopped batch of large files is one value of gigabytes**, past what either engine takes in a row, or one commit that holds SQLite's writer throughout.

At the reference deployment this is 1,500 stops a day by the plan's assumption, 37,500 at its ceiling, and some of them are batches of 10,000 files.

## Decisions

### The tables

### 1. Three tables join `build_kernel_tables`, and the kernel's format number goes up by one

`KernelTables` gains `jobs`, `job_pages` and `job_subjects`. `names_to_drop` begins with `vfs_job_pages`, `vfs_job_subjects`, `vfs_jobs`, and goes on as today. No foreign key is declared, as none is in the family.

`KERNEL_FORMAT_VERSION` becomes one more than `dev` holds when the part is built: 9 at `0b0dbfda`. Where part 4 of [the second half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) has landed, `KERNEL_FORMAT_DIGEST` is set in the same change to what its test prints.

### 2. `vfs_jobs` holds one row a job, with small parts inside it

A time is `DateTime(timezone=True)`, bound from `store.now()`. JSON is the text of `canonical_json` (READ, `src/vfs/storage/request_keys.py`), which is ASCII. So a NUL or a lone surrogate in a message never meets Postgres's text type, and such a text came back equal (EXECUTED, rows).

| Column | Type | Null | Holds |
|---|---|---|---|
| `job_id` | `BytewiseString(32)`, primary key | no | the id |
| `owner_key` | `BytewiseString(64)` | no | `owner_key(authority)` |
| `authority` | `Text` | no | the caller's authority in full, decision 18 |
| `session_owner_id` | `BytewiseString(255)` | yes | the session's owner id |
| `session_id` | `BytewiseString(255)` | yes | the session's id |
| `session_life` | `String(26)` | yes | the session's life |
| `turn_number` | `BigInteger` | yes | the turn it stopped in; 0 outside every turn |
| `turn_id` | `BytewiseString(255)` | yes | that turn's id, for `Job.turn` alone |
| `session_policies` | `Text` | no | JSON list of the names of the session's policies that judged at any stop, or that what was stopped may meet, each once; `[]` |
| `kind` | `String(16)` | no | `call`, `line`, `tool` or `program` |
| `verb` | `String(32)` | no | the verb of the step it stopped before |
| `path` | `BytewiseString(MAX_PATH_LENGTH)` | yes | the first path that step names |
| `paths_count` | `Integer` | no | how many paths it names |
| `join_digest` | `BytewiseString(64)` | no | decision 6 |
| `fingerprint` | `String(64)` | yes | of the build, where the kind has one |
| `state` | `String(16)` | no | `interrupted`, `running`, `finished`, `cancelled` |
| `revision` | `Integer` | no | 1 when stored, one more at each change |
| `claims` | `Integer` | no | how many times it was claimed |
| `claims_at_stop` | `Integer` | no | what `claims` was at the last stop |
| `first_claimed_at` | time | yes | when the present answer was first claimed |
| `lease_ends_at` | time | yes | when the claim ends; null unless running |
| `created_at` | time | no | when the job was first stored |
| `stopped_at` | time | no | when it last stopped |
| `lapses_at` | time | no | decision 15 |
| `ended` | `Text` | yes | of a cancelled job, part 2's record of who answered, reason included |
| `question` | `Text` | yes | JSON of the interrupt's `id`, `message`, `schema`, `raised_by` and `details`, with `place`, `question_digest` and `step_digest` |
| `preview` | `Text` | yes | JSON of the `StepPreview` |
| `answers` | `Text` | no | JSON list of the recorded answers, oldest first; `[]` |
| `saved` | `LargeBinary` | yes | the saved part, when it is at most `JOB_INLINE_BYTES` |
| `result` | `LargeBinary` | yes | the result, under the same bound |
| `pages` | `Text` | no | decision 4 |

Two columns are more than the plan lists. Part 2's `Job` prints a turn's id and the time of the first store, so `turn_id` and `created_at` are needed. The plan's "who ended the job and the reason" is one column, because part 2 puts both in one record. Part 6 adds one more, `session_write_guard`, a `Boolean` that is null for a job with no session, and with it the field `write_guard: bool` of `JobSession`.

The question, the preview and the answers are always in the row. Part 2's constants bound the first (2,000 characters and two parts of 64 KiB), part 4 bounds the second, and each answer is at most 64 KiB. A job with many answers writes their list again at each one. That grows with the square of the answers, which are a person's acts, so no cap is set.

An item of `answers` is an object with the fields of `RecordedAnswer` by name: `value` is the text of its UTF-8 bytes, `who` is part 2's record without its `reason`, and `answered_at` is ISO 8601 in UTC. A path in `preview` is its text.

`JOB_INLINE_BYTES` is 65,536. The reason for a small bound is that SQLite writes a whole row again at each update, and a job's row is updated about three times.

### 3. `vfs_job_pages` holds what is larger, and `vfs_job_subjects` holds who may answer

`vfs_job_pages`, with the primary key of its first four columns:

| Column | Type | Holds |
|---|---|---|
| `job_id` | `BytewiseString(32)` | the job |
| `part` | `String(8)` | `saved`, `journal` or `result` |
| `write_id` | `BytewiseString(32)` | the write |
| `page_number` | `Integer`, no autoincrement | from 0 |
| `written_at` | time | when its group was written |
| `body` | `LargeBinary` | at most `JOB_PAGE_BYTES`, 1,048,576 |

`vfs_job_subjects`, with the primary key of its first two:

| Column | Type | Holds |
|---|---|---|
| `job_id` | `BytewiseString(32)` | the job |
| `principal_id` | `BytewiseString(255)` | one id of `Interrupt.asked_for`, which holds each id once |
| `lapses_at` | time | the job's `lapses_at`, moved with it at every change |

There are at most 64 rows of it a job, `MAX_SUBJECTS`.

**A change of one job moves these rows by an upsert.** `claim_job`, `stop_again`, `finish_job` and `cancel_job` each send one `store.upsert_rows` over the ids of `asked_for`, which sets `lapses_at`. An update would not do. A destroy pass that has begun on a lapsed job may have removed its people and not yet the job, and a held finish made then would leave a job in nobody's list. The upsert puts the people back: a chunk of the pass removed the people of 4 such jobs and left the jobs, 4 finishes were then stored, and each job had its row of people (EXECUTED, lapse).

The indexes, all named here:

| Index | Columns | For |
|---|---|---|
| `uq_vfs_jobs_join`, unique, where `state IN ('interrupted', 'running')` | `join_digest` | the join |
| `ix_vfs_jobs_session`, where `session_life IS NOT NULL` | `session_life`, `state`, `turn_number` | a cancel and a list of one session |
| `ix_vfs_jobs_lapses_at` | `lapses_at` | the destroyer |
| `ix_vfs_job_pages_written_at` | `written_at`, `write_id`, `page_number` | the destroyer |
| `ix_vfs_job_subjects_principal` | `principal_id`, `lapses_at`, `job_id` | a person's list |

Two differ from the plan's words, and both are departures.

- **The session's index begins with the life alone.** A life is 128 random bits and names one making of one session. The owner id and the id beside it would only widen the index.
- **A person's list is by the time a job lapses, and not by the time it stopped.** Lapsed rows stay until a host calls `destroy`. In an index by the stop they lie among the rows wanted, and each list would walk them. By the lapse, one seek passes them all: with 3,000 lapsed jobs of one person and 5 waiting, the index gave 5 rows on each engine (EXECUTED, lists). For jobs that wait under one lifetime the two orders are the same, longest waiting first.

### 4. A row names its pages in one JSON column, and a page it does not name is nobody's

`pages` is a JSON object of three lists, `saved`, `journal` and `result`. An item is `[write id, pages, bytes]`. `saved` and `result` hold one item at most. `journal` holds one for each stop, in order. A journal is always in pages, however small.

One column is enough because nothing seeks by it but the destroyer, which asks whether one row's text holds one write id. An id is 32 random hexadecimal characters, so to find it in the text is to find it named.

A write that dies before its row leaves pages no row names. So does a part that is replaced or dropped. Both are removed by decision 16.

### The values

### 5. What the store takes and gives is a few frozen values in `src/vfs/jobs/records.py`

They are stdlib dataclasses, `frozen=True, slots=True, kw_only=True`. The module holds no statement and imports no SQLAlchemy. It is private: nothing of it is exported. Its rung in `LAYERS` is that of `vfs.session_records`, the one below `vfs.kernel_store`: it imports `vfs.authority`, `vfs.results` and part 2's `vfs.jobs.values`.

| Value | Fields |
|---|---|
| `JobSession` | `owner_id`, `id`, `life`, `turn_number`, `turn_id: str \| None`, `policies: tuple[str, ...]` |
| `JobWork` | `kind`, `saved: bytes`, `fingerprint: str \| None = None`, `journal: bytes \| None = None` |
| `JobStop` | `authority`, `interrupt: Interrupt`, `place: str`, `question_digest`, `step_digest`, `verb`, `path: Path \| None`, `paths_count`, `session: JobSession \| None = None`, `work: JobWork \| None = None` |
| `RecordedAnswer` | `interrupt_id`, `place`, `question_digest`, `step_digest`, `value: bytes`, `who: Answerer`, `answered_at` |
| `PageSet` | `write_id`, `count`, `bytes` |
| `StoredJob` | every column of the row, decoded: `id`, `authority`, `session: JobSession \| None`, `interrupt: Interrupt \| None`, `place`, `question_digest`, `step_digest`, `answers: tuple[RecordedAnswer, ...]`, `ended: tuple[Answerer, str \| None] \| None`, `saved` and `result` (`bytes \| None`), `pages: dict[str, tuple[PageSet, ...]]`, and the rest under the column's name; and `held: bool = False` |
| `JobWritten` | `word`, `job: StoredJob \| None = None` |
| `JobEnd` | `stored: bool`, `warning: ResultError \| None = None` |

`place`, `question_digest` and `step_digest` of a `StoredJob` are `None` when its `question` column is null.

`StoredJob` has two members of its own.

- **`job`**, a property: part 2's `Job`. `started_by` is the actor's id and `expires_at` is `lapses_at`. `interrupt` is set only while the state is `interrupted`, as part 2's decision 2 requires. The `Interrupt` it holds is built from `question` and `preview`, with `asked_for` the distinct ids, sorted, of the authority's subjects of kind `user`: one person may stand in an authority twice, with different scopes. With the id twice the insert of a stop was refused as unavailable and the upsert of a claim raised `ValueError`; with it once both were stored (EXECUTED, last). `people_of(authority)` of `src/vfs/authority.py` gives these ids (part 4, decision 10). This part lands first, so it adds the function, and part 4 uses it.
- **`claimed_again`**, a property: `claims - claims_at_stop > 1`, the plan's second claim.

The job's id is made by the caller, because part 4 derives an interrupt's id from it before anything is stored. `new_job_id()` in the store's module is `secrets.token_hex(16)`. An id is a name and never a credential.

### 6. The join digest is one function, and it is over the owner, the session, the kind of join and the work

`join_digest(authority, session, kind, work)` is `digest(["vfs.job.join.1", owner_key(authority), [owner id, id, life], kind, work])`, with three empty strings for no session. Part 6 puts the sorted names of `session.policies` after the life, with an empty list for no session. `kind` is the verb, `cli` or `exec`, and `work` is `call_digest` or a running thing's `inputs_digest()`, both the caller's to give. The function is in `src/vfs/jobs/records.py`, and `digest` is that of `request_keys.py`.

`owner_key` counts names alone (READ, `src/vfs/authority.py:653`). So the same people calling with other scopes join the waiting job, and it is carried on under the scopes it was stored with.

### Storing and joining

### 7. `store_job` reads the index, writes large pages, then inserts the row, and one of rivals wins

`async def store_job(store, stop, *, join, lifetime) -> JobWritten`. `stop.work` must be given.

1. **The read.** One `query` reads the row of the digest that is `interrupted` or `running`. A row that has not lapsed is the answer: `joined` or `running`, with its job. No page is written.
2. **The early pages.** The parts that need pages are cut, and written as decision 14 says, all but the last group.
3. **The commit.** It holds the session (decision 8), inserts the row, inserts the subjects in one statement of at most 192 binds, and inserts the last group of pages. The insert is `ON CONFLICT DO NOTHING` on the partial index, with the predicate written as text, since Postgres matches an index to it only so.
4. **A lost insert.** The same transaction reads the row that won and answers as step 1 does. When that row has lapsed, it deletes it by its id and the revision it read, then, only when that removed the row, its subjects, and inserts again either way: a holder's finish or stop may have landed since the read. By the id alone, a finish that had been answered as stored was then removed; with the revision it stayed (EXECUTED, last). When it is gone, because it ended meanwhile, it inserts again. After `JOIN_TRIES`, 3, it raises `KernelStoreUnavailable` with a retryable `vfs.unavailable`: `the same call kept being stored and ended while this one was made; send it again`.

The words are `stored`, `joined`, `running` and `no_turn`. Part 4 turns `running` into the plan's retryable `vfs.unavailable`, which holds no id of the job.

With no page and no session it is three statements: one read, and two in one commit. A join is one. Twenty equal stops from two stores at once left one row and gave one id on both engines, and so they did where a lapsed row held the digest (EXECUTED, rivals).

The index covers `running` because an index over `interrupted` alone lets a second job in, and then refuses the first its next stop (EXECUTED, [the join probe](probes/part_3_a_join_that_covers_a_job_being_carried_on.py)).

A join writes nothing, so it adds no name to `session_policies`: the job stays the first call's, and goes on under the policies that judged that call. From part 6 on it needs to add none: the names are in the digest, so a job that is joined holds at least the names the joining call would have given.

A caller cancelled before the commit has no job. One cancelled after it has a job it never heard of: the same call made again joins it, a list shows it, and it lapses.

### 8. A stop under a session holds the session's row first and reads its turn second

Where `stop.session` is given, the transaction's first two statements are these.

1. It reads the key of the live session with that owner id, id and life, held `FOR KEY SHARE` on Postgres by `locking(..., shared=True)`.
2. It reads the turn's row by that key and `turn_number`. For `NO_TURN`, 0, this statement is not sent.

Where either finds nothing, nothing is written and the word is `no_turn`.

**They are two statements, and may not be joined into one.** On Postgres a statement that waits for a lock on a row nobody changed goes on with what it read before the wait. The rewind changes the turns and not the session's row. In one statement, 9 of 12 stops were stored under a turn that was gone. In two, none was, on both engines (EXECUTED, lists). `resolve` and `live_numbers` are two statements for the stamps already.

Part 6 reads the life, fills `JobSession` and uses the word. Until then no caller passes a session.

### Carrying on

### 9. A change of state is one conditional update on the revision

| From | To | Function | The guard beside `job_id` and `revision` |
|---|---|---|---|
| none | `interrupted` | `store_job` | the partial unique index |
| `interrupted` | `running` | `claim_job` | `state`, and not lapsed |
| `running` | `running` | `claim_job` | `state`, not lapsed, and `lease_ends_at <= now` |
| `interrupted` | `interrupted` | `stop_again` | `state`, and not lapsed |
| `running` | `interrupted` | `stop_again`, held | `state` |
| `running` | `finished` | `finish_job`, held | `state` |
| `interrupted` | `cancelled` | `cancel_job`, `cancel_session_jobs` | `state`, and not lapsed |
| `running` | `cancelled` | `cancel_job` | `state`; and, when not held, not lapsed and `lease_ends_at <= now` |

Each adds one to `revision`. Each takes the `StoredJob` its caller read, and its state chooses the row of the table. An update that changes no row is lost, and its caller reads the job again. A `StoredJob` in a state the function has no row for, or not held where that is needed, is a `ValueError`: it is a fault of the caller's code.

Each transaction writes the row of `vfs_jobs` before the rows of `vfs_job_subjects`, so two of them never wait on each other in a ring. The destroyer goes the other way, since `expiry_destroyer` removes dependents first. It takes only rows that have lapsed. So it can meet a stop that replaces a lapsed row, and a held finish, cancel or stop made after the lapse, and nothing else. The engine may then end one, and the store's retry runs it again: 180 finishes made after the lapse against 6 chunks of a pass all committed or were lost, some after a retry on Postgres, and left no finished job without its people and no people without a job (EXECUTED, lapse). A pass runs each chunk at snapshot isolation (READ, `src/vfs/kernel_store/destroy.py:225`), so a chunk that waits for a held finish starts over once it commits and leaves the job alone: it removed nothing, with the people still standing and with them gone already (EXECUTED, last).

### 10. `claim_job` lets one of many through, and the claim is a lease of 300 seconds

`async def claim_job(store, job, *, answer: RecordedAnswer | None, lifetime: timedelta) -> StoredJob | None`. It is one commit of two statements: the update of the job, and, when that won, the `lapses_at` of its people's rows. It sets `state`, `revision`, `claims + 1`, `lease_ends_at` to now and `JOB_LEASE_SECONDS`, 300, and `lapses_at` to the lease's end and `lifetime`.

So a claimed job is found, listed and joined as running for a whole lifetime after its lease, and a resume that comes after a lost process is told what is in doubt. Reason: work may outlast its lease. If the job lapsed at the lease's end, the same call made then would be stored as another job, and the work could run twice under two approvals. A job with a lifetime of 10 seconds still answered `running` 305 seconds after its claim, and was in its person's list (EXECUTED, lapse).

- **From `interrupted`**, `answer` is appended to `answers`, and `first_claimed_at` is now. `answer` may be `None`, for a run that ended without its question.
- **From `running`, after the lease**, `answer` must be `None`, and `first_claimed_at` stays. What such a claim may do is part 5's rule.

It returns the job as it now stands, with `held=True`, or `None` when lost. Twenty claims at one revision from two stores let one through. So did twenty second claims after the lease, and none got in before its end. The first claimer's finish then changed nothing (EXECUTED, rivals; the counts of the claims were the same in lapse, where a claim that won was 2 statements and a lost one 1).

No transaction is open while the work runs. Work longer than the lease can be claimed again while it runs, and nothing renews a lease. The honest limit: work that outlasts the lease and the lifetime together loses its record. With the default that is 7 days and 5 minutes. A claimer that renews its own lease is the direction for both, and is not built.

### 11. `stop_again` puts a job back to wait, with or without a claim

`async def stop_again(store, job, stop, *, answers, lifetime) -> JobWritten`. The words are `stored`, `lost` and `no_turn`.

- `stop.interrupt` carries the new interrupt's id and this job's id. It writes the question, the preview, the verb, the path and the count from `stop`. `claims_at_stop` becomes `claims`, `first_claimed_at` and `lease_ends_at` become null, and `stopped_at` is now.
- `answers` is the whole list to keep, or `None` to leave it. A run with no claim passes the old ones and the new one. A run that must record nothing after its claim passes the old ones.
- **`stop.work` given** writes `kind`, `saved` and `fingerprint` again. **`None` leaves them**, for a stop at the empty place. A job of another kind than `call` refuses a `work` of the kind `call`, by `ValueError`, since the plan says it never turns back.
- **`work.journal`** is added after the writes the row names, and never takes their place. A journal that grew shorter is still an addition: the encoding of [part 7](part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md), decision 10, carries its own cut, so an entry read back at a position already taken drops everything from that position on, and part 8 appends `journal.changes()` as it is. A flag that replaced the stored journal would be used by nothing.
- The authority, the owner, the join digest, `created_at`, and the session's owner id, id, life and turn never change. A `stop` of another authority or another job's id is a `ValueError`.
- **`session_policies` grows.** It becomes the names it held and then those of `stop.session.policies` that are not among them, in order. Reason: a line may be judged by a policy of its session at its second question and not at its first, and a job that any of them judged is resumed only through a handle that carries them. The names are read from the `StoredJob`, and the guard on the revision keeps two stops from losing one. A `stop.session` of `None` adds no name. One whose owner id, id, life or turn number is not the job's is a `ValueError`, and so is any session given for a job that has none.
- Where the job has a session, decision 8's two statements come first. On `no_turn` nothing is written, and the caller ends the job with `cancel_job`.

The `lapses_at` of the people's rows is set in one more statement, decision 3's upsert.

### Ending

### 12. `finish_job` stores the result whole, and never raises for a failure of the store

`async def finish_job(store, job, result: bytes, *, lifetime) -> JobEnd`, and the job must be held.

The result is a part like the others: in the row to 64 KiB, in pages beyond. Every group of pages, and then the update with the last group, is a `record_after`. The work has already been done, so a failure is the warning that `record_after` gives, and the job stays `running` until its lease ends. A lost update is `stored=False` with no warning: the job was claimed again or cancelled after the lease, or it lapsed and its row was removed or replaced. The caller reads the job again to learn which, and its own result is still the true answer of the work it did. When the update wins, decision 3's upsert moves the people's rows.

The update sets `saved`, `question`, `preview` and `lease_ends_at` to null, and names no page but the result's. A finished job needs none of them, and a stopped batch's bodies need not be kept for another week.

Decided 2026-12-25: the source cut a result over 1 MiB down to its verdict. It is kept whole, because the plan pages it, and the first caller and a later one then read the same answer.

### 13. `cancel_job` ends one job, and `cancel_session_jobs` ends a session's in the transaction it is given

`async def cancel_job(store, job, *, who: Answerer, reason: str | None, lifetime, result: bytes | None = None) -> StoredJob | None`. It sets `ended`, clears `lease_ends_at`, and returns the job, or `None` when lost. With a `result`, or for the kind `call`, it drops the saved part, the question, the preview and the journal, as a finish does. Otherwise it keeps them, so that part 8 can still work out what a line had printed. When the update wins, decision 3's upsert moves the people's rows.

A result is a part like the others: in the row to 64 KiB, in pages beyond, with every group but the last in a commit of its own and the last in the commit of the update. A failure of the store is raised, since nothing has been carried out.

`async def cancel_session_jobs(store, transaction, life, *, who, reason, lifetime, from_turn: int | None = None) -> int` is called inside a caller's `commit` and opens none. It is two statements of fixed binds at any number of jobs, over `ix_vfs_jobs_session`:

1. The jobs of that life that are `interrupted` and have not lapsed, and whose `turn_number` is at least `from_turn` where one is given, become `cancelled`. It returns how many.
2. The subjects of the jobs of that life that are `cancelled` with that very `lapses_at` get it too.

It drops no part. A job that is `running` is left to finish. It changed 200 of 300 jobs from the second turn of three, and then the other 100 (EXECUTED, lists). Part 6 makes `life` several lives, `lives: Sequence[str]`, cut by `store.key_chunks`; the second statement is then left out where the first changed no row, and `from_turn` is lawful with one life.

**Its caller holds the session's row first**, by the `FOR UPDATE` of a rewind or by the update that frees a removed session's name. Each of the two waits for every stop that decision 8 holds. The close of a removal, which sets `removed_at` alone, does not wait for them, so a cancel in that commit could miss a job. Of the three statements, run on the real `vfs_sessions` of Postgres while a stop's hold stood, the first two waited and the close did not (EXECUTED, lapse).

### 14. `write_pages` commits at most 16 MiB at a time, and `read_pages` says when the job has moved

**Writing.** A write id is `secrets.token_hex(16)`. A page is 1 MiB of the part, and a group is `JOB_GROUP_PAGES`, 16, pages. When several parts are written at one stop, their pages are one sequence. Every group but the last is a commit of its own. The last goes in the commit of the row, after its insert or its update has won, so a stop with little to write leaves nothing behind when it loses. Pages go in by `store.insert_rows`.

So 40 MiB was 40 pages in 3 commits, the row's among them, and the same call again was no commit at all (EXECUTED, pages).

`async def write_pages(store, job_id, part, data) -> PageSet` writes all of one part in commits of its own. `store_job`, `stop_again`, `finish_job` and `cancel_job` share its helper. It is the public form of that helper. No value of this part takes its `PageSet` yet: the part that first stores before it stops adds that field to `JobWork`, and until then its pages are orphans after a day.

**Reading.** `async def read_pages(store, job, part) -> tuple[bytes, ...] | None` gives one item for each write of the part, in order, from the row or from its pages, and an empty tuple when there is none. It is one `query`, with one statement for each 16 pages, by the range of `page_number`. When a page is missing or the bytes do not add up, it reads the job's revision. If that has moved or the row is gone, it answers `None`: the pages were let go while they were being read, and the caller reads the job again. If not, it raises `UnreadableJobError`.

The honest limit: a part is read and written as one value in memory, as part 2 says of a saved call.

### 15. A job lapses `job_lifetime` after it last stopped or ended, or after its claim's lease, and a lapsed job reads as none

`lapses_at` is set to now and the lifetime at a stop, a finish and a cancel, and to the lease's end and the lifetime at a claim. Every read and every guard compares it with `store.now()`, but for the held ones. So what a read answers never depends on whether the destroy pass has run.

A held change made after the lapse is stored where the job's row still stands, and is lost where the row was removed or replaced. Reason: the work was done, and its record is worth keeping where nothing has taken its place.

A time past the calendar is an `OverflowError` in Python (EXECUTED, rows). The sum is taken in one helper that answers the first moment of the year 9999 in its place. That time came back equal from both engines (EXECUTED, rows).

`async def find_job(store, job_id) -> StoredJob | None` is one read by the key, with both inline parts. A lapsed job is `None`, as one that never was.

Nobody is told that a job lapsed.

### 16. Two destroyers remove lapsed jobs and orphaned pages, 16 pages a commit

`AsyncVirtualFileSystem.__init__` registers both after the call log's, with no condition. The `log` option does not matter to them.

**`jobs`** is `expiry_destroyer(jobs, key=job_id, expires=lapses_at, dependents=(subjects.job_id,))`, called with the smaller of the pass's limit and `JOB_DESTROY_ROWS`, 256. Reason for the smaller chunk: a row may hold about a quarter of a mebibyte, and 5,000 of them would be over a gigabyte in one transaction.

**`job_pages`** removes at most 16 pages a call. It reads the keys of the pages written `JOB_ORPHAN_AGE`, one day, ago or earlier that no job's row names, in the order of the index, past the place its `PassCursor` holds. It deletes them by their key, 64 binds, and stages the last one. The test that a row names a page is `NOT EXISTS` of a job with that id whose `pages` contains the write id.

- **The cursor** keeps a pass linear. Without it each call would walk again every page a waiting job still names.
- **The day** protects the pages of a stop still being written. A stop that writes for longer than a day would lose its first ones.
- **The honest limit**: a call stops at its 16th orphan, so between two orphans, and at the end of a pass, one transaction walks every named page in its way, one probe of a job's key for each. That is once a day and for each page once. On Postgres nobody waits for it. On SQLite it holds the file's writer for that walk. The direction is a call that stops after a fixed count of pages visited, which needs a pass that goes on when a chunk removed nothing and staged a place. The docstring says so.
- **16** is what a commit of a stop writes. A delete reads the key and never brings a body to this process.

A pass over 40 pages that a waiting job named, 20 orphaned a day before and 2 just written removed the 20. After a finish it removed the 40. A week later nothing was left (EXECUTED, pages).

A lapsed job's pages go in the same pass as its row, since `jobs` is registered first and they are older than a day, unless `job_lifetime` is shorter.

### Reading

### 17. `list_jobs` gives a page of `Job` values, for the system, for one person or for one session

`async def list_jobs(store, *, state=None, subject=None, owner=None, life=None, after=None, limit) -> JobPage`.

| Given | Rows | Order and key |
|---|---|---|
| neither `subject` nor `life` | every job | by `job_id` |
| `subject`, a principal's id | the jobs that person may answer; with `owner`, an owner key, only those of that owner | by the subject's `lapses_at`, then `job_id` |
| `life` | the jobs of one session | by `job_id` |

- `state` is one state or `None`. A lapsed job is never given. `limit + 1` rows are read. The page is the first `limit` of them, and `next_after` is set when the one beyond was there.
- `next_after` is made from the last row read for the page, decoded or not: its job id, and in a person's list the `lapses_at` of its `vfs_job_subjects` row, written as the microseconds since 1970, a hyphen and the id. An `after` of neither form raises `ValueError("after is not the next_after of a page of jobs")`, which part 5 answers as `vfs.invalid`. So do `subject` and `life` together, and `owner` without `subject`, by `ValueError`.
- It reads no `saved`, `result`, `answers` or `pages`.
- Part 6 adds `shown: Callable[[Authority], bool] | None = None`, lawful only with `life` and asked about each row after it is read, so a page may then hold fewer rows than `limit`.
- A row that cannot be decoded is left out, and one `WARNING` on the logger `vfs.kernel_store.jobs` names its id. One damaged row must not hide every other job.

A person's list visits the rows it returns, and besides them those that `state` or `owner` leaves out. In it a job that is claimed moves toward the end, so one walk may show it twice. A job that finishes, is cancelled or stops again inside its lease moves back by at most `JOB_LEASE_SECONDS`, where one lifetime is in use, so one walk may miss it, and the next one shows it. A walk of one row a page missed a job that finished after the first page, and gave the one that only waited (EXECUTED, last). A session's list visits all of that session's jobs. The system's list visits lapsed rows that no destroy has removed, and the system is who calls `destroy`.

Who is shown which list, the default of `limit` and its bound are part 5's.

### 18. The caller's authority is stored in full and rebuilt through one private door

`authority_record(authority) -> dict[str, object]` in `src/vfs/authority.py` gives `subjects`, sorted by their canonical JSON, `actor`, `provenance`, `narrowing`, `source_identity` and `session_folder`. A principal is `sub`, `kind` and its sorted `scopes`. Every string is exact.

`_authority_from_record(record: Mapping[str, object]) -> Authority` is the way back. It passes `door=_DOOR` once and is listed in `_REBUILD_DOORS`. It takes the record whole and keeps the stored provenance, `edge` included, as decision 12 of the door spec rules. The invariants run on what it builds. A `session_folder` that `_is_session_folder` refuses is a `ValueError` here, since the constructor does not check it (READ, `src/vfs/authority.py:300-326`). `src/vfs/kernel_store/jobs.py` is its one caller.

A `ValueError`, `KeyError` or `TypeError` from it is `UnreadableJobError`. Four authorities, with scopes, a source and a session folder among them, came back equal. The widest set of 64 people was 18,844 characters (EXECUTED, rows).

Reason for the full record and not the names: a resumed call is judged and written down as the caller, and the audit must say how that caller was proven.

### 19. A row that cannot be read is one exception, and it says no more than which job and what

`UnreadableJobError(ValueError)` is raised by `find_job`, `read_pages` and the join's read, for JSON that is not JSON, a missing field, an unknown state or kind, an authority no door would build, or pages that do not add up. Its words are `the stored job {id} cannot be read: {column}`. It never holds the value. Parts 4 and 5 answer it as `vfs.internal`.

There is one format of a row, the store's own number. No row holds a pickle.

### The file system

### 20. `job_lifetime` is an argument of both file systems, 7 days by default, and never `None`

`job_lifetime: timedelta = JOB_LIFETIME` stands after `session_lifetime` in both constructors. `JOB_LIFETIME`, `timedelta(days=7)`, and `checked_job_lifetime(value) -> timedelta` are in `src/vfs/jobs/values.py`. Anything but a `timedelta` above zero raises `ValueError`: `job_lifetime must be a timedelta greater than zero`. `AsyncVirtualFileSystem` keeps it as `_job_lifetime`, which part 4 passes at a stop and part 5 at a claim, a finish and a cancel. The 7 days are ruling 4.

`None` is refused, where the two other lifetimes take it. A question with no end would keep its files' bodies for good.

It is this process's value. Each job carries its own `lapses_at`, so of two processes on one database each gives its own lifetime to the jobs it stores and to those it changes.

### 21. A root that names no place stores no job

`KernelStore` gains `place_named: bool`, `True` when it is built, and `store_for_root` sets it to `False` where the root names no place. `store_job` then raises `KernelStoreUnavailable` with `classified(ErrorKind.unsupported, detail="the root storage names no database for the kernel's records, so a question cannot be kept; make the root storage a database")`, before any statement. The paragraph on producer exclusivity in the docstring of `ErrorKind` gains this producer.

This is the plan's rule. Reason: such a root may outlive the process while its records do not, and a question stored there would be gone when the answer came. A root in memory names its place and keeps its jobs, which end with it, as the how-to says.

A failure of the store in any function but `finish_job` is raised as `KernelStoreUnavailable`, whose `error` parts 4 and 5 answer with.

## Cost

The multiplier is the stop: 1,500 a day, 37,500 at the ceiling, about 5 a second at peak.

| What | Statements | A day |
|---|---|---|
| A call that is not stopped | 0 | 0 |
| A stop, small | 1 read; 2 in one commit | 4,500; ceiling 112,500 |
| The same through a session | 2 more | |
| A join | 1 read | |
| A resume | find 1, claim 2, finish 2 | 7,500; ceiling 187,500 |
| A stop again | 2, and 2 more through a session | |
| A stop of 40 MB | 40 pages, 3 commits | rare |
| A page of a list | 1 | in proportion to its rows |
| A rewind or a removal of a session | 2 | a person's act |
| A destroy pass | 1 commit for each 256 rows of jobs and subjects, 1 for each 16 pages, 2 that find nothing, and one probe of a job's key for each page a job names | once a day |

The plan counts 3 statements a resume. The other two move the people's rows to the new lapse, at the claim and at the finish, which decision 3 needs.

- **Rows standing**: 10,500 jobs, 262,500 at the ceiling, and as many subjects for a call of one person.
- **Budgets**: no statement grows with a batch. The largest are the subjects' insert and upsert, 192 binds, and the pages' delete, 64. Pages go through `insert_rows`, which cuts by the live parameter budget. No `IN` list of ids is sent.
- **Locks**: each commit locks one job's rows, for a commit. On Postgres a rival of the same digest waits for the first stop's commit, 16 MiB at most. A stop through a session shares its session's row with every other stop and with the flushes of stamps, and only a rewind or a removal waits for it. No read verb touches the three tables or waits on them.
- **On SQLite** each commit takes the file's one writer. Behind a batch it waits its four tries and is then refused as unavailable, as every kernel record is.
- **Memory**: one group of pages is copied at a time, beside the part itself.

## Left as it is

- **`Call.job_id`** and `vfs_calls.job_id`, which part 4 fills.
- **The functions that end a session.** Part 6 calls `cancel_session_jobs` from them.
- **`DESTROY_CHUNK`** and `expiry_destroyer`.
- **`_record_place_of`**: sessions and the call log of a root that names no place stay in memory.

## Tests

Each is written first and seen failing. A test of the store runs on `BOTH_ENGINES`: a SQLite file, and the Postgres leg on asyncpg and on psycopg 3 (READ, `tests/support/kernel_store.py`). Time is moved by `SteppedClock`. `tests/support/job_records.py`, new, makes a `JobStop`.

`tests/kernel_store/test_jobs.py`, new:

- `test_a_stop_is_one_read_and_one_commit_and_reads_back_whole`: 3 statements; `find_job` equals what `store_job` answered, field by field, with a NUL, a lone surrogate and 64 subjects; an authority that names one person twice is stored with one row of people, and is claimed.
- `test_the_same_call_joins_the_job_that_waits_and_is_refused_while_it_runs`: 1 statement each, 0 pages, 1 row; another owner, session, kind of join and work are each another job; a finished, a cancelled and a lapsed job are not joined.
- `test_twenty_equal_stops_from_two_stores_leave_one_job`: 1 row and 1 id; again where a lapsed row holds the digest, with no subject of a missing job left; on Postgres, a held finish made between the read of a lapsed row and its delete is stored and stays.
- `test_a_digest_that_never_settles_is_refused_and_may_be_sent_again`: with the read made to find nothing, 3 inserts, then a retryable `vfs.unavailable`.
- `test_every_change_of_state_is_guarded_by_the_revision`: for each row of decision 9's table, 1 row changed, then 0 for the same value again; a state with no row in the table, and one not held, are `ValueError`.
- `test_one_of_twenty_claims_holds_the_job`: once from `interrupted`, once after the lease; none inside it; the first claimer's finish is not stored.
- `test_a_second_claim_is_known_by_the_counts`: `claimed_again` after one claim, two, a stop and one more; `first_claimed_at` stays through the second and is null after a stop.
- `test_a_claimed_job_outlives_its_lease_by_a_lifetime`: a lifetime of 10 seconds; at 305 seconds the same call answers `running`, `find_job` and the person's list give the job, a second claim wins, and a finish by its holder is stored; a job claimed 60 seconds before a lapse of 7 days is still found a day later; each claim is 2 statements, and a lost one is 1.
- `test_a_held_change_after_the_lapse_puts_its_people_back`: a pass is stopped after the chunk that removed the people of a lapsed running job; a held finish, a held stop and a held cancel are each stored, and the person's list shows each job; where the job's row has gone too, each is lost and no row of people is made.
- `test_a_job_that_stops_again_keeps_its_work_or_takes_new_work`: with and without a claim; the answers left and replaced; `call` to `line`, and `line` to `call` refused; the journal added to; the subject's lapse moved; a job stored with no policy of its session and stopped again with one names it, a third stop with another names both, and one with none names both still; a stop of another life or turn, and one with a session for a job that has none, is a `ValueError`.
- `test_a_job_is_not_stored_under_a_turn_that_is_gone`: `no_turn` for a session removed, one of another life and a missing turn; 0 rows and 0 pages; turn 0 is stored.
- `test_a_stop_against_the_rewind_of_its_turn_leaves_no_job_waiting`: the stop is held at a seam until the rewind holds the session, and the reverse; 0 jobs wait under the turn. It fails on Postgres when decision 8's statements are one.
- `test_a_sessions_cancel_is_two_statements_in_the_callers_transaction`: 300 jobs in three turns, with and without `from_turn`; a running and a lapsed job untouched; a rollback leaves all.
- `test_a_finished_job_keeps_its_result_and_lets_the_rest_go`: a small result, and one of 17 MiB in 2 commits; the row names no other page. A finish after another claim, after a cancel and after its row is gone is `stored=False` with no warning.
- `test_a_finish_that_cannot_be_written_warns_and_leaves_the_job_running`: at the first group and at the last.
- `test_a_cancel_keeps_what_a_line_had_and_drops_what_a_call_had`: and a result of 17 MiB given to `cancel_job` is in 2 commits and reads back equal; a failure of the store at either is raised, and the job still waits.
- `test_pages_are_written_in_groups_and_the_last_goes_with_the_row` (`slow`): 65,536 bytes in the row and 65,537 in one page; 40 MiB in 3 commits and never more than 16 pages in one; read back equal in 3 statements; a stop that loses at the insert leaves the early groups and not the last.
- `test_pages_let_go_while_they_are_read_answer_none`, and with the revision unmoved raise.
- `test_a_lapsed_job_is_found_by_nothing_before_it_is_destroyed`: `find_job`, each list, the join, a claim and a cancel.
- `test_a_pass_removes_lapsed_jobs_and_orphaned_pages_and_no_other`: the probe's plan; at most 16 pages and 256 rows a commit; each page read once in a pass, by the statements' binds.
- `test_a_persons_list_seeks_past_what_has_lapsed`: 3,000 lapsed and 5 waiting; the plan names `ix_vfs_job_subjects_principal` with a bound on `lapses_at` on SQLite, and the scan of it gives 5 rows on Postgres.
- `test_a_list_is_paged_by_its_key_and_shows_each_job_once`: the three lists, two jobs that lapse at one moment, `state`, `owner`, a wrong `after`; a page whose last row cannot be decoded still gives the `next_after` of that row; a job that finishes inside its lease between two pages is in the next walk, and one that only waits is in both.
- `test_a_job_that_cannot_be_read_is_named_and_hides_no_other`: one column at a time made wrong; the words hold no stored value; the list gives the others and logs once.
- `test_a_root_that_names_no_place_stores_no_job`: `vfs.unsupported` and 0 statements; a root in memory stores one.

`tests/jobs/test_records.py`, new: `test_a_join_digest_moves_with_each_thing_it_is_over`: and not with a scope, a source or the order of subjects. `test_a_stored_job_is_a_public_job`: each state; a question only while it waits; `asked_for` leaves out a service; a person named twice with different scopes is one id. `test_a_recorded_answer_comes_back_equal_from_its_text`: the keys of the object, a `value` beyond ASCII, and the time in UTC.

`tests/test_authority.py`: `test_an_authority_comes_back_equal_from_its_record`: every door, `edge` included; a record with an unlawful name, a system actor with a subject, a missing field and a folder outside `/tmp` are refused.

`tests/models/test_kernel_rows.py`: `test_the_three_tables_of_a_job_keep_their_columns_keys_and_indexes`, and the predicate of the join's index on each engine.

`tests/base/test_job_lifetime.py`, new: `test_a_job_lifetime_is_a_timedelta_above_zero`, on both faces: `None`, 0, a negative one and an `int` refused; 7 days by default. `test_a_destroy_of_the_roots_trash_removes_lapsed_jobs`: 1 job, its subjects and its pages; a mount's own trash head removes none; `log=False` changes nothing.

Existing tests that change:

- `tests/models/test_kernel_rows.py:60` and `:74`; `tests/kernel_store/test_store.py:680`, `:1594` and `:1611`: the names to drop and the number.
- `tests/test_call_log_lifetime.py:263`, `:528` and `:941`: the list of destroyers gains `jobs` and `job_pages`. The second one's name then says too much, and becomes `test_no_log_lifetime_registers_no_destroyer_of_the_log`.
- `tests/lint/test_code_shape.py`: the rung of `vfs.jobs.records`.
- `tests/base/test_authority.py` holds the new door with no change (READ, `:467-483`).

No right of a file changes, so there is no leak test of rights. The test of the three lists holds that a person's list shows no other person's job.

## Scope

**In.** One pull request, green at its end.

- New: `src/vfs/kernel_store/jobs.py`; `src/vfs/jobs/records.py`; the tests named; `tests/support/job_records.py`.
- Changed: `src/vfs/models/kernel_rows.py`; `src/vfs/kernel_store/store.py` (`place_named`); `src/vfs/authority.py` (the record and its door, and `people_of`); `src/vfs/jobs/values.py` (`JOB_LIFETIME` and its check); `src/vfs/result_errors.py` (a docstring); `src/vfs/base.py` and `src/vfs/sync.py` (`job_lifetime`, and the two destroyers in `base.py`); the tests listed; the pages below.

`base.py` imports the two makers, `jobs_destroyer()` and `job_pages_destroyer()`, and no SQLAlchemy, as the lint asks.

**Out.**

- The stop, the interrupt's id, the digests of the question and of the step, the words of each refusal, `Call.job_id`: part 4.
- `resume`, `jobs`, who may answer, when a claim is taken, what a second one may do, the check of `limit`: part 5.
- Filling a session's columns, `REWIND_CANCEL_REASON`, and each call of `cancel_session_jobs`: part 6.
- What a journal's bytes are: part 7. When they are stored: part 8.

## What the docs must say

- **[The kernel's store](../../documentation/maintainers/kernel-store.md)**: a section "What a job keeps", with the three tables, the order of a stop, the claim and decision 8's rule of two statements. "What the kernel registers" lists five destroyers: it says two today, and `call_claims` is a third already (READ, `src/vfs/call_log.py:516`). "Not built yet" says that no public call stores a job until part 4.
- **The docstrings of both file systems** describe `job_lifetime`: how long a question waits and how long an ended job is kept, that `destroy` of the root's trash removes both, that the lifetime should be longer than the longest work an answer may start, since a running job is kept for its lease and one lifetime, and that no call stores a job yet. Part 4 takes the last clause out.
- **The module docstring of `jobs.py`** shows the four calls of the example above.
- The how-to, the planned page and [the production guide](../../documentation/how-to/take-vfs-to-production.md) already say what this makes true, and are not changed.

## Earlier decisions this reverses

- The job source's decision 4: the part `paths`, `session_key` as the name of a session, `attempts`, and pages with no write id.
- Its decision 6, one commit for all: pages first, by the plan.
- Its decision 24, `JOB_RESULT_BYTES` and a result cut to its verdict: the result is whole.
- Its decision 26, a fingerprint of a step: the join digest, by the plan.
- Its decision 35, one update: two, with the subjects' rows, and by the session's life.
- [The plan](plan.md), in two places: the person's index is by the lapse, and a resume is five statements.

## Not checked

- Nothing was built in the tree. The prototype holds the columns the statements read, and not all of decision 2's, and the text of an item of `answers` was not written. `stop_again`, `cancel_job`, the list of a session and the system's were not run.
- Postgres ran on version 16 alone. The rule of decision 8 is that of READ COMMITTED in every version (INFERRED).
- The two orders of locks of decision 9 were run for a finish against the pass. A held stop, a held cancel and a stop that replaces a lapsed row were not. The names of a session's policies were joined in Python alone, and no stop wrote them.
- How long the last call of a pass holds SQLite's writer over many named pages was not measured.
- The planner of Postgres read the 3,305 rows of `vfs_jobs` whole and joined them, since the table is small. Its plan at 262,500 rows was not seen.
- That a cancel in a removal's close misses a job follows from the lock that does not wait. The miss itself was not made.
- No existing test was run. The ones that change were found by a search for the number, the names and `_destroyers`.
- A write of a part over 40 MiB was not made.
- The share of calls that are stopped is the plan's assumption.

## Choices to confirm

1. **`job_lifetime=None` is refused.** The other side takes it as "never", as the two other lifetimes do. Taken because a question keeps its files' bodies, and `None` can be allowed later.
2. **A person's list is ordered by when each job lapses, the longest waiting first.** The other side is the newest first, as an inbox. Taken because it seeks past what has lapsed and a job that only waits is never missed while it is paged. The order of a page is not promised until part 5 publishes it.
3. **A finished job is kept `job_lifetime` from when it finished.** The other side counts from when it stopped, so that who answered is kept 7 days and no longer. Taken because the planned page says so, and because an answer given on the last day could otherwise not be asked for again.
4. **A result is kept whole at any size.** The other side cuts it to its verdict over 1 MiB. Taken because a second reader then reads what the first did, and a bound can be added later.
5. **A call that joins a waiting job adds no policy's name to it.** The other side adds the names of the policies that judged the second call, so that the job is then resumed only through a handle that carries them. Taken because a join stays one read, and the job is the first call's, which none of them judged; an update can be added later.

## One line

A job is one row in the root's database, with its large parts in pages written before it and its people in rows beside it; an index lets one of equal calls in, a revision lets one resume at a time hold it, and a pass removes it once it has lapsed.
