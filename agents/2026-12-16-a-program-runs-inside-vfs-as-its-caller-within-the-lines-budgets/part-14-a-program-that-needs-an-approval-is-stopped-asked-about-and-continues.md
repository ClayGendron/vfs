# A program whose call a policy asks about is stopped, asked about, and started again from its top

A draft, written on 2026-12-17, not reviewed; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `34939fc6`, whose `src/`, `tests/` and `crates/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 14, the last, of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it is the "guest that asks from inside a run and continues" that the ten specs fold into spec 6. It is written from spec 3's drafts, read as evidence of intent: [the job](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), [the ask](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/), [the line that replays](../2026-11-22-an-interrupted-line-replays-its-replies/spec.md) and [the approval over MCP](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/). None of them is built. A line marked READ was read in the named file; one marked EXECUTED was run by a probe under [probes/part-14/](probes/part-14/), each beside its output: the policy probe and the within probe against vfs, the checkpoint probe and the start-again probe against the built wasiverse wheel.

## The outcome wanted

A program run by `exec` makes a call that a policy wants a person to approve. The run ends there, having changed nothing. The caller is answered at once with an interrupted result that names a job. When the person approves, the program is run again from its first line as the same caller, the approved call is carried out where it stands, and the run finishes.

```
$ cat tidy.py
data = open("/work/draft.md").read()
open("/work/contracts/acme.md", "w").write(data)   # a policy asks about this write
print("filed")
$ python3 tidy.py
Not approved yet: writing /work/contracts/acme.md needs approval (job 5d0c81aa…)
$ echo $?
126
```

After `fs.resume("5d0c81aa…", answer=True, authority=Authority.of(alice))`, the job's result is the run's own: `filed`, status 0, and the contract written once.

- **A run is stopped only before its first change.** A program that asks after it has written, made, moved or deleted anything has its asked call refused, because starting it again would repeat the change.
- **Nothing of the run is kept while it waits**: no place, no thread, no instance, no memory, no lock and no transaction. What is kept is spec 3's job row and the run's inputs.
- **The program never sees the ask.** It sees its call fail and its run end; on the run started again it sees the approved call succeed, or a refusal if the person said no.
- **A call that names no person is never stopped.** Its asked call fails as spec 3's ask directory rules.

## Builds on

- **Spec 3's second half, not built**: the policy that asks and `interrupt` (the job spec's decisions 8 and 9; the ask directory's decisions 4 to 6), the stored job and its kinds (decisions 2 to 6, 37, 40), `fs.resume` and who may answer (16, 17), the dispatch of an approved step with the vids it saw (22), the lease and `again` (23), the stored result (24), the join of a call sent again (26), the kinds `vfs.interrupt.denied` and `vfs.interrupt.cancelled` (27), cancel (29), the system refusal (30), a job's lifetime (36), and the five rules for tools that stop (READ, the job spec's `spec.md:859-863`). Part 14 uses them and decides none of them.
- **The line that replays**, not built: a line's job kind, its rule that a host program is started again from its first verb (decision 19), its interrupted `LineResult` with status 126 (22), and a line claimed twice (29).
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built: each file call one verb judged as the caller in a copy of the call's context (decision 4), one step and one row beneath `exec` (5), and `ERRNO_OF` (19 to 21).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: the changes a program makes (write committed at close, `mkdir`, delete, move, copy), the `seen` and `made` record, and that a change lands during the run and is not undone.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, not built: `RunMeter.charge`, `Stop`, the table of ends `ENDS`, `answer_of` and `within`, the run's outer deadline.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, reviewed, not built: `run_word` (decisions 9, 10), the system actor refused (decision 9), `LoopHop` and the run loops (17, 18), `RUN_PLACES`.
- **[Part 10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md)** and **[part 12](part-12-exec-of-a-stored-webassembly-module-runs-it.md)**: a script and a stored module run by `exec` of their path.
- **[Part 13](part-13-a-program-calls-a-verb-directly-through-the-door.md)**, reviewed, not built: the door, `Door._call`, its eight verbs and its answers.
- **The policy spec as built**: `Decision` is allow or deny (READ, `src/vfs/decisions.py:37-50`); `judge` asks the policies in turn, each under `POLICY_TIMEOUT_SECONDS`, 10.0 (READ, `src/vfs/judging.py:43-92`, `src/vfs/decisions.py:31`); `decisions.within(fs)` marks the kernel as inner (READ, `src/vfs/decisions.py:268-276`), and `_admit` asks no policy for a call inside it (READ, `src/vfs/base.py:4049`).

## What this part asks of wasiverse

Nothing. The shape chosen starts the program again through `run_async` as part 6 does, so no checkpoint, suspend or snapshot of wasiverse is used. A `Session` checkpoint was studied and set aside (decision 1).

## Terms

- **Ask**: a policy's answer that a step needs a person, raised by spec 3's `interrupt` from inside the judging of one verb.
- **Stopped run**: a run that ended because one of its calls was asked about. Its job waits.
- **Change**: a file call or door call that writes, makes a directory, deletes, moves or copies, or an `edit` or `write` through the door. A read, stat, list, glob, grep or search is not a change.
- **Started again**: run once more by `exec`, from the first line of the program, with the same words, environment, directory and input.
- **Place**: where in a run the asked call stands, so that the run started again can find it (decision 9).
- **Run job**: a job of spec 3 whose kind is `run` and whose saved part is the run's inputs (decision 7).

## What the code does today

- **No policy can ask.** A `Decision` holds `allowed` and `reason` and refuses a `None` (EXECUTED, the policy probe). No public name of vfs speaks of an interrupt, an approval, a resume or a job, the file system has neither `resume` nor `jobs`, and no `ErrorKind` names an interrupt (EXECUTED, the policy probe).
- **A policy that waits for a person is refused or holds the call.** Under its default timeout a policy that waits is refused after ten seconds with `vfs.permission_denied.policy`; with a timeout of 0.2 it answered "the policy waits did not decide within 0.2 seconds, so the step was refused" (EXECUTED, the policy probe). With a timeout of an hour it held the write until the caller's own deadline cancelled it, and nothing was stored (EXECUTED, the policy probe).
- **A stop raised from a policy escapes the verb.** A `BaseException` raised inside a policy left the verb as itself, and the write was not stored (EXECUTED, the policy probe). Spec 3's `interrupt` is a `BaseException` for this reason.
- **The system authority reaches no policy**; a named caller's write reached one (EXECUTED, the policy probe).
- **A kind the tree does not name answers status 126.** `exit_status` gives 126 to `vfs.interrupted`, `vfs.interrupt.denied` and `vfs.interrupt.cancelled`, and 130 to `vfs.cancelled` (EXECUTED, the policy probe; READ, `src/vfs/results/execution.py:496-512`).
- **`exec` is not a keyed verb**: it is not in `KEYED_OPS` (EXECUTED, the policy probe).
- **An `exec` inside `decisions.within(fs)` runs its inner verbs unjudged.** A stored script that writes a file a policy refuses was refused when run plainly, one policy call, and wrote the file with no policy call when run inside `within` (EXECUTED, the within probe). `within` is used today only by a rewind (READ, `src/vfs/rewind.py:1114`).
- **wasiverse checkpoints only a `Session`.** `run`, `run_async` and `run_wasm` take no checkpoint; a `Session` runs Python code strings and takes no program or words (EXECUTED, the checkpoint probe). A checkpoint during a turn blocked inside a provider call fails, "a turn is already running in this session", and one with a file held open fails, "left 1 file open; close them first" (EXECUTED, the checkpoint probe). A checkpoint of `x = 1` saved 7,846,919 bytes and one after `import pandas` 22,269,576 bytes; a saved checkpoint loaded in a second process ran (EXECUTED, the checkpoint probe).
- **A program started again repeats what came before its ask.** A program that appended to a log and then asked appended a second time when started again; one whose first change was the asked write left the store unchanged by its first run, and its second run's first two calls equalled the first run's two (EXECUTED, the start-again probe). The order of a set's iteration was the same in four runs without determinism and three with a seeded `DeterminismConfig` (EXECUTED, the start-again probe).

## The problem

Spec 3 lets a policy stop a verb and ask a person. A program run inside vfs makes many verbs, and the one asked about may be its tenth. vfs cannot answer the ask in place: holding the run alive while a person thinks holds a place of sixteen at most, a thread, a wasiverse instance, and the run's deadline, and spec 3's first ruling is that "VFS never asks a person and never waits for one". It cannot save the run's memory: spec 3's second ruling says nothing saved is a memory snapshot, and wasiverse checkpoints only a `Session` between turns. What remains is to end the run and start it again, and a run started again repeats whatever it did before the ask. This part decides when a run may be stopped, what the program and the caller each see, what is stored, and how the run started again finds and carries out the approved call.

## Decisions

### The shape of a stopped run

1. **A stopped run ends at the ask and is started again from its first line on the answer.** Three shapes were costed. (a) Blocked alive: the run holds a place of `RUN_PLACES`, which is at most 16 (part 6), a thread, an instance and its memory, for as long as a person takes, and its own deadline of part 5 ends it in seconds anyway; it breaks spec 3's first ruling and the rule that a lock other callers need is held for a commit. Today's only form of it is a policy with a long timeout, which held the call until the caller's deadline (EXECUTED, the policy probe). (b) Ended and started again: nothing is held while the job waits, and spec 3's tools (`spec.md:859`) and its line (decision 19) already work this way. (c) A wasiverse `Session` checkpoint: it breaks spec 3's second ruling, runs only Python code strings and not a program by its words, cannot be taken while a turn is inside a provider call, which is exactly where an ask is raised, and saves 7.8 to 22 MB a stop (EXECUTED, the checkpoint probe). (b) is taken. A fourth shape, a journal of the run's answers replayed on its start again, is the other side in "Choices to confirm".

2. **A run may be stopped only before its first change.** Once a run has made a change that succeeded, was refused in doubt, or raised, an ask from any later call is not a stop: that call fails, as spec 3's rule for tools has it, "a tool asks before it changes a file" (`spec.md:860`), and as the line spec's law of one change and no verb after it. The reason is EXECUTED: a change before the ask was made again when the run was started again, a log appended twice (the start-again probe). Part 4's changes land during the run and are not undone, an append has no guard, and part 4's decision 25 keys no change, so nothing could keep the change from being made twice. The asked call fails with `vfs.invalid` and the words "this call needs approval, and the program changed a file before it; a run is stopped for approval only before its first change", and its file call answers `EINVAL` by part 3's table. The asked call itself may be a change: it is the first.

3. **A call that names no person is never stopped.** The ask directory's decision 4 holds: the asked call fails with `vfs.invalid` and its words, and no job is made. A run by the system authority is refused by part 6 before it starts, and spec 3's decision 30 refuses its ask besides. A program cannot pass the stop by running under another subject: the run's authority is the caller's (part 6).

### What the program sees

4. **The stop ends the run at the asked call, and no call follows it.** The asked call's verb raises spec 3's `interrupt` out of `judge`. The provider of part 3 or `Door._call` of part 13 catches it, records it on the run (decision 8), and asks the meter to end the run with `Stop.asked`, a new stop of part 5's `Stop`. From then on `RunMeter.charge` answers `ECANCELED` to every call, as it answers `EDQUOT` once the verb calls are spent, and the run loop ends the instance as it ends one at its deadline. The reason: a program that went on after a failed call could read, print or change things that the run started again would do again; ending it keeps the first run to what came before the ask, which decision 2 has already made free of changes.

5. **The program sees a failed call, never the ask.** A file call answers `ECANCELED`. A door call raises `ToolError("<tool> stopped: the run is ending")`, the words part 13 gives a call refused by the meter; it carries no job, question, preview or payload. The reason: the program is not the one asked, and spec 3's ninth ruling shows no invitation to resume to the one that made the call. A program that could read the question could print it to the caller as its own output and dress a forged approval in it; a program that sees only a failure has nothing to forge.

6. **On the run started again, the approved call succeeds as itself and a denied one fails as a refusal.** An approved call answers as the verb answered when carried out (decision 10). A denial is spec 3's `vfs.interrupt.denied`: a file call answers `EACCES` and a door call answers the payload of kind `vfs.interrupt.denied`, as a refusal by a policy reads today. A cancelled job runs nothing again (decision 13). Part 3's `ERRNO_OF` gains three rows: `interrupt.denied` to `EACCES`, `interrupt.cancelled` to `ECANCELED`, `interrupted` to `ECANCELED`; its test that every `ErrorKind` is placed then holds them.

### What the caller sees

7. **The answer of a stopped `exec` is an interrupted `Run`, and its job is a run job.** It has `success` false, one error of kind `vfs.interrupted` with spec 3's words and the job, empty standard output and error, and status 126, the status `exit_status` gives an unknown kind today and the line spec gives an interrupted line (decision 22). The job is a spec 3 job of kind `run`, made by the kind object of decisions 37 and 40. Its saved part is the asked step, spec 3's own, and the run's document: the path `exec` ran, its words, environment, directory, input, and the session, if any. Output written before the stop is not returned and not stored: it is output of a run that will be run again and print it again. The reason for 126 over another number: a program whose run did not finish reads "found and not run", which is what the caller must do next, and no new status is invented.

8. **The job is stored when the run stops, never earlier.** Spec 3's decisions 2 and 6: the job row and its saved part are written and committed before the interrupted `Run` is returned, and nothing is written for a run that does not ask. The fingerprint of decision 26 is taken over the run's document, so the same `exec` sent again by the same caller while the job waits joins it rather than making a second.

9. **The place of the asked call is its verb, a digest of its paths, and its count among such calls.** The run started again must find the asked call among calls whose number and order are its own. The place is the verb's name, a SHA-256 of its sorted paths, and `k`, the number of earlier calls in the same run with the same verb and the same digest. Spec 3's decision 9 makes the interrupt's id from this place. A counter of all calls is not taken, because a read that answers differently on the start again, a listing grown by one, shifts every later count; a call is found by what it does, not by when. Inside a line, the place is the line's own place of its `exec` command followed by the run's place, as the line spec writes `12.2`; inside a running line the line's kind owns the job and the run's document is part of the line's.

10. **On the run started again, the call at the place is carried out by spec 3 if it is the step approved, and judged live if not.** The run job's `carry_out` runs `exec` again as the caller, through part 6's `run_word`, with a fresh budget (decision 12). When a call reaches the place, its step's canonical form (the ask directory's decision 6) is compared with the stored step's. Equal, it is dispatched by spec 3's decision 22, with the vids the stored step saw, and its answer is handed to the program; a vid that has moved ends the job as decision 22 says, and the program's call fails with that answer's errno. Not equal, the approval does not cover it: the call is judged as any call is, and a policy may ask about it again (decision 11). Every other call of the run is judged live as the caller, as in the first run.

11. **A second ask on the run started again stops it again, before a change; after one, it fails.** Before a change, the job is stopped again by spec 3's `stop_again` with the new place and step, and the caller of `fs.resume` is answered with the job still waiting. After a change, decision 2 holds. The rule of one interrupt at a time (spec 3's fourth ruling) is kept: a run asks one question at a time and is started again once per answer.

12. **Budgets and the deadline are counted afresh on each run.** While the job waits nothing runs, so nothing is charged. The run started again gets `budget_for` at the time of the resume and part 5's deadline of its own, as the line spec's decision 23 does. A run started again that ends before it reaches the place, by its deadline, a budget, a failure or by finishing, finishes the job with that `Run` as its result, and the approval is not used.

13. **A denial runs the program again; a cancel does not.** A denied job is started again, so the program can go on with the denial in hand; most programs print the refusal and stop. A cancelled job (spec 3's decision 29) is finished with `vfs.interrupt.cancelled`, status 130 by `exit_status` of a cancelled kind once spec 3 places it, and nothing runs. The reason for running a denial: that is what a program that asked a question expects, and it costs one run.

14. **How a caller continues: `fs.resume`, the same call again, or the sealed resend over MCP.** A library caller passes the job id to `fs.resume(job_id, answer, authority=)`, spec 3's decision 16, and who may answer is spec 3's decision 17, read and write on the step's paths; a program never can, since it holds no authority and no job id. The same `exec` sent again by the same caller joins the waiting job (decision 8). Over MCP the approval directory's sealed state, bound to the caller, the call and its arguments, is resent with the answer. `exec` gains no request key: it is not a keyed verb, and the job's fingerprint is its join.

15. **The job's result is the run's whole `Run`.** Spec 3's decision 24 bounds a stored result at 1 MiB, and the line kind stores its result whole. A run job stores its `Run` whole as the line kind does, since its two streams are each bounded by part 5's `output_bytes` and the run is one call. A run job is claimed once: `again` is false, and a job claimed a second time after its lease lapsed is finished with a conflict and no run, as the line spec's decision 29 has it, because a run cannot know whether its first claim's change landed.

### What runs a stop can come from

16. **Every run kind stops the same way, through the provider or the door.** A catalogue word run by `exec` or typed in a line (part 6), a `#!` script or a word script (part 10), a stored WebAssembly module (part 12, file calls only, no door), a run inside a pipeline, a run through a session, and a run asked for over MCP. Each reaches the same provider and the same door, so each stops by decision 4. The run started again is `exec` of the same path, so a script or module is read again from the store; a run in a pipeline or a line is started again only as part of its line, by the line's kind; a run in a session is resumed through the session as spec 3's decision on sessions says.

