# A program whose call a policy asks about is stopped, asked about, and started again from its top

Not yet revised to [the plan](plan.md) of 2026-12-22, which stands where the two disagree: see "What changes in each part" there. This part is revised before it is built.

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-14-spec-review.md), "Not yet" both times) and amended on 2026-12-17 to answer both, the second review's fix text written in; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `ed62acaf`, whose `src/`, `tests/` and `crates/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It was read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again and the text has not been reviewed since. It is part 14, the last, of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md): the "guest that asks from inside a run and continues" folded into spec 6. It is written from spec 3's drafts, read as evidence of intent and none built: [the job spec](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), [the ask directory](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md), [the line that replays](../2026-11-22-an-interrupted-line-replays-its-replies/spec.md) and [the approval over MCP](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md). A line marked READ was read in the named file; one marked EXECUTED was run by a probe under [probes/part-14/](probes/part-14/), each beside its output: the policy, within and mkdir probes against vfs, and the checkpoint, start-again and binding probes against the built wasiverse wheel. The review's within and determinism probes are under [probes/part-14-review/](probes/part-14-review/).

## The outcome wanted

A program run by `exec` makes a call that a policy wants a person to approve. The run ends there, having changed nothing but the folders it made. The caller is answered at once with an interrupted result that names a job. When the person approves, the program is run again from its first line as the same caller, the approved call is carried out where it stands if it is the same call, and the run finishes.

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

- **A run is stopped only before its first change.** A `mkdir` is not counted as one, since making a folder again changes nothing.
- **An answer covers one call exactly**: its verb, its paths, every checked argument with its body by digest, and the files the run had read. Another call at that place is asked about afresh.
- **One run is started again at most eight times**, so no program can ask without end.
- **Nothing of the run is kept while it waits** but the job row and the run's inputs. The program never sees the question.

## Builds on

