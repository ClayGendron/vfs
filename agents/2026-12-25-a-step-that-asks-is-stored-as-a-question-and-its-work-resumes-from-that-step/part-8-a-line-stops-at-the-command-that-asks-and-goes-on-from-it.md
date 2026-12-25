# A line stops at the command that asks, and goes on from it

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was [reviewed](reviews/part-8-spec-review.md) twice on 2026-12-25; every finding is answered in the text, and nothing is built. It is part 8 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves story H4, "the durable run", and F3 of [the roadmap](../../context/standards/roadmap.md). It is converted from decisions 1, 4, 9, 13, 16, 17, 19 to 25, 27 and 29 of [the line that replays](../2026-11-22-an-interrupted-line-replays-its-replies/spec.md), "the line source", and decision 37 of [the job that resumes](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), "the job source". It rests on parts 2 to 5 and 7 of the plan.

EXECUTED names one of four probes of this part, all on SQLite in memory: [cut](probes/part-8/a_line_cut_where_a_policy_asks.py) ([output](probes/part-8/a_line_cut_where_a_policy_asks_output.md)), which cuts today's host where a policy asks, runs the line again on its replies and goes on; [stands](probes/part-8/where_each_step_of_a_line_stands.py) ([output](probes/part-8/where_each_step_of_a_line_stands_output.md)), which counts the steps, verbs and changes of each request; [walks](probes/part-8/the_place_at_the_stop_and_on_the_walk.py) ([output](probes/part-8/the_place_at_the_stop_and_on_the_walk_output.md)), which takes the place of an asked step at the stop and on the walk; and [clock](probes/part-8/a_clock_that_turns_while_a_nested_line_runs.py) ([output](probes/part-8/a_clock_that_turns_while_a_nested_line_runs_output.md)), which takes the time a script in a line is given and moves an open limit. A probe of another part is named with its part. READ was read at the place named. INFERRED is reasoning.

## The outcome wanted

A line does what it can, stops at the command that needs a person, and goes on from that command once the person has answered.

```python
result = await fs.cli("echo 'replaced acme' >> /notes.md; cp /d.md /contracts/a.md; rm /d.md", authority=scout)
result.interrupted, result.exit_code, result.stdout        # True, 126, ""
done = await fs.resume(result.job.id, True, authority=ada)
done.success                                               # True: the note stands once, the copy is made, the draft is gone
```

- **Nothing runs twice.** The commands before the stop are not run again at a resume.
- **A no fails one command.** `cp` prints who denied it and why, exits as a refused command does, and `|| fallback` runs.
- **The last result is the whole one.** It holds all the line printed, from its first command.
- **A script that `exec` runs** behaves the same way.
- **A cancelled line** returns what it had printed, with status 130.
- **A line that never asks** is not slowed by a statement, nor ended by the record kept for one that does.

## Builds on

| What | Its state | What is relied on |
|---|---|---|
| [Part 2](part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) | specified, not built | 10: `with_job` puts the waiting fact first and gives a `Run` the status 126. 11: the words for a job of the kind `line`: "so this step was not done. What ran before it stays done, and that may include a part of the same command. Do not run it again or do it another way." 13 and 14: `denied_by` and `cancelled_by`, whose status is 130. 15: "No fact of any kind carries a job's id". 16 to 20: `SavedCall`, `encode_call`, `decode_call`, `call_digest`. |
| [Part 3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) | specified, not built | 5: `JobWork` with `kind`, `saved`, `fingerprint` and `journal`. 7: the words of `store_job`. 11: `stop_again` adds a journal after the writes the row names. 12: a result is kept whole. 13: `cancel_job` takes a `result`, and without one a job that is not a `call` keeps its saved part and journal. 14: `read_pages` gives one item for each write, and `None` when the job has moved. 21: a root that names no place stores no job. |
| [Part 4](part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) | specified, not built | 6: a thing that has stopped answers every call beneath it. 7 and 8: `stop_call` and `store_stop`. 9: `store_stop` puts the place and the seen vids in front of the saved part. 11: `cannot_stop(why)`. 12: `Running`, `let_through`, `run_thing`, `things`, and the stand-ins, two of which this part replaces. 13: `KINDS`. 19: the log's rows. |
| [Part 5](part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md) | specified, not built | 5: the flow of `resume`. 6: `Run`, with `door`, `thing` and `claim()`. 8: what `_admit` does for a step the run is about, and that a step inside a stand-in has no place. 9: how a resumed call ends, and the codec of a result. 11: "A kind that is not `call`. `resume` claims, finishes the job as in doubt, and runs nothing." 12: a run that stops again puts its own job back. 13: a `Cancel`, to which "Part 8 adds what a line had printed, by the `result` that `cancel_job` takes." 16: a denial names the person. |
| [Part 7](part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md) | specified, not built | 1: `decisions.guarded(fs)` and an optional journal. 2: `LineStart`. 8: `hold_reads`. 9: `journal.unusable`. 10: one journal for nested lines, `opened`, and `changes()`, which carries its own cut. 11: `line_fingerprint()`. 12: `Journal.resumed(entries, stopped)`. 13: `in_hand` and `failed`. 14: `WORDED_REFUSALS` and `worded(fact)`. |

**Order.** This part follows 5 and 7. It may be built beside 6, 9 and 10. The seam `Running` is the plan's, under "The seam `Running`, settled here", and is not decided again here.

## Terms

- **The host**: the Python code that answers a shell machine's requests, one `_Host` for each machine.
- **A request**: what the machine asks its host for, such as a `stat` or a `copy`. A command makes one or more.
- **A step**: one verb call as a policy is shown it. One request makes none, one or a few.
- **Live**: answered by a verb now, and not from the journal.
- **A walk**: one run of a line on its journal, whether or not it then goes on.
- **An outermost line**: a line that no other running thing stands around. **A nested line** is a script run inside a line.
- **A typed line** came by `cli` or `run_line`. **An exec'd line** is a stored script, or a shipped word that is no program, that `exec` started with nothing around it.

## What the code does today