17. **A run's file calls and door calls are judged even when the `exec` itself is dispatched inside `within`.** Spec 3's decision 22 carries out an approved step inside `decisions.within(fs)`, so that its inner kernel calls are not judged again. An `exec` carried out that way would run all of its program's calls unjudged (EXECUTED, the within probe). The provider and the door therefore make each call in a context with the kernel removed from `ctx.inner`, through a new function `decisions.outside(fs)` beside `within`. The run job's `carry_out` does not use `within` for the `exec` either; only the one approved call at the place is dispatched as spec 3's decision 22 says.

### What is stored, where, and for how long

18. **One job row and one saved part a stop, kept for the job's life.** The row is spec 3's `vfs_jobs` row; the saved part holds the asked step and the run's document. The input is stored as given, up to part 6's 16 MiB; it is paged into `vfs_job_pages` past `JOB_INLINE_BYTES` (spec 3's decision 4). The row lives in the mount spec 3 places jobs in, is read only by the caller that made the job and those spec 3 lets answer it, and is lapsed after `job_lifetime`, seven days (spec 3's decision 36). A stopped run keeps nothing else: no instance, place, thread or memory. The run's own output before the stop is not kept (decision 7).

### Where it lives

19. **A new module `src/vfs/programs/stops.py` holds the run job's kind and the place.** It holds `RunStop` (the place and the stored step), `run_place`, the run job's kind object with `carry_out` and its fingerprint, and the comparison of decision 10. The provider, `Door._call`, `RunMeter`, `ENDS` and `ERRNO_OF` each gain one branch or one row in their own parts' modules; `decisions.outside` is added beside `within`. Part 6's `run_word` gains the conversion of a run that stopped into the interrupted `Run`.

