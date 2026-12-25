# An error line and its flag agree about a retry, and a time carries its zone

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-2-spec-review.md) is answered in the text. Nothing is built. It is part 2 of [the plan](plan.md), and it belongs to spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves the promise that every failure is a classified answer, and no roadmap story asks for it by name. It is made from [a refusal that no retry helps](../2026-12-03-a-refusal-that-no-retry-helps-does-not-read-retry-shortly/spec.md), [a server too old to serve](../2026-12-04-a-server-too-old-to-serve-is-not-told-to-retry-shortly/spec.md) and [a time carries its zone](../2026-12-07-a-time-on-an-answer-carries-its-zone-on-every-engine/spec.md). The draft of 2026-12-10 on the branch `claude/cool-dijkstra-cxradg` gave a list of producers and nothing else. This part waits on no other. Parts 3, 4 and 5 wait on it.

EXECUTED marks a fact shown by a probe that is named beside it. READ marks a fact read at `path:line` at `0b0dbfda`, and a path with no folder is under `src/vfs/`. INFERRED marks a conclusion that was not run.

## The outcome wanted

An agent reads the text of an error, and a program reads its fields. Both are told the same thing about sending the call again.

A server too old to serve is refused so:

```text
ERROR: Deployment cannot serve: this postgresql server is version 14.0, older than 15, the oldest vfs supports — The deployment must change before this call can succeed; tell the person who runs it. (retry: never)
```

```python
error = answer.errors[0]
assert error.kind is ErrorKind.deployment  # "vfs.unavailable.deployment"
assert error.retryable is False
assert error.retry_class is RetryClass.never
```

A file system that was closed says "The same call sent again would answer the same, or repeat a change; act on what the message says, or report it. (retry: never)", and its flag is false. A mount whose connection failed under a read says "(retry: transient)", and its flag is true. A shell line that its deadline stopped part way says "(retry: never)", because what it changed before then stands.

One grant has one time, whichever verb answers it and whichever engine holds it:

```python
written = (await fs.grant("/docs", "ann", "read")).grants[0]
rows = (await fs.grants("/docs")).grants
listed = next(row for row in rows if row.principal_id == "ann")
assert written.granted_at == listed.granted_at
assert listed.granted_at.utcoffset() == timedelta(0)
```

## Builds on

- **`classified`**, the one constructor of an error in vfs (`result_errors.py:635-683`), and `KIND_CONTRACTS`, which gives each kind its phrase, its retry class and its hint.
- **`kind_family`**, which reads an unknown kind as its longest known prefix. So a new child of `vfs.unavailable` reads as `vfs.unavailable` to an older reader.
- **The column types of `models/rows.py`**: `BytewiseString`, `ULIDKey` and `ULIDBytes` are SQLAlchemy `TypeDecorator` classes, each the one place where its value is converted.
- **`slice_rows`** (`storage/slicing.py:130-137`), which reads `unavailable` with a false flag as a body that was not verified.
- Nothing of another part.

## Terms

- **The flag**: `ResultError.retryable`, a field that is sent on the wire.
- **The retry class**: `never`, `transient` or `refresh`, the advice of a kind's contract. `ResultError.retry_class` answers it. It is not sent.
- **The line**: one error as text, made by `_error_line` in `results/render.py`. It ends with a hint and with `(retry: <class>)`.
- **A producer**: a place in `src/vfs` that calls `classified`.
- **An advisory**: an error of severity `warning` or `info`. The answer it rides on succeeded.
- **A carrier**: a small record of the MCP client, such as `CallOutcome`, that holds a kind and a detail until an error is built from them.
- **A naive time**: a Python `datetime` with no zone. An aware one has a zone.

## What the code does today

**The line does not read the flag.** `_error_line` prints the class of the kind's contract (READ, `results/render.py:921`). `classified` gives the flag false unless it is told otherwise (READ, `result_errors.py:643`). So a timeout built with no flag prints `(retry: transient)` beside `retryable=False` (EXECUTED, [part_1_which_producers_leave_the_retryable_flag](probes/part-1/part_1_which_producers_leave_the_retryable_flag_output.md)).

**Most producers of a transient kind say nothing of the flag.** 34 of the 56 producers of `unavailable` leave it at its default. So do 16 of 17 of `backend_unavailable`, all four of `timeout`, and the one each of `busy` and `cancelled`. 17 of the 18 calls that choose their kind while running leave it too (EXECUTED, the same probe). That is 73 calls, and 16 of them build an advisory (EXECUTED, [part_2_which_side_each_producer_takes](probes/part-2/part_2_which_side_each_producer_takes_output.md)).

**Some of those a retry can clear, and some it cannot.** A failed transport under a read is one kind of case. A server that is too old, a closed file system and a write already committed are the other. Today one false flag stands on all of them.

**Which form a time has depends on the engine, the driver and the verb.** EXECUTED, [part_2_what_zone_each_time_on_an_answer_holds](probes/part-2/part_2_what_zone_each_time_on_an_answer_holds_output.md), with the Postgres session of psycopg in the zone Asia/Kolkata:

| Where the time comes from | SQLite | asyncpg | psycopg |
|---|---|---|---|
| `stat`, `read`, `ls`, `tree`, `glob`, `versions`, the trash, `grants` | no zone | UTC | the zone of the database session, `+05:30` here |
| `vfs.deleted_at`, the text that a refusal of a deleted path carries | no zone | `+00:00` | `+05:30` |
| `grant`, `add_member`, `delete`, a keyed `grant` sent again | UTC | UTC | UTC |
| One grant's time, from `grant` and from `grants`, equal | no | yes | yes |

The driver's part is new here: the source spec took it that every Postgres time was as asyncpg gives it. Under psycopg the instants compare equal and their text differs.