- Every entry to the shell ends in `_line_run`, which makes the machine's start and drives it (READ, `src/vfs/shell/host.py:583`). `cli`, a session's `cli`, `ctx.cli`, a script and a shipped word that is no program all reach it (READ, `src/vfs/base.py:3702`, `:3733`, `:4244`, `:4400`).
- The requests of one pass are answered one after another, and only its waits run together (READ, `src/vfs/shell/host.py:855-875`). No request of the 6 probed lines called two verbs at once (EXECUTED, stands).
- No request made two changes, and no step followed a change inside its request, over every changing request and every program of the host's own (EXECUTED, stands). Each acting program is one verb call (READ, `src/vfs/shell/programs.py:247-343`).
- One request can make several steps. An `exec` of a script is an `exec` and a `read`. One of a tool given a file reads the file, then asks for the `exec` (EXECUTED, stands).
- A nested script's output reaches the outer machine only once the script has ended (READ, `src/vfs/shell/host_components.py:530-590`).
- The machine is given its deadline when it is made, and it cannot be moved later (READ, `src/vfs/shell/host.py`, `_started`).
- A script inside a line is given an instant to end by when it starts: its own 30 seconds from then, or the line's instant where that is sooner. In a line that may take 60 seconds, a script started after 12 had to end by 42 (EXECUTED, clock; READ, `src/vfs/shell/host.py:559-566`).
- An `exec` of a tool or a shipped word reaches `_admit` only where a policy is typed for `exec` (READ, `src/vfs/catalogue.py:510`, `:707`; `src/vfs/mcp_servers/call.py:285`).
- A command whose step a policy denied prints `Permission denied`. A `vfs.conflict` prints `Invalid argument`, since the table holds no such kind (READ, `src/vfs/shell/invocation.py:57`).

## The problem

Part 4 refuses every question asked inside a line, because nothing can carry a line on. A shell line is how most agents change files. So a policy that asks would in practice be a policy that denies.

A line cannot be made again as a single call is. Its earlier commands have changed files, and `echo >> notes` run twice is two notes. Part 7 gives a line that can be walked on its record. What is missing is who starts that record, where a step stands in it, what is stored, who goes on, and what each ending hands back.

At the reference deployment the plan assumes 1,500 stops a day, with a ceiling of 37,500, against 150,000 verb calls. So the stop may cost a few statements, and a line that does not stop may cost none.

## Decisions

### The running line

### 1. `RunningLine` in `src/vfs/shell/line_job.py` is the running thing of a line, and `_line_run` makes it

The module is in the unit `vfs.shell`, which stands above `vfs.jobs.running` and `vfs.jobs.stopping`. It imports nothing of `host.py`, since `host.py` imports it. A `RunningLine` is handed two functions when it is made: one that gives the fingerprint, and one that walks a journal without a live call. `_line_run` hands them for a new line, and `src/vfs/jobs/kinds.py`, which imports both modules, for a stored one.

`_line_run` is the one place every line passes, so it decides once, when a line starts, by the first row that holds:

| What runs around the line | What the line does |
|---|---|
| The innermost thing is a `RunningLine` that has begun no line yet | It becomes that thing's line (decision 9). |
| The innermost thing is a `RunningLine` that has begun one | It is nested. It makes no thing, shares the journal, and adds a group to the place (decision 2). |
| Another thing, such as a tool | It makes a `RunningLine` with no journal, which only gives a place. The outer thing stores, and starts again from its top. |
| Nothing, and a `Run` holds a `RunningLine` not yet taken | It takes `run.thing`. |
| Nothing, and `decisions.guarded(fs)` is true | It makes a `RunningLine` with a new `Journal`. |
| Nothing, and it is false | Part 4's `CannotStop` stays, with the words `it began when no policy could ask`. |

The last row matters when a policy is added while a line runs. Without a stand-in, a step of that line would look like a lone call, and an answer would carry out one command of a line that has long ended.

Reason for one place: `run_line`, `cli` and a script then cannot differ, and `run_line` needs no caller that knows of jobs.

`Router` gains `_stop_kernel() -> StopKernel`. The file system answers part 4's, and a session's guard that of the file system it holds.

### 2. A step's place is a chain of numbers, one group for each line that is running

`place()` is one group for each host that is answering, outermost first, joined by `:`. A group is `request.call.step`:

- `request`: which request of its own host this is, from 1. The waits of a pass are numbered after its other requests. Requests answered from the journal are counted too.
- `call`: which verb the host is calling for that request, from 1.
- `step`: how many steps of that call have been let through already, from 0.

So `7.1.0` is the seventh request's only step, and `1.1.1:7.1.0` is the seventh request of a script that the line's first request started.

- `_Host` counts requests. Every verb it calls, for itself or for a program, goes through one wrapper that counts calls. The wrapper counts the verbs of `Op`, with `exec_streams` as `exec`. It does not count `exec_takes_input`, which the record answers on a walk, nor any other member that is no verb. A nested line is handed the router beneath that wrapper.
- `let_through` counts steps, and only when this line is the innermost thing. It passes over a step made inside `within(fs)`, such as the reads of a preview. A tool's own calls beneath the line are the tool's to place, and some of them run side by side.
- A nested host adds its group when it starts and takes it away when it ends, however it ends.
- An exec'd line has the one group `0.1.n` until its script begins, for what is asked before that: the read of the script, and the `exec` of a program its first line names. So the two admissions of such a script differ, which part 4 asks for. From the moment the script begins, the place is the groups of the hosts alone, so a step inside it stands at `7.1.0`, at the first run and at every resume.

**A place is the same at the stop and on every walk.** An answer is found by its place, so a place that moved would have the same question asked again at every answer. Three of the rules above hold it: the group in front that goes, the calls that are not counted, and the steps inside `within` that are passed over. Two more are needed.

- `_admit` works the place out once, at its head, and hands it to the `recall` and to `stop_call`.
- An `exec` beneath a line always reaches `_admit`. `has_exec_policy` of both runtimes in `_exec_core` is also true where a `RunningLine` is among the things of this file system. Otherwise an `exec` of a tool or a shipped word is counted only where a policy is typed for `exec`. Part 9's decision 18 has it admitted whenever a run is set. So it was not counted at the first run and was counted at the resume, and a step inside that tool was found at another place.

[Walks](probes/part-8/the_place_at_the_stop_and_on_the_walk_output.md) took the place of one asked step both ways, in seven cases. Without these rules it moved in three: a script that `exec` runs, an `edit` whose preview reads, and a tool that writes. With them it moved in none (EXECUTED). No target that takes no input behind a pipe was found to reach its admission, so the rule on `exec_takes_input` is held by a test of the count alone.

