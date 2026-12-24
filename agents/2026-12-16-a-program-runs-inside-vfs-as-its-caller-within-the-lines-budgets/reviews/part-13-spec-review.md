# Spec review: A program calls a verb directly, such as `search`, through the door, as its caller

Dated 2026-12-22. Round 1 of at most 2 on the text rewritten that day, by a fresh reader that did not write the spec. The review of the text of 2026-12-17, which stood in this file, is in git at `34939fc6`. The text read is [part 13](../part-13-a-program-calls-a-verb-directly-through-the-door.md), an uncommitted draft over `14eed554`, judged against [the plan](../plan.md), parts 3, 4, 5, 6, 12 and 14 where they meet it, the tree, and wasiverse 0.1.0 at `08726512`. Seven questions came with it and no answer, summary or expected verdict. The box was 30 minutes and every step was reached inside it. The saved probe `what_ends_a_door_call_and_what_a_stop_leaves` was run again and printed the same figures. The probes of the ceilings, of the three programs, of the cut read and of the legs were read beside their outputs. Three throwaway probes were run on SQLite in memory: what a batch read, a bytes file and a ranged read answer inside the door's ceilings, with how long the event loop was held; what `tool` makes of the hints, what the byte limit answers, what an `ExecStep` holds and what a read of a session leaves; and what an empty path does. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## The author's questions, answered first

1. **Buildable as written.** Five places leave a guess: what an `entries` that names a bad path answers (M2), how `run_program`'s router is typed (M3), what an empty path means (H1), whether an empty `paths` is the same as none (L1), and the severity of the error that stands for a part (M1).
2. **Facts.** Every `path:line` cited holds. The EXECUTED claims match their saved outputs. One expectation is false: the batch that holds a file past 4 MiB (M1). One sentence contradicts part 14 (L6).
3. **Rights and security.** Each call is judged as the caller, is one step and one row, is charged once, and passes the guard (EXECUTED in the saved probe). Nothing was found that a program could read or learn and its caller could not. No verb lands after the answer, because `settled` waits inside the task part 5 awaits, and the charge that makes part 5 wait comes before the verb. A session's guard can be moved past a version that was never shown (H2). The ask protects nobody, since a stored script can set it (L2). A refusal can be told from a result by `success`.
4. **Scale.** Rows, bodies and batches are bounded. The largest answers hold the event loop, which the text does not say (L3).
5. **Tests.** All count or state. One cannot pass (M1). Six decisions have a test missing or partial (L7).
6. **Contradictions.** With part 14 (L6) and with one sentence of part 6 (L8). The plan's row for this part, "a tool runs on the file system's loop", is met. No ruling of the brief is broken.
7. **Premortem**: below.

## Decisions, one line each

- 1, one file: holds.
- 2, eight tools: holds. `tool` made the right schema from `Literal`, `list[str] | None`, `tuple[str, ...]` and `dict[str, str] | None`, each closed to unknown names (EXECUTED).
- 3 and 4, what is left out: hold.
- 5, `Door`: M3 for the router's type.
- 6, the steps: M2.
- 7, relative paths: H1 and L1.
- 8, the answer: holds. Past `LINE_FACTS` errors a group keeps its first path only (`src/vfs/results/envelope.py:364-369`), and decision 9 names the way to find the others.
- 9, whole bodies: H2, M1 and L4.
- 10, the figures: hold, but for L5.
- 11, `grep` without lines: holds.
- 12, a fault: holds, but for M2.
- 13, one charge: holds, but for L5.
- 14, the wait: holds (EXECUTED). L9 for what the kept tasks hold.
- 15, evidence: M1 for a read that is cut.
- 16, a session: H2.
- 17, open files: holds as parts 3 and 4 state it.
- 18, the ask: L2. A line's `VFS_DOOR=1 word` and a stored script's `export` both reach the `ExecStep` of the word (EXECUTED).
- 19, 20 and 21: hold.
- 22: L6.

## Acceptance criteria, countable as written