- **The job spec**, draft, not built: `interrupt` and the asking context (its decision 8), the interrupt's id (9), the stored job (2 to 6), `resume` (16), who may answer (the ruling of 2026-12-05 above its choices, which overtakes its decision 17, and the overview's ruling 19), the dispatch of an approved step with the vids its preview saw (22), the lease (23), the stored result (24), the join (26), the kinds `vfs.interrupt.denied` and `vfs.interrupt.cancelled` (27), cancel (29), the system refusal (30), `GuardedRouter.for_job` (34), `job_lifetime` (36), the kinds of a job (37, 40), and its five rules for tools (`spec.md:859-863`). Part 14 needs five amendments to it, listed below.
- **The ask directory**, draft: a call that names no person fails (its decision 4), `review` typed `Mutation | ExecStep` (5), a step's canonical form (6).
- **The line that replays**, draft: a host program started again from its first verb (decision 19), an interrupted `LineResult` at 126 and a cancelled one at 130 (22), budgets afresh (23), the join at the stop (25), a line claimed twice (29).
- **[Parts 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md), [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) and [5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, standing "Not yet": the provider and `ERRNO_OF`; the changes, and the `seen` record (part 4 decision 10); `RunMeter.charge`, `Stop`, `ENDS`, `limits.within`, `RUN_PLACES`.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, **[part 10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md)**, **[part 12](part-12-exec-of-a-stored-webassembly-module-runs-it.md)** and **[part 13](part-13-a-program-calls-a-verb-directly-through-the-door.md)**: `run_word`, a script, a module, the door and `Door._call`.
- **The policy spec as built**: `Decision` is allow or deny (READ, `src/vfs/decisions.py:37-50`), each policy timed at `POLICY_TIMEOUT_SECONDS`, 10.0 (READ, `:31`), `decisions.within` (READ, `:268-276`) and `_admit`'s skip (READ, `src/vfs/base.py:4049`).
- **[An approved `exec` judges each call its script makes](../2026-12-17-an-approved-exec-judges-each-call-its-script-makes/spec.md)**, a spec of its own: the hole of the job spec's decision 22 for every `exec` (decision 20 here).

## What this part asks of wasiverse

Nothing. A run is started again through `run_async` as part 6 runs it; no checkpoint or seed of wasiverse is used (decisions 1, 14). At `75c8eeb` the call is `run_async(program, args, ...)`, and a `Session`'s `checkpoint()` is `snapshot()` (READ, `tests_wasiverse/public_api.txt:40-45`, `:85`); neither changes this.

## What this part asks of the job spec

Five amendments, each to be written into the job spec by its review, or filed as a spec of their own under `agents/` before part 14 is built. Each reads `stops.RUNNING`, part 14's context variable of decision 4.

1. **Decision 8, the asking context**: `asking` takes the place of a call made while `stops.RUNNING` is set from the running run (decision 9 here), as it takes a line's from `journal.running`.
2. **Decision 8, step 3**: a `Run` made while the running run's `changed` is set, or its `starts` has reached `RUN_JOB_STARTS`, may not be interrupted, and `interrupt` raises part 14's refusal with its words (decisions 2 and 13 here).
3. **Decisions 37 and 40**: while `stops.RUNNING` is set and no line is running, `store_job` and `stop_again` store a job of the kind `run`, found by the running run and not by the class of the stopped step, with the run kind's fingerprint and the run's document as the saved part's own document.
4. **Decision 20**: for a job of the kind `run`, as for `line`, a denial by an answer, a denial by a policy and an allow whose answer was never used are handed to the kind and do not finish the job.
5. **Decision 22**: an approved step met by a running run at the place of the resume that started it is dispatched by `_admit` with no policy and with the vids its preview saw; a step at an earlier approved place is judged with its recorded answer in the `Run`; and `decisions.within` covers that step's own admission alone (the spec of its own above).

A sixth is to the line spec's decision 19, for a run inside a line (decision 9 here).

If the job spec takes any of the five otherwise, part 14 is not built until it is amended to that spec's shape and reviewed again; choice 3's other side then holds for 0.1.0.

## Terms

- **Stopped run**: a run that ended because one of its calls was asked about. Its job waits.
- **Change**: a file call or door call that commits a write, deletes, moves or copies, or a door `write`, `edit` or `delete`, that landed, was refused in doubt, or raised. A read, stat, list, glob, grep, search or `mkdir` is not one.
- **Started again**: run once more by `exec`, from the program's first line, with the stored words, environment, directory and input, as the job's caller.
- **Place**: where in a run the asked call stands (decision 9). **Approved place**: a place with an answer recorded for one exact step (decision 11).
- **Run job**: a job of the kind `run` (decision 7).

## What the code does today

- **No policy can ask.** `Decision` holds `allowed` and `reason` and refuses `None`; no public name speaks of an interrupt, a resume or a job; `exec` is not in `KEYED_OPS` (EXECUTED, the policy probe).
- **A policy that waits for a person is refused or holds the call.** At a timeout of 0.2 it was refused "the policy waits did not decide within 0.2 seconds"; at an hour it held the write until the caller's deadline cancelled it, and nothing was stored (EXECUTED, the policy probe). A `BaseException` raised in a policy left the verb as itself (EXECUTED, the policy probe).
- **`exit_status` gives 126 to an unknown kind**, `vfs.interrupted` and both `vfs.interrupt.` kinds included, and 130 to `vfs.cancelled` (EXECUTED, the policy probe).
- **An `exec` inside `decisions.within(fs)` runs its inner verbs unjudged**: a script's denied write landed with no policy call (EXECUTED, the within probe), and so did a nested `exec` (EXECUTED, the review's within probe, A); removing the kernel from `ctx.inner` restored the policy (C).
- **wasiverse checkpoints only a `Session` between turns.** `run_async` takes no checkpoint; a checkpoint inside a provider call fails "a turn is already running", one with a file open fails; a checkpoint saved 7.8 to 22 MB (EXECUTED, the checkpoint probe). At `75c8eeb`, READ and not run: still only a session, between turns. `Session(program, ...)` and `open_session(program, ...)` open one for `python`, `js` or `perl`, each a program whose catalogue row says `supports_sessions` and `supports_snapshots` (`crates/wasiverse-manifest/artifacts.toml:14-15`, `:64-65`, `:104-105`); `Session.snapshot()`, renamed from `checkpoint()`, refuses during a turn, "a turn is running; snapshot between turns", and with a file left open (`crates/wasiverse/src/session.rs:434-450`). A `Snapshot` can be written to a file and read back in a later process (`Snapshot.save`, `Snapshot.load`), names the program that made it and is refused for another (`63c7c00`; `docs/wasiverse/sessions.md:90-133`). A session takes code a turn and no words of a program (`public_api.txt:40-45`); it has no lifetime limit by default and ends after 15 minutes idle (`6c6fae6`; `sessions.md:214-215`). `run_async` still takes no snapshot of a run in progress. The size of a snapshot was not measured again.
- **A program started again repeats what came before its ask**, a log appended twice; one whose first change is the asked write leaves the store unchanged and repeats its calls up to it (EXECUTED, the start-again probe).
- **A folder made again changes nothing.** `mkdir` with `parents` and `exist_ok` made a second time succeeded with the folder's vid unchanged; as the provider sends it, both false, it answered `vfs.exists` with the vid unchanged (EXECUTED, the mkdir probe). `os.makedirs(exist_ok=True)` stats first and sends no `mkdir` for a folder that is there (READ, part 4 decision list, "The other calls").
- **A step holds more than its path.** Two writes to one path with other bodies, and a third with `append`, reached the policy with equal `reach` and unequal fields; no step has a canonical form yet (EXECUTED, the mkdir probe).
- **What a program sees differs between runs.** `time.time`, `random.random`, `os.urandom` and `uuid4` differed in two runs; with a seeded `DeterminismConfig` all but the clock were equal; a set's order and `hash` of a `str` were equal in both (EXECUTED, the review's determinism probe; the start-again probe). At `75c8eeb` `DeterminismConfig` has the same fields (READ, `public_api.txt:4`); not run again.
- **What an answer must bind.** Run against wasiverse with a simulated ask: a program whose policy asks about two reads never finished in eight starts when a second stop replaced the stored step, and finished in three when every answered place was kept; a write whose body holds a `uuid4` was carried out under an answer given for another body when places were found by path alone, and was asked again at every start, ended by the cap, when bound by digest; with a seed it finished (EXECUTED, the binding probe).