20. **Part 5's table of ends gains a row for `Stop.asked`.** Its kind is `vfs.interrupted`, its status 126, its words none of the meter's (the job's words are spec 3's), and its stream is empty.

### When it is built

21. **Part 14 is built after spec 3's third landing, as one pull request.** Nothing of it can be built before: there is no ask to catch, no job to store and no resume (EXECUTED, the policy probe). A run in a line waits also on the line spec's third landing; until that lands, a run in a line that asks fails its call as decision 2's refusal with the words "a run inside a line cannot be stopped yet", and a run by `exec` stops. The test doubles of the tests' first group can be written before, but not merged before spec 3 lands, since they import its names. Whether this is in 0.1.0 is the third choice.

## Cost

Figures from the reference deployment, at 150,000 verb calls a day.

- **Runs that ask.** No measurement exists. As an *assumption*, one run in a hundred is asked about, and runs are a small share of verb calls; even at 1,500 runs a day that is 15 stops a day. Each stop is one job row and one saved part, written in one transaction before the answer: a few KB for a typical run, at worst the 16 MiB input and the asked body, paged. Each is kept seven days at most, about a hundred jobs standing.
- **Waiting.** Nothing. No place of the sixteen, no thread, no instance, no memory, no lock and no open transaction is held while a person decides. This is the multiplier the shape was chosen for: under shape (a) one waiting run holds one place in sixteen for as long as a person takes.
- **The run started again.** One more run per answer, with its reads repeated: at most part 5's verb calls, and a program that stops before its first change has, in practice, read a few files. One run for 15 stops a day is a rounding error at the reference deployment.
- **Per call.** A run that never asks pays one comparison of an empty stop record per call and one `ctx.inner` copy per call for decision 17. Nothing is added to the write path, the index path or a batch.
- **Per lock.** None. The job is written in spec 3's own transaction, committed before the answer, and no lock outlives it.

