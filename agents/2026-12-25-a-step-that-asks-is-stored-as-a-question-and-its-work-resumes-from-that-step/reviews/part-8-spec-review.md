# Spec review: a line stops at the command that asks, and goes on from it

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 8](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md) whole, as an uncommitted draft over `0b0dbfda`, SHA-256 beginning `db3002dc8e7c`, with [the plan](../plan.md) whole; parts [2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md), [3](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md), [4](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md), [5](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md), [6](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md), [7](../part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md) and [9](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md) at the decisions it relies on or meets; [the line source](../../2026-11-22-an-interrupted-line-replays-its-replies/spec.md) at the decisions it is converted from; and the tree. Six questions came with it, and no answer and no expected verdict. Two probes were run. The part's own [cut](../probes/part-8/a_line_cut_where_a_policy_asks.py) was run again, and its output equals the saved one. A throwaway probe listed the router calls each request makes, the steps that reach `_admit` from a preview's two reads, and the retry class and `exec` status of six kinds. The saved output of the part's other probe was read and not run again. The box was 45 minutes, and every step was reached inside it. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **`make_ready` between the preview and the second asking.** Not as written. Part 4 holds because no await stands between its second look at `stopped`, the second asking and the setting. The part places the new await "after the preview is made and before it asks `refusal()` the second time", and part 4 places the look in that same gap (READ, part 4, decision 12). With the look first, two askers may both pass it, both wait in `make_ready`, and the later one sets `waiting` over the earlier (INFERRED). M1 gives the order. With the look after `make_ready` the guarantee stands.
2. **The places `0.1.0` and `0.1.1`.** They agree with part 5's rule on which steps a run is about: a running thing stands around both, so each is one, and neither is the lone call, so neither gets a key. The stand-ins agree too. A first line's program is run through `_exec_core` (READ, `src/vfs/base.py:4483`), whose arm for a program keeps part 4's stand-in, and its `exec` is admitted before that stand-in is set. What does not hold is the group's life after the script begins: H1.
3. **Can the three numbers differ on the walk.** The request number cannot. The call number can, where a request asks `exec_takes_input` before it runs its target. The count of steps can, in two ways. H1 has all three. A policy that is added or removed changes none of them, since part 4 tells a thing of each step "with a policy and with none". A replayed request that calls no verb matters to no later number, since each request counts from its own start.
4. **The bound of a walk.** `D` × stops is right for the outermost line, and stands beside the lease without touching it, since a walk ends before the claim. The live part begins with the claim and may take `D`, 30 seconds by default (READ, `src/vfs/shell/budgets.py`, `DEFAULT_DEADLINE_MS`), against 300. A host that sets more than 300 seconds meets part 5's second claim: L1. A walk whose time passes answers `vfs.timeout`, whose class is transient (EXECUTED), so the job waits. The rule does not reach a nested line: M2.
5. **A cancel, state by state.** Waiting: covered. A lease that ended: covered, with the in-doubt fact. Already cancelled by a session: covered, and nothing is written. A rival that wins between the walk and the cancel: covered by part 5's decision 13, by which a lost cancel begins again, and the part should say so. A job whose saved part or journal cannot be read is not covered: L2.
6. **What a caller still holds at the store.** Nothing that another caller waits for. `_session_cli` holds no lock around its line (READ, `src/vfs/base.py:3733-3785`). The capture of `/mcp/cli` is a context variable that `_driven` takes for itself and puts back (READ, `src/vfs/shell/host.py:736`, `:828`). An outermost line has no tool above it, so no place of the tool pool is held. The capture does hold a candidate body until it is released, and the stop must take the road that releases it: L3.

## Decisions, one line each

