# Spec review: a policy that asks stops the call and stores it with its question and a preview

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 4](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) whole, as an uncommitted draft over `0b0dbfda` whose SHA-256 begins `983b21b22921`, with [the plan](../plan.md) whole, [part 2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) at decisions 1 to 20, [part 3](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) at decisions 3 to 14, [the job source](../../2026-11-22-a-job-is-interrupted-and-resumed/spec.md) at decisions 8, 9, 11, 13, 14, 25, 26 and 30, [the ask source](../../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md) at decisions 1 to 6, and the four saved outputs. No summary of the spec, no account of how it was written and no expected verdict was given. The probe of the writer on how a stop leaves a policy was run again and showed what its saved output says. Five throwaway probes were run, on SQLite in memory or on no store: each refusal of decision 16 beside the storage's own, at the root and on a mount (22 cases each); a stop beside the caller's cancellation and in a nested task group; what `cli`, a walk and an `exec` send a storage before any admission; a change allowed by a slow policy after another has been stopped; and how the work of `difflib` grows. The box was 45 minutes, and every step was reached. No probe of this review ran on Postgres. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Decision 12, other places where a public verb is made as the caller inside larger work: none was found.**
   - The calls of the public verbs under `src/vfs` were listed by a search (EXECUTED). They are the shell host and its programs, a program's files and its door, a tool's context, a connected tool's reads and writes, the session's guard and handle, the read of a stored script, `add_mount`, and the saved output. Each is inside one of the table's stand-ins or is itself the whole call.
   - `remove_mount` deletes as the system, which no policy is shown (READ, `src/vfs/base.py:932`). The anchors of an edge and the folder of a session are made on the storage and not by a public verb (READ, `:6139-6155`, `:1471-1495`). Each of the two MCP doors makes one call (READ, `src/vfs/mcp/verb_tool.py:241`, `line_tool.py:169`).
   - The context reaches a tool's thread and the tasks it starts, by a copied context (READ, `src/vfs/offload.py:719`, `src/vfs/tool_context.py:2133`, `:2174`, `:2211`).
   - A saved output is cut only for a caller that carries a session's folder (READ, `:3797-3799`). Where the session's check answers first, its `why` is the one printed, and the stand-in's own is not seen until part 6.
2. **Decision 6: yes, by two roads.**
   - *A call that passed the first check and then waited.* `_admit` awaits the kept answers, the proofs and every policy after the check, and nothing looks again. This is H1.
   - *A line.* `cli` reaches neither check. A line of `echo hi` sent the storage 5 statements, made no admission and succeeded (EXECUTED). This is M1.
   - A walk from a tool's own address reads the caller's rights before `_admit` (READ, `src/vfs/base.py:3614`), and an `exec` with no policy typed for it reads the entry and starts the body with no admission (EXECUTED).
3. **Decision 4: a nested group is covered. A stop together with a cancellation is not decided.**
   - `split` finds a stop at any depth and leaves no rest (EXECUTED).
   - A policy whose `finally` asks while its caller is being cancelled gave a plain stop. The cancellation was used up, the next await completed, and the job would be stored for a caller that has left. A task group in the same case was cancelled again at the next await (EXECUTED, Python 3.13). The table has one row for each reading. This is L1.
4. **Decision 16: the order holds, and the fact does not in three cases.** It was the same at the root and on a mount (EXECUTED).
   - A path that holds nothing: the `stat`'s fact equals the storage's, also beneath a missing folder. A move whose target stands adds the target's identity.
   - A stale vid: equal, for `write`, `edit`, `delete` and `move`.
   - `if_absent` over a file: not equal. M3 has this and the two cases the table lacks.
   - A trash address is reached by `restore` and `destroy`, which no row judges. A session's folder is behind the refusal of a session until part 6. Both engines share the code that judges these (READ, `src/vfs/storage/backends/database/staging.py:285-320`, `:593-605`), so one order on both is INFERRED for the new cases.