## Left as it is

- **Spec 3's ask, job, resume, preview, lease, lifetime and kinds.** Part 14 uses them and changes none of them.
- **Part 4's changes**: they land during the run and are not undone; decision 2 is built on that, not against it.
- **Part 5's budgets and deadline**, except the new stop and its row.
- **What a run prints.** A run that stops before its first change may have printed; that output is dropped and printed again by the run started again.
- **The program's own idempotence outside vfs.** A program has no network and no host file system (part 6), so a run started again can repeat nothing outside vfs.

## Tests

Tests first, at the layer each lives. `tests/programs/test_stops.py` holds the first two groups; the third needs program files and is marked `programs("python")`, `programs("awk")` and `programs("wasm")`.

Without program files, with a recording double of the run loop that makes file calls and door calls from a list:

- `test_an_ask_before_any_change_ends_the_run_and_stores_one_job`: one job row, one saved part, the `Run` is `vfs.interrupted`, status 126, empty streams; counted rows, not time.
- `test_no_call_runs_after_the_stop`: the double's later calls each answer `ECANCELED`, and the policy is asked once.
- `test_an_ask_after_a_change_fails_the_call_and_makes_no_job`: `vfs.invalid` with decision 2's words, `EINVAL`, zero job rows; once for each change verb, write, mkdir, delete, move, copy, and the door's `write`, `edit`, `delete`.
- `test_a_call_that_names_no_person_is_never_stopped`: anonymous and a service subject, `vfs.invalid`, zero jobs.
- `test_the_door_hands_the_program_no_job_and_no_question`: the `ToolError`'s text holds neither the job id nor the question.
- `test_a_resume_starts_the_run_again_and_carries_out_the_approved_step_once`: one dispatch by spec 3, policy calls counted, one write stored.
- `test_a_step_that_differs_at_the_place_is_judged_live`: changed arguments at the place reach the policy again.
- `test_the_place_survives_a_listing_grown_by_one`: an extra read before the asked call is found by verb, digest and count.
- `test_a_second_ask_before_a_change_stops_the_same_job_again` and `test_a_second_ask_after_a_change_fails`.
- `test_a_denial_answers_eacces_and_a_door_denial_payload`, `test_a_cancel_runs_nothing`, `test_a_run_job_claimed_twice_is_a_conflict_and_not_run`.
- `test_the_same_exec_sent_again_joins_the_waiting_job`: one job row after two calls.
- `test_a_run_carried_out_inside_within_still_judges_its_calls`: the within probe's case, one policy call, the file not stored.
- `test_errno_of_places_the_three_interrupt_kinds` and `test_the_table_of_ends_has_a_row_for_asked`.