- 1, `RunningLine` is made in `_line_run`: holds; every entry reaches it (READ). L6 for the import cycle.
- 2, the place: does not hold (H1). That a position in the journal is not used holds (EXECUTED, cut).
- 3, `make_ready`: holds in its purpose; its order is not decided (M1).
- 4, the machine ends first: holds (EXECUTED, cut: no fallback had run at 25 stops). L4 for `in_hand`.
- 5, what is stored and when: holds; the stored deadline has no source (M4).
- 6, the endings: holds, but for the words of a line that could not be stored (M3) and the status of an `exec`'d line (L5).
- 7, `KINDS["line"]` and `carry_on`: holds. Another build is found before any claim.
- 8, the same line made again: holds, on the line source's decision 25; the digest holds a time that is not fixed (M4).
- 9, an `exec`'d script: holds. That the text is kept is the plan's ruling.
- 10, the time: holds for one line and not for a nested one (M2).
- 11, the words: holds. The departure from the hint is named.
- 12, when a line cannot go on: holds, but for one kind (L7).
- 13, the cancel: holds, on ruling 12; L2.
- 14, `journal_bytes`: holds; it follows `program_runs` (READ, `src/vfs/shell/budgets.py`).
- 15, a session: holds, and names the part that lands second.

## Acceptance criteria, countable as written

- `tests/shell/test_line_job.py`: countable. `test_a_step_has_a_place_no_other_step_of_its_line_has` asks that places differ within one run, and no test asks that a place is the same on the walk (H1).
- `tests/base/test_stopped_lines.py`, `test_stopped_scripts.py` and `test_cancelled_lines.py`: countable. Each names rows, vids, statuses, notes, machines or live calls, and each would fail before its code, since no name of it is in the tree.
- `test_the_live_part_has_the_whole_deadline` replaces the clock and reads none. It lacks a nested script (M2).
- `test_every_thing_is_made_ready_after_the_preview_and_before_it_is_asked_again`: countable. It lacks two askers at once (M1).
- The six tests of the tree that will change exist where they are named (READ). The policies that deny in `tests/test_bin_words.py`, `tests/programs/test_word_scripts.py` and `tests/base/test_exec_scripts.py` were read, and none pins the words.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end. It adds no table, no storage method and no verb.
- Dependencies: parts 2 to 5 and 7, each unbuilt and named so, each by decision. The quoted decisions say what is relied on (READ). The crossings with parts 6, 9 and 10 name who carries them.

## Scale and the production posture

- A line where no policy could ask adds one call of `guarded` and no statement. A guarded line that does not stop keeps about 180 bytes a request, under `journal_bytes`.
- A stop is 2 to 6 statements beside parts 3 and 4, at 1,500 a day and 37,500 at the ceiling. No statement grows with a batch beyond one storage's list budget, which part 7 cuts by.
- A resume makes one fetch for each file the line had opened, which part 7 names with its direction. `n` stops are `n` walks, which is named and rides on a person's answers.
- No lock is held past a commit, and no read waits. The store is written with no line turn held. Nothing differs between the engines.

## Constitution and AGENTS.md checks

The part composes the namespace's verbs and a record of the kernel, and adds no sixth primitive. No numpy, no designed cap, no assertion that validates, no clock that judges a test, and no document named in a docstring. Imports at the top are at risk by one cycle (L6).

## Premortem

1. A person approves a step of a script that `exec` runs, and is asked the same question again at every answer. H1.
2. A database is away for a moment while a line stops. The agent reads that it may send the line again, and the note is appended twice. M3.
3. A script typed in a line computes for most of its time and then asks. Every answer ends in a timeout, although the page says that the live part has the whole deadline. M2.

## Findings, most severe first

**H1. A step's place on the walk is not the place it had at the stop, on three roads, so an answer is not found** ([decision 2](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#2-a-steps-place-is-a-chain-of-numbers-one-group-for-each-line-that-is-running)). An answer is used only where the place is equal. The three:

- *An `exec`'d script.* It "has one group more in front, `0.1.n`", and `n` counts the steps let through. At the first run the read of the script is let through, so a step inside stands at `0.1.1:7.1.0`. At the resume "the script is not read" (decision 9), so the same step stands at `0.1.0:7.1.0`.
- *The preview's own reads.* Part 4 makes them inside `decisions.within`, and tells a running thing of every step but those of a policy that is being asked. The `stat` and the `read` of an edit's preview both reached `_admit` and were let through (EXECUTED: `['stat', 'read']`). The line is the innermost thing then, so its count moves from `7.1.0` to `7.1.2` between the asking and the storing. Neither part says at which of the two the place is taken. A `recall` can only use the first.
- *A target that takes no input behind a pipe.* `echo hi | count` makes two router calls in one `execute`, `exec_takes_input` and then `exec_streams` (EXECUTED). "Every verb it calls" goes through the wrapper that counts. On the walk the `opened` entry answers the first question (READ, part 7, decision 5), so the `exec` is call 2 at the stop and call 1 at the resume. The part's own probe leaves `exec_takes_input` out of its count and the text does not say so (READ, `probes/part-8/where_each_step_of_a_line_stands.py`, `VERBS`).

Consequence if built: the job's own step never comes, by part 5's decision 8. The answer is dropped as one for something that changed, the same question is asked under a new id, and the job can never end but by a cancel. Fix text, to follow the list of decision 2 that ends "which part 4 asks for":

"**A place is the same at the stop and on every walk.** Three rules hold it. The group `0.1.n` stands only until the script begins: from then on the place is the groups of the hosts alone, so a step inside an `exec`'d script stands at `7.1.0`, at the first run and at every resume. `let_through` passes over a step made inside `within`, such as the reads of a preview, and `_admit` works out the place once, at its head, and hands it to the `recall` and to `stop_call`. The wrapper counts the verbs of `Op`, with `exec_streams` as `exec`, and not `exec_takes_input`, which the record answers on a walk."

The third bullet of that list then reads "An exec'd line has the one group `0.1.n` until its script begins". A test closes it: `test_a_step_has_the_place_on_the_walk_that_it_had_at_the_stop`, over an `exec`'d script, an `edit` whose preview reads, and a tool behind a pipe whose `exec` is asked about, each answered once and each ended by that one answer.

**M1. Where part 4's second look stands beside `make_ready` is not decided** ([decision 3](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#3-a-line-makes-itself-ready-to-be-stopped-before-the-person-is-asked)). Two calls that a tool makes side by side beneath a line may ask at once. With the look before `make_ready`, both pass it, and the second sets `waiting` after the first has. The stored question is then not the one the first caller was answered with, and `stopped`, which the plan says is set once, is set twice. Fix text, to replace the sentence that begins "`stop_call` awaits it": "`stop_call` awaits it on every running thing, outermost first, as soon as the preview is made. Only then does it look at the outermost thing's `stopped` again, ask every `refusal()` a second time and set `waiting` and `stopped`, with no await among the three. `make_ready` may run twice at once for one line, and the second changes nothing that the first has set." A test closes it: two calls that ask at once beneath a line give one job, whose question is the one both answers carry.