**Two places add the zone by hand.** `_utc` in `storage/backends/database/replays.py:489` does so for a kept answer's two times (used at `:318` and `:329`), and `as_utc` in `storage/backends/database/cutoffs.py:27` does so for an instant that a caller gave. The kernel store takes `as_utc` from there, and its session and turn answers are aware already (READ, `kernel_store/store.py:82`).

## The problem

An agent acts on what the line says. "Retry shortly" beside a server that must be upgraded costs a call each time it is obeyed, and at 150,000 calls a day a loop of refused calls is work for the database and not an answer. The other direction is as bad: a program that reads `retryable=False` on a dropped connection gives up a call that would have succeeded.

A program that wants to tell "the person who runs this must act" from "wait a little" has only words to read, because all of them are `vfs.unavailable`.

A caller who sorts or subtracts times meets a `TypeError` on SQLite and none on Postgres. A test written on SQLite then passes for the wrong reason.

## Decisions

### 1. Three kinds are added beneath `vfs.unavailable`

Decided 2026-12-25 by the plan. Each is a member of `ErrorKind`, in the group "runtime liveness", after `in_doubt`, and a row of `KIND_CONTRACTS`:

| Member | Value | Class | Phrase | Hint |
|---|---|---|---|---|
| `deployment` | `vfs.unavailable.deployment` | `never` | `Deployment cannot serve` | `The deployment must change before this call can succeed; tell the person who runs it.` |
| `corrupt` | `vfs.unavailable.corrupt` | `never` | `Store damaged` | `The store's own records are damaged; tell the person who runs it to repair or re-provision it.` |
| `database_busy` | `vfs.unavailable.busy` | `transient` | `Database busy` | `Another writer held the database; send the same call again shortly.` |

The `path_means` of each is `None — source carries the mount`. The hint speaks to an agent, which cannot upgrade a server and can tell someone. The member is `database_busy` and not `busy`, because `ErrorKind.busy` is a mount point in the way.

`database_busy` has no producer in this part. Part 3 gives it its first. It is added here so that the count of kinds and the tables that hold every kind change once.

Four places hold a list of kinds, and each takes the three:

- `ERRNO_OF` in `programs/caller_files.py`: each is `Errno.EIO`, as every other child of `unavailable` is.
- `_STORAGE_AWAY` in `base.py:415`: it matches a kind exactly (`:1600`, `:1615`), so a session whose store answers `deployment` would otherwise be read as a session that does not exist.
- `THE_FAMILY` in `tests/shell/test_refusal_words.py:37`.
- The docstring of `ErrorKind`, whose text states what each kind means.

Nothing else needs them. `base.py:7315`, `call_log.py:1348`, the shell's words (`shell/invocation.py`) and the exit status 126 (`results/execution.py:507`) read a prefix or a parent (READ).

### 2. A refusal that only the person who runs the deployment can clear is `deployment`

Decided 2026-12-25 by the plan. The detail and the data of each stay as they are. Only the kind changes:

| Place | What it refuses |
|---|---|
| `engine.py:598`, `_refuse_old_server` | a server older than the oldest supported |
| `engine.py:637`, `_probe_vector_function` | a missing cosine distance function |
| `engine.py:659`, `_probe_text_encoding` | a SQLite file in UTF-16, `vfs.unavailable.schema` today; `data` keeps `found` and `expected` |
| `schemas.py:167`, `:173`, `:186`, `:204` | a missing schema, and a privilege the role lacks, at first touch |
| `kernel_store/store.py:1072`, `_classify` | a privilege the role lacks on the kernel's tables |

The first four rows are under `storage/backends/database/`. The encoding leaves `schema_mismatch`, because that kind's hint speaks of a version of the tables, and no version of vfs would serve the file.

A privilege refused inside a running verb is still `vfs.internal` after this part. Part 3 moves it.

### 3. A store whose own records are damaged is `corrupt`

Decided 2026-12-25 by the plan. Two refusals move, both under `storage/backends/database/`: `engine.py:729`, a store with some of its tables and not the rest, and `meta_row_missing` at `retention.py:106`. The detail of each stays.

### 4. The default of the flag follows the kind

Decided 2026-12-25 by the plan. `classified` takes `retryable: bool | None = None`. `None` gives true where the kind's class is `transient`, and false for `never` and for `refresh`.