With program files, end to end:

- A Python program that reads, asks to write, and prints: stopped, resumed, `filed` printed once, the file written once.
- A Python program that appends and then asks: the ask fails, the log holds one line, no job.
- An `awk` script by `#!` that writes an asked file: stopped and resumed.
- A WebAssembly module of part 12 whose file write is asked: stopped and resumed.
- A door call asked about from Python: `ToolError` on the stop, the verb's answer after the approval.
- On the Postgres leg, the job row and its pages of a run with a 1 MiB input.

## Scope

In: decisions 1 to 21; `src/vfs/programs/stops.py`; the branch in the provider, the door and the meter; the rows in `ENDS` and `ERRNO_OF`; `decisions.outside`; `run_word`'s conversion; the tests above; the docs below.

Out: anything of spec 3 itself; a journal of a run's answers; a checkpoint of wasiverse; a stop after a change; a run in a line before the line spec's third landing; a request key on `exec`.

## What the docs must say

- `documentation/how-to/interrupt-a-job-and-ask-a-person.md`, a section "A program that asks": a run is stopped at the asked call and started again from its first line when the job is answered; a program asks before it changes a file, and a call asked about after a change fails; the program sees its call fail, never the question; the status is 126 while the job waits.
- `documentation/reference/programs.md`, a row in its table of ends for a stopped run, and a line under file calls: `ECANCELED` once the run is stopping, `EACCES` for a denial.
- `documentation/reference/programs.md`, under the door: the `ToolError` text of a stopped run and the denial payload.
- The glossary: "stopped run" and "started again".