## The problem

Spec 3 lets a policy stop a verb and ask a person. A program makes many verbs, and the one asked about may be its tenth. vfs cannot hold the run while a person thinks, since "VFS never asks a person and never waits for one" (the overview's ruling 1), nor save its memory (ruling 2). It can end the run and start it again, and a run started again repeats what it did before the ask and may make other calls than before. This part decides when a run may stop, what the program and the caller see, what an answer covers, how often a run may be started again, and what is stored.

## Decisions

### The shape of a stopped run

1. **A stopped run ends at the ask and is started again from its first line on the answer.** (a) Blocked alive holds one place of `RUN_PLACES` (part 5), at most 16, a thread, an instance and its memory for as long as a person takes, against ruling 1 and the rule that a lock others need is held for a commit; part 5's deadline ends it in seconds anyway, as the hour-long policy showed (EXECUTED, the policy probe). (b) Ended and started again holds nothing while the job waits, and the job spec's tools and the line spec's programs already work so. (c) A `Session` checkpoint breaks ruling 2, runs Python code strings and no program by its words, cannot be taken inside a provider call, where an ask is raised, and saves 7.8 to 22 MB a stop (EXECUTED, the checkpoint probe). (b) is taken; a journal replayed is the other side of choice 1. At `75c8eeb` (c)'s facts are these, by reading: a session's snapshot exists for Python, JavaScript and Perl, not Python alone, and can be saved to a file and loaded in another process; it still runs code a turn and no program by its words, and is still refused while a turn runs, so it cannot be taken inside a provider call (`crates/wasiverse/src/session.rs:437-440`). Ruling 2 and the last two reasons hold; the choice is open again only in the sense choice 10 names.

2. **A run may be stopped only before its first change.** After a change, an ask from any later call is not a stop: that call fails `vfs.invalid`, "this call needs approval, and the program changed a file before it; a run is stopped for approval only before its first change", and a file call answers `EINVAL`. A change before the ask is made again when the run starts again (EXECUTED, the start-again probe), part 4's changes are not undone and are keyed by nothing, and the job spec's rule 2 for tools says the same. The asked call itself may be a change: it is the first. The refusal is made inside `interrupt`, before any job is stored, by the job spec's step 3 as amended (amendment 2), reading the running run's `changed`, which part 4's write half sets. A `mkdir` does not set `changed`: made again it changes nothing (EXECUTED, the mkdir probe), so a program that makes its output folder first can still be stopped; a run denied or cancelled after a `mkdir` leaves the folder, empty, and the docs say so. `os.mkdir` of a folder the first run made raises `FileExistsError` at the start again, so a program that uses it ends there and the answer is not used; `os.makedirs(exist_ok=True)` passes. A temporary folder (`tempfile.mkdtemp`, `TemporaryDirectory`) is named at random, so each start makes one more, up to eight, and a call asked inside it is asked again at each start (decision 14).

3. **A call that names no person is never stopped.** The ask directory's decision 4 holds: the call fails `vfs.invalid`, and no job is made. The system authority is refused a run by part 6 and an ask by the job spec's decision 30.

### What the program sees

4. **A run marks itself to the job spec for its whole length, and the asked verb's interrupted answer ends it.** `run_word` sets `stops.RUNNING: ContextVar[RunningRun | None]` around the run, before `CallerFiles` and `Door` copy the context. `RunningRun`, a dataclass of `stops.py`, holds the run's document (decision 7), the place counter (decision 9), `changed: bool` (decision 2), part 4's `seen` record by reference, `starts`, and, on a start again, the job's id and its approved places (decision 11). The job spec reads it at the points its five amendments name. The asked verb returns its interrupted result; the provider and `Door._call` read `result.interrupted`, set part 5's new `Stop.asked`, and from then `RunMeter.charge` answers `ECANCELED` to every call, as it answers `EDQUOT` once calls are spent. Ending the run keeps the first run to what came before the ask, which decision 2 keeps free of changes.

5. **The program sees a failed call, never the question.** A file call answers `ECANCELED`. A door call answers the payload of a `vfs.cancelled` outcome, "the run is ending", with no verb, as part 13 decision 8(c) answers a refused charge; the asked door call answers the same. The payload carries no job, question, preview or step. The program is not the one asked, and a program that could read the question could print it as its own output and dress a forged approval in it.

6. **On the run started again, an approved call succeeds as itself and a denied one fails as a refusal.** An approved call answers as the verb answered when carried out (decision 10). A denial is `vfs.interrupt.denied`: a file call answers `EACCES` and a door call that kind's payload. Part 3's `ERRNO_OF` gains `interrupt.denied` to `EACCES`, `interrupt.cancelled` and `interrupted` to `ECANCELED`.

### What the caller sees, and what is stored

7. **The answer of a stopped `exec` is an interrupted `Run`, and its job is a run job.** `success` false, one `vfs.interrupted` error with the job spec's words and the job, empty streams, status 126, as `exit_status` gives an unknown kind and the line spec an interrupted line. The job is of the kind `run` (amendment 3). Its saved part is the asked step and the run's document: the path `exec` ran, its words, environment, directory, input, the session, `starts`, `claims_at_stop` (decision 18), part 4's `seen` record as at the stop, and the approved places. Output before the stop is neither returned nor stored: the run started again prints it again.

8. **The job is stored when the run stops, never earlier, and the join is checked then.** The job spec's decisions 2 and 6: written and committed before the interrupted `Run` is returned. The fingerprint is checked when the run stops, as the line spec's decision 25 does: the same `exec` sent again by the same caller runs the program again up to its ask and then joins, one whole run for each resend; a program that no longer asks finishes as its own run and leaves the job waiting. Where the meter already holds another stop when the asked verb answers, by part 5's first stop wins or its deadline, the run ends by that stop, and the job is cancelled by the system in one update with the reason "the run ended before its question reached its caller", where this run's stop stored it; a job the stop joined is left waiting.

9. **The place of the asked call is its verb, a digest of its paths, and its count among such calls.** The place is `f"{verb}:{digest}:{k}"`, where `digest` is the first 32 hexadecimal characters of SHA-256 over the step's paths, each by `normalize_path`, sorted, joined by NUL, and `k` counts the earlier calls of the run with that verb and digest that reached the verb, refused ones included. A counter of all calls is not taken, since a listing grown by one would shift every later count. The place finds a call; it approves nothing (decision 11). Inside a line, the place is the line's position of the `exec` request, a dot, and the run's place; this amends the line spec's decision 19 for a wasiverse run, whose law of one change is decision 2 here, and is written there before the line spec's third landing.

10. **On the start again, the call at an approved place is carried out as approved if it is the same step; every other call is judged live.** The run job's `carry_out` calls the kernel's `exec` with the run's document as the job's caller, never the answerer, so the gate, the system refusal, the depth of `exec` and the `exec` step are judged live as at the first run; through a session it calls it on `GuardedRouter.for_job(fs, session_key, turn_number, caller, strict=False)`, which `run_word` wraps in part 4's `SessionRouter`, and a job a session's own policy judged is resumed by `session.resume` alone. At a place, `_admit` builds the step as for any call. The step the resume that started this run was asked about is dispatched with no policy, since that resume has just asked the policies about it, and with the vids its preview saw (amendment 5). A step at any other approved place is judged by the policies as any call, with the job's `Run` holding that place's recorded answer only where decision 11 finds the step bound, so its policy's `interrupt` returns the answer, a policy that now denies denies, and a policy that no longer asks decides as it now does. Either way the verb's answer is handed to the program; a vid that moved ends as the job spec's decision 22 says, and the call fails with that answer's errno. The run job's `carry_out` sets `stops.RUNNING` for the job before it calls `exec`, so an ask about the `exec` step at a start again is a place of the run, `exec:<digest>:0`, bound, kept and answered as any other (decision 11); `review` then asks about one run job's `exec` once.

11. **An answer binds one exact step of one run of one caller, and the files the run had read.** Each answer the job records is kept in the run's document as one approved place, `(place, sha256(step.canonical()), answer, interrupt id)`, added by the resume that records it and never removed while the job lives. The job binds the caller and the run's document, so a resend with other words, input or environment, or by another caller, is another job (the job spec's decision 26; the MCP spec seals the same). The canonical digest covers the verb and every checked argument by the ask directory's decision 6: bodies by their SHA-256, `if_vid` and `if_vids`, `append`, `parents`, `exist_ok`, `cascade`, a move's or copy's destination and `replace`, an edit's strings. The run's document keeps part 4's `seen` record as at the stop, at most `verb_calls` entries; at an approved place, a path of that record that the run started again saw at another vid, or did not see, leaves the answer unused, as the job spec's rule 4 for tools says. A call at an approved place with an equal digest and unchanged reads is carried out with that place's answer, an approval as decision 10 says and a denial as decision 6 says. Any other call there is judged with no recorded answer, so a policy may ask about it afresh (EXECUTED, the binding probe: kept places let two asked reads finish in three starts; a path-only binding carried out a body never approved).

12. **A second ask stops the run again before a change, and fails after one.** Before a change, the job is stopped again by the job spec's `stop_again` with the new place and step, adding to `starts`, and the caller of `fs.resume` is answered with the job still waiting and the new question. After a change, decision 2 holds. One question is asked at a time (the overview's ruling 4).

13. **One run job is started at most `RUN_JOB_STARTS`, 8, times.** `starts` counts the runs carried out for the job, the first included, and is stored with each stop. A run whose `starts` has reached 8 is not stopped again: its asked call fails `vfs.invalid`, "this run has been stopped for approval 8 times; ask for fewer calls, or for one call that covers them", `EINVAL`, and the job finishes with that run's result. Each start needs a person's answer, so nothing spins unattended; the cap ends the program that reaches another step at every start (decision 14) after seven answers, and the job's seven-day lifetime ends one nobody answers. A program that needs more than seven approvals before its first change is better asked once about a batch.

14. **A run is handed no seed; a program whose asked call comes from the clock, a random number or a uuid is asked again at each start, up to the cap.** Such a call reaches another step at each start, the binding probe's case, so decision 11 asks about it afresh, and decision 13 ends it at the eighth start. The caller is answered each time with the job waiting and the new question, which names the new step. A stored seed was set aside: it made `random`, `os.urandom` and `uuid4` equal across runs (EXECUTED, the review's determinism probe; `DeterminismConfig` unchanged at `75c8eeb`, not run again) but left the clock apart, and it would make every token a program draws, `secrets` included, reproducible by whoever reads the job's row. The docs tell a script's writer to ask first and to name and fill the asked call from what the program read, never from the time or a random draw before it.

