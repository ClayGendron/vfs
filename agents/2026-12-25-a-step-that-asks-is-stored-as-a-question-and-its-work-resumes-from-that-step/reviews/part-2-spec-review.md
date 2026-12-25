# Spec review: a question, an answer and a job are values that print, and a call is written down and read back

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) whole, as an uncommitted draft over `0b0dbfda` whose SHA-256 begins `c8bdd42f8210`, with [the plan](../plan.md) whole, decisions 10, 12, 13, 15, 27, 29 and 31 of [the job source](../../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), decision 6 of [the ask source](../../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md), the planned reference page, the three saved probe outputs and the tree. Six questions came with it, and no summary, no proposed answer and no expected verdict. The box was 45 minutes and every step was reached inside it. The writer's codec probe was run again up to its digest section and printed the same lines, 34 calls over 28 verbs among them. Three throwaway probes were run on SQLite in memory. The first ran three shell lines under a policy that denies one path, made eight shapes of `exec` again from the prototype's saved call, and compared the digest of one write with and without a request key. The second gave the codec values that are nearly right, printed what a program is handed of an answer with a job, and demoted a `Versions`. The third printed what `_admit` holds of a keyed write and what its policy sees, and placed the new modules on the linted ladder. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **The exact-type table.** It covers all 20 kinds, and so every argument of all 28 verbs (READ, `src/vfs/steps.py:58-79`; EXECUTED, the writer's probe again). Vids keyed by path are safe to rekey, since a second spelling of one path is refused before `_admit` (READ, `src/vfs/preconditions.py:97-114`). For a tool, `_admit` holds a rewritten call and not the caller's own: words and standard input have become `arguments`. That call made again gave the same output for words, `--json`, `--help`, text input, bytes input and an object, as did a shipped word (EXECUTED). A stored script exited 126 both times in the probe, so its case shows only that the refusal is the same. Dropping an entry's stamps is safe, because the database storage stamps its own time (READ, `src/vfs/storage/backends/database/writes.py`, `_material_values`, `_entry_values`). The table falls short for a few values that are nearly right (L1).
2. **`job` on an answer.** Stays correct on every path but one that decision 10 does not name: `Versions` has a `_demoted` of its own, which keeps the job (L3). `refused` and `as_answer` need nothing: the first builds a new answer and the second only checks a type (READ, `src/vfs/results/__init__.py:195-220`).
3. **What reaches an agent.** The text, the MCP reply and the record carry no id. MCP builds each reply by hand and adds only undeclared extras, and `job` is declared (READ, `src/vfs/mcp/reply.py`, each `_project_*`). One channel is missed: a program is handed `to_payload()` of each answer, and that holds the job (M2).
4. **The endings.** True for a call of one verb, for a batch of which one mount was refused, and for a stored script or a tool stopped at its own `exec`. False for a line whose command had already done part of its work, and for a tool that asks from inside its body (M1).
5. **The digest.** Stable, and distinct where part 3 joins. Not usable where part 5 compares, because a resume adds a request key of its own (H1).
6. **The ladder.** Every import the spec implies points down (EXECUTED, `placement` of the lint with the new rungs). One type has no home stated, and the obvious home would be an upward import (L2).

For the questions every review answers. A builder would guess at three places: what digest a step is held to (H1), the module of `Answerer` (L2) and the error for a value that fails its own type (L1). The facts of the tree that were checked hold, but for "neither does an MCP reply" being taken as the only structured channel to an agent. The contradictions with the plan are H1 and the second half of M2. Costs are below. The tests count or read states, and each would fail before its code.

## Decisions, one line each

- 1, frozen dataclasses in a leaf module: holds; the rungs are right (EXECUTED).
- 2, a job holds an interrupt exactly while it waits: holds, on the plan's four kinds.
- 3, an interrupt holds no step: holds; the departure from the job source is named, and the reason, the authority and the bodies, is sound.
- 4, one class reads every answer: holds, on the job source's decision 10.
- 5, `Approval` has no truth value: holds; the precedent, `Outcome.__bool__`, says what is claimed (READ).
- 6, the preview's text: holds; every form is decided.
- 7, text from a file is escaped: holds. The two separators are of the categories `Zl` and `Zp`, which `_shown` lets through today, as said (EXECUTED).
- 8, the text of the three values: holds.
- 9, two ids at most: holds, by the plan.
- 10, an answer has a job: holds, but for L3.
- 11, the text of an interrupted answer: the endings do not all hold (M1).
- 12, one warning in a process: holds; `to_str` is defined six times (READ).
- 13, three kinds and who answered: holds, but for L2.
- 14, the tables by kind: holds. A kind that `_HOST_ERROR_TABLE` lacks prints `Invalid argument`, as said (READ, `src/vfs/shell/invocation.py:421-430`).
- 15, an MCP reply carries no job: holds; the departure from the plan is named. It is not carried to programs (M2).
- 16, exact types and no authority: holds, but for L1.
- 17, a head and raw bodies: holds (EXECUTED, the writer's output).
- 18, a changed record is refused: holds, but its last paragraph rests on the wrong digest (H1).
- 19, the digest: holds for the join and not for the comparison of a step (H1).
- 20, plain functions for the offload pool: holds, on the keyed call's precedent.

## Acceptance criteria, countable as written

- The tests of `tests/jobs/` and `tests/test_shown.py`: countable; each names its cases, and `test_ten_thousand_files_are_encoded_with_each_body_once` counts bytes and calls and never time.
- The tests of `tests/results/`: countable. `test_an_interrupted_answer_says_what_was_not_done` pins the three endings as words, so it would pass with M1 standing. The kept-and-dropped test needs `Versions` (L3).
- The tests of the replay store, MCP, the shell, the authority and the package: countable.
- "The two tests that no id reaches an agent": countable, and one short, for a program (M2).
- The existing tests that change: the counts 31 are where the spec says (READ, `tests/programs/test_caller_files.py:564`, `tests/results/test_execution.py:74`), and no other test holds the number of kinds (EXECUTED, search).

## The diagram and the scope

- Diagram: none. Note only: the template for a spec under `agents/` asks for none.
- Scope: one pull request. It adds values and functions that nothing calls yet, and is green at its end.
- Dependencies: none that must land first. Spec 10's part 3 is named with its state and the place where the two meet.

## Scale and the production posture

- No statement and no lock is added, so the two engines do not differ.
- What grows with input is a saved call: one pass and one copy of its bodies, on a stop and never on a call that is not stopped. At 1,500 stops a day, or 37,500 at the ceiling, that is bounded by calls already in memory.
- A 10,000-file write costs 298 bytes a file beside its body (EXECUTED, the writer's output). Holding a stopped batch twice is said honestly, with the direction named, and no cap is declared.
- The validator is one comparison an answer.

## Constitution and CLAUDE.md checks

- Primitives: composes Entry and Revision, by their vids. A job is a record of the kernel, as the plan rules, and no sixth primitive.
- No numpy, no designed scale cap, no Python stand-in for a kernel, imports at the top. No text asks a comment to name a document.
- `assert`: `canonical_path` asserts that a path resolves. In the codec that would make an `assert` validate (L1).

## Premortem

1. Every approved write is asked about again, for ever, because the resumed call carries a key that the approved one did not: H1.
2. An agent reads "this command was not run" about an `rm` that had removed two files, and plans from that: M1.
3. A script an agent wrote prints a job id it was handed: M2.

## Findings, most severe first

1. **H1. The digest an answer is held to changes when the call is resumed** ([decisions 18 and 19](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#a-call-written-down)). Decision 18 has part 5 compare the digest of the step with the stored one before it uses an answer. `call_digest` is the only digest this part makes, and it covers `request_key`. The plan gives a resumed call that was sent no key a key made from the job's id ("The key of a resumed call"), and uses an answer only where the step's digest is equal. `_admit` holds that key among the call's arguments, while a policy's step has no such field (EXECUTED), and the digest of one write with and without a key differs (EXECUTED). Consequence if built: a `write`, `edit`, `move`, `delete` or `grant` sent without a key and then approved never matches its answer, so the person is asked again at every resume and the change is never made. The join does want the key, as choice 6 says, so two digests are needed. Fix text, at the end of decision 19: "`step_digest(call) -> str` is the same digest with `request_key` left out. `call_digest` is for the join, which is over the public call. `step_digest` is for a recorded answer, which is held to the step as it was shown. A policy is shown no key, and a resume gives a call that had none a key made from the job's id, so a digest with the key in it would never match. Part 4 stores `step_digest` of the call the policies were shown, and part 5 compares it." In decision 18, `call_digest` in the paragraph on a changed body becomes `step_digest`. The tests gain `test_a_key_changes_the_call_digest_and_not_the_step_digest`, and the outcome's line on part 3 and part 5 names both.

2. **M1. "This command was not run" is false of a command that makes several calls** ([decision 11](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#an-answer-that-waits)). `rm /w/a /w/b /w/contracts/c` made one `delete` for each path. Its first two had removed their files when the third was judged, and `tee` with two files had written the first (EXECUTED). A stop there prints "so this command was not run. The commands before it ran", and an agent takes the two files to be still there. The same holds of a question a tool asks from its body by `ctx.interrupt`: its verb is `exec`, so it reads "before it can run" and "so it was not run", though the body ran up to the question (INFERRED, from the plan's part 9). Closes with this fix text for the table of endings. Of the kind `line`: "`so this step was not done. What ran before it stays done, and that may include a part of the same command. Do not run it again or do it another way.`" Of the kind `tool` or `program`, a verb outside `WRITE_GATED_OPS`: "`so it was not finished, and no file was changed. Do not retry it or do it another way.`" And after the two forms of the hint: "For a job of the kind `tool` or `program`, `before it can run` reads `before it can go on`." The render test then has four endings.

3. **M2. A program an agent wrote is handed the job** ([decision 15](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#an-answer-that-waits)). The door gives a program `answer.to_payload(...)` for every verb it calls (READ, `src/vfs/programs/door.py:707-709`), and with a declared `job` that payload holds it, id and all (EXECUTED, with a prototype field). Decision 15 withholds the job from MCP because an agent reads that form, and an agent writes and reads what a program prints. Nothing sets a job on such an answer until spec 6's part 14, so nothing leaks on the day this lands, but the field is made here and the guarantee is stated here. Separately, the plan's section on the join has a call that meets a running job refused "with the job's id in its data", and an MCP reply sends an error's data whole, so that sentence contradicts decision 15 too. Closes with this fix text, in decision 15: "A program reads the same way: `_payload` of `src/vfs/programs/door.py` clears the job, by `model_copy(update={"job": None})`, before it makes the payload, and the fact stays. No fact of any kind carries a job's id in its `data`. This corrects the plan's sentence on a call that meets a running job: its refusal holds no id, and part 3 follows this." `src/vfs/programs/door.py` joins the Scope, and the tests gain `test_a_program_is_handed_no_job`, in `tests/programs/test_door.py`.

4. **L1. Some values that are nearly right have no answer** ([decision 16](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#a-call-written-down)). `_canonical_path` returns a subclass of `Path` as it is, and fails an `assert` for a path that does not resolve. An `Entry` changed after it was built can fail its own validators. An integer of more than 4,300 digits in an `exec`'s `arguments` raises a plain `ValueError` from the JSON writer. A NaN there digests alike but is not equal when read back (all EXECUTED). Fix text, after the list of what `UnsavableCallError` is raised for: "It is raised as well for a path that does not resolve, for an `Entry` or an `Edge` that its own validators refuse, and for an integer too long for JSON's text. A path whose type is not exactly `Path` is made plain text first and then resolved, so a subclass is not kept. A NaN reads back as a NaN and digests alike, though it is equal to nothing."

5. **L2. `Answerer` has no module** ([decision 13](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#an-answer-that-waits)). `denied_by` is in `vfs.result_errors`, beneath `vfs.authority`, where `answerer_of` is, so a class made beside `answerer_of` would be an upward import (EXECUTED). Fix text: "`Answerer` is defined in `src/vfs/result_errors.py`, beside `denied_by`, and `src/vfs/authority.py` imports it from there."

6. **L3. `Versions` demotes by a method of its own** ([decision 10](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#an-answer-that-waits)). `Versions._demoted` is a `model_copy` that would keep a waiting job on an answer that then succeeds (EXECUTED; READ, `src/vfs/results/versions.py:154-157`). Fix text, in place of "`Outcome._demoted` clears it too": "`Outcome._demoted` and `Versions._demoted`, which each copy the answer, clear it too, and `Rows._demoted` builds anew and so drops it". The test of what keeps and drops the job gains `_demoted` of the three.

## Checked and found clean

- Existing names the spec moves or renames are named in no test (EXECUTED, search).
- The replay codec refuses a field it has no rule for, so the word there is needed; leaving the name out by hand keeps the record's bytes (READ, `src/vfs/storage/backends/database/replays.py:532-610`).
- The three new kinds pass the two laws over every kind, since each is a member (READ, `tests/results/test_result_laws.py:151-174`).
- A question's newline cannot forge an error line: `_error_line` joins its lines (READ, `src/vfs/results/render.py:889-937`).
- Every departure from the job source and the ask source that was found is under "Earlier decisions this reverses". Each entry under "Choices to confirm" names its other side and takes the one that can be reversed.
- Note: a release that adds an argument to a verb changes that verb's `call_digest`, so a call made again after an upgrade opens a second job beside one that waits. It is rare, it lapses in 7 days, and nothing is lost.
- Note: the tag `vfs.call.1` is also the tag of the keyed store's fingerprint (READ, `replays.py`, `_CALL_TAG`). The two are never compared.
- Not reached: a stored script that runs from its saved call, the docs gate, how a page draws `SkipJsonSchema`, and Postgres, where nothing changes.

## Disposition

2026-12-25, after round 1. A fourth probe, [what a resumed call digests as](../probes/part-2/what_a_resumed_call_digests_as.py) ([output](../probes/part-2/what_a_resumed_call_digests_as_output.md)), ran the facts the findings rest on.

**H1**: taken in decisions 18 and 19, The outcome wanted, Cost and Tests: `step_digest` leaves out `request_key`, part 4 stores it of the call the policies were shown, and part 5 compares it; `call_digest` is for the join alone. The probe made 34 calls again over 28 verbs: all kept their `step_digest`, and none of the 14 that were given a key kept its `call_digest`. Added beyond the fix text: the digest is over the narrowed call where a mount refused a part, and a second test makes the calls again.

**M1**: taken in decision 11, decision 13 and Tests, with the four endings. Two departures. "Before it can go on" is said where the verb is `exec` and the kind is not `call`, and not of every step of a tool, since a `write` a tool makes has not begun, and since a tool inside a line is a job of the kind `line`; the ending "it was not finished" is held to `exec` too. The hint used when a fact has no record said "so nothing was changed", which is false of a line, and now says "so it was not done".

**M2**: taken in decision 15, its title, Scope, Cost, Tests and choice 1: `_payload` clears the job, no fact carries a job's id in its `data` or its words, and the plan's sentence on a running job is corrected. A program is handed the same keys as today (EXECUTED).

**L1**: taken in decision 16 and Tests, with the fix text. Two additions. The four functions that can meet such a value raise the one class, since the integer and the nesting were met in the digest as well as in the encoder. `_canonical_path` is not used and not renamed, since its `assert` would validate; `resolve_path` is called in its place.

**L2**: taken in decision 13 and Scope, as written.

**L3**: taken in decision 10 and Tests, as written. The probe ran the three `_demoted`.

Found while answering, and added under Tests: `tests/results/test_outcome.py:59` and `:69` and `tests/results/test_graph.py:55` hold the exact fields of an answer, and each gains `job`.

## Round 2

Dated 2026-12-25, the last round. By another fresh reader that did not write the spec or round 1. The amended text, whose SHA-256 begins `096dd750433e`, was read whole from the working tree against round 1 and its Disposition, with the plan whole, part 3 at the lines that name this part, and the tree. The probe [what a resumed call digests as](../probes/part-2/what_a_resumed_call_digests_as.py) was run again and printed the same lines but for one: its `rm` of three files ended 124, the deadline of a line on a loaded machine, with nothing removed. That says nothing of the product, and round 1 and the saved output both saw two files removed. One throwaway probe made 11 calls of `exec` again from their saved form, on SQLite in memory, and compared the digests. The box was 45 minutes and every step was reached inside it. The labels are those of the first paragraph.

**Round 1's findings.**

- **H1: closed.** Decision 19 gives each digest its use, and part 3 stores a `step_digest` and joins on `call_digest`, as said (READ, part 3). 34 calls of 34 kept their `step_digest`, and none of the 14 given a key kept its `call_digest` (EXECUTED). The case most likely to break it was an `exec` of a tool, since `_admit` holds a rewritten call there. The 11 shapes were words, `--json`, an object, no argument, a date as a word and in an object, a text and a bytes standard input, an `@` file, a shipped word and a stored script. Each kept its digest and gave the same output when its saved form was made again (EXECUTED).
- **M1: closed.** The four endings are in decision 11 and are in the render test. The table is read from the top, so a line's ending wins over its verb's.
- **M2: closed.** `_payload` is the one place where the door makes a payload (READ, `src/vfs/programs/door.py:563-572`, `:707-709`), and it clears the job. An answer that a host tool returns is turned into text by `to_str`, which holds no id (READ, `src/vfs/catalogue.py`, `_convert_return_to_run`). The sentence that corrects the plan names the wrong part (L4).
- **L1: closed.** The spec names each value and the one class. `resolve_path` gives the path a route gives, and answers a reason in place of raising (READ, `src/vfs/paths.py:462-498`).
- **L2: closed.** `Answerer` is beneath `vfs.authority`. **L3: closed.** The three `_demoted` are named and tested.

**The departures, judged.**

- **`before it can go on` for `exec` alone, and not for every step of a tool: sound.** A `write` that a tool makes has not begun. For an `exec` typed in a line, which a policy asks about before it starts, the words are loose and not false, and the ending of a line covers it.
- **The table's hint now ends "so it was not done": sound.** It is true of a line as well.
- **The digest is over the narrowed call: sound.** With and without a key it was equal where one mount refused (EXECUTED). It costs a second pass over the parts left, which Cost states.
- **`UnsavableCallError` from all four functions, and `resolve_path` in place of `_canonical_path`: sound.** No `assert` validates.
- **Three existing tests that hold an answer's fields: right.** They are at the lines named (READ, `tests/results/test_outcome.py:59`, `:69`, `tests/results/test_graph.py:55`), and a search of `tests/` for `model_fields` found no other that holds an answer's fields.

**The six questions, after the amendment.**

1. Yes. The exact types cover the 20 kinds, and the rebuilt call digests and answers as the original, tools included.
2. Yes. No path was found that decision 10 lacks.
3. No field or text that reaches an agent holds an id. The job is cleared for a program and never sent by MCP.
4. Yes, with four endings in place of three.
5. Yes, now that each use has its own digest.
6. Yes. `Answerer` was the one type with no place, and it has one.

**L4 (new, Low). The refusal of a call that meets a running job is part 4's, not part 3's** ([decision 15](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#an-answer-that-waits)). Decision 15 says "the refusal holds no id, and part 3 follows this". Part 3 answers the word `running` with the job, and says that part 4 turns it into the refusal (READ, part 3, "The words are `stored`, `joined`, `running` and `no_turn`"). A builder of part 4 who reads the plan alone would put the id in. Round 1's fix text made this fault. Fix text, for the end of decision 15: "the refusal holds no id. Part 3 answers the word `running` with the job, and part 4, which makes the refusal from it, follows this."

- Note: a release that adds an argument to a verb changes the `step_digest` of a call that waits, as it does the `call_digest`. The question is then asked once more, and not for ever, since the new question is stored with the new digest (INFERRED).
- Not reached: a stopped call itself, which no part has built; the docs gate; and Postgres, where nothing changes.

Disposition of round 2, on 2026-12-25: **L4** is taken in decision 15 with the fix text as written, and Scope names that refusal under part 4; the note on a release that adds an argument is said in decision 19, as INFERRED; nothing is left open in this part, and the plan's own sentence on the join is still to be corrected in the plan; no third round is held.

## Verdict

Not yet: H1, with M1 and M2. The values, the codec and the ladder are sound, and each finding closes by writing its text into the spec. On the draft whose SHA-256 begins `c8bdd42f8210`.

2026-12-25, round 2, re-read on the draft whose SHA-256 begins `096dd750433e`: Fit to build. No High and no Medium stands. L4 is one sentence, with its fix text.