## Earlier decisions this reverses

- **Part 5's `Stop` and its table of ends** gain `asked`; part 5 listed three stops.
- **Parts 3 and 4's `ERRNO_OF`** gain three rows.
- **Part 6's `run_word`** gains a conversion of a stopped run, and the run's document becomes the run job's saved part.
- **Part 13's `Door._call`** gains the branch of decision 4.
- **The plan's table of ownership** gives part 14 part 13's door and spec 3's job; these four amendments to parts 3 to 6 and the function in `src/vfs/decisions.py` are outside it. They are written here as cut and are each one branch or one row.

## Not checked

- Nothing of this part is run end to end: spec 3 is not built, so no ask, job or resume exists to probe. The probes show what the tree and wasiverse do today.
- The JavaScript guest was not run; the door's `ToolError` for `node` and `perl` is taken from part 13.
- The Postgres leg was not run.
- That a program started again makes the same calls was checked only for a set's order; a program that reads the clock or random numbers was not checked, and decision 9's place is chosen so that it need not be.
- The share of runs that ask is an assumption with no measurement.

## Choices to confirm

1. **End and start again (taken) or replay a journal.** Taken: the run is started again and every call but the approved one is judged live. The other side stores every answer of the first run and hands them back in order, so a change before the ask is not repeated and decision 2's limit falls; it needs the run to make the same calls in the same order, which only a deterministic run can promise, stores every body read, and answers a program from a store a policy has not judged afresh. Reversing it later replaces decision 10's comparison with a journal and lifts decision 2; the stored job keeps its shape.