**The honest limits.** A program of the host that is made again reads again, and what it reads may have changed. Its later calls then have other numbers, and the question is asked again, once for each such change. A re-ranker that makes calls of its own side by side beneath a line's `search` may give two of them one place; the step's digest then tells them apart unless they are equal.

Over 88 steps of 6 lines, no two steps had one place. Without `step`, an `exec` and the `read` of its script shared one (EXECUTED, stands).

**The position in the journal is not used.** A finished script is folded into one entry, so the positions after it are given out again. In a line that ran one script twice, the second copy of the first run and the first copy of the second run stood at one position, with equal arguments (EXECUTED, cut). An answer is found by place, question and step. So a yes to the first would have let the second through with nobody asked. This departs from the line source's decision 19, whose place was a position and a count.

### 3. A line makes itself ready to be stopped before the person is asked

`Running` gains `async def make_ready(self) -> None`. `stop_call` awaits it on every running thing, outermost first, as soon as the preview is made. Only then does it look at the outermost thing's `stopped` again, ask every `refusal()` a second time and set `waiting` and `stopped`, with no await among the three. Where part 9 has landed, all of this is in its `stop_beneath`, so a question a tool asks beneath a line makes the line ready too. A stand-in and a tool do nothing in it. For an outermost line it does two things:

- `await journal.hold_reads(fs)`, which finds the ids of the files the line has read (part 7, decision 8);
- for an exec'd line, `SavedCall.of("exec", call)`, `encode_call` and `call_digest`, on the offload pool, kept for the store.

`refusal()` stays synchronous and answers the first that holds, by `cannot_stop`:

| What | `why` |
|---|---|
| `journal.unusable` is set | that sentence |
| the `exec` call has no exact form | `its arguments cannot be written down` |
| the root's records have no place (`KernelStore.place_named`) | `this file system has nowhere to keep a question` |

Then the asking step is refused, its command fails, and the line goes on.

`make_ready` may be asked for twice at once for one line, when a tool makes two calls side by side beneath it and both ask. A lock of the line, an `asyncio.Lock` on the `RunningLine`, lets one run at a time. The second then finds that no read lacks an id and that the saved call is made, so it sends nothing and changes nothing. Without the lock, a second search that failed after the first had stopped the line would mark the journal broken, and the line would be stored without it (INFERRED).

Reason: `hold_reads` sends statements, and part 4 lets no wait stand between its second look, the second asking and the stop. With the look before the wait, both askers would pass it, and the second would set `waiting` over the first (INFERRED). If the ids were looked for once the line had ended, a file moved by another caller would end a line that part 7's decision 9 says goes on.

`let_through` counts nothing against a line: what it changed before the stop is in its journal. Its own steps run one at a time, so no change of its own is under way when one of them asks.

`answer_holds(place)` is `True`, by the plan. `fingerprint()` is `line_fingerprint()`, by the function of decision 1, or `None` before the line has begun.

### 4. The host ends the machine before it hears that a command was stopped

After each live request, and after the claim of a resume is lost, the host reads the outermost thing's `stopped`. When it is set:

1. The request in hand gets no entry. `journal.in_hand` is its key, name and digest, and an `opened` entry stays as part 7's decision 10 says. A stop that comes while entries are unread, as when a policy asks something new about a script made again, leaves `in_hand` and the entries as they were.
2. No later request of that pass is answered. Its waits are cancelled.
3. The machine is cancelled.
4. The run ends as one a budget ended does, so a terminal capture gives up its candidate before the line turn is given back (READ, `src/vfs/shell/host.py:805-809`).

A nested host does the same and answers its outer host, which looks and does the same. A line that has stopped is stopped even when its deadline passes in the same moment.

Reason: a machine that was told of a refusal would run what comes after `||`. With the machine ended first, the command after `||` had not run at its stop, and 25 stops over an `if`, a pipeline, a loop and nested scripts led to the ends of the same lines never cut (EXECUTED, cut).

### 5. A stopped line is stored when its run has ended, with its start, its journal and nothing it printed

The outermost line gives its line turn back first, then calls `store_stop` with:

| Argument | Its value |
|---|---|
| `kind` | `line` |
| `body` | `saved()`: the tag `vfs.line.1` and a newline, eight bytes of length, a JSON head, then `encode_call` of the `exec` for an exec'd line, or nothing |
| `join_kind`, `work` | `cli` with the digest of decision 8, or `exec` with the `call_digest` of the `exec` |
| `fingerprint` | decision 3's |
| `journal` | `journal.changes()`, or `None` when there are none |
| `run` | the `Run`, in a resume |

The head is `{"start": ..., "in_hand": ..., "deadline_ms": ..., "stops": ...}`: the `LineStart` or `null`, the request in hand, the time `D` the line was given in milliseconds, or `null` for none, and how many times it has now stopped. Standard input is entry 0 of the journal. A script's text is `start.line`.

**Where `D` comes from.** `_line_run` is handed an instant today (READ, `src/vfs/shell/host.py:593`). It gains `deadline_ms: int | None` beside it.

- `_cli_run` fills it with the lowered budget.
- `run_line` with no deadline fills it with `DEFAULT_DEADLINE_MS`, which is what such a line has today.
- `run_line` with an instant fills it with the whole milliseconds left when it was called. The digest of decision 8 then holds the word `instant` in its place, since the same call made again has another instant.
- `Deadline.never()` gives `None`, in both.

`changes()` is only what was added or altered since the last stop, so `stop_again` only ever adds to the stored journal (part 3, decision 11). In a `Run`, `store_stop` puts the job back by `stop_again`. The encoding runs on the offload pool.

The store is outside the line's deadline, because what is stored is that the line has ended. The store's own bounds hold. Reason for giving the turn back: the turn bounds machines, and none is held any more.

A tool, a program or a connected call in progress at the stop starts again from its top (part 7, decision 10). A host's own program does too. Before its one change it has only read, so nothing is done twice (EXECUTED, stands).

### 6. What each ending answers

`ops` is `("cli",)` for a typed line and `("exec",)` for an exec'd one, in the first call and at a resume. The one exception is a cancelled line whose saved part cannot be read (decision 13).