15. **Budgets and the deadline are counted afresh on each run.** While the job waits nothing runs. The run started again gets `budget_for` at the resume and part 5's deadline of its own, as the line spec's decision 23. A run started again that ends before its approved place finishes the job with that `Run`, and the answer is not used.

16. **A denial runs the program again; a cancel does not.** A denied job is started again, so the program goes on with the denial in hand. A cancelled job (the job spec's decision 29) is finished with `vfs.interrupt.cancelled` and runs nothing; `stops.py` sets status 130 on the cancelled `Run` itself, as the line spec's decision 22 sets it on a cancelled `LineResult`, and `exit_status` is not changed.

17. **A caller continues with `fs.resume`, the same call again, or the sealed resend over MCP.** A library caller passes the job id to `fs.resume(job_id, answer, authority=)`. Who may answer is the overview's ruling 19, as the job spec's ruling of 2026-12-05 writes it over its decision 17: any one subject of kind `user` of the run's authority, as itself or through a service actor, and the system authority; the run's actor is refused when it is none of them. A program holds neither an authority nor the job id. The same `exec` sent again joins at its stop (decision 8). Over MCP the approval spec's sealed state is resent with the answer. `exec` gains no request key.

18. **The job's result is the run's whole `Run`, and one answer is claimed once.** A run job stores its `Run` whole, as the line kind does, each stream bounded by part 5's `output_bytes`. `again` is false. The run's document holds `claims_at_stop`, the job's `attempts` when it last stopped; a claim is a second claim of one answer when `attempts` exceeds it by more than one, and the job then finishes with a conflict and no run, as the line spec's decision 29, since the first claim's change may have landed. A host that sets a deadline over `JOB_CLAIM_SECONDS`, 300, can see a long start again claimed twice; it ends so.

### What runs a stop can come from

19. **Every run kind reaches the same provider and door, and stops by decision 4.** A catalogue word by `exec`, a `#!` script or a word script (part 10), a stored module (part 12, file calls only), and a run asked for over MCP stop. A script or module is read again from the store at the start again (choice 5). A run typed in a line, or in a pipeline, is started again only as part of its line, by the line's kind. A run inside a stored shell script (spec 5 part 8) is a run inside a line, refused with decision 24's words until the line spec says whether a stored script's line is a running line. A run through a session resumes through the session (decision 10).

20. **A verb that runs code a caller wrote is judged call by call even when its `exec` is dispatched inside `decisions.within`.** `decisions.outside(fs)`, beside `decisions.within`, sets the call context with `fs` removed from `inner`; `_exec_core` (`src/vfs/base.py:3702`) enters it after the `exec` step is admitted and before any arm runs, so the stored-file arm of spec 5 part 8, a word of part 6, a `#!` script of part 10, a module of part 12, the door of part 13 and a nested `exec` all judge their calls (EXECUTED, the review's within probe, C). The function and its call belong in the job spec's third landing, which brings the dispatch inside `decisions.within`, as [the spec of its own](../2026-12-17-an-approved-exec-judges-each-call-its-script-makes/spec.md) says; where that landing does not carry them, part 14's first commit adds both. The provider and the door add nothing for it. The run job's `carry_out` does not use `decisions.within`.

### What is stored, where, and where it lives

21. **One job row and one saved part a stop, kept for the job's life.** The `vfs_jobs` row and its saved part, paged into `vfs_job_pages` past `JOB_INLINE_BYTES` (the job spec's decision 4), in the mount the job spec places jobs in, read only by the caller that made the job, those ruling 19 lets answer it, and the system authority, and swept after `job_lifetime`, seven days (its decision 36). The run's document keeps the caller's environment values for that time; the docs say a secret handed in `env=` is stored with a stopped run. Nothing else is kept: no instance, place, thread or memory.

22. **`src/vfs/programs/stops.py` holds the run job's kind, `RunningRun`, `RUNNING`, the place and the approved places.** The provider, `Door._call`, `RunMeter`, `ENDS`, `ERRNO_OF`, part 4's write half and `run_word` each gain one branch or row; `_admit` gains the branch of decision 10; `decisions.outside` is decision 20's.

23. **Part 5's table of ends gains a row for `Stop.asked`**: kind `vfs.interrupted`, status 126, no words of the meter's, empty streams.

### When it is built

24. **Part 14 is built after the job spec's third landing, as one pull request.** Nothing of it can be built before: there is no ask, job or resume (EXECUTED, the policy probe), and its five amendments must be in the job spec. A run in a line waits also on the line spec's third landing; until then its asked call fails as decision 2's refusal with the words "a run inside a line cannot be stopped yet". A run through a session waits also on the job spec's fourth landing; until then its asked call fails with "a run through a session cannot be stopped yet". Whether this is in 0.1.0 is choice 3.

## Cost

Figures from the reference deployment.

- **Runs that ask.** No measurement exists. As an *assumption*, one run in a hundred of 1,500 a day: 15 stops a day, about 105 jobs standing at seven days. Each is one job row and one saved part in one commit: a few KB typically, at worst the 16 MiB input, the asked body and a `seen` record of 10,000 vids, paged; about 1.7 GiB standing at the worst.
- **Waiting.** Nothing: no place, thread, instance, memory, lock or transaction. Under shape (a) one waiting run holds one place in sixteen for as long as a person takes.
- **Each answer.** One more whole run, bounded by part 5's budgets, at most eight runs a job (decision 13); a resend while the job waits is one more run up to the ask (decision 8).
- **Per call.** Every run computes the place's digest for each verb call and keeps a counter of at most `verb_calls` keys, about 10,000 × 48 bytes; nothing is stored unless it stops. Decision 20 adds one context copy per `exec`. Nothing is added to the write path, the index path or a batch.
- **Per lock.** None beyond the job spec's commit, made before the answer.

## Left as it is

- **The job spec's ask, job, resume, preview, lease, lifetime and kinds**, but for the five amendments above.
- **Part 4's changes** land during the run and are not undone; decision 2 is built on that.
- **What a run prints before a stop** is dropped and printed again by the run started again.
- **What a program does outside vfs**: nothing, since it has no network and no host file system (part 6).

## Tests

Tests first. `tests/programs/test_stops.py` holds the first group, on a recording double of the run loop that makes file and door calls from a list and needs no program's files; the second is marked `programs("python")`, `programs("awk")` and `programs("wasm")`. Every test counts rows, calls or runs, never time.

- `test_an_ask_before_any_change_ends_the_run_and_stores_one_job`: one job row of kind `run`, the `Run` `vfs.interrupted`, 126, empty streams.
- `test_no_call_runs_after_the_stop`: later calls answer `ECANCELED`; the policy is asked once.
- `test_an_ask_after_a_change_fails_the_call_and_makes_no_job`: `vfs.invalid`, `EINVAL`, zero jobs, once for each change verb and each door change.
- `test_a_mkdir_before_the_ask_still_stops_the_run`: one job; the folder made once.
- `test_a_call_that_names_no_person_is_never_stopped`: anonymous and a service subject, zero jobs.
- `test_the_door_hands_the_program_no_job_and_no_question`: the `vfs.cancelled` payload's text and data hold neither the job id nor the question.
- `test_a_resume_starts_the_run_again_and_carries_out_the_approved_step_once`: one dispatch, one write.
- `test_a_policy_added_since_an_earlier_answer_denies_that_step`: two asked steps; a policy that denies the first is added after its answer; the start after the second answer refuses the first step and asks the new policy once.
- `test_review_asks_about_the_exec_of_a_run_job_once`: under `review`, an `exec` that asks and a call inside it that asks leave one job row, and the `exec` is asked about once across the starts.
- `test_a_step_that_differs_at_the_place_is_judged_live`: another body at the place reaches the policy again.
- `test_an_answer_at_an_earlier_place_does_not_cover_another_body`: two asked reads then a write; after both are answered the write's body changes at the first place; one new ask, zero writes.
- `test_two_asked_reads_finish_after_two_answers`: two resumes, three runs, then the run's own result.
- `test_a_file_read_before_the_ask_that_changed_stops_the_job_again`: the answer unused, one new ask.
- `test_the_eighth_start_is_not_stopped_again`: a step that differs at every start; eight runs, seven answers, the job finished with `EINVAL`.
- `test_the_place_survives_a_listing_grown_by_one`.
- `test_a_second_ask_before_a_change_stops_the_same_job_again` and `test_a_second_ask_after_a_change_fails`.
- `test_a_denial_answers_eacces_and_a_door_denial_payload`; `test_a_cancel_runs_nothing_and_answers_130`; `test_a_second_claim_of_one_answer_is_a_conflict_and_not_run`, after a stop again.
- `test_the_same_exec_sent_again_joins_at_its_stop`: one job row after two calls, two runs counted.
- `test_a_stop_that_loses_to_the_deadline_cancels_its_job`.
- `test_an_approved_exec_of_a_stored_script_judges_its_calls`: one policy call, the write refused; and the same for a wasiverse run.
- `test_errno_of_places_the_three_interrupt_kinds` and `test_the_table_of_ends_has_a_row_for_asked`.

End to end: a Python program that reads, asks to write and prints, stopped, resumed, `filed` printed once and the file written once; one that appends and then asks, refused, one line in the log, no job; one that makes its folder with `os.makedirs` and then asks, stopped and resumed; an `awk` script by `#!` and a part 12 module whose write is asked, each stopped and resumed; a door call asked about from Python; on the Postgres leg, a run job with a 1 MiB input.

## Scope

In: decisions 1 to 24; `src/vfs/programs/stops.py`; the branches in the provider, the door, the meter, part 4's write half, `run_word` and `_admit`; the rows in `ENDS` and `ERRNO_OF`; `decisions.outside` where the job spec's landing does not carry it; the tests and docs here.

Out: anything of spec 3 but the amendments it is handed; a journal; a wasiverse checkpoint or seed; a stop after a change; a run in a line before the line spec's third landing, or through a session before the job spec's fourth; a request key on `exec`.

## What the docs must say

- `documentation/how-to/interrupt-a-job-and-ask-a-person.md`, a section "A program that asks": a run is stopped at the asked call and started again from its first line when the job is answered; a program asks before it changes a file, and a call asked about after a change fails; making a folder first is allowed, and a denied run leaves it; make the output folder with `os.makedirs(..., exist_ok=True)`, never with `os.mkdir`, and never ask about a call inside a temporary folder; the asked call must be named and filled from what the program read, never from the time or a random draw, or it is asked about again at every start, up to eight; the program sees its call fail, never the question; the status is 126 while the job waits and 130 when it is cancelled; a secret handed in `env=` is stored with a stopped run for up to seven days.
- `documentation/reference/programs.md`: a row in its table of ends for a stopped run; under file calls, `ECANCELED` once the run is stopping and `EACCES` for a denial; under the door, the `vfs.cancelled` payload of a stopped run and the denial payload.
- The glossary: "stopped run", "started again" and "approved place".

## Earlier decisions this reverses

- **The plan's rule**: "Each module is made by one part; a later part adds to it only where this table says so (parts 4, 9, 11, 12, 13 and 14), and never changes what the making part decided."
- **The plan's row 14**, second column: "`src/vfs/programs/stops.py`: the run job's kind, `RunningRun`, the place and the approved places; what a door call or a file call that a policy asks about does to a run, and how the run continues"; third column: "part 3's provider (the branch that reads an interrupted answer and sets `Stop.asked`, three rows of `ERRNO_OF`); part 4's write half (it sets the running run's `changed`); part 5's `Stop.asked`, its row of `ENDS`, and `charge`'s `ECANCELED` after a stop; part 6's `run_word` (the running run set around a run, the interrupted `Run`); part 13's `Door._call` (the same branch, and the answer after a stop); `_admit`'s branch for an approved place; `decisions.outside` and its call in `_exec_core` where the job spec's third landing does not carry them; the job spec's decisions 8, 20, 22, 37 and 40 once built, by the amendments part 14 names".
- **Part 3, after decision 19**: "Part 14 adds three rows, `interrupt.denied` to `EACCES` and `interrupted` and `interrupt.cancelled` to `ECANCELED`, and one branch: a verb whose answer is interrupted sets the meter's `Stop.asked`."
- **Part 4, after decision 10**: "Part 14 sets the running run's `changed` at each commit, `delete`, `move` and `copy` that lands, is refused in doubt or raises; a `mkdir` does not set it; the write half reads nothing of it."
- **Part 5, decision 1**: "`Stop` (the meter's or the deadline's stop: `verb_calls`, `output_bytes`, `deadline`, and `asked`, which part 14 adds)"; decision 7: "Once the meter's stop is `Stop.asked`, `charge` answers `Errno.ECANCELED` and adds nothing (part 14)"; decision 23's table gains the row "`asked` | `Stop.asked` | `interrupted` | 126 | none".
- **Part 6, decision 10**: "`run_word` sets part 14's `RunningRun` around the run, before `CallerFiles` and `Door` copy the context, and turns an end of `Stop.asked` into part 14's interrupted `Run`."
- **Part 13, decision 8(c)**: "after part 14's `Stop.asked`, `ECANCELED` answers a `vfs.cancelled` outcome, 'the run is ending', and a verb whose answer is interrupted answers the same and sets `Stop.asked`."
11. **Under what turn a run started again files its changes.** Found on 2026-12-18 with the ruling of that day: everything a program calls goes through the session of its `exec`, so that a rewind puts back what it changed (part 4 decision 26). A change is filed under the session's label bound in the context of the call (`src/vfs/base.py:5962-5969`). Decision 10 starts a run again on `GuardedRouter.for_job(fs, session_key, turn_number, caller, strict=False)`, which gives the guard its session and turn; whether the label is also bound around the job's `exec` is the job spec's to say, and `for_job` is not built. The side taken: the run job's `carry_out` calls `exec` with the label of the job's session and the turn it was stopped in bound, so the changes of both starts are one turn's and one rewind puts them back. The other side files the start again under the turn of the resume, which leaves one run's changes in two turns, and a rewind between them puts back half a run.

## Not checked

- Nothing of this part is run end to end: spec 3 is not built. The binding probe simulates the ask in a bare path provider, which is handed an empty write at an open that part 4's provider does not send.
- The JavaScript guest and the Postgres leg were not run.
- No probe was run again at `75c8eeb`. The checkpoint, start-again, binding and determinism probes ran on the wheel of `b79f2eb`, through the Python driver that `7d40fea` deleted. Sessions and snapshots of JavaScript and Perl (`d86b998`, `f225b09`), `Session.snapshot()`, `Snapshot.save`, `load` and `check`, and the refusal of another program's snapshot (`63c7c00`) were read, not run; the size of a snapshot at `75c8eeb` is not known.
- The share of runs that ask is an assumption with no measurement.

## Choices to confirm

1. **End and start again (taken) or replay a journal.** The other side stores every answer of the first run and hands them back in order, so a change before the ask is not repeated and decision 2's limit falls; it needs a run that makes the same calls in the same order, stores every body read, and answers a program from a store no policy judged afresh. Reversing replaces decisions 10 and 11 with a journal; the job keeps its shape.
2. **No stop after a change (taken) or a stop with the change repeated.** The other side warns that earlier changes run again, which writes a log twice (EXECUTED, the start-again probe). Reversing is one branch removed, and cannot be undone for a caller once a change is made twice.
3. **In 0.1.0, built last (taken) or after it.** Part 14 is built in 0.1.0 if the job spec's third landing is; otherwise it moves to 0.2 with spec 3. The other side ships 0.1.0 with programs whose asked calls are refused as today. Reversing costs nothing built.
4. **Status 126 (taken) or a status of its own.** The other side reserves 75 (`EX_TEMPFAIL`) so a shell can tell "waits for a person" from "not run". Reversing is one row of `exit_status` and the docs.
5. **The run started again runs the program as stored at the resume (taken) or at the stop.** The approval binds the step, not the program; the other side pins the program's vid in the run's document and refuses a resume when it moved. Reversing is one vid and one refusal.
6. **Where the run leaves `decisions.within`.** Taken: in `_exec_core`, for every arm. The other side places `outside` in the program's provider and door alone, which leaves a stored shell script unjudged under an approved `exec`. Reversing moves one call from `_exec_core` into the provider and the door.
7. **`mkdir` is not a change (taken) or is one.** The other side refuses any ask after a `mkdir`, which shuts out every program that makes its output folder first, and leaves no empty folder after a denial. Reversing is one line of part 4's write half and the docs.
8. **No seed (taken) or a stored seed.** The other side stores 32 random bytes in the run's document and hands every start a `DeterminismConfig(seed=...)`, which made `random`, `os.urandom` and `uuid4` equal in two runs and left the clock apart, at the price of tokens readable from the job's row. Reversing adds one keyword to part 6's one call.
9. **Eight starts (taken) or another cap.** The other side lets a job start as often as it is answered, bounded by its seven days alone. Reversing is one constant.
10. **Whether a wasiverse snapshot can now hold a stopped run (decision 1).** Decision 1 set (c) aside when a `Session` checkpoint existed for Python alone. At `75c8eeb` a session and its snapshot exist for `python`, `js` and `perl`, a snapshot can be saved to a file and loaded by a later process, and it is bound to the program that made it (`63c7c00`; `docs/wasiverse/sessions.md:90-133`); sessions have no lifetime limit by default and an idle bound of 15 minutes (`6c6fae6`). A snapshot is still taken only between turns, never inside a provider or door call where an ask is raised (`crates/wasiverse/src/session.rs:437-440`), a session still runs code a turn and not a program by its words, and ruling 2 still forbids vfs to save a run's memory. The options now open: keep (b); run each program as a one-turn session of the three programs and snapshot it, which still cannot stop inside the asked call and would need ruling 2 changed; or ask wasiverse for a snapshot of a run suspended inside a call, which no specification of wasiverse names. The side kept: (b), since it holds nothing while the job waits and changes no wasiverse call, and a mechanism built on a snapshot later replaces decisions 10 and 11 without changing the job's shape.

## One line

A program whose call a policy asks about is ended at that call before it has changed anything, the caller gets a job, and on each answer the program is run again from its top, at most eight times, with only the exact call answered carried out as answered.