**`classified` raises `ValueError` where it is given `retryable=True` for a kind of class `never`.** The words are `f"{kind} is never retryable: its contract says no retry can help"`. The precedent is the `ValueError` for a missing detail, four lines below: a producer that breaks the contract has a bug. No producer does so today (EXECUTED on every node of [the prototype's run](probes/part-2/part_2_which_tests_change_under_the_prototype_output.md); READ for the calls that pass `True`).

**The field keeps its default, false.** An error built with `ResultError(...)`, by a host's own storage or read from a peer's text, says what it was given. An absent flag is read as false, so vfs never invents advice to send a call again. An error read from the wire is not refused, whatever its flag and kind.

### 5. The line and the class follow the flag where the flag is false

Decided 2026-12-25 by the plan, and it reverses an archived rule, named below. `ResultError.retry_class` becomes the one place that knows the rule:

| The kind's class | Flag true | Flag false |
|---|---|---|
| `transient` | `transient` | `never` |
| `refresh` | `refresh` | `refresh` |
| `never` | `never` | `never` |
| an unknown kind | `None` | `None` |

`_error_line` prints `error.retry_class` in place of `contract.retry_class`. `_error_hint` answers one constant of `render.py` where the error's class is `never` and its contract's class is `transient`:

```python
_NEVER_HINT: Final = (
    "The same call sent again would answer the same, or repeat a change; "
    "act on what the message says, or report it."
)
```

This is tested first in `_error_hint`. The one special hint there is for `not_found`, whose class is `never`, so the two never meet.

One constant serves a closed file system, a mount point in the way, a change already committed and a tool that may have run, because in each the detail says what is so and the hint says why a second send does not help. It gives a reason and a way out, and forbids nothing, for two cases: a detail that names nothing to act on, as a storage that broke its contract gives, and an advisory of a search that worked. A hint for each case would be a second place to write the detail. The lost hints are "Remove the mount first, then retry" for `busy`, whose detail says "unmount first" already (READ, `base.py:6432`), and the two of `timeout` and `cancelled`, where the call may still be running.

`refresh` keeps its line whatever the flag, because "read again, then retry" is not advice to send the same call. A `conflict` keeps the flag its producer sets.

The roll-up of many errors already groups by kind, severity and flag (READ, `results/envelope.py:530-542`, `:1005-1023`), so a rolled line is right without a change.

### 6. Each producer that takes the default today has a stated side

The rule, in one sentence: **a producer passes `False` only where what it saw says that the same call cannot succeed until something is changed, or must not be sent twice.** An unknown cause keeps its kind's class. EXECUTED: [the probe](probes/part-2/part_2_which_side_each_producer_takes_output.md) holds this table against the tree, prints the side of all 73 calls, and fails if a place it names holds no such call.

**These 28 pass `retryable=False`:**

| Place | Why |
|---|---|
| `cursor.py:218` | a storage's page did not move past its cursor; it breaks its contract each time |
| `kernel_store/store.py:766`, `:839`; `mounts.py:773`; `sync.py:1086`, `:1095`, `:1104`; `storage/backends/database/core.py:255` | the file system, or the storage, is closed until it is started |
| `base.py:6432` | a mount point is in the way; unmount first |
| `base.py:1439` | the fork is stored; the detail says to open it, and a second fork is refused as existing |
| `base.py:3827` | the run ended and only its output was not saved; sending it runs it again |
| `kernel_store/sessions.py:554`, `:803`, `:806` | the removal is committed and its ending is not; the detail names `destroy`, which ends it. The same call is refused as busy for an hour, `SESSION_CLOSE_GRACE`, before it can finish the ending (READ, `kernel_store/sessions.py:525-528`, `session_records.py:68`), so "retry shortly" would be a loop |
| `kernel_store/store.py:395` | the change is committed, and its record may not be |
| `pairs.py:672`; `programs/caller_files.py:1023`; `views.py:154`, `:157`; `tool_input.py:709` | a storage answered without what its contract promises; `programs/caller_files.py:1023`, which has no detail today, gains `the storage answered a window without the bytes asked for` |
| `storage/backends/database/embed.py:664` | the mount has vectors and no provider that made them |
| `storage/backends/database/engine.py:431`, `:992` | an advisory about planner statistics; the write is committed |
| `storage/backends/database/indexing.py:330` | an advisory; this host could start no process to parse in, and the pass is done |
| `storage/backends/database/integrity.py:240`; `storage/backends/database/point_reads.py:358` | stored text that is not UTF-8 |
| `storage/backends/database/signals.py:232` | an advisory whose words say to run `rebuild` |
| `tool_context.py:2156` | the tool's call has ended, and a change in flight may have landed |

**Two choose by what was asked.** `storage/dispatch.py:145`, a transport that failed under a call to a storage, passes `retryable=op not in WRITE_GATED_OPS | EXEC_OPS`: a read can be sent again, a change may have landed, and a thing that `exec` runs may have run. A storage "runs the thing once for each call it is sent; the verb takes no request key" (READ, `storage/protocol.py:608-609`). `tool_input.py:314` passes `isinstance(cause, ToolNotStartedError)`: true where the tool never got a place, and false where it may still be running.

**Three choose by whether a line or a program had started.** What a line or a program changed before it was stopped stands, and the same call sent again changes it again. EXECUTED, [the stopped-call probe](probes/part-2/part_2_what_a_call_stopped_part_way_is_told_output.md): a line that appends to a file and then meets its deadline, sent twice, leaves two lines in the file.

- `shell/budgets.py:254` and `:256`: `ended_fact` gains the keyword `started: bool = True`, and passes `retryable=False if started else None` for `cancelled` and for `timeout`. `_timed_out` in `shell/host.py:684`, the answer of a line stopped before its machine was made, passes `started=False`. The call at `shell/host.py:812` keeps the default, so a line whose deadline passes between its machine and its first command is false too.
- `programs/words.py:300`: `_error_of` passes `retryable=False if ended.end is End.deadline else None`. `End.not_started`, a run whose deadline passed before it got its place, keeps true. A run stopped while it waits for its program's image is `End.deadline`, and so false; that is the safe side, and the end does not tell the two apart.

A line or a program that only read is marked false as well. vfs does not work out what a stopped line changed, and a wrong true repeats a change where a wrong false costs a look.

**Nine carry a flag from an MCP carrier.** Decision 7 has them.

**Eight move to a kind of class `never`**: the seven of `deployment` and the one of `corrupt` above that take the default. `engine.py:659` and `retention.py:106` are the other two of decisions 2 and 3, and pass their kind or their flag today. `retention.py:106` drops its `retryable=False`, which its new kind implies.

**The other 23 take the default.** Of these, 18 become true:

- a transport or a store that failed under a question of rights: `base.py:4372`, `:6712`; `mounts.py:420`, `:443`, `:470`; `views.py:151`; `mcp_servers/fanout.py:226`;
- a race that the next try does not meet: `storage/backends/database/backend.py:1734`, `:2259`; `tool_input.py:652`;
- a deadline that passed before the work began: `mcp_servers/batch.py:334`; `tool_input.py:320`;
- an advisory that the same call finishes or repairs when it is sent again: `base.py:1685`, `:1692`, `:2837`; `manual_search.py:654`; `mcp_servers/directory.py:149`; `storage/backends/database/replays.py:439`.

Five choose their kind while running, and the default is right for each kind they can choose: `base.py:4366`, `mcp/testing.py:454`, `rewind.py:919`, `shell/host.py:756` and `storage/backends/database/replays.py:495`.

A call that passes the flag today keeps what it passes.

### 7. A call of an MCP tool that may have run is never marked for a retry

`PoolRefusal` (`mcp_servers/pool.py:81`), `CallOutcome` (`owner.py:113`), `ResourceReadResult` (`snapshot.py:182`) and `ReplyRefusal` (`reply.py:119`) each gain a last field `retryable: bool | None = None`. `CallErrorClassification` (`transport.py:174`) gains a last field `retryable: bool = False`, since each of them describes a call that was sent. The nine places hand the field to `classified` as it is: `mcp_servers/batch.py:180`, `:337`; `call.py:356`, `:417`, `:493`; `directory.py:529`, `:1038`; `fanout.py:851`; `tool_edges.py:306`. `_fixed_refusal` in `call.py:416` gains the keyword `retryable: bool | None = None`, and its callers that hold a `PoolRefusal` pass that record's. `CallOutcome.unsent`, `_committed_unsent` and `registry.py:377`, `:397` pass it on in the same way.

These carry `False`:

| Place, under `mcp_servers/` | Why |
|---|---|
| `owner.py:1058`, from `classify_call_error`; `owner.py:1034`, from `classify_credentialed_refusal` | the request was sent; the flag is the classification's |
| `owner.py:533`, where `cmd.entered` is true | the words say that the tool may have run; where it is false the flag stays `None` |
| `_withheld` (`owner.py:1337`) and `ECHO_READ_DETAIL` (`owner.py:941`) | the reply held a credential, and the next one will |
| `owner.py:403`, `:461`, `INBOUND_TOKEN_DETAIL`; `pool.py:375` | the store hands out the caller's own token; the host must change it |
| `owner.py:958`, a read refused by `classify_credentialed_refusal` | a server that answers 401 or a redirect to its own credential |
| `reply.py:193`, `:237`, `:246` | the tool ran and its reply could not be read |
| `call.py:299` | no call of this file system is in progress; a defect of the caller's code. Its detail becomes `the call was not sent: no call of this file system is in progress` |

**One answer to a sent call can be true**: the branch of `classify_call_error` for a status from 400 to 499 (`transport.py:847`) passes `retryable=obs.is_session_expired() or status == 429`. An expired session was not found and a rate limit is judged before the work, so in each the server did not take the request.

**408 is false.** The standard says that it means a request that was not received in time. Ordinary timeout layers send it for a handler that ran too long, and the handler is the tool: `TimeoutLayer` of `tower-http` 0.6.2, a common layer of Rust web servers, does so (READ in its source for [the review](reviews/part-2-spec-review.md), H3). So the tool may have run.

**The warning of a reply whose blocks could not be saved** (`call.py:389`) is copied with `retryable` false as well as its severity: `model_copy(update={"severity": Severity.warning, "retryable": False})`. The tool ran, and the same call would run it again. The write that failed is vfs's own, and the caller has no smaller call to send in its place. EXECUTED, [the stopped-call probe](probes/part-2/part_2_what_a_call_stopped_part_way_is_told_output.md): today that warning carries the write's own true flag beside a successful answer.

Every other carrier keeps `None`. A server that is disconnected, not reached or slow to open, a store that failed, a read that failed, and lists too large to hold for another caller are each `transient`. The last can clear when another caller's lists are let go.

`_run_claim_commit` (`call.py:447-452`) turns a failure of the kernel store into an outcome. It carries `exc.error.kind` where that kind is one of `schema_mismatch`, `deployment` and `corrupt`, held in one frozenset, in place of `schema_mismatch` alone. For `in_doubt` it answers `unavailable` with the flag at its default, since nothing was sent and the next call makes a claim of its own. For any other kind it answers `unavailable` with `retryable=exc.error.retryable`.

### 8. An advisory of a transient kind states its flag

A `classified` call that names a member of class `transient` and passes `severity=` must pass `retryable=` too. `tests/lint/test_code_shape.py` holds it, over the syntax tree of `src/vfs`. The reason: an advisory rides on an answer that succeeded, and there "send the call again" may repeat a change. That is a question to answer at each, and a default hides it.

Six calls that take the default by decision 6 therefore write `retryable=True`: `base.py:1685`, `:1692`, `:2837`; `manual_search.py:654`; `mcp_servers/directory.py:149` and `storage/backends/database/replays.py:439`. The other advisories pass `False` by decision 6 or pass the flag today.

The check reads calls of `classified`. It does not see an error that is made a warning by `model_copy`; decision 11 rules those.

### 9. Every stored time of a mount is read as UTC with its zone

Decided 2026-12-25 by the plan. `models/rows.py` gains one class, and `_timestamp()` answers it:

```python
class UTCDateTime(TypeDecorator[datetime]):
    """An instant, bound and answered in UTC with its zone on every engine."""

    impl = DateTime(timezone=True)
    cache_ok = True
```

`process_bind_param` and `process_result_value` do one thing through one helper: `None` stays `None`, a naive time is given the zone UTC, and an aware one is converted to UTC. The first covers SQLite, which stores the text with no zone. The second covers psycopg, which answers in the zone of the session. Converting at the bind matters on SQLite, where the zone is dropped and a time in another zone would be stored as the wrong instant.

It is put at the column type and not where a row is built, because seventeen columns of a mount's tables hold a time and each reader would have to remember. The precedent is `ULIDKey` in the same file, "the one conversion home".

EXECUTED, [the same probe](probes/part-2/part_2_what_zone_each_time_on_an_answer_holds_output.md), with the type swapped in: every time in the table above is UTC on SQLite, asyncpg and psycopg, one grant has one time, and `vfs.deleted_at` ends in `+00:00`. The `CREATE TABLE` statements of both engines are the same to the character. So the number of the format does not change.

Three things follow from the type no longer being a `DateTime`:

- **`_typed_cell`** (`storage/backends/database/writes.py:1034`) tests a column for `(Integer, DateTime, Boolean, ULIDKey)` and casts it. `UTCDateTime` takes the place of `DateTime`. The one time it is asked about is `updated_at`, which every update sets, so no call the probe made fails without the change (EXECUTED, its third run). The cast is kept for time columns, because the docstring there promises it.
- **`_utc` in `replays.py` is removed**, and its two uses read the row's value.
- **`as_utc` in `cutoffs.py` stays.** It is for an instant that a caller gave, it holds the clamp for a time before the year 1, and the kernel store uses it. The column type does not import it: `models` sits below the storage. The type has no clamp, since a stored time is read off the clock by vfs.

`models/kernel_rows.py` keeps its plain `DateTime(timezone=True)`. Its readers convert already, and a call log's column is read by an application through SQL. INFERRED: moving it would change no answer.

### 10. The words that teach the flag are rewritten

The docstring of `ResultError` says what the flag means and that `retry_class` follows it. `RetryClass` says "derived, never wired" and gains "from the kind and the flag". The comment on `unavailable` ("a resource failed; retry shortly") loses its last clause. The docstrings of `classified`, `_error_line`, `results/render.py`, `engine.py`, `schemas.py:19`, and `storage/backends/postgres.py:60`, which names a kind that moves, are brought in line.

### 11. An error kept as a warning keeps the flag of the call it speaks of

Decided 2026-12-25. Nine places turn a failed answer into a warning with `model_copy`, and today each leaves the flag as it is: `listing.py:778`, `shell/host_components.py:118`, `results/envelope.py:294` and `:807`, `results/versions.py:156`, `tool_edges.py:205`, `catalogue.py:1045` and `:1050`, and `mcp_servers/call.py:389`, which decision 7 changes. The other eight stay so.

The one that needs its reason said is `RefusalLog.keep` (`shell/host_components.py:118`), which keeps what was refused inside a line or a program. A line `echo landed >> /log; cat /gone` that ends by itself, with a transport that dropped under the `cat`, succeeds, and its warning says `retryable=True` (EXECUTED, [the stopped-call probe](probes/part-2/part_2_what_a_call_stopped_part_way_is_told_output.md), the same on the tree and on the prototype). That flag speaks of the `cat`, whose path and kind are on the warning, and the caller wrote that command and can send it alone. To lower it would say "never" of a read that a second try answers. The error of the line itself, where the line was stopped, is the one that speaks of the whole line, and decision 6 marks it false.

`catalogue.py:1045` and `:1050` hand on an answer that a host's own tool returned, in the same way. The docstring of `ResultError` says it: the flag speaks of the call that failed, which on a warning kept from inside a line is the one at its path, and never of the line.

`call.py:389` differs because no caller sent the write that failed.

## Cost

| What | Rides on | Arithmetic | Verdict |
|---|---|---|---|
| The flag and the line | an error | One lookup in a dictionary. | nothing |
| A time read | a row answered | One Python call for each time. A listing of 10,000 rows with two times makes 20,000. | nothing |
| A time written | a file write | One Python call for each time bound, two for an entry. | nothing |
| A bulk insert on Postgres | an index visit | asyncpg takes a table with no conversion through a faster path. Five tables that hold a time lose it: `vfs_gram_epochs`, `vfs_grants`, `vfs_memberships`, `vfs_meta` and `vfs_signal_epochs` (EXECUTED, the zone probe). None holds a row for a file or a chunk. The tables that do convert an id already. | nothing |
| Statements | a call | None more. | nothing |
| Calls saved | a refused call | An agent that follows the line stops where a retry cannot help, or would repeat a change. | saves |

No lock is taken or held longer.

## Left as it is

- **`slice_rows`** reads `unavailable` with a false flag as a body not verified. Both producers of undecodable text pass `False`, so it keeps its meaning. Neither may move to `corrupt` while that test stands.
- **`vfs.busy` keeps its class.** A second look at whether a mount point is `transient` at all would change a kind's contract, and the flag now says what is so.
- **`integrity`, `program_unavailable` and `schema_mismatch`** keep their kinds, classes and hints.
- **The message of a store's failure that `_run_claim_commit` wraps** names its phrase twice, once from the store and once from the outcome. It does so today for `schema_mismatch`.
- **A write whose transport failed is `backend_unavailable` with a false flag**, and not `in_doubt`. No storage in the tree sits behind a wire. The kind stays with [its own draft](../2026-12-03-a-wire-mutation-whose-transport-fails-is-not-retried-blindly/spec.md).
- **The wire carries the flag and not the class.** A reader derives it with `retry_class`.
- **A failure that `classify_failure` does not know stays `unavailable` with a true flag** (`storage/backends/database/core.py:274`). One such failure no retry can clear: a schema name over Postgres's 63 characters prints "Retry shortly" at first touch (EXECUTED by hand on Postgres 16.16). The branches of that function are part 3's.
- **The guards that read a naive time** in `programs/caller_files.py:264`, `shell/host.py:1162` and `results/versions.py:63` stay, since a host's own storage may answer one.

## Tests

Each new test is written first and seen to fail, but tests 4, 16 and 23, which hold what is so today: that a `refresh` kind keeps its line, that a kept answer's time equals the first answer's once `_utc` is gone, and decision 11. On Postgres with asyncpg tests 14 and 15 pass before the code too, since every time there is UTC today; they fail first on SQLite.

New, for the flag and the line:

1. `tests/results/test_facts.py::test_the_default_flag_follows_the_kinds_class`, over every kind: `classified(kind, detail="x").retryable` is true exactly where the class is `transient`.
2. `tests/results/test_facts.py::test_a_kind_of_class_never_refuses_a_true_flag`, over every kind of that class: `ValueError`; and `ResultError(kind=..., message="x", retryable=True)` is built, and its class is `never`.
3. `tests/results/test_render.py::TestErrorRendering::test_the_line_and_the_flag_say_the_same_of_a_retry`, over every kind and both flags, with `ResultError`: `(retry: transient)` is printed exactly where the class is `transient` and the flag is true, and the line's class is `error.retry_class`. The never hint is printed exactly where a `transient` kind has a false flag.
4. `tests/results/test_render.py::TestErrorRendering::test_a_refresh_kind_keeps_its_line_whatever_its_flag`.
5. `tests/results/test_result_laws.py::TestKindContracts::test_an_older_reader_sees_each_new_kind_as_unavailable`: with the three taken out of the known values, `kind_family` answers `unavailable`.
6. `tests/lint/test_code_shape.py::test_an_advisory_of_a_transient_kind_states_its_flag`, and `::test_the_advisory_lint_names_a_call_that_does_not`, which feeds it one bad call and one good one.

New, for the producers. Each asserts the kind, the flag and the end of the line through the public call:

7. `tests/base/test_dispatch.py::test_a_transport_that_fails_is_retryable_for_a_read_and_not_for_a_change`, over `read`, `write` and `exec`.
8. `tests/test_sync.py::test_a_closed_file_system_says_no_retry_helps`, and `tests/storage/database/test_closing.py::test_a_closed_storage_says_no_retry_helps`.
9. `tests/base/test_gates.py::test_a_mount_point_in_the_way_says_no_retry_helps`.
10. `tests/base/test_tools.py::test_a_tool_that_may_still_run_is_not_marked_for_a_retry`, with its twin that never started, whose flag is true.
11. `tests/mcp_servers/test_call.py::test_a_call_that_was_sent_is_not_marked_for_a_retry`, over a JSON-RPC error, an unreadable reply, a 401, a 408 and a deadline after the send; `::test_a_call_the_server_did_not_take_is_marked_for_a_retry`, over 404 for an expired session and 429; and `::test_a_call_that_was_not_sent_is_marked_for_a_retry`, over a deadline before the send and a lost server.
12. `tests/mcp_servers/test_claim.py::test_a_claim_the_store_refuses_carries_the_stores_kind_and_flag`, over `schema_mismatch`, `deployment`, `corrupt`, and `unavailable` with each flag.
13. `tests/base/test_session_changes.py::test_a_store_the_deployment_cannot_serve_is_a_store_away_and_not_a_missing_session`, for `_STORAGE_AWAY`.

New, for the times, each on SQLite, asyncpg and psycopg through the contract its file holds:

14. `tests/support/grants_contract.py`, in its contract class: `test_a_grants_time_is_one_utc_time_whichever_verb_answers_it`, for `grant`, `set_posture` and `add_member` against the listing.
15. `tests/support/storage_contract.py`: `test_every_time_of_a_row_is_utc_with_its_zone`, over `stat`, `ls`, `versions`, a row of the trash and `vfs.deleted_at`.
16. `tests/storage/database/test_replays.py::test_a_kept_answers_time_equals_the_first_answers`.
17. `tests/storage/test_conformance.py::test_a_time_is_utc_in_a_session_of_another_zone`, marked `postgres_psycopg`, with `options=-ctimezone=Asia/Kolkata` in the URL.
18. `tests/models/test_rows.py::TestDDL::test_every_instant_keeps_sub_second_precision_and_its_zone_on_every_engine`, the test there is today, made to pick its columns by `UTCDateTime` and to say that no column of a mount's tables is a plain `DateTime`. It pins the DDL already: `DATETIME` on SQLite and `TIMESTAMP WITH TIME ZONE` on Postgres.
19. `tests/models/test_rows.py::test_a_time_in_another_zone_is_stored_as_its_instant`, on SQLite, with a naive time read as UTC.

New, for a call that was stopped part way or answered with a warning:

20. `tests/shell/test_host.py::test_a_line_stopped_part_way_is_not_marked_for_a_retry`: a line that appends to a file and goes on, whose deadline passes once the append is answered, moved by the file's `_answered` helper and its clock and not by waiting. The file holds the text, the flag is false and the line ends `(retry: never)`. Its twin, whose deadline has passed before its machine is made, is true and changed nothing. A third case asks `ended_fact({"kind": "cancelled"})` itself, with `started` true and false, since a cancelled call raises and answers no line.
21. `tests/programs/test_words.py::test_a_program_stopped_part_way_is_not_marked_for_a_retry`, with the twin whose end is `End.not_started`, whose flag is true.
22. `tests/mcp_servers/test_reply.py::test_a_reply_whose_blocks_were_not_saved_is_not_marked_for_a_retry`, over a write that failed with a true flag: the answer succeeds, its one warning has a false flag, and the tool ran once.
23. `tests/shell/test_host_components.py::test_a_refusal_kept_from_inside_a_line_keeps_its_own_flag`, over both flags. It passes before the code and holds decision 11.

Changed. EXECUTED: [the prototype](probes/part-2/part_2_prototype.diff) with [its extension](probes/part-2/part_2_prototype_extension.diff) holds the behaviour of decisions 1 to 7, 9 and 11, and the test files that name a time type, a transient kind, its phrase or a retry were run on it whole, one at a time ([the run](probes/part-2/part_2_which_tests_change_over_whole_files_output.md)). Those marked * failed there, each for the reason in its row, and no other test did. The rest pass and are changed for their words. An [earlier run](probes/part-2/part_2_which_tests_change_under_the_prototype_output.md) took single nodes.

| Test | What moves |
|---|---|
| `tests/results/test_results.py::TestRetryableFlag::test_defaults_false_and_is_orthogonal_to_retry_class` | It passes as it stands, since it uses `internal`. Its name and comment state the reversed rule. It is rewritten as `test_the_field_defaults_false_and_lowers_a_transient_class`. |
| `tests/results/test_render.py::TestErrorRendering::test_errors_append_after_body_on_partial_success` * | Its error gains `retryable=True`; the line stays. |
| `tests/results/test_result_laws.py::TestKindContracts::test_unknown_child_degrades_to_longest_known_prefix` * and `::TestMergePolicy::test_merge_branches_demotes_when_any_branch_progressed` * | Their errors gain `retryable=True`. |
| `tests/results/test_execution.py::test_exit_status_reads_the_kind_and_its_parents` * and `tests/programs/test_caller_files.py::test_every_error_kind_is_in_the_errno_table` * | 31 becomes 34. |
| `tests/models/test_rows.py::TestBuildVFSTables::test_the_rights_history_tables_key_their_changes_and_index_their_subjects` * and `::test_the_trash_history_tables_key_their_changes_and_index_all_five_lookups` * | `DateTime` becomes `UTCDateTime`. |
| `tests/models/test_rows.py::TestDDL::test_every_instant_keeps_sub_second_precision_and_its_zone_on_every_engine` * | It picks its columns by `DateTime` and finds none; it picks them by `UTCDateTime`. It is test 18. |
| `tests/documentation/test_record_pages.py::test_every_columns_type_key_and_null_rule_are_the_tables` *, for the rights and the trash history | `type_word` in `tests/support/pages.py` has no word for the type. `TYPE_WORDS` gains `(UTCDateTime, "time")`; its `DateTime` row stays for the kernel's tables. |
| `tests/storage/database/test_schemas.py::test_a_role_that_may_not_make_the_schema_is_refused_naming_it_and_create` * and `::test_first_touch_refusal_reads_privilege_and_missing_schema_only` * | `deployment` |
| `tests/storage/database/test_schemas.py::test_every_refusal_reads_as_a_sentence_with_and_without_a_schema_name` * | Its two "Unavailable: " become "Deployment cannot serve: ". |
| `tests/storage/database/test_sqlite_vec.py::TestSqliteVec::test_an_interpreter_without_extension_loading_refuses_at_first_touch` *, `::TestVectorProbe::test_a_probe_answering_no_row_refuses_naming_the_fix` * and `::TestInstallExtensions::test_off_sqlite_the_verb_runs_in_its_callers_task` * | `deployment` |
| `tests/storage/database/test_engine.py::TestFirstTouch::test_a_sqlite_file_whose_text_is_not_utf8_is_refused_at_first_touch` *, `::TestServerFloor::test_a_server_older_than_the_oldest_supported_is_refused_at_first_touch` *, `::TestSchemaAtFirstTouch::test_a_role_that_may_not_create_the_tables_is_refused_naming_the_schema_and_create` * and `::test_a_privilege_refusal_outside_provisioning_names_the_schema_only` * | `deployment` |
| `tests/storage/database/test_engine.py::TestDurability::test_a_refused_mount_declares_no_durability` *, `::TestSchemaAtFirstTouch::test_a_missing_schema_at_first_touch_is_never_retryable` * and `::test_an_unwrapped_driver_error_at_first_touch_is_answered_only_for_a_refused_privilege` *, and the Postgres pins of the same class * at `:1064`, `:1098`, `:1119`, `:1166`, `:1191` and `:1243` | `deployment` |
| `tests/storage/database/test_engine.py::TestFirstTouch::test_half_provisioned_database_refuses_with_a_classified_error` *, `::test_history_days_is_seeded_and_changed_as_trash_days_is` * and `tests/storage/database/test_trash.py::TestStoredTrashRetention::test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear` * | `corrupt` |
| `tests/storage/database/test_commits.py::test_a_rights_change_and_its_history_row_commit_together` *, `tests/storage/database/test_slices.py::test_trash_history_edge_cases_retries_and_gating` * and `tests/storage/database/test_trash.py::TestStoredTrashRetention::test_trash_days_warning_latch_missing_meta_legacy_schema_and_int_subclass` * | `corrupt` |
| `tests/kernel_store/test_store.py::test_a_refused_privilege_is_never_a_defect` *, `::test_an_unwrapped_driver_error_at_the_stores_first_touch_is_raised_as_its_one_exception_only_if_refused` *, `::test_a_role_that_may_not_create_is_told_the_grant` *, `::test_a_store_whose_role_may_not_make_the_schema_names_it_and_create` *, `::test_a_store_whose_role_is_refused_connect_raises_its_one_exception` *, `::test_a_schema_dropped_after_the_stores_step_is_refused_as_the_mount_refuses_it` * and `::test_a_missing_schema_at_the_stores_first_touch_is_refused_as_no_retry_helps` * | `deployment` |
| `tests/mcp_servers/test_claim.py::test_a_closing_file_system_refuses_the_call` | It gains the words of `call.py:299` and a false flag. |

`tests/base/test_dispatch.py::test_fanout_one_dead_mount_demotes_to_warning`, the integrity, statistics, ranged read, embed and session tests that pin a flag, and the import ladder stayed green under the prototype.

## Scope

In:

- `src/vfs/result_errors.py`, `src/vfs/results/render.py`, `src/vfs/models/rows.py` (`UTCDateTime`, `_timestamp`).
- `src/vfs/storage/backends/database/`: `engine.py`, `schemas.py`, `retention.py` (kinds and flags); `replays.py` (`_utc`); `writes.py` (`_typed_cell`); `cutoffs.py` is read and not changed.
- `src/vfs/kernel_store/store.py` and `sessions.py` (kinds and flags).
- `src/vfs/base.py` (`_STORAGE_AWAY` and its flags), `src/vfs/programs/caller_files.py` (`ERRNO_OF`, its flag and its detail).
- `src/vfs/shell/budgets.py` (`ended_fact`), `src/vfs/shell/host.py` (`_timed_out`), `src/vfs/programs/words.py` (`_error_of`), `src/vfs/storage/dispatch.py`.
- `src/vfs/mcp_servers/`: `pool.py`, `owner.py`, `snapshot.py`, `reply.py`, `transport.py`, `registry.py`, `call.py`, `batch.py`, `directory.py`, `fanout.py`; `src/vfs/tool_edges.py`.
- Each other producer of decision 6, its flag alone.
- `tests/support/pages.py` (`TYPE_WORDS`), and the tests and pages named in this spec.

Out:

- The branches of `classify_failure`, a busy writer's answer, a privilege refused in a running verb, and `SQL_ASCII`: part 3.
- Which side of a changed format is older, and a damaged meta table that is found by reading it: part 4.
- The kernel store's commit guard and the words of `record_after`: part 5.
- The deadline of a slow mount: part 7. Its `vfs.timeout` for a read takes the default, true.
- Any new data key, and `retry_after_ms` at any producer.

It is one pull request. The three kinds, the default and the flags land together, because the default alone would mark a closed file system for a retry.

## What the docs must say

- `documentation/reference/python-api/results.md`: a section "Whether to Send a Call Again" beside what it says of errors. It says that `retryable` is the answer for this error, that the line says the same, and that `refresh` means "read again first". It has the table of decision 5 and one example of `deployment`. It also says that every time on an answer is UTC with its zone.
- `documentation/reference/shell.md:54`: the row for `unavailable` gains "a deployment that cannot serve, a damaged store, a busy database".
- `documentation/reference/shell.md:424`, status 124: "The line's deadline passed. What the line changed before then stands." The paragraph beneath the table gains: "The error's `retryable` is false for a line that had started, since the same line would repeat what it changed, and true for one that had not."
- `documentation/reference/programs.md:187`, status 124, gains: "`retryable` is true only where the program did not start." `programs.md:257` needs nothing; it says "and their children".
- `documentation/maintainers/kernel-store.md:44`: a refused privilege is `vfs.unavailable.deployment`.
- `documentation/how-to/connect-an-mcp-server.md:222`: "the tool may have run" gains "and its `retryable` is false". The same paragraph says that a server's 408 is one of these.
- `documentation/how-to/take-vfs-to-production.md`: one sentence, that an alert on `vfs.unavailable.deployment` or `vfs.unavailable.corrupt` is one a person must answer.
- `examples/search_walkthrough.ipynb`: ten stored outputs end "Retry shortly … (retry: transient)" for a mount with no embedding provider. The notebook is run again.
- `documentation/reference/rights-history.md:57`, `trash-history.md:64` and `call-log.md:145` stay true: the text SQLite stores has no zone suffix.
- `scripts/docs.sh check` is part of the build, since docstrings change.

## Earlier decisions this reverses

- **[Archived spec 057](../../context/specifications/archive/057-result-envelope/spec.md), rule 7**, that retryability is a contract table read off the kind, and that the line prints it. The table still gives the class of a kind. The class of an error is now the kind's, lowered to `never` by a false flag. The reason is the line that says "retry shortly" on an error whose own flag says no.
- **`classified` builds a false flag unless told otherwise.** It now follows the kind.
- **A SQLite file in UTF-16 is `vfs.unavailable.schema`.** It is now `deployment`.
- **The docstring of `retention.py:105`**, "not retryable, since no retry brings the row back", stays true and is now said by the kind.

## Not checked

- Neither prototype holds the lint of decision 8, the removal of `_utc`, or a rewritten docstring. The carriers of decision 7 were run through the tests there are today and through the probe's few cases, not each on its own.
- That no server sends 429 after beginning a tool is INFERRED.
- That no call answers a line whose end is `cancelled` is INFERRED from `_driven`, which cancels the machine and raises.
- The programs' own runs (`tests/programs/test_limit_runs.py`) were not run on the prototype, since no program is downloaded here. A program's flag was asked of `_error_of` with each end.
- Whether a retry in fact clears each error that becomes true was judged from the code of each producer. None was provoked and sent again.
- A kept answer that was stored before this change was not replayed after it. INFERRED from the code: the times of a kept answer were taken from vfs's clock with their zone, so none is naive.
- Postgres 15, 17, 18 and 19 were not run.
- How agents read the never hint was not measured.

## Choices to confirm

1. **Does the line follow the flag?** The options: the line follows the flag; or the line stays with the kind, and each refusal that no retry helps moves to a kind of class `never`. The side taken: the first, as the plan decides, because the second needs a kind for each of about 28 places and says nothing of an error from a host's own storage.
2. **Are `deployment`, `corrupt` and `busy` added before the names freeze?** The options: now, or after 0.1.0. The side taken: now. An answer that changes its kind after the release breaks a caller who matches it.
3. **Is every time UTC with its zone?** The options: UTC on both engines, or no zone on either. The side taken: UTC. A caller must guess the other.
4. **Is an unknown cause marked for a retry?** The options: true, as the kind's class says; or false until a producer proves that a retry can help. The side taken: true. A caller who retries a lost cause pays one refused call, and one who gives up on a dropped connection loses the work.
5. **Is a change or an `exec` whose transport failed marked false?** The options: false, since it may have landed or run; or true, as for a read. The side taken: false. With a `request_key` a second send of a change is safe, and a caller who sent one may ignore the flag; `exec` takes none.
6. **Is there one hint for every false flag?** The options: one constant; or the kind's own hint kept beside `retry: never`. The side taken: one constant, since "Retry shortly" beside `never` is the contradiction this part removes.
7. **Is a line or a program that was stopped part way marked false, whatever it did?** The options: false for every one that started; or true where the line changed nothing, which vfs would have to track. The side taken: false. It says what the tree's flag says today, and a later change could mark a line that only read as true.
8. **Does a refusal kept from inside a line keep its own flag?** The options: it keeps the flag of the verb that was refused; or it is lowered to false, since the whole line sent again repeats what the line changed. The side taken: it keeps it, as today, because it names its own path and its caller can send that command alone.

## One line

The line, the flag and the class of an error say the same thing about a retry, a program can tell a deployment that must change from a wait, and every time is UTC with its zone.