| What happened | `success` | `exit_code` | Streams and `statuses` | `errors` |
|---|---|---|---|---|
| The line stopped, first or again | no; `interrupted` | 126 | empty | the one waiting fact, by `with_job` |
| It could not be stored | no | 126 | what it had printed | the line's own fact, below, then its warnings |
| It was carried to its end | as any line | the line's | everything from its first command | the line's warnings, from before and after each stop |
| The walk could not go on | no | 2, or 124 for a deadline | empty | the one fact |
| It was cancelled | no | 130 | what it had printed (decision 13) | `cancelled_by`, then the line's warnings |
| It was claimed a second time | no | part 5's | empty | in doubt |

For an exec'd line the status of a failure is `failed_status`'s, as today: 126 where the table says 2, and the same as the table for every other row (EXECUTED, walks; READ, `src/vfs/shell/host.py:409-411`).

- **An interrupted result holds no output.** Ruled in the plan. Output that is given once cannot be shown twice, and the last result holds it all.
- **A line that could not be stored** has ended with the step not done. The store may be away, or part 3 may answer `running` because the same line is being carried on. No job will ever return what it printed, so this answer does.
- **Its fact is `cannot_stop`'s and not the store's**, with the `why` `its question could not be stored, so that step was not done; what ran before it stays done, and the line is not to be run again whole`. Its `data` is part 4's for such a refusal, with `"unstored"` and the store's own kind. The store's fact goes to the log as one `WARNING` on the logger `vfs.shell`, which is new. Reason: the store's fact is true of a lone call, which has changed nothing. A line sent again would do its first commands twice. Keeping the store's kind and only its `retryable` false is not enough: `vfs.unavailable` still prints `Retry shortly` and `(retry: transient)`, since both come from the kind. The denial prints `Do not retry it` and `(retry: never)` (EXECUTED, walks).
- **In a resume that holds no claim**, a line that stops again and cannot be stored answers the store's own fact and prints nothing. Its job still waits, and the same answer may be given again (part 5, decision 9). With the claim held, the fact is the line's own as above, and `resume` stores the result as the job's.
- `fuel_used` is what the machine had spent when the call returned.
- **The result of an ended line is stored whole**, by part 5's decision 9, so a second `resume` reads the same output. It is bounded by the line's own output budget of 16 MiB.

### Going on

### 7. `KINDS["line"]` refuses another build, and `carry_on` walks the line on its journal and then goes on

`resume` reads the journal beside the saved part, for a job whose row names one, and sets it on `Run.journal`. A journal that cannot be read is part 5's `vfs.internal`, and the job is left as it was.

The entry in `src/vfs/jobs/kinds.py` decodes the head. Where the job's `fingerprint` is set and is not `line_fingerprint()`, it answers a `vfs.conflict` that is not retryable, with `data` of `{"vfs.line": {"reason": "build"}}`:

`this line was stopped by another build of the shell, which alone can go on with it; cancel this job to make the line again`

Nothing is claimed and the job is left waiting. Reason: while a new version is rolled out, a process of the old build may still carry it on. The words name the cancel because the same line made again would join this very job.

`carry_on(run)` for a typed line calls `run.door._cli_again(thing, authority=...)`. This is one private method beside `_tool_cli`, logged as `cli`, with the same refusals, that hands the thing to `_line_run`. For an exec'd line it makes the saved `exec` again (decision 9).

`_line_run` then:

- takes everything the machine is started with from the stored `LineStart`, and asks neither for the words the caller holds nor for the host's budgets;
- takes a line turn, as a new line does;
- makes `Journal.resumed(entries, in_hand)`, and runs the same loop as any line.

The step that asked is then a live step at its old place. `_admit` meets it with the person's answer, the seen vids and the claim. This part adds nothing there. Every later step is judged as the caller, now.

In [cut](probes/part-8/a_line_cut_where_a_policy_asks_output.md), 9 lines were cut at 1 to 3 places, answered yes and answered no. Output, status, statuses and files were those of the same line never cut, in all 18 cases (EXECUTED). The probe used a stand-in for the journal and a policy's denial for the stop.

One answer is one walk. A line that stops `n` times is walked `n` times more. No machine is kept in memory between a stop and its answer, since the answer may come to another process.

### 8. The same line made again runs again, and joins its waiting job at its first stop

The work of a typed line's join is `digest(["vfs.line.1", line, cwd, env, name, args, limits, fuel, D, words, sha256 of standard input])`, over the `LineStart` and the `D` of decision 5, or its word `instant`. Any difference is another job.

Nothing is looked up when a line starts. So a line sent again runs its earlier commands again, and they are done twice. At its first stop it finds the waiting job and answers with it, and its own journal is dropped.

Reason: a look at the start would be a statement for every line of every caller, and the plan promises none before a stop. The waiting fact already says `Do not run it again`. The how-to says so to the host, whose own code may run again after a crash. This is the line source's decision 25.

### 9. A script or a word that `exec` runs is a job of the kind `line`, and goes on with the text it had

`_exec_core` makes the `RunningLine` in two places, where part 4 had set a stand-in:

- in `_exec_script_streams`, after its own admission, around the read of the script and `_exec_first_line`;
- in the arm of `/bin`, around `answer_bin_exec`, when the entry is a shipped word that is no program (READ, `src/vfs/base.py:4244`, `_run_word`).

It is made by the same rows as decision 1, so with nothing around it and a policy that could ask. The `exec` itself is admitted before the thing is set, so its place is empty. The place that made the thing stores it, by one helper in `line_job.py` that `_line_run` uses too.

**At a resume** the saved `exec` is made again, on `run.door`, as the stored caller. It is made by part 5's `make`, which for a session's guard is its `send`, since a guard has no `exec`:

1. It is admitted at the empty place, where its recorded answer is found, if it was asked about. A policy that now denies it ends the job with that refusal, and nothing more of the script runs. One that asks something new stops the job there, and the job keeps its kind, saved part and journal.
2. The arm takes `run.thing`. Where a line had begun, the script is not read. The stored text goes on.
3. Where none had begun, as when the read of the script was asked about, the script is read live.

**A script changed or deleted while it waited** therefore goes on as it was. Its text is what the person's question came out of. A nested script is another matter: its text is not kept, and part 7 refuses the walk.