5. **Decisions 14 and 17: no.** The reads are the caller's, and the rights of several people are what each of them holds. The count beneath a folder is of the rows the caller's `tree` gives. A fact of decision 16 goes to the caller, who may read the file it names. An argument line shows what the call itself carries, `env` and `stdin` included, which is the host's and the caller's to choose, as `details` is. An owner's key counts names alone, so a call with narrower scopes joins a job whose folder count was made with wider ones; the person is the same, so nothing reaches one who could not read it (INFERRED).
6. **Decision 9: it holds for a first stop of every kind. It does not hold for a stop at the empty place that keeps the saved part.** The frame kept there belongs to another place than the row then names. This is M2.

## Decisions, one line each

- 1, `interrupt`: holds. The five steps leave nothing to guess (EXECUTED for the shapes, stops, again).
- 2, one context a policy: holds. A task left behind was refused (EXECUTED, stops, again). The digest that `recall` compares is L3.
- 3, `require_approval`: holds.
- 4, deny, stop, allow: holds, but for L1. It keeps the ask source's decision 1.
- 5, the docstrings: holds.
- 6, the order in `_admit`: does not hold for a call that waits in it (H1), nor for `cli` (M1).
- 7, `stop_call`: holds. `base.py` is 7,315 lines (EXECUTED).
- 8, the job stored: holds with part 3's decisions 5 to 7 and part 2's decisions 15 and 19 (READ).
- 9, the seen vids in front: does not hold for a kept saved part (M2).
- 10, a call that names no person: holds with ruling 7 and the ask source's decision 4. `people_of` needs each id once (L2).
- 11, a call that cannot be stopped: holds. The kind's reason is given, and it is a choice to confirm.
- 12, the seam and the stand-in: holds, but `refusal()` is read once and too early (H1). The two stand-ins the plan lacks are named as a departure.
- 13, `KINDS` and `Run`: holds, but for L3.
- 14, the preview: holds. The first line's nouns are part 2's.
- 15, the bounds: holds.
- 16, a change that cannot be made: does not hold as worded (M3).
- 17, no more than each may read: holds; question 5.
- 18, a rewind: holds (READ, `src/vfs/rewind.py:960-982`).
- 19, the log's row: holds.
- 20, `review`: holds with both published pages (READ, `documentation/how-to/interrupt-a-job-and-ask-a-person.md:470`).

## Acceptance criteria, countable as written

- `tests/test_decisions.py`, `tests/test_judging.py`: countable. No test there is of a cancelled caller (L1).
- `tests/base/test_stopping.py`: countable, by rows, asks, storage calls and equal calls. `test_a_thing_that_stopped_answers_every_call_beneath_it` makes its second call after the stop, so it passes while H1 stands, and it makes no `cli` call, so it passes while M1 stands.
- `tests/base/test_stopping_previews.py`: countable. `test_a_change_that_cannot_be_made_answers_as_it_does_with_no_policy` would fail on the text of decision 16 for `if_absent` (EXECUTED, M3), so the test is right and the decision is not.
- `tests/base/test_session_rewind_files.py`, `tests/test_policies_review.py`, `tests/test_authority.py`, `tests/shell/test_host.py`: countable.
- Each would fail before its code, since none of the names exists. None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, large, green at its end. Its seam can be tested with a test's own running thing, and nothing is exported.
- Dependencies: parts 2 and 3, not built and named so, with the decisions relied on quoted as they stand. Part 5 follows before any release.

## Scale and the production posture

- **The multiplier** is the stop: 1,500 a day by the plan's assumption and 37,500 at its ceiling. Six statements and three make nine, so 13,500 and 337,500 on Postgres are right. The plan's own table has five a stop; the part's figure is measured and is the one to keep.
- **A call that is not stopped** pays one read of a context variable, and no statement.
- **A batch of 10,000 files**: one `stat` in chunks by the storage's budget, 20 entries kept, one row a path in the frame, and the call's bytes, which are in memory already. Nothing is unbounded, and no cap is declared.
- **The diff** is bounded by `PREVIEW_BODY_BYTES`. For unlike texts its work grew about fourfold for each doubling of lines, to 798,165 visits at 8,000 lines of 24,000 bytes (EXECUTED), so about 6 million at the bound (INFERRED). It holds one worker of the shared pool for that long and never the loop.
- **Locks**: none but part 3's commit. No read waits on a stop.