- `test_door.py`: each names a state or a count. `test_a_part_that_was_not_asked_for_is_an_error` states two rows where the verb answers one (M1).
- `test_door_runs.py`: countable. The run that is stopped is held by an event and reads no clock.
- `test_words.py` and `test_code_shape.py`: the change to each is stated.
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) asks for none, so this is a note.
- The scope: one landing, green once M3 is in it.
- Dependencies: parts 3, 4, 5, 6, 9 and 11, none built and named so. The seams: the one call of `run_async`, `Run` warnings, part 5's promise and the test of the call are each stated as changes here. `ProgramRouter` is not (M3).

## Scale and the production posture

No statement is added, and no lock or transaction is held across a call. A `glob` of 10,000 rows answers 5.0 MB of JSON with `next_after`, and a `grep` of 25,000 files 12.4 MB, both under 16 MiB (EXECUTED). A `read` past 4 MiB is an error that names the size. A limit is refused and never cut silently. The event loop is held for each large answer (L3).

## Constitution and CLAUDE.md checks

The part composes the namespace's verbs and adds no primitive. No numpy, no cap on scale, no assertion that validates. The figures are declared constants with reasons.

## Premortem

1. A Perl script with an unset variable called `delete(path => "", cascade => true)`, and the working directory was gone. H1.
2. In a session, a program asked for a file that had grown past 4 MiB, was told its size, wrote its own older text, and another caller's change was lost with no refusal. H2.
3. A program read forty files in one call, one of them large, saw `success` true and worked on the three it was given. M1.

## Findings, most severe first

**H1. An empty path becomes the run's directory, so a `delete` of `""` removes it** ([decision 7](../part-13-a-program-calls-a-verb-directly-through-the-door.md#one-call)). `absolute("/work", "")` is `/work` (EXECUTED). `delete(absolute("/work", ""), cascade=True)` answered `success` true and `/work` was gone (EXECUTED). Neither neighbour does this: the verb refuses `delete("")` as `vfs.invalid`, and `rm -r ""` in a line prints "cannot remove ''" and removes nothing (EXECUTED). An empty string is what an unset variable gives in Perl or JavaScript. Text to add to decision 7:

> An empty string among `path`, `paths`, `after` and the keys of `entries` is refused by decision 6's first step, `vfs.invalid`, "<tool>: a path is empty", with no charge and no verb. Reason: `absolute` reads it as the run's directory, so a `delete` of an unset variable would remove that directory, where the verb and `rm` both refuse it.

Test: `test_an_empty_path_is_refused_with_no_charge_and_no_verb`, for each of the four arguments, and `delete` with `cascade` leaves the directory there.

**H2. Through a session, a read whose body the door takes out still moves the guard's stamp, so a later write lands over a change nobody was shown** ([decisions 9 and 16](../part-13-a-program-calls-a-verb-directly-through-the-door.md#the-answer)). The guard stamps every file row that a `read` returns (`src/vfs/session_guard.py:666-669`), before the door cuts the answer. EXECUTED: a session read a file past 4 MiB, another caller changed it, and the session's write was refused `vfs.conflict.changed`. After one ranged read through the guard, which the door would turn into the error of decision 9, the same write landed. The same held for a bytes file, at any size, whose `content` the door removes. Part 3 decision 6 gave part 3's later windows another route for this very reason: "a stamp of it would let the session overwrite a version nobody was shown". Decision 17's "none replaces a version unseen" is false here. The rule that a part leaves a stamp covers a part that was handed over, and these were not. Text to add to decision 16:

> **A body the door does not hand over leaves no stamp.** `Door` takes `windows: Router | None`, as `CallerFiles` does, and `run_program` hands it the same. Where it is set, a door `read` is made on it, so it has its step and its row under the session and leaves nothing. After decision 9 has cut the answer, the rows that still hold their `content`, and the errors, are given to `SessionGuard.remember(result: Rows[EntryRow]) -> None`, which leaves the stamps the guard's own `read` leaves (`_leave(_shown(result))`). A file refused for its size and a bytes file therefore leave none. Reason: a stamp says that the session was shown a version.

`SessionGuard.remember` joins Scope's "In" (`src/vfs/session_guard.py`), "Left as it is" says so, and `Router.read` must name `range` or the argument take the file system's own type. Test: `test_a_body_not_handed_over_leaves_no_stamp`: a stamp at one version, another caller's change, a door `read` past 4 MiB and one of a bytes file, and each later `write` refused `vfs.conflict.changed`; a whole read and an asked part each move the stamp. A text that keeps today's behaviour must name the lost change as its price in decision 16 and in the reference page, and correct decision 17.