**The honest limit**: the caller's right to the script file is not judged again once it had begun. What the script does is, step by step. The caller had read the text already.

**A script whose first line names a program** runs that program beneath this thing. Its `exec` may be asked about, at `0.1.1`. What the program does stays behind part 4's stand-in until [spec 6's part 14](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-14-a-program-that-needs-an-approval-is-stopped-asked-about-and-continues.md).

### 10. The time a line may take is counted for its live part, and a walk has a bound of its own

`D` is the line's own `deadline_ms`, as stored.

- While entries are left, the walk may take `D` × `stops`. Each earlier part ran inside one `D`, so its replay has as much time as the first run had.
- When the entries run out, the live part gets `D` from that moment.
- The machine is made with the sum of the two, since its deadline cannot be moved. The host holds the tighter one, as it holds a deadline today.
- A line with no deadline has none here.

**The two times are one clock**, `LineClock` in `line_job.py`, held by the outermost line and read by every host beneath it. It turns once, when the last entry has been given.

- Before it turns, a nested line has no deadline but the walk's. When it turns, each nested line that is running gets its own whole deadline from that moment, or the outer line's where that is sooner. Its own is the router's `deadline_ms`, as at its start today.
- A nested machine that is made during the walk is given the outer machine's time that is left, and its host holds the tighter one.
- A host asks the clock for its deadline before each slice and each request, in place of the value it holds today. `ActiveLineBudget.deadline` is read from the clock too, so a nested line, a program or a connected call that starts after the turn takes the live one (READ, `src/vfs/programs/limits.py:123-127`, `src/vfs/mcp_servers/directory.py:613`).
- **A limit that is open when the clock turns is moved.** The outer line's request stands around the nested line's whole run, so `_within` has opened its limit in the walk. `_within` hands each limit it opens during a walk to the clock, which moves those still open by `Timeout.reschedule`.

A script given its 30 seconds at its start would end inside a replay of 50, and one whose open limits were moved came to its end (EXECUTED, clock).

A walk whose time passes answers `vfs.timeout`, whose class is transient. No claim was taken, so by part 5's decision 9 the job waits on and the person need not answer again.

Reason: one `D` for both, as the line source had it, would leave a line that computes for most of its deadline and then asks with no way to end: every resume would spend its time on the replay. Fuel, memory, output and verb calls are counted once over the whole line, by the replay itself. So a line that was stopped may do what one never stopped may do, and no more.

The claim is a lease of 300 seconds and the live part begins with it. Under a `deadline_ms` above that, a second resume may end the job as in doubt while the first still runs. The first still answers its own caller, and its result is not stored. The budget's row on the shell's page says so.

### 11. An answer's no, a policy's no and an unasked answer each fail one command, in their own words

`WORDED_REFUSALS` gets three entries. A function may answer `None`, and the command then prints what it prints today.

| Kind | The words |
|---|---|
| `vfs.interrupt.denied` | the message, then `: ` and the reason where there is one: `Denied by ann: Still in force.` |
| `vfs.permission_denied.policy` | the fact's message: `Refused by a policy: no peeking (policy keep_out)` |
| `vfs.conflict` | the detail, only where `data` holds `"unasked": True` |

`_admit` puts that mark on part 5's fact for an answer nobody asked for. Every other conflict prints as today.

So `rm f` prints `rm: cannot remove 'f': Denied by ann: Still in force.` and exits 1. The line goes on. The fact is kept among the line's warnings, as every refusal is.

- The hint is left out, against the line source's decision 18. It repeats the message, and the words are cut at 1,024 bytes, so the reason must come first.
- The second row changes what every command denied by a policy prints from this part on, also where nothing asks. An agent then reads the rule it met and does not look for a missing right.
- A step that cannot be stopped is of the second kind, so its command says why.

### 12. When a line cannot go on

| What | When it is found | The job |
|---|---|---|
| Another build | before any claim | waits (decision 7) |
| The walk differs, a nested script changed, or a version is gone: `vfs.conflict` of part 7 | before any claim | ends with that conflict: part 5 claims it and finishes it |
| A storage failure in the walk that may pass, by part 5's `may_pass`, or the walk's time | before any claim | waits |
| A storage failure that may not pass, `vfs.internal` | before any claim | ends with that failure: part 5 claims it and finishes it |
| It stops again and the store is away | before any claim | waits (decision 6) |
| The same | after the claim | ends with what it had printed and decision 6's fact, or in doubt where that cannot be stored either |
| The claim is lost | at the first claim | is the winner's. The host ends the machine as at a stop, and the output is dropped. |
| The live part spends a budget, or its time, with the claim held | after the claim | ends with that result and its output |
| The live part spends a budget before anything was claimed | before the claim | ends with that result: part 5 claims it and finishes it |
| The live part runs out of its time before anything was claimed | before the claim | waits, by part 5's decision 9 |
| The process dies after the claim | at the next `resume` | ends in doubt, and nothing is walked (part 5, decision 11) |

No row makes a live call after a difference was found (part 7, decision 13). An answer that does not fit its question is refused before any claim and leaves the job as it was. A line cannot hold a claim then, since its first live step is the one the answer is for (INFERRED).

### 13. A cancelled line is walked to its stop, and its result holds what it had printed

`Running` gains `async def printed(self, fs, journal: tuple[bytes, ...]) -> vfs.Run | None`: what the thing had printed at its last stop. A tool answers `None`. For a `Cancel` of a job that is not a `call`, `resume` reads the saved part and the journal, makes the thing by `KINDS`, awaits `printed` outside any `Run` of the jobs, and then calls `cancel_job` with the result. A result of `None` leaves part 5's decision 13 as it is.

For a line, `printed` walks the journal and makes no live call:

- It ends at the last entry, or at the first `opened` one. No policy is asked and no claim is taken. The only calls are part 7's reads of the bodies the line saw.
- It takes a line turn, and its time is decision 10's for a walk.
- Its answer is the output, the statuses and the warnings the walk rebuilt. `resume` sets the status 130 and puts `cancelled_by` first.