## Constitution and CLAUDE.md checks

- Primitives: the part composes Entry, Mount and Revision, by the vid. A job is a record of the kernel, and no sixth primitive is added.
- No numpy, no designed cap, no clock in a test. The imports fit the rungs named: `vfs.decisions` may import `vfs.jobs`, and `vfs.judging` stands above it (READ, `tests/lint/test_code_shape.py:76-106`).
- `compute_diff` is Python that is there today, used for a page a person reads and not on a hot path.
- The spec asks no code comment to name a spec.

## Premortem

1. A tool that makes two changes at once is asked about one of them. The other lands after the stop, the body is run again from its top, and that change is made twice. This is H1.
2. A line whose `exec` is asked about again loses the link between an approved edit and the version that was shown. This is M2.
3. An agent reads another refusal for an `if_absent` write once a policy is installed than it read without one. This is M3.

## Findings, most severe first

1. **H1. A change that waits in its policies when the thing above it stops still lands** ([decision 6](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#6-the-order-in-_admit-is-as-built-with-the-stop-last) and [decision 12](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#12-srcvfsjobsrunningpy-holds-the-seam-and-a-stand-in-that-always-refuses)). The check of `stopped` is made once, at the start of `_admit`. After it come the kept answers, the proofs and every policy, each of which may take its 10 seconds, and then the dispatch (READ, `src/vfs/base.py:4710-4767`). Two changes were gathered, the second waiting in its policy while the first was refused, and the second landed after it (EXECUTED, with a denial standing for the stop). The plan's seam says that from the stop on every call beneath the thing "reaches no policy and no storage". The spec excuses only a change dispatched before the stop. The other half of the fault is `refusal()`: it is read before the preview, and the preview awaits several statements, in which a sibling's change may land. Consequence if built: a tool that makes two changes at once is stored as a job although it changed a file, its body starts again from its top, and that change is made twice.
   - Fix text, decision 6, after item 4: "5. **A step that may run** is looked at once more. When the outermost running thing has its `stopped` set by then, the call is answered as in 1. No await stands between this look and the return that lets the dispatch begin. So a change that was waiting for its kept answer, its proof or a policy when the thing stopped is not made."
   - Fix text, decision 6, in the paragraph on `_exec_core`: "It makes the check again just before a tool's, a program's or a connected tool's body starts where no policy is typed for `exec`, since `_admit` is not called there. The two runtimes are handed the check as a callable, beside `has_exec_policy`."
   - Fix text, decision 12, in place of "Once the preview is made, `stop_call` looks at the outermost thing again. When it has stopped meanwhile, that outcome is the answer. Otherwise `waiting` and `stopped` are set on it with no await between them.": "Once the preview is made, `stop_call` looks at the outermost thing again. When it has stopped meanwhile, that outcome is the answer. Otherwise it asks every running thing's `refusal()` a second time, since a change made beside this one may have been let through while the preview was read, and any fact fails the step as before. Then `waiting` and `stopped` are set. No await stands between the second asking and the setting. A thing whose `refusal()` speaks of changes counts one from the moment `_admit` lets it through, and not from the moment it lands."
   - Fix text, Tests, `tests/base/test_stopping.py`: "`test_a_change_waiting_in_its_policy_when_the_thing_stops_is_not_made`: a test's own `Running`, two changes gathered, the second held in its policy until the first has stopped; the second reaches 0 storage writes and answers the stopped outcome. The same for a tool with no policy typed for `exec`, whose body runs 0 times." And: "`test_a_refusal_that_appears_while_the_preview_is_read_fails_the_step`: `refusal()` answers `None` and then a fact; `stopped` is not set and 0 rows are stored."
2. **M1. A line beneath a thing that has stopped runs, and may succeed** ([decision 6](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#6-the-order-in-_admit-is-as-built-with-the-stop-last)). `cli` passes neither `_admit` nor `_exec_core`. `fs.cli("echo hi")` made no admission, sent 5 statements for the words the caller holds, and succeeded (EXECUTED). So a stopped tool that calls `ctx.cli` gets status 0 for a line of builtins, and goes on. The refusal of a call made inside a policy is already repeated at these entries for the same reason (READ, `src/vfs/base.py:3713`, `:3750`). Consequence if built: the plan's "every call beneath it is answered with that outcome" is false for one verb. Closes with this text and its test.
   - Fix text, decision 6, after the paragraph on `_exec_core`: "`_run_cli_call` and `_session_cli` make the check of 1 too, beside their refusal of a call made inside a policy, and answer `refused_line` with the outcome's failures. Reason: a line asks which words its caller holds before it makes any call, and a line of builtins makes none. The method that routes a `traverse` makes the check first as well, since it reads the rights of a seed at a tool before it is admitted."
   - Fix text, Tests, in `test_a_thing_that_stopped_answers_every_call_beneath_it`: "`exec` of a tool, `cli` of a line of builtins and a `traverse` from a tool's address among them". In Scope, `src/vfs/base.py` gains `_run_cli_call`, `_session_cli` and the routing of `traverse`.
3. **M2. The seen vids are kept without the place they belong to** ([decision 9](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#9-the-seen-vids-stand-in-front-of-the-saved-part)). By the plan, when a policy asks something new about the `exec` of a line, a tool or a program at a later resume, the job stops at the empty place and keeps its saved part. The row's place is then empty and its question is about the `exec`, while the kept frame holds the vids shown at the earlier place, whose answer is recorded and not yet used (READ, the plan, "One piece of work is one job"; part 3, decision 11). Nothing in the frame says so. Consequence if built: the next resume either hands an edit's vids to the `exec`, or carries out the approved edit with no guard on the version that was shown. Closes with this text and its test.
   - Fix text, decision 9, in place of the first paragraph's signatures: "`encode_saved(place, seen, body) -> bytes` and `decode_saved(data) -> tuple[str, dict[str, str], bytes]`", and in the layout "the ASCII JSON of the place and the seen vids, with sorted keys" in place of "the seen vids as ASCII JSON with sorted keys".
   - Fix text, decision 9, a new paragraph: "The place is that of the step the preview showed. A resume hands the vids to the step at that place and to no other. A job of the kind `call` writes its saved part anew at every stop, so its vids are always those of the preview it shows. A job of another kind that stops again at the empty place keeps its saved part, and with it the vids and the place of the earlier question, whose recorded answer is still to be used. The `exec` asked about there has no seen vids, so none is lost."
   - Fix text, Tests, `tests/base/test_stopping.py`: "`test_the_saved_part_names_the_place_its_vids_belong_to`: a stop beneath a test's own thing, and one of a lone call, each decoded; a record cut short or of another tag raises `SavedCallError`."
4. **M3. Three of the facts of decision 16 are not the storage's own, and its title promises more than its table** ([decision 16](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#16-a-change-of-one-path-that-cannot-be-made-is-refused-and-nobody-is-asked)). What follows is EXECUTED at the root and on a mount, but for the edit of a bytes file, which the saved output of reads shows.
   - `if_absent` over a file: the storage's fact holds `kind`, `version`, `vid` and `content_hash` in its `data`, and `classified(ErrorKind.exists, path)` holds none. Over a directory it is `vfs.exists` too, with no hash.
   - `if_vid="absent"` over a file is `vfs.exists`. The table's second row makes it `stale_vid`.
   - A `write` with an `if_vid` where nothing is, is `vfs.not_found`. The first row leaves `write` out, and the second has no version or vid to name.
   - Five more changes of one path can never land and are in no row, so a person would be asked: an edit of a directory or of a bytes file, a write over a directory, a write whose parent is missing, a delete of a full folder without `cascade`, and a move onto a file without `replace`.
   - Consequence if built: the spec's own test of equal errors fails, and the build chooses between the two. Closes with this text.
   - Fix text, the table's rows, in this order: "a `write` whose entry has `if_absent`, or an `if_vid` of `absent`, where anything stands: `classified(ErrorKind.exists, path, data=...)`, the data being the `kind`, `version` and `vid` of the row seen, and its `content_hash` where it has one"; "an `edit`, `delete` or `move` of a path that holds nothing, or a `write` that requires a vid there: the `not_found` the `stat` gave"; "an `if_vid` that is a vid and not the vid seen: `stale_vid(path, version, vid)`"; "an `edit` whose text is not there, or is there twice: the fact of `applied_text`". The `stat` asks for `content_hash` as well.
   - Fix text, the title: "A change of one path that its own reads show cannot be made is refused, and nobody is asked". A sentence after the table: "What these rows do not hold is asked about, and the storage refuses it when it is carried out: a target of the wrong kind, a missing parent, a full folder deleted without `cascade`, a target that stands where a move or a copy does not replace. Each may be added later without a change of any record. Where a move's source is missing and its target stands, the storage's fact also names the target, and the one given here does not."
5. **L1. Which wins when a stop and the caller's cancellation arrive together** ([decision 4](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#4-deny-is-stronger-than-stop-and-stop-is-stronger-than-allow)). A policy that asks in a `finally` while its caller is cancelled used the cancellation up, and the job would be stored (EXECUTED). The two rows of the table that match say opposite things. Fix text, below the table: "The caller's cancellation wins over a stop. `judge` reads `task.cancelling()` before each policy. When a stop comes out, alone or in a group, and the count has grown, `judge` raises `CancelledError` and nothing is stored. The count is compared with the one before the policy, and not with 0, since a call made while a task cleans up after an earlier cancel is an ordinary call." In `tests/test_judging.py`: "`test_a_cancelled_caller_is_not_stopped`: a policy that asks in a `finally`, and one that asks in a `TaskGroup`, each cancelled while it waits; and a call made in the cleanup of a cancelled task, which is stopped as any other."
6. **L2. `people_of` must give each id once** ([decision 10](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#10-a-call-that-names-no-person-is-never-stopped)). One person may stand in an authority twice, with different scopes, and part 3's decision 5 takes `asked_for` as distinct ids, since an id twice made its insert fail. Fix text: "gives their distinct ids, sorted: one person may stand in an authority twice, with different scopes". `test_people_of_an_authority` gains that case.
7. **L3. Where the step's digest is worked out inside a `Run`** ([decision 13](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#13-kinds-is-an-empty-mapping-in-srcvfsjobskindspy)). "The step's digest is worked out then" reads as inside `recall`, which is synchronous and runs on the loop, and the digest hashes every body of a batch. Part 2's decision 20 sends that to the pool. Fix text, in place of the sentence: "Where a `Run` holds an answer at this place, `_admit` works out the step's digest before it calls `judge`, by `call_offloaded(offload_pool(), ...)`, and the `recall` closes over it. A call with no `Run` never works it out."

## Checked and found clean

- What the code does today: the order in `_admit`, the two sides of an `exec`'s admission, the two verbs made inside the kernel, `judge`'s cases and the rewind's own judging are as written (READ, `src/vfs/base.py:884`, `:3811`, `:4170-4334`, `:4697-4766`; `src/vfs/judging.py:43-97`).
- What is stored for a tool is the call with its bound arguments and no words (READ, `src/vfs/catalogue.py:510-522`). It is a call `exec` takes, so it can be made again.
- `no_reply_ceilings`, `call_offloaded`, `current_session`, `rows_of`, `compute_diff`, `applied_text` and `digest` exist where they are named (EXECUTED).
- The router a nested script runs on is the one the line was given, and never the metered wrapper, whose every attribute is a coroutine function. So `_kernel` can be read there as a property (READ, `src/vfs/shell/host.py:902-918`, `:1063`).
- The reversal of each source decision is named with its reason. The five choices to confirm each take the side that can be added to or dropped.
- Note: until part 8 lands, `review` over a stored script whose first line names a program asks twice, the second time beneath the script's stand-in, so such a script is always refused under `review`. The text of decision 12 implies it.
- Note: the paths of a batch that hold nothing are known by the absence of a row. The `not_found` of a path beneath a missing folder is at the folder, with the path in `vfs.target` (EXECUTED).

## Disposition

2026-12-25, after round 1.

- **H1**: taken in decisions 6 and 12, Cost, Tests and Scope: `_admit` looks at `stopped` again as its last act, `refusal()` is asked a second time after the preview, and a body looks just before it starts. Run by a new probe, [held](../probes/part-4/what_a_stopped_thing_holds_back.py) ([output](../probes/part-4/what_a_stopped_thing_holds_back_output.md)): each fault was seen without its look and was gone with it. Two departures, both additions. `Running` gains the method `let_through`, since nothing in the seam told a thing that a change had been let through. The look before a body takes the place of `closed_run`, which the runtime of a tool asks at that moment already, and so stands whether or not a policy is typed for `exec`.
- **M1**: taken in decision 6 and Tests: `cli`, a session's `cli` and the walk look first. The same probe found one more such route, a batch of edges at a connected server's tool, which reads a rung and writes an anchor before it is admitted, and reading found another, a copy on a mount that cannot make a folder. Both look first too. "Left as it is" says that an anchor stands after a stop, as after a denial today.
- **M2**: taken in decision 9 and Tests: the place stands in front of the saved part beside the seen vids. One departure in form: `decode_saved` gives a named `SavedPart` and not a bare tuple.
- **M3**: taken in decision 16, its title, its four rows and the sentences after them, with a test of what is not judged. One addition: the facts made here lacked the `source` a storage's answer carries, so the test of equal errors would still have failed on the fix text. With it, 28 cases were equal in every field, at the root and on a mount, on SQLite and on Postgres 16, by a new probe, [facts](../probes/part-4/what_a_change_that_cannot_be_made_answers.py) ([output](../probes/part-4/what_a_change_that_cannot_be_made_answers_output.md)). One departure: the third row also holds an `if_vid` of `absent` for an `edit`, a `delete` or a `move`, which the storage answers in the same way. The `stat` needs no added column, since its default ones hold the hash.
- **L1**: taken in decision 4, its table and Tests, and run on Python 3.11, 3.12 and 3.13 by a new probe, [cancels](../probes/part-4/which_wins_a_stop_or_a_cancel.py) ([output](../probes/part-4/which_wins_a_stop_or_a_cancel_output.md)). On 3.11 and 3.12 a task group too left the stop standing, where 3.13 cancelled the next await.
- **L2**: taken in decision 10, as written, with the case in the test.
- **L3**: taken in decision 13, as written, with a count in the test.
- **Notes**: decision 20 says that `review` refuses a stored script whose first line names a program until part 8. Cost says that the plan's five statements a stop are nine as counted.

## Round 2

Dated 2026-12-25, the last round. A fresh reader read the amended text whole from the working tree, on the draft whose SHA-256 begins `151d423b577d`, against round 1 and its Disposition, with the plan whole and parts 2, 3, 5 and 7 where they name this part. The code read is that of `0b0dbfda`: nothing under `src/`, `tests/`, `crates/` or `documentation/` has changed since (EXECUTED). The probes held, facts and cancels were run again, cancels on Python 3.13 alone. Each showed what its saved output says. Two throwaway probes were added, on SQLite: what reaches a storage by roads the text does not name, and what `let_through` would be told. The labels are those of the first paragraph.

- **H1: closed.** A waiting write did not land, a body did not start, and a change made while the preview was read refused the stop (EXECUTED, held). Decisions 6 and 12 say where each look stands, and that no await follows it. What `let_through` counts is M4 and L4.
- **M1: closed**, but for one more road that reads and changes nothing (L5).
- **M2: closed.** The place is in the frame, with its reason and a test.
- **M3: closed.** 28 cases were equal in every field on SQLite and on Postgres 16, at the root and on a mount (EXECUTED, facts). The list of what is not judged is short of some cases (L6).
- **L1: closed.** The comparison with the count before each policy holds in the four cases of the probe (EXECUTED, cancels). The row of the table that names the timeout says "whatever came out", and the sentence below it puts the cancellation first, so the order is stated.
- **L2, L3: closed**, as written.

**The questions, on the amended text.**

1. *Decision 12*: no further place was found. A rewind with files makes its changes by the public verbs, inside `decisions.within` (READ, `src/vfs/rewind.py:1114`, `src/vfs/base.py:1386-1396`). So each passes `_admit`, where the look and the telling hold for it.
2. *Decision 6*: one road is left, `exec_takes_input`, and one piece of the kernel's own work, the entries of new tools. Both are L5.
3. *Decision 4*: yes, with the new row and the paragraph below the table.
4. *Decision 16*: yes for its four rows on both engines. An `append` with `if_vid="absent"` never reaches them, since the gate of parameters refuses it (READ, `src/vfs/params.py:329-330`).
5. *Decisions 14 and 17*: no. The facts now made hold the `vid` and the hash of a file the caller's own `stat` showed.
6. *Decision 9*: yes, with the place in front.

**The departures, judged.**

- **`let_through`, a new member of `Running`: sound.** Without it a thing could not know of a change on its way. It is told of too much in one case, M4.
- **`may_not_start` in place of `closed_run`: sound.** `closed_run` is asked at that very moment, in the tool's own thread and before an `async` body (READ, `src/vfs/catalogue.py:556`, `:586`). Between that and the start of the body no other task's stop can come for an `async` tool. For a plain one the text says what may cross.
- **`_route_edge_batch` and `_route_pairs`: needed.** The first was run, and the second read (`src/vfs/base.py:5798-5819`).
- **`SavedPart` as a named value, and the `source` of a fact: sound.**

**M4 (new, Medium, made by the amendment). A change made by a policy counts as the running thing's own** ([decision 6](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#6-the-order-in-_admit-is-as-built-with-the-stop-last) and [decision 12](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md#12-srcvfsjobsrunningpy-holds-the-seam-and-a-stand-in-that-always-refuses)). A policy may call its file system as the system authority. That call passes `_admit` in the same context as the step being judged, so every running thing would be told of it. A policy that appended a line to a log before it judged an `edit` had its `write` let through while the policy was being asked (EXECUTED). `let_through` is given the verb and the call, and nothing that says a policy made it. Consequence if built: a tool or a program under a policy that keeps such a log, and then asks, always "changed a file" before the stop. Its `refusal()` answers a fact, and the call can never be stopped. Closes with this text and its test.

- Fix text, decision 6, item 5, after "Otherwise every running thing is told of the step, by `let_through` (decision 12), and `_admit` returns.": "A call made while a policy of this file system is asked is not told, which `_admit` knows by `self in ctx.consulting`. It is the policy's own act and not the thing's, and a policy runs again from its first line at every resume, whatever it judges."
- Fix text, decision 12, in the paragraph on `let_through`, in place of "for each step it lets through, with the public call": "for each step it lets through, but for those a policy makes while it is asked, with the public call".
- Fix text, Tests, in `test_a_thing_is_told_of_each_step_let_through`: "a policy that writes a file as the system and then asks: its `write` is not told, and the thing stops".

**L4 (new, Low, made by the amendment). A change the storage then refuses stays counted, and the text does not say so.** An `edit` whose text is not there is let through and then fails with `vfs.invalid`, and the file is as it was (EXECUTED). The plan says a tool answers a fact "after it has changed a file". The side taken is safe, and the parts that make the kinds should know of it. Fix text, decision 12, at the end of the paragraph on `let_through`: "A change that the storage then refuses stays counted, so a tool whose `edit` failed cannot be stopped later in that run, although no file changed. This is the safe side: a failure may be in doubt, and nothing in the seam says that a call has ended. A way to take a count back can be added."

**L5 (new, Low, made by the amendment). The table of what looks first leaves out `exec_takes_input`.** The shell's host asks it before an `exec`, to learn whether standard input is to be gathered (READ, `src/vfs/shell/host_components.py:473`). At a tool it sent 3 statements and reached no `_admit` (EXECUTED). At a server that acts as its caller it may open a connection (READ, `src/vfs/mcp_servers/call.py:138-140`). A list of `/bin` after `add_tool` also stored the new tool's entry before `_admit` was reached, with 14 statements (EXECUTED). That is the kernel's own work, done once, and needs no look.

- Fix text, decision 6: "six places" in place of "five places", and a row of the table: "`exec_takes_input`, before it resolves the path | reads the entry of a tool, or a server's | `False`, so that nothing is gathered; the `exec` that follows is answered the stop".
- Fix text, decision 6, below the table: "What the kernel does for itself is not held back: the entries of tools added since the last call are stored by the next call that names `/bin`, whichever it is."
- Fix text, Tests, in `test_a_thing_that_stopped_answers_every_call_beneath_it`: "`exec_takes_input` at a tool" beside the others, and "no tool was added since the last call". Scope, `src/vfs/base.py`, gains `exec_takes_input`.

**L6 (new, Low, made by the amendment). The list of what decision 16 does not judge reads as whole and is not.** An `edit` of a text over `PREVIEW_BODY_BYTES` whose text is not there fails at the storage, and its preview reads no text to judge it by. A `chmod`, a `copy` and a `restore` of a path that holds nothing, and a `mkdir` of a folder that stands, fail too (EXECUTED), and their previews read nothing. Fix text, in place of "and a target that stands where a move or a copy does not replace.": "a target that stands where a move or a copy does not replace; an `edit` of a text over `PREVIEW_BODY_BYTES` whose text is not there; and every call whose preview reads nothing, such as a `chmod` or a `copy` of a path that holds nothing."

**A note for part 5, not counted.** Its table of what it takes from this part says that `decode_saved` gives the seen vids and the body. It gives the place too. The vids belong to that place, and not to the place of the row, wherever a job stops again at the empty one.

Not reached: the look before a connected call is sent, and the `let_through` made there, were read and not run, as the text says of itself.

Disposition of round 2, on 2026-12-25: M4 is taken in decisions 6 and 12 and Tests, as written, with two additions: the same rule holds for the telling before a call of a connected server, and decision 5 says that what a policy writes for itself is written again. L4 is taken in decision 12 and Tests, as written. L5 is taken in decision 6, Cost, Tests and Scope, as written but for one phrase: the entries of new tools are stored by the next call that can see `/bin`, since a search of every path does so without naming it (READ, `src/vfs/base.py:5189-5190`). L6 is taken in decision 16 and Tests, as written. The facts were run by a new probe, [told](../probes/part-4/what_a_policys_own_call_and_an_input_question_reach.py) ([output](../probes/part-4/what_a_policys_own_call_and_an_input_question_reach_output.md)). The note for part 5 is handed on; no third round is held.

## Verdict

Not yet: H1, M1, M2 and M3. The signal, the order of deny, stop and allow, the stand-ins and the bounds of the preview are sound; a stopped thing must also hold back what was already waiting beneath it. On the draft whose SHA-256 begins `983b21b22921`.

2026-12-25, round 2: Not yet: M4. The High and the three Mediums of round 1 are closed, and no High stands. M4 is closed by the text given in full above, with its line of a test, and L4 to L6 by their fix text. On the draft whose SHA-256 begins `151d423b577d`.