**M1. In a batch the verb never answers what the test and decision 9 expect of a large file** ([decision 9](../part-13-a-program-calls-a-verb-directly-through-the-door.md#the-answer) and [Tests](../part-13-a-program-calls-a-verb-directly-through-the-door.md#tests)). The verb charges each file against one budget and stops at the first that does not fit, dropping every later path too (`src/vfs/storage/backends/database/point_reads.py:441-442`). EXECUTED inside the door's ceilings: a small file, one of 4 MiB and 1 byte, and a small file answered one row and one warning, with no path and no size, and `success` true. The large file first answered it alone, and the small one after it was dropped. So "two rows, one `truncated` error with the size" cannot pass over the real verb. The text also leaves open the severity of the door's own error, which decides `success`, and whether decision 15 keeps it. Text to replace the last sentence before decision 9's reason:

> The verb reads the paths in order and stops at the first body that does not fit in what is left of the 4 MiB. That path and every later one have no row, and one `truncated` warning with no path says so, while `success` stays true. So a program compares the rows with the paths it sent, and asks again from the first that is missing. A file past 4 MiB is told by name only where it is the first body of its call. That error has the severity `error`, so `success` is false where it stands, and `Door` keeps it as a refused read. A warning is not a refusal and is not kept.

The test becomes: alone, no row and one `truncated` error with the size, `success` false; before a small file, the same and the verb's warning; between two small files, the first row and the warning alone.

**M2. A bad path or text in `entries` is reported as a fault of vfs** ([decisions 6 and 12](../part-13-a-program-calls-a-verb-directly-through-the-door.md#one-call)). The verb takes `Entry` objects, and the text never says where they are made. EXECUTED: `Entry` raises `ValidationError` for a NUL, a path past 1,024 bytes, `/` and a lone surrogate, where `write(path=...)` answers `vfs.invalid` for each. By decision 12 the program is told "internal error", the caller gets `vfs.internal`, and the host's log an `ERROR`, for the caller's own mistake that any program can repeat 10,000 times. Text to add to decision 6, step 1:

> `entries` becomes one `Entry(path=, content=)` for each key in this step, before the charge. An `Entry` that refuses its path or its text is a `vfs.invalid` answer of the whole call, "write: <key>: <reason>", at that path where it can be one. Two keys that name one path after decision 7 are refused the same way.

Test: `test_an_entry_that_cannot_be_made_is_an_answer_and_no_fault`: a NUL, 1,025 bytes, `/`, a surrogate, and `a` beside `./a`; `faults` is empty and no verb is called.

**M3. `run_program`'s router lacks the verbs the door calls, and the change is not stated** ([decision 5](../part-13-a-program-calls-a-verb-directly-through-the-door.md#one-call) and [Scope](../part-13-a-program-calls-a-verb-directly-through-the-door.md#scope)). Part 6 decision 8 types it `ProgramRouter`, which names `read`, `stat`, `ls`, `write`, `mkdir`, `delete`, `move` and `copy` "with the keywords used above" (part 4 decision 25). It has no `search`, `glob`, `grep` or `edit`, and no `paths`, `entries` or `if_absent`. So `Door(router, ...)` in `run_program` fails `ty` (INFERRED from the two protocols). Text to add to decision 5:

> `DoorRouter` extends part 4's `ProgramRouter`, with `search`, `glob`, `grep` and `edit` added and `stat`, `read`, `write` and `delete` declared again with the door's keywords. Part 6 decision 8's `router: ProgramRouter` becomes `router: DoorRouter`, and `CallerFiles` keeps the narrower type. This amends part 6; `_run_word` hands the same two objects as before.

Scope's "In" names that signature. `test_the_file_system_and_the_guard_are_door_routers` pins it, with `ty`.

**L1. An empty `paths` is not the same as none** (decision 7). The verb answers nothing for `paths=[]`, "a hand-off of nothing" (`src/vfs/base.py:3405-3407`; EXECUTED for `search` and `glob`). The sketch of the saved probe writes `paths or [self.cwd]`, which searches the whole directory. Fix text: "`search`, `glob` and `grep` whose `paths` is absent or null read the run's directory. An empty `paths` is handed on as it is and answers no row." `test_a_relative_path_is_read_from_the_runs_directory` gains that case.

**L2. The ask is no protection, and Security should say so** (decision 18, Security). EXECUTED: a stored script that holds `export VFS_DOOR=1` starts its next word with it. So whoever wrote a script that a caller runs can open the door in that caller's name, as they can type `rm`. Fix text for Security: "**What the ask is not**: a permission. A stored script can set `VFS_DOOR=1` for the words it starts, so the ask says which runs are handed the door and never who may use it. It adds no right: every call is the caller's own. To forbid the door, a policy denies an `exec` whose `env` holds it, which holds for a direct call, a line and a stored script alike." A test pins the last sentence: `test_a_policy_can_refuse_the_ask`, for the word typed in a line and in a stored script.

**L3. A large answer holds the event loop, and Cost does not say it** ([Cost](../part-13-a-program-calls-a-verb-directly-through-the-door.md#cost)). EXECUTED on this machine, for `to_payload` and the JSON text together: about 80 ms for a `glob` of 10,000 rows, 100 for a `stat` of 10,000 paths and 200 for a `grep` of 25,000, after gaps of 110 to 320 ms inside the verbs themselves. Every other caller waits meanwhile. Fix text for Cost: "**An answer is made on the file system's loop.** 10,000 rows held it for about 0.1 s and 25,000 for 0.2 s, beside what the verb itself holds (EXECUTED, research and no test). It is the size of one fork's gap in the plan. A program that asks for less holds less, and `glob`'s default is 1,000. Making the payload on a worker is the way on if it is felt."

**L4. Reading a file part by part repeats a character unless the next part starts where the row ended** (decision 9, the docs). The edges of a range move outward to whole characters. EXECUTED: a range of 5 bytes at 3 in two-byte text answered `range_start` 2 and `range_length` 6. A program that adds its own `length` each time joins a doubled character into its text, with no refusal. Fix text for the bullet of the docs: "a file over 4 MiB is read in parts, each next `start` being the last row's `range_start` plus its `range_length`, since a part ends on a whole character".

**L5. What the byte count of requests does when it is met is not said, and four times a large `verb_calls` raises** (decisions 10 and 13). EXECUTED: past `max_tool_request_bytes` the request answers `budget_exceeded`, its tool does not run, and a smaller one after it still passes. EXECUTED: `max_tool_requests` past 2**64 - 1 raises `ValueError`, which part 5 would report as a fault of vfs's. Fix text for decision 13: "The request count is at most 2**64 - 1, as part 5's file calls are. A request that would pass `DOOR_REQUEST_BYTES` is answered `budget_exceeded` as well and calls no verb; a smaller one still passes." `test_door_keywords_by_program_and_ask` gains `verb_calls` of 2**63.

**L6. Decision 22 says the program waits inside the call while an approval is asked for, and part 14 ends the run.** Part 14 decision 4 has the asked verb's interrupted answer end the run, and decision 6 starts it again. It also names a method `Door._call` that this text does not have. Fix text: "**22. Part 14 finds a door call at the verb's own policy step**, and says what an ask does to the run. All eight tools go through one private method, `Door._call`, where that part adds its branch. Until it is built, a policy that asks answers as it does for any call inside an `exec`."

**L7. Six decisions have no test, or half of one.** Fix text, cases to add: `edit` whose result passes 4 MiB is refused inside the ceilings (decision 6); `output_mode` `"lines"` is not in `grep`'s schema (11); two door calls whose verbs raise, beside a fault of `CallerFiles`, give one `vfs.internal` warning (12); a file that `CallerFiles` holds open to read answers `ESTALE` after a door `write` (17); `RunBudget.keywords` names none of the three (20); a policy that refuses the ask (18, L2).

**L8. Two sentences of part 6 are left false.** Its Security says that a program cannot reach "a host function", and that it reaches the caller's files "through one provider". Fix text, for "Earlier decisions this reverses": "In part 6, Security's two lists hold for a run that did not ask; one that did reaches the eight verbs as well, as its caller."

**L9. The tasks `Door` keeps can hold every answer of a run, and a `timeout` can name a change that landed** (decision 14, the docs). A done task holds its answer, up to 16 MiB, and a run makes up to 10,000 calls; the sketch never drops one. Fix text for decision 14: "A done callback takes the task out of the set, so an answer is not held after it is handed over." The saved probe shows a program told `timeout` whose `write` was there when the run answered. Fix text for the docs: "a call that answers `timeout` may have changed the file, so `stat` it before trying again".

## Checked and found clean

- A cancel, a `timeout_s` and a cancel during the wait each answered after the commit, run again (EXECUTED).
- wasiverse runs an `async` tool as a task of its own on the caller's loop (READ, `python/wasiverse/_door_tools.py:423-441`), so `settled` never waits for itself.
- Part 5 decision 20 waits only for a run that made a charge. A door call charges before its verb, so every run with a door verb in flight is waited for.
- After a `timeout` the program has 20 ms (READ, `crates/wasiverse/src/tools/bound.rs:29`), and can send one more change while the first settles. Both are waited for. Note: part 5 decision 21's "at most one verb is cut" is then two.
- A bad range, a directory and a start past the end are each the verb's own answer.
- `Program.tools` is true for `js`, `python` and `perl` alone.
- The rung of `vfs.programs.door` agrees with parts 3, 5 and 6.
- Not reached: Postgres, a build over parts 3 to 6, `bun`, and the figures of memory, which were read and not run again.

## Disposition

Answered on 2026-12-22 in the text of part 13. Every finding is taken. The claims were run again by one saved probe, [`what_a_door_read_leaves_in_a_session_and_what_odd_input_answers`](../probes/release-0.1.0/what_a_door_read_leaves_in_a_session_and_what_odd_input_answers.py), with the same results but for the figure under L3.

- **H1**: taken as written, in decision 7, with its test.
- **H2**: taken, the fix and not the price. Decision 16 has the rule and `SessionGuard.remember`, and Scope, "Left as it is" and the tests follow. The probe ran both ways: a write landed over an unseen change with the read made on the guard, and was refused with the fix. Two additions: `Door` knows the guard by `isinstance`, since `DoorRouter` has no `remember`, so the module's rung moves above `vfs.session_guard`; and the door's own error of decision 9 is not handed to `remember`, only the verb's errors.
- **M1**: taken as written, in decision 9 and the test.
- **M2**: taken as written, in decision 6 and the test.
- **M3**: taken in decision 5. One addition: `windows` becomes `DoorRouter | None` as well, since a `DoorRouter` is no shell `Router`, whose `read` requires `columns`; `CallerFiles`' own `windows` becomes `ProgramRouter | None` (L11). The change to part 6 is stated in part 13 as one it makes when it lands, and part 6 is not edited.
- **L1**: taken as written, in decision 7 and its test.
- **L2**: taken, in Security, with the test, which also covers an export in a line and a direct call. The ask is kept. Decision 18 says what it earns, and choice 1 states the side taken.
- **L3**: taken, in Cost. The saved probe measured about 70 ms for a `glob`; the figure for 25,000 rows is this review's.
- **L4**: taken, in the docs bullet.
- **L5**: taken, in decision 13 and the test. The byte limit and the count past 2**64 - 1 were both run again.
- **L6**: taken, in decision 22, which also says what holds until part 14 is built. Part 14's text is left alone.
- **L7**: taken. Each of the six cases is a test or a case of one.
- **L8**: taken, under "Earlier decisions this reverses", beside every other change this part makes to parts 5 and 6.
- **L9**: taken, in decision 14, its test and the docs.
- The note on part 5 decision 21, two verbs at a stop and not one, is stated in the same list.
- Beyond the findings: `Door` keeps refused changes in a `RefusalLog` of their own and gives them first, as part 4 decision 23 now does.

## Round 2

Dated 2026-12-22, the last round, on the amended working-tree draft over `14eed554`, by the same reader. The whole text was read again, each disposition was checked against it, and the new saved probe was read beside its output, not run again. Two new throwaway probes were run: `ty` over sketches of `ProgramRouter`, `DoorRouter` and the two signatures, and what `_leave(_shown(...))` leaves for a part with its `vid` removed, a part with it, and an empty part.

- **H1**: closed. Decision 7 refuses an empty path in all four places, with its test.
- **H2**: closed in design. The probe shows the write refused with the rule and landed without it. The `isinstance` check is sound, because the guard is handed as it is, and `vfs.programs.door` above `vfs.session_guard` and below `vfs.programs.words` breaks no rung. Keeping the door's own error from `remember` is right: it says nothing about absence. One sentence needs its order put right (L10).
- **M1**: closed. The three cases of the test are what the verb answers (EXECUTED in round 1 and in the saved probe).
- **M2**: closed.
- **M3**: closed for `router`: `ty` took the file system and the guard as a `DoorRouter` that extends `ProgramRouter` (EXECUTED on a sketch of four of the verbs). The addition for `windows` leaves a type error (L11).
- **L1** to **L9**: closed. Each fix is in the text, and each of the six cases of L7 has its test.
- **Refused changes in a log of their own**: sound, and the same as part 4 decision 23. The test of 150 refused reads pins it.
- **The ask kept, and called no permission**: sound. The probe refused it by one policy in all four ways it can be set.
- **The changes to parts 5 and 6, listed and not edited**: complete but for L11, which is a change to part 4.

New findings. Each is Low, because the `ty` gate or a test the text already names stops the build that follows the wrong sentence, and the fix is exact and changes no design.

**L10. A part that was asked for has lost its `vid` by the time `remember` is given it, so it would leave no stamp** (decision 16). The text hands over the rows "after decision 9 has cut the answer", and decision 9 takes the `vid` off such a part. `_shown` skips a row with no `vid` (`src/vfs/session_guard.py:669`). EXECUTED: with the `vid` removed the session's next write was refused, and with it kept the write landed, which is what the text and `test_a_body_not_handed_over_leaves_no_stamp` want. The saved probe passes because its sketch hands over the row with its `vid`. An empty part, from a `start` at or past the end, also moved the stamp and showed nothing (EXECUTED). Fix text, in place of "After decision 9 has cut the answer, the rows that still hold their `content`, and the verb's own errors, are given to": "The rows whose `content` decision 9 hands over, each as the verb answered it and so with its `vid`, and the verb's own errors, are given to". Add after that sentence: "A part of no bytes, of a file that is not empty, is not among them, since it shows nothing." The test gains a `start` past the end, after which the write is refused.

**L11. `windows: DoorRouter | None` cannot be handed to `CallerFiles`, whose `windows` is the shell's `Router`** (decision 5). "`CallerFiles` keeps its narrower types" is true of `router` and false of `windows`: `Router` is the wider protocol, with `_shell_words_held`, `traverse` and others. EXECUTED: `ty` answered "protocol `DoorRouter` is not assignable to protocol `Router`", and took the same call with `windows: ProgramRouter | None`. The disposition's reason is also wrong, as was round 1's hint: `Router.read` does name `range` (`src/vfs/shell/invocation.py:115`), and what the door cannot meet is its required `columns`. Fix text for decision 5, in place of its last sentence: "`CallerFiles` keeps `router: ProgramRouter`, and its `windows` (part 4 decision 8) becomes `ProgramRouter | None`, since only `read` is called on it and a `DoorRouter` is no shell `Router`. The closure hands the same two objects as before." Under "Earlier decisions this reverses", one bullet: "`src/vfs/programs/caller_files.py`, part 4 decisions 8 and 25: the type of `windows` (decision 5). No behaviour and no test moves; `ty` holds it." That section's opening then says "parts 4, 5 and 6", and Scope's "In" names the file.

**L12. The opening paragraph is out of date.** It says that the rewrite is not reviewed and that the review is of the earlier text. Fix text: "It was reviewed in two rounds on 2026-12-22, and [the review](reviews/part-13-spec-review.md) holds each finding and what was done about it."

Not reached: Postgres, and a build over parts 3 to 6, as in round 1.

Disposition of round 2, on 2026-12-22: L10, L11 and L12 were applied with their fix text.

## Verdict

2026-12-22, round 2, on the amended draft over `14eed554`: Fit to build. L10, L11 and L12 are write-ins, to be put in the text before the build, and need no round. Round 1's verdict was "Not yet: H1 and H2, and M1, M2 and M3", and all five are closed.