**A walk that fails does not stop the cancel**, by ruling 12 of the plan. A walk that cannot go on, another build and a storage that is away are all such failures. So is a saved part or a journal that cannot be read. The refusals of decision 7, and those of part 5's decision 5 for a kind with no entry in `KINDS` and for a stored call that cannot be read, are for an answer and never for a cancel. The result then holds no output and one warning of the failure's own kind: `what this line had printed could not be worked out, so none of it is here`.

That result and its warning are for a job of the kind `line` alone. Its `ops` is `("cli",)` where the saved part cannot be read, since nothing else on the row says whether `exec` began it: `verb` is the step's, and the kind of the join is only inside a digest (part 3, decisions 2 and 6). For a job of any other kind, one with no entry in `KINDS` among them, a failure to read or to make the thing counts as an answer of `None`, and part 5's decision 13 stands.

**A nested script that was running prints nothing here.** Its output is handed on when it ends. `echo before; bash /s.sh`, stopped inside the script, gives `before` alone, although the script had printed `in` (EXECUTED, cut). What such a script changed stands. An exec'd script is the outermost line, so its own output is there.

**A job cancelled with no result**, by a rewind or by the end of its session, keeps its journal. `resume` on it walks it the same way and answers the same result. It is worked out at each asking and is not stored, since a cancelled row takes no further write.

**A cancel after a lease ended** holds the output up to the last stop, and part 5's in-doubt fact beside it, since the lost resume may have gone further.

Two cancels at once each walk, and one of them wins the row. The other answers the stored result. A cancel that a rival beats begins again at the row, by part 5's decision 13, and walks again only where the job still waits.

### The rest

### 14. `journal_bytes` is a budget of the host

`HOST_BUDGETS` and `ShellBudgets` gain `journal_bytes`: the most bytes of the record one running line keeps, 16 MiB by default, a count from 0. Its default is part 7's `JOURNAL_BYTES`. With 0 nothing is kept, so no step of a line can be stopped, and each that asks is refused with `journal.unusable`.

It is not in `LOWERABLE`, so a `cli` call that names it is `invalid`, as with `program_runs`. It is not handed to the machine. A bare `run_line` uses the default. Reason: it bounds the host's memory, which is `lines` × `journal_bytes` at most, and one caller's line does not choose that.

### 15. A line stopped through a session is part 6's rules and three more

The later of parts 6 and 8 to land adds these, with the test of the crossing, by the plan.

- The door is the guard of the turn the line stopped in, so every live change is filed there. The guard gains `_cli_again`, which carries a typed line on with the guard as the line's router. The job names every policy of `kernel.session_names`, by part 6's decision 5, since the rest of the line may meet any of them.
- A stopped line stores no shell state. The resumed line stores it when it ends, by `keep_line_state` at that turn (READ, `src/vfs/base.py:3780`). The saved head gains `kept_cwd`, the directory the session's shell stood in, which `run_session_cli` needs to work out the new state.
- A line that asks again after a rewind removed its turn is answered `no_turn` by the store. Its job ends cancelled with part 6's reason, and the result has status 130 and what the line had printed.

A replayed read records nothing as shown. The first run recorded it when it read.

The log has a row for the `cli` or `exec` that stopped and one for the call that carried it on, and both hold the job's id. The rows of the verbs beneath hold none.

## Cost

| What | Rides on | Arithmetic | Bound |
|---|---|---|---|
| A line where no policy could ask | lines | one call of `guarded` | nothing kept, no statement |
| A guarded line that does not stop | its requests | part 7's hash and about 180 bytes a request, now paid | `journal_bytes`; no statement, but for part 7's before the line's own `rm`, `mv` or script |
| The place | verb calls of lines, within the 150,000 a day | three counters | none needed |
| An `exec` beneath a line that is always admitted | runs of tools and shipped words in guarded lines | one mapping, and the bound arguments read once more; `_admit` returns at once where no policy matches (READ, `src/vfs/base.py:4705-4707`) | the tool's input budget; no statement |
| A stop | 1,500 a day; ceiling 37,500 | `hold_reads`, 2 to 6 statements, beside part 4's two reads and part 3's three statements | a journal past 64 KiB adds one 1 MiB page a MiB, 16 a commit |
| A resume | the same | find, one read of each paged part, one fetch for each file the line had opened, claim, finish; and the machine's work up to the stop | the line's own fuel, verb calls and output |
| A line that stops `n` times | its stops | `n` walks, the work of about `n` / 2 lines when the stops lie evenly | the same, for each answer |
| A cancel | cancels | one walk and one commit | the same |

- **Per lock.** None is added in the database. The lock of decision 3 is in memory, and only calls beneath the same line wait for it, while the ids are found and the `exec` is encoded. A walk holds no transaction. The store is written after the line turn is given back.
- **A read never waits.** The statements of a walk are plain reads by key.
- **Memory.** One journal for each outermost running line, at most `lines` × 16 MiB, and one more copy while a stop is encoded.
- **The same on both engines.** Every statement is one of part 3's or part 7's.

## Left as it is

- **What a tool may do before it asks** is part 9's. Inside a line the outermost thing is the line, and the tool still answers its own `refusal()`.
- **The machine.** No Rust changes here.
- **`cmd > file`** stays two changes, one that empties the file and one that fills it. A policy that asks about each stops the line twice (EXECUTED, cut, "a program's output redirected").
- **The MCP reply** of a stopped line, and asking a client: part 10.
- **A line of the system actor** is refused as today, so no job of the kind `line` is the system's.

## Tests

Each is written first and seen failing. A store is in memory unless it says otherwise. No test reads a clock to judge a result.

**`tests/shell/test_line_job.py`**, new:

- `test_a_step_has_a_place_no_other_step_of_its_line_has`: the probe's lines, and a tool whose calls run side by side beneath a line; no two alike.
- `test_a_step_has_the_place_on_the_walk_that_it_had_at_the_stop`: an `exec`'d script, an `edit` whose preview reads, with no policy typed for `exec` a tool that writes, by whichever of parts 8 and 9 lands second, and a shipped word run by `exec_streams` beneath the line. Each is answered once and ended by that one answer. Mutant: `has_exec_policy` as today.
- `test_whether_a_target_takes_input_is_not_a_call_of_the_place`: the count after `exec_takes_input` and after a verb.
- `test_two_calls_that_ask_at_once_beneath_a_line_store_one_question`: a test's own thing makes two calls side by side, both held in `make_ready`; one job, whose question is the one both answers carry. `hold_reads` sends its statements once, and a second search made to fail does not run.
- `test_a_second_run_of_a_script_does_not_take_the_first_ones_answer`: the line of decision 2, whose two equal copies share a position; the person is asked four times and each answer lets one copy through.
- `test_a_line_with_no_policy_keeps_no_journal_and_sends_the_statements_it_did`.
- `test_a_policy_added_while_a_line_runs_cannot_stop_it`: 0 rows, and the `why`.
- `test_a_saved_line_reads_back_equal`: a typed line, a script, a script not yet read, a word; one cut short raises `SavedCallError`.
- `test_what_a_line_had_read_is_held_before_the_person_is_asked`: a file moved by another caller before the stop; the step is refused with the journal's sentence, the next command runs, 0 rows.
- `test_a_line_past_its_journal_bytes_goes_on_and_its_step_is_refused`, at the bound and at 0.

**`tests/base/test_stopped_lines.py`**, new. Those marked † also run on the Postgres leg:

- `test_a_line_stops_at_the_command_that_asks_and_goes_on_from_it` †: the outcome above, resumed from a second file system on the same database; the note stands once, and the interrupted result has status 126, no output and one error.
- `test_a_resumed_line_ends_as_one_that_never_stopped`: the nine lines of the probe, answered yes and no; streams, statuses, status and files.
- `test_no_fallback_runs_at_a_stop`: `||`, `if`, `set -e`, a pipeline, a script.
- `test_two_commands_of_a_pipeline_stop_the_line_twice` †: one job, two questions, a journal of two writes.
- `test_a_denied_command_prints_who_denied_it_and_the_line_goes_on`: with a reason and without; a reason of 2,000 characters with line breaks prints one line.
- `test_an_answer_nobody_asks_for_fails_its_command`: the policy is removed while the job waits; the file is unchanged and the next command runs.
- `test_a_line_that_ends_unstored_returns_what_it_printed`: a store that is away, and a second run while the first is claimed. `retryable` is false, the class is `never`, and the printed text holds neither `Retry` nor `send it again`. And a line that stops again in a resume with no claim while the store is away: the job waits and its revision is unchanged.
- `test_the_same_line_made_again_joins_at_its_first_stop`: one row, one id, and two notes; also by `run_line` called twice with a deadline, and with none; another directory, variable, input or limit is another job.
- `test_another_build_leaves_the_job_waiting`: the fingerprint replaced; the row's revision is unchanged, and a `Cancel` still ends it.
- `test_a_walk_that_differs_ends_the_job_and_changes_nothing`: a nested script edited while the line waited; one conflict, and 0 live changes.
- `test_a_storage_away_during_the_walk_keeps_the_answer_open`, and one whose walk ran out of its time, with the module's clock replaced.
- `test_the_live_part_has_the_whole_deadline`: the clock replaced; a line that spent most of its time before the stop goes on to its end; the same line run as `bash FILE` and by the script's path. And a nested live part that passes its own deadline still ends `timeout`.
- `test_a_failure_that_may_not_pass_ends_the_job`: a walk whose fetch answers `vfs.internal`.
- `test_a_stop_lets_go_of_the_terminal_capture`: no candidate is held when the turn is given back.
- `test_a_status_of_a_failed_walk`: 2 by `cli` and 126 by `exec`.
- `test_two_resumes_at_once_run_the_rest_once` †: one change, and the loser's output is dropped.
- `test_a_line_whose_resume_died_is_ended_in_doubt`: 0 machines made.
- `test_a_right_taken_away_while_a_line_waits_is_gone_when_it_goes_on`, the leak test: `read` and `write` are revoked, the live steps are refused, and no byte of a file read for the first time after the resume is in the result or the stored job.
- `test_a_tool_in_progress_starts_again`, and a finished one does not: the count of runs.
- `test_a_line_stopped_through_a_session_is_filed_under_its_turn`, by whichever of parts 6 and 8 lands second.

**`tests/base/test_stopped_scripts.py`**, new:

- `test_a_script_that_exec_runs_goes_on_from_its_step`: by `exec` with arguments and input; `ops` is `("exec",)`.
- `test_an_approved_exec_that_stops_inside_is_one_job`: asked about once for the `exec` and once inside; the kind goes from `call` to `line`.
- `test_a_script_edited_or_deleted_while_it_waits_goes_on_as_it_was`.
- `test_an_exec_denied_at_the_resume_runs_nothing_more`, and one that a new policy asks about keeps its journal.
- `test_a_script_whose_read_is_asked_about_is_read_after_the_answer`.
- `test_the_two_admissions_of_a_script_that_names_a_program_have_their_own_answers`.
- `test_a_shipped_word_that_exec_runs_is_stopped_as_a_line`.

**`tests/base/test_cancelled_lines.py`**, new:

- `test_a_cancelled_line_returns_what_it_had_printed`: status 130, the output, the warnings, and 0 verbs called or policies asked; a second `resume` answers the same.
- `test_a_cancelled_line_does_not_show_a_script_that_was_still_running`.
- `test_a_walk_that_fails_does_not_stop_the_cancel`: another build, a destroyed version, a storage away, a journal and a saved part that cannot be read; cancelled, no output, one warning, and `ops` of `("cli",)` where the saved part cannot be read. And a job of the kind `program`, which has no entry in `KINDS`: cancelled with no result.
- `test_a_cancel_beaten_by_an_answer_does_not_walk_again`: the rival wins between the walk and the cancel; one walk.
- `test_a_line_cancelled_with_its_session_can_still_say_what_it_printed`: through `cancel_session_jobs`; the row's revision is unchanged.

**Others.** `tests/base/test_stopping.py::test_every_thing_is_made_ready_after_the_preview_and_before_it_is_looked_at_again`. `tests/shell/test_budgets.py::test_the_journals_budget_is_the_hosts_alone`.

**Tests in the tree that change.** These pin `Permission denied` for a policy's denial, and will hold its reason:

- `tests/shell/test_host.py::test_a_denied_step_fails_as_a_command` and `::test_a_trash_address_on_a_mount_is_denied_as_its_original_path`;
- `tests/shell/test_refusal_words.py::test_commands_print_the_words_of_the_stat_refusal`, whose second case is a policy's;
- `tests/shell/test_lookup.py::test_a_lookup_that_failed_is_126_and_runs_nothing`, `::test_type_command_which_and_hash_say_a_refused_lookup_was_refused`, and `::test_each_refusal_prints_bashs_line`, whose last case is a policy's.