**M2. The two times of a resumed line are not given to a line nested in it** ([decision 10](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#10-the-time-a-line-may-take-is-counted-for-its-live-part-and-a-walk-has-a-bound-of-its-own)). A script inside a line is given a deadline of its own when it starts, the sooner of the router's from that moment and the outer line's, as a fixed instant (READ, `src/vfs/shell/host.py:559-566`). On a walk it starts while entries are left. So its replay is taken from its own 30 seconds, and its live part has what remains. This is the fault the decision's reason names, one level down. Fix text, to follow the list of decision 10: "The two times are one clock, held by the outermost line and read by every host beneath it. While entries are left, a nested line has no deadline but the walk's. When the entries run out, each nested line that is running gets its own whole deadline from that moment, or the outer line's where that is sooner. Its machine is made with the outer machine's time, and its host holds the tighter one." `test_the_live_part_has_the_whole_deadline` gains the same line run as `bash FILE` and by the script's path.

**M3. A line that could not be stored tells its reader to send it again, and its first commands are then done twice** ([decision 6](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#6-what-each-ending-answers)). The answer's error is "the store's fact". For a job that is being carried on, part 4 words it `the same call is being carried on; send it again shortly`, retryable; a store that is away gives a `vfs.unavailable`, whose class is transient (EXECUTED). Both are true of a lone call, which has changed nothing. A line has run every command before the stop. An `echo >>` sent again is two notes, which is the harm the Problem section names. Fix text, to follow the bullet "A line that could not be stored": "The fact keeps its kind, is not retryable, and its detail is the line's own: `a command of this line needs an answer, and the question could not be stored, so that step was not done; what ran before it stays done; do not run the line again whole`. Its hint says the same, and not that a retry may succeed." `test_a_line_that_ends_unstored_returns_what_it_printed` gains the check of `retryable` and of the printed text.

**M4. The line's own time in milliseconds does not reach the place that stores and digests it** ([decisions 5, 8 and 10](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#8-the-same-line-made-again-runs-again-and-joins-its-waiting-job-at-its-first-stop)). `_line_run` is handed a `Deadline`, which is an instant, and `run_line` takes one from its caller (READ, `src/vfs/shell/host.py:287`, `:593`). Part 7's `LineStart` leaves it out. A build that reads what is left at that point puts another number in the digest at each call, and a line made again never joins its job. Fix text, to follow the list of decision 5's head: "`_line_run` gains `deadline_ms: int | None`, which `_cli_run` fills with the lowered budget. `run_line` with no deadline stands for `DEFAULT_DEADLINE_MS`. With one, the whole milliseconds left when it was called are stored as `D`, and the digest of the join holds the word `instant` in their place, since the same call made again has another instant." `test_the_same_line_made_again_joins_at_its_first_stop` gains a `run_line` called twice with a deadline.

**L1. A live part longer than the lease is not spoken of** ([decision 10](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#10-the-time-a-line-may-take-is-counted-for-its-live-part-and-a-walk-has-a-bound-of-its-own)). Fix text, at its end: "The claim is a lease of 300 seconds and the live part begins with it. Under a `deadline_ms` above that, a second resume may end the job as in doubt while the first still runs. The first still answers its own caller, and its result is not stored. The budget's row on the shell's page says so."

**L2. A cancel of a job whose saved part or journal cannot be read is not decided** ([decision 13](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#13-a-cancelled-line-is-walked-to-its-stop-and-its-result-holds-what-it-had-printed)). Decision 7 leaves such a job as it was, and the person could not end it. Fix text, to follow "All such failures" in the paragraph on a walk that fails: "So are a saved part or a journal that cannot be read, and a kind this version does not know: decision 7's refusal is for an answer and never for a cancel. A cancel that a rival beats begins again at the row, by part 5's decision 13, and walks again only where the job still waits."

**L3. The stop does not say that a terminal capture is let go** ([decision 4](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#4-the-host-ends-the-machine-before-it-hears-that-a-command-was-stopped)). Fix text, as step 4 of its list: "The run ends as one a budget ended does, so a terminal capture gives up its candidate before the line turn is given back."

**L4. `in_hand` is said to be the request in hand at every stop, and part 7 says otherwise for one** ([decision 4](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#4-the-host-ends-the-machine-before-it-hears-that-a-command-was-stopped)). Fix text, at the end of its step 1: "A stop that comes while entries are unread, as when a policy asks something new about a script made again, leaves `in_hand` and the entries as they were."

**L5. The status of an `exec`'d line that failed is not the one of the table** ([decision 6](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#6-what-each-ending-answers)). A failed script takes its status from its first fatal error, and a conflict gives 126 there (READ, `src/vfs/shell/host.py`, `run_script_streams`; EXECUTED). Fix text, to follow the table: "For an exec'd line the status of a failure is `failed_status`'s, as today: 126 where the table says 2, and the same as the table for every other row."

**L6. `line_job.py` and `host.py` would each import the other** ([decision 1](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#1-runningline-in-srcvfsshellline_jobpy-is-the-running-thing-of-a-line-and-_line_run-makes-it)). `_line_run` makes a `RunningLine`, while `fingerprint()` and `printed` need `line_fingerprint` and the loop, which are in `host.py`. Imports stand at the top of a file here. Fix text, to follow the first paragraph of decision 1: "`line_job.py` imports nothing of `host.py`. A `RunningLine` is handed two functions when it is made, one that gives the fingerprint and one that walks a journal without a live call. `_line_run` hands them for a new line, and `src/vfs/jobs/kinds.py`, which imports both modules, for a stored one."

**L7. One storage failure of a walk ends the job, against the table** ([decision 12](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#12-when-a-line-cannot-go-on)). Part 7 counts `vfs.internal` among the failures of a storage, and its class is never (EXECUTED), so part 5 ends the job on it. Fix text, for the first cell of the third row: "A storage failure in the walk that may pass, by part 5's `may_pass`, or the walk's time". And one row more: "A storage failure that may not pass, `vfs.internal` | before any claim | ends with that failure".

## Checked and found clean

- The claims about today's tree that were read hold: every entry ends in `_line_run`; the requests of a pass are answered in order and only its waits together; the machine takes its deadline when it is made; `vfs.conflict` is in no row of the shell's table.
- [Cut](../probes/part-8/a_line_cut_where_a_policy_asks_output.md) gives the same output again: 18 cases of 18 end as the uncut line does, and one position is shared by two steps at three rounds (EXECUTED).
- Part 5's rule on an answer nobody asked for meets a line as the part says: the command fails and the line goes on.
- A resumed line that reads on with no claim, after its own step was refused by rights, changes nothing before it claims, since every change claims (READ, part 5, decision 8).
- A body that gave way before the stop and is held on the walk makes no verb call, so a question about that second read is not met again. The bytes are those the caller had read, and the answer is left unused. No rule is needed.
- A cancel in a job's running lease is part 5's `vfs.unavailable`, and nothing is walked.
- The two resumes of one line that race do only reads and replay before the claim.
- Each entry under Choices to confirm names its other side and takes the additive one, or the one the plan rules.
- No open question and no placeholder word.

## Disposition

2026-12-25, after round 1. Two probes were added: [walks](../probes/part-8/the_place_at_the_stop_and_on_the_walk.py) and [clock](../probes/part-8/a_clock_that_turns_while_a_nested_line_runs.py).

- **H1**: taken in decision 2, Cost, Scope and Tests, with the three rules of the fix text. One more road was found and closed. An `exec` of a tool or a shipped word reaches `_admit` only where a policy is typed for `exec`, and at a resume always, by part 9's decision 18, so a step inside it moved from `3.1.0` to `3.1.1` (EXECUTED, walks). Such an `exec` beneath a line is now always admitted. With the rules the place moved in none of seven cases. One claim of the finding is narrowed: a host's tool that takes no input is refused behind a pipe before its admission, so the third road was not met. Its rule is kept and tested by the count.
- **M1**: taken in decision 3, in the words of the fix text, with its test and an entry under Not checked. The order is also given for part 9's `stop_beneath`, which a tool's own question passes.
- **M2**: taken in decision 10 and its test. One rule is added to the fix text: a limit that `_within` holds open when the entries run out is moved, since the outer line's request stands around the nested line's whole run (EXECUTED, clock). The active line's deadline that programs and connected calls read is taken from the same clock.
- **M3**: taken in decision 6, decision 12, the tests and choice 8, with one departure. The fact does not keep the store's kind. `vfs.unavailable` with `retryable` false still prints `Retry shortly` and `(retry: transient)`, since both come from the kind (EXECUTED, walks). It is `cannot_stop`'s, whose class is `never`, and the store's kind stands in `data`. In a resume that holds no claim the store's own fact is answered, because the job still waits.
- **M4**: taken in decisions 5 and 8 and the test, as written, with `Deadline.never()` named beside it.
- **L1**: taken at the end of decision 10 and in What the docs must say.
- **L2**: taken in decision 13, with two tests.
- **L3**: taken as step 4 of decision 4, with a test.
- **L4**: taken in step 1 of decision 4.
- **L5**: taken after the table of decision 6, with a test (EXECUTED, walks).
- **L6**: taken in the first paragraphs of decision 1; decision 3 takes the fingerprint from the same function.
- **L7**: taken in the table of decision 12, with a test.

## Round 2

Dated 2026-12-25, the last round. The amended text was read whole from the working tree, SHA-256 beginning `62c47d203c3e`, against round 1, its Disposition and the saved outputs of the two new probes, with the plan whole and parts 3, 4, 5, 7 and 9 at the decisions it meets. Both new probes were run again, and every row of each equals the saved one: [walks](../probes/part-8/the_place_at_the_stop_and_on_the_walk.py) and [clock](../probes/part-8/a_clock_that_turns_while_a_nested_line_runs.py). [Cut](../probes/part-8/a_line_cut_where_a_policy_asks.py) was not run a third time. The box was 45 minutes, and every step was reached inside it. The labels are those of the first paragraph.

**The questions, on the amended text.**

1. **Two askers at once.** The guarantee of part 4 stands. `make_ready` is awaited before the look, and the look, the second asking and the setting have no await among them (READ, decision 3). What a second `make_ready` that fails may do to the journal is L8.
2. **The thing set before the script is read.** It agrees with part 5: a running thing stands around the read and around the program's `exec`, so the run is about both. Every stand-in of part 4 in that arm is accounted for: the script's and the word's are replaced, and the program's stays beneath (READ, decision 9; part 4, decision 12).
3. **The three numbers.** None was found to move under the five rules, but for a program that is made again over changed files, which the text names. A policy added or removed changes no count, since an `exec` beneath a line is now always admitted. A replayed request that calls no verb still counts as a request, and each request counts its calls from its own start.
4. **The bound of a walk.** It is right beside the lease, which begins only at the claim, and beside part 5's rule, since `vfs.timeout` is transient and leaves the job waiting. The live part past 300 seconds is now named.
5. **The cancel.** Waiting, a lease that ended, cancelled by a session, a rival that wins, and an unreadable record are each decided. One detail of the last is L9.
6. **What a caller still holds.** Nothing. The capture gives up its candidate on every end that is not `done` (READ, `src/vfs/shell/host.py:805-809`), which step 4 of decision 4 now takes, and the turn is given back before the store.

**The findings of round 1.**

- **H1: closed.** The three rules of the fix are in decision 2, with a fourth that is right. `answer_bin_exec` and `answer_mcp_exec` ask for the admission only under `has_exec_policy` (READ, `src/vfs/catalogue.py:510`, `:707`; `src/vfs/mcp_servers/call.py:285`), and part 9's decision 18 makes that true in a resume alone, so the count would have moved. With the rules the place moved in none of the seven cases (EXECUTED, walks).
- **M1: closed.** The order is in decision 3 with a counted test, and it is the order that part 9's `stop_beneath` can hold.
- **M2: closed.** One clock is read by every host, and part 7's own limits, which are set when the entries run out, agree with it (READ, part 7, decision 10).
- **M3: closed**, by another kind than the fix named.
- **M4: closed.** `deadline_ms` reaches `_line_run`, and each caller's value is given.
- **L1, L3, L4, L5, L6 and L7: closed**, each at the place the Disposition names. **L2: closed**, but for L9.

**The departures, judged.**

- **The unstored fact is a policy's denial: sound.** The kind chooses the hint and the retry class, so the store's own kind would print `Retry shortly` whatever the flag says (EXECUTED, walks). The hint's `so nothing was changed` speaks of the step, and the detail before it says that what ran earlier stays done. No change is asked.
- **An `exec` beneath a line is always admitted: sound.** Where no policy matches, `_admit` returns before any statement (READ, `src/vfs/base.py:4705-4707`).
- **Open limits are moved: sound.** Without it a script's limit, opened in the walk, ends its live part (EXECUTED, clock).
- **The third road of H1 is narrowed: sound.** `count --help` behind a pipe did not reach its admission (EXECUTED, walks), and the rule is kept.

**L8 (new, Low). A second `make_ready` that fails can empty the journal of a line that has stopped** ([decision 3](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#3-a-line-makes-itself-ready-to-be-stopped-before-the-person-is-asked)). Two askers beneath one line may both be inside `hold_reads`, each with its question on its way. The first finds every id and stops the line. The second then fails, as when a file was moved between the two questions, and part 7 marks the journal broken and lets its entries go (READ, part 7, decisions 8 and 9). The line is stored with no journal, and the person's yes meets a walk that differs at its first request (INFERRED). "The second changes nothing that the first has set" does not say how. Fix text, to replace the paragraph that begins "`make_ready` may run twice at once":

> `make_ready` may be asked for twice at once for one line, when a tool makes two calls side by side beneath it and both ask. A lock of the line lets one run at a time. The second then finds that no read lacks an id and that the saved call is made, so it sends nothing and changes nothing. Without the lock, a second search that failed after the first had stopped the line would mark the journal broken, and the line would be stored without it.

`test_two_calls_that_ask_at_once_beneath_a_line_store_one_question` gains: "`hold_reads` sends its statements once, and a second search made to fail does not run".

**L9 (new, Low). A cancel whose saved part cannot be read has no `ops` and speaks of a line for every kind** ([decision 13](../part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md#13-a-cancelled-line-is-walked-to-its-stop-and-its-result-holds-what-it-had-printed)). Decision 6 gives `("cli",)` or `("exec",)` by whether the saved part holds an `exec`, and that part is what cannot be read. The rule also covers a kind this version does not know, and a tool's record, where "what this line had printed" is untrue. Fix text, to follow the sentence that ends "could not be worked out, so none of it is here`":

> That result and its warning are for a job of the kind `line` alone. Its `ops` is `("cli",)` where the saved part cannot be read, since nothing else on the row says whether `exec` began it. For a job of any other kind, one this version does not know among them, a failure to read or to make the thing counts as an answer of `None`, and part 5's decision 13 stands.

`test_a_walk_that_fails_does_not_stop_the_cancel` gains a job of an unknown kind, which is cancelled with no result.

Each new finding is a write-in that changes no decision. A builder with this part, the plan, the parts it names and the tree has nothing else left to guess. No claim about the tree that was read again was false.

Not reached: nothing of the text. Not run: the clock and the lock, which are not built, and any road on Postgres, since every statement is one of parts 3 and 7.

Disposition of round 2, on 2026-12-25: both findings are taken, and no probe was added. **L8**: taken in decision 3 in the words of the fix text, with the lock named as an `asyncio.Lock` on the `RunningLine`, in its test, in Cost under "Per lock" and under Not checked. **L9**: taken in decision 13, decision 6 and the test, with one departure: "a kind this version does not know" became "a kind with no entry in `KINDS`", since a row whose kind is none of the four words is refused by `find_job` before any cancel (part 3, decision 19; part 5, decision 5). The test's job is therefore of the kind `program`. No third round is held.

## Verdict

2026-12-25, on the uncommitted draft over `0b0dbfda`: **Not yet: H1, M1, M2, M3 and M4.**

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`: **Fit to build.** H1, M1 to M4 and L1 to L7 are closed. L8 and L9 are write-ins, and their fix text closes them as it stands.