2. **No stop after a change (taken) or a stop with the change repeated.** Taken: an ask after a change fails its call. The other side stops anyway and warns that earlier changes run again, which writes a log twice (EXECUTED, the start-again probe). Reversing it is one branch removed and a word in the docs, and it cannot be undone for a caller once a change has been made twice.

3. **In 0.1.0, built last (taken) or after it.** Taken: part 14 is built in 0.1.0 if spec 3's third landing is, as the last pull request of spec 6; if spec 3's second half has not landed, part 14 moves to 0.2 with it, as part 12 moves with its own dependency. The other side ships 0.1.0 with programs that cannot stop, whose asked calls are refused by a policy as today. Reversing costs nothing built.

4. **Status 126 (taken) or a status of its own.** Taken: 126, what the tree and the line spec give an interrupted kind. The other side reserves a status, for example 75 (`EX_TEMPFAIL`), so a shell can tell "waits for a person" from "not run". Reversing is one row of `exit_status` and the docs.

5. **The run started again runs the program as stored at the resume (taken) or as stored at the stop.** Taken: the approval binds the step, not the program; a program changed in between is judged afresh call by call and the approved step is carried out only if it is reached unchanged. The other side pins the program's vid in the run's document and refuses a resume when it moved. Reversing is one vid and one refusal.

6. **A run's calls are judged inside `within` (taken) or `within` is left as spec 3 has it.** Taken: decision 17's `decisions.outside`. The other side has spec 3's dispatch never use `within` for an `exec`, which is spec 3's and spec 5's to rule. Reversing removes one function.

## One line

A program whose call a policy asks about is ended at that call before it has changed anything, the caller gets a job, and on the answer the program is run again from its top with only the approved call carried out as approved.