Part 4's `test_a_call_that_cannot_be_stopped_fails_and_stores_nothing` loses its cases of a line and of a script.

Where part 9 has landed, a call of a connected server in a line is told that it may ask, since `may_stop` then gives no fact. The line's row of `test_a_server_is_told_of_forms_only_where_the_call_can_be_stopped` moves, and `test_a_tool_inside_a_stand_in_is_given_no_answer` changes.

Where part 10 has landed, this part adds the tests of a line over MCP that part 10 names, `test_a_line_stopped_over_mcp_goes_on_from_its_answer` and `test_an_approved_picture_is_shown_once`.

## Scope

One pull request. No table, no storage method, no new verb.

**In**: `src/vfs/shell/line_job.py`, new; `src/vfs/shell/host.py`; `src/vfs/shell/host_components.py`; `src/vfs/shell/journal.py`, for the walk that makes no live call; `src/vfs/shell/invocation.py`; `src/vfs/shell/budgets.py`; `src/vfs/jobs/running.py`, `stopping.py`, `kinds.py` and `resuming.py`; `src/vfs/base.py`, with `has_exec_policy` of both runtimes; `src/vfs/session_guard.py`, for `_stop_kernel`; the tests above; the pages below.

**Out**: the journal and the replay, part 7; a tool or a server that asks, and `guarded` for a file system that holds a tool, part 9; a session's policies and the guard as the door, part 6; the MCP client, part 10; a program that asks, spec 6's part 14; output of a nested script that was running at a cancel, which needs its text kept and is in no part.

## What the docs must say

- **[The how-to](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md)**, step 7, loses the mark of what is not built. Five sentences change. The one that says the command was not run, of an interrupted result turned into text, becomes: it says that the step was not done, and that what ran before it stays done, which may include a part of the same command. A resume that finds another build leaves the job waiting, and the other refusals end it. A file moved while the line waits does no harm; one whose version was destroyed does. The LangGraph section gains: a line made again runs its earlier commands again before it joins its waiting job, so look for the job with `fs.jobs` first. The sentence on a cancelled line gains that a script still running shows nothing.
- **The jobs reference page** that part 5 makes gains the table of decision 6, without its unstored row's reasons, and the time of decision 10.
- **[The shell's page](../../documentation/reference/shell.md)**: the budget row "Record of one line, kept so that it can be stopped (`journal_bytes`, set by its host only) | 16 MiB"; status 126 gains "or the line waits for an answer"; the sentence on a refused lookup prints the policy's reason in its example; one paragraph on what a denied command prints; and, on the row of `deadline_ms`, that a stopped line whose live part may take more than 300 seconds can be ended in doubt by a second answer while the first still runs.
- **[Take vfs to production](../../documentation/how-to/take-vfs-to-production.md)**: `lines` × `journal_bytes` in the plan for memory, where a policy is installed.
- **The docstrings** of `cli`, `exec` and `run_line`, and of `HOST_BUDGETS`.

## Earlier decisions this reverses

- Line source, decision 17: the stopped step is judged first and its outcome delivered in the walk. The step is met live at its place, by the plan.
- Line source, decision 19: a place is a position and a count (decision 2).
- Line source, decision 18: the words hold the hint (decision 11).
- Line source, decision 23: one deadline covers the replay and the rest (decision 10).
- Line source, decisions 17 and 22: a cancel walks nothing. Reversed by its own choice 5, ruled 2026-12-05.
- Line source, decision 16: every resume that cannot replay ends the job. A failure that may pass leaves it waiting.
- Line source, decision 28, falls away with the record of what a line outside a session was shown.
- Part 7's choice 4: a policy's denial prints `Permission denied` until this part.

## Not checked

- No line was stored in a database, or carried on by another process. The probe cuts and goes on in one process, with a stand-in for the journal.
- No real question was asked: parts 4 and 5 are not built. The probe's policy denies, and the host ends the machine before it hears it.
- The probe put no tool, connected call or program at the stop. That each starts again from its top is part 7's rule, and its test is here.
- That a replay fits in the time the first run had. It is reasoned from the work being the same, and no time was measured.
- The clock of decision 10 was not built. The probe moved two open limits of its own, and took a nested script's instant from today's host.
- That two askers beneath a line would both pass a look made before `make_ready` was reasoned and not run. So was the harm of a second search that fails, and the lock is not built.
- No Postgres was used. The statements are those of parts 3 and 7, which ran theirs there.
- The list of tests that change was found by reading for policies that deny inside a line. One in another folder may be missing.

## Choices to confirm

1. **A line made again runs its earlier commands again** before it joins its job. The other side looks for a waiting job when a line starts, one read for each line where a policy is installed. Taken because the look can be added later, and because the plan promises no statement before a stop.
2. **A command that a policy denied prints the policy's reason.** The other side keeps `Permission denied` and leaves the reason in the warnings. Taken because the reason stops an agent from trying another way.
3. **An exec'd script goes on with the text it had**, though its file was changed, deleted or closed to the caller. The other side refuses it, as a nested script is refused. Taken because the plan rules that the text is kept, and because each step is still judged.
4. **The output of a nested script that was running is not in a cancelled result.** The other side keeps each nested script's text, and prints it. Taken because it adds nothing to what is stored, and can be added.
5. **The live part of a resumed line has the whole deadline.** The other side counts the replay against it. Taken because a long line could otherwise never end.
6. **A line stopped by another build waits.** The other side ends it at the first resume. Taken because a process of the old build may still answer it, and it lapses in 7 days.
7. **`journal_bytes` is the host's alone.** The other side lets a `cli` call lower it. Taken because letting a call lower it can be added later.
8. **A line whose question could not be stored fails as a policy's denial.** The other side keeps the store's own kind, whose printed hint tells an agent to retry. Taken because a line sent again does its first commands twice; the store's kind stands in `data`, so a host can still tell.

## One line

A line, or a script that `exec` runs, is kept with its record when a command needs a person, and one answer walks it back to that command and on to its end, with nothing run twice.
