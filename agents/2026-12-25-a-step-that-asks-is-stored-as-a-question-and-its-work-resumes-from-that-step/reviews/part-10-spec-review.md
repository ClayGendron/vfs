# Spec review: over MCP the question goes to the client, and the same call made again finishes

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 10](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `02d3d5b7390f`), with [the plan](../plan.md) and [part 5](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md) whole, the decisions of parts [2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md), [3](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) and [4](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) it rests on, [the MCP source](../../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md), the served front in `src/vfs/mcp/` and the SDK's `request_state.py`. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes and every step was reached inside it. Two throwaway probes were run. The first asked which types pydantic refuses from JSON values though their schema is flat, what `run_of` keeps of an answer's verb, and how a Markdown reader draws a preview. The second asked which callers share an owner key, and what a batch's reply says when it holds one mount's failure alone. The saved probe of the sealed state was run again and showed what its output says; the outputs of the other two were read. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## The author's questions, answered first

1. **Every row of decision 6 against part 5's states.** The rows for waiting, finished, cancelled and lapsed hold (READ, part 5, decisions 4, 5 and 9). The row for a running job does not hold in full. The look and the resume are two reads. Between them the holder may stop again, or put the job back on the same question (part 5, decision 7). `resume` then finds an `interrupted` job and offers `None` to the policy as the answer. The text also does not say whether `interrupt=` goes with it. `Approval` and `Choice` refuse `None`, so nothing is approved by it. A host's own type may take it: a text type with a validator that runs first has a flat schema and read `None` as `''` (EXECUTED). M1.
2. **The reply that leaves out the waiting job.** It is wrong in the case the question names. A call that stops again carries the new question and also the facts of the parts that were refused (READ, part 4, decision 6, step 4). Where such a part failed for a while, every fatal fact but `vfs.interrupted` is retryable, and the new question is hidden. H1. For a call that did not stop again the rule is right.
3. **`look_at_job`, `make=` and `as_served`.** For a verb the type is right. For `exec` and `cli` the type is right and the verb is not: `run_of` keeps the verb of the step inside, so the reply of a `cli` says `write`, and that of an early refusal names none (EXECUTED). L1. The job is kept by `with_job` on every way. The terminal image is caught where the line runs, since the capture and the ceilings are context variables set inside the shielded task, but no place is given for the row between `run` and `reply` (L3), and a result read back from the row has none (L4).
4. **The owner key at sealing and at opening.** No request was found for which it lets a wrong caller in. It is over names alone (READ, `src/vfs/authority.py:653-678`). A user `bob` and a service `bob` share it (EXECUTED), and the rule of exactly one person refuses the service. A service `desk` that attests `ann`, and `ann`'s own token through the client `desk`, share it too (EXECUTED). Both are the same person through the same program, and the call runs as the stored authority, so nothing is widened by the state. It differs for a caller that is lawfully the same where the client's id changed between the two requests, as one that registers anew does; that call is refused, and the job waits. Over stdio the authority is fixed. An older revision is bound in the same way.
5. **A form whose answer can never fit.** Yes. A model or a field declared strict gives a flat schema for a `date`, an `Enum` or a set, and refuses every value JSON can carry (EXECUTED). M2.
6. **Markdown in the message.** Yes. A line of the new text that has the shape of a link definition was drawn as an empty bullet, and an image was drawn as an image (EXECUTED). A line of an approved change can so be hidden by whoever wrote the text, which is the agent. M3.

## Decisions, one line each

- 1, who is asked: holds, on the plan's choices 8 and 9 and the SDK's own rule for a bare declaration (READ, `mcp/server/mcpserver/resolve.py:673-684`).
- 2, the text shown: does not hold for a client that draws Markdown (M3). Leaving out `details` and every id holds.
- 3, the form: holds for what it accepts; M2 for what can never fit, L5 for an integer with an `enum`.
- 4, the state: holds (READ, `mcp/server/request_state.py:327-520`; EXECUTED, the saved probe run again). It gains a count by M2.
- 5, `state_keys=`: holds. The words of the SDK's errors give places and lengths alone (READ).
- 6, a state never makes the call anew: the rule holds and is the right one. M1 and H1 are in two of its rows.
- 7, the look: holds; one statement, no claim.
- 8, the call's own type and bounds: L1, L3 and L4.
- 9, one place that asks: holds.
- 10, the answer is the person's own: holds, on ruling 36 and part 5's decision 3.
- 11, what is not shown: holds; M3 adds a sentence.

## Acceptance criteria, countable as written

- `tests/mcp/test_asking.py`: countable. Each names a count of questions, versions, statements or replies. No test covers a call that stops again beside a part that failed (H1), a job that moves between the look and the resume (M1), or an answer that never fits (M2).
- `tests/mcp/test_question_forms.py`: countable; ten forms and seven that are none.
- `tests/base/test_looking_at_a_job.py`: countable, by the row's revision and one statement.
- `tests/mcp/test_serve.py`: countable.
- None reads a clock, and each would fail before its code.

## The diagram and the scope

- The diagram: none. The template for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end.
- Dependencies: parts 2 to 5, specified and not built, and named so with the decisions used. The quoted places say what is claimed. The crossings with parts 8 and 9 are given to whichever lands second.

## Scale and the production posture

- An answer is 6 statements, 9,000 a day and 225,000 at the ceiling: the arithmetic holds. A dismissal is one.
- No statement grows with a batch. The arguments sent twice are bounded by the cap on a request body, the message by part 4's 64 KiB, and a result is read in pages.
- No lock is taken, nothing is held between the two calls, and no read waits.

## Constitution and CLAUDE.md checks

- No sixth primitive: the state names a kernel record, and nothing new is stored.
- No numpy, no scale cap, no clock in a test, no cipher written here. Imports stand at the top, with the guard the module beside it uses.
- The public surface gains one keyword and one field. Both are named and checked.

## Premortem

1. An agent edits files on two mounts, one is away, and the reply speaks of that one alone. The agent repeats that one, and the approved change is never made or missed. H1.
2. An agent hides a line of its change in a client that draws Markdown, and the user approves what was not seen. M3.
3. A process dies while it carries an answer, and the agent's new calls read "send it again shortly" for a week. L2.

## Findings, most severe first

**H1. A question that a call has just stopped on is hidden when a part of the batch failed for a while** ([decision 6](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#6-a-call-that-carries-a-state-never-makes-the-call-anew), "What `resume` answered"). The rule looks at the facts alone. Take a `write` over `/a` and `/b` with two policies, while the storage of `/b` is away. The user answers the first question. The call stops on the second, by part 5's decision 12, and its answer holds `vfs.interrupted` and the retryable `vfs.unavailable` of `/b` (READ, part 4, decision 6, step 4; part 5, decision 9, row 3). Every fatal fact but the first is retryable, so the job and that fact are taken out and nobody is asked. The same happens with one policy when `/b` goes away between the stop and the resume, since the step then has another digest and is asked about anew. Consequence if built: the whole reply is `write errors: ERROR /b/x.md: Unavailable ... Retry shortly` (EXECUTED, on an answer of that one fact). It does not say that `/a` was not written. An agent that repeats `/b` alone, as the reply invites, makes another call, and `/a` is silently never changed. The reason given for the rule, that the same question would be put again, is not true here: the question is new. Fix text, for the first bullet:

> - **Where the job still waits on the question the state names, and every fatal fact but `vfs.interrupted` has `retryable` true**, and there is one, the job and the fact `vfs.interrupted` are left out of the reply, and `ask` is false. The agent reads that a storage was away and may call again. Part 5 made no part of the call and kept the job, so the call joins it and the user is asked. Asking at once would put the same question before the user while the storage is still away. A job that waits on another question has stopped again. It is asked about by the next bullet, whatever else its answer holds, since a reply without it would not say that the other paths were not changed.

And a test: `test_a_new_question_is_asked_though_a_mount_is_away`: a batch over two mounts, the second away; two policies that ask in turn, and one policy with the mount lost between the stop and the answer; in each the second question is shown, and a client that cannot be asked by then reads both paths' facts. Mutant: the test of the question's id is left out.

**M1. `None` handed to `resume` can reach a policy as an answer** ([decision 6](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#6-a-call-that-carries-a-state-never-makes-the-call-anew), the row of a running job). The state is read twice, by the look and by `resume`. When the holder stops again between them, `resume` finds an `interrupted` job, and `None` is then a given answer (READ, part 5, decisions 5 to 7). Without `interrupt=` it is offered to any question the job now waits on; with it, only to the same one put back. A lenient type takes it (EXECUTED), so an answer nobody gave would be recorded as the person's. An `Approval` refuses it, and the user then reads that an answer they did not give does not fit. Closes with this text for the third cell of the row:

> `fs._carry_on_job(job_id, authority=person)`, a private method beside `_look_at_job`. It takes no answer. It is part 5's decision 5 for a job that is `running` and for no other: inside the lease `vfs.unavailable`, and once the lease is over the second claim, which uses the answer the job already holds. When it reads any other state, it answers what `look_at_job` answers for that state and claims nothing. So no value stands in for an answer, and none can reach a policy.

And a test: `test_a_job_that_stops_again_between_the_look_and_the_claim_is_offered_no_answer`: the policy asks for a type that takes `None`; the row's recorded answers are the same, and the present question is asked.

**M2. A question whose type is strict is asked again without an end** ([decision 3](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#3-form_of-turns-a-flat-question-into-a-form-and-gives-none-for-any-other)). `form_of` reads the JSON Schema, which does not show strictness, and part 2's `check` reads the answer in pydantic's Python mode. For a strict `date`, a strict model with an `Enum`, and a strict set, the form is given and every value a client can send is refused, as `Input should be a valid date` (EXECUTED). The user is told each time that a right answer is wrong. The SDK's client gives up after 10 rounds with an exception at the agent (READ, `mcp/client/_input_required.py:23`, `:86-87`), and not with the complete refusal. A client that answers by itself, or sends no response, goes round in the same way. Nothing in the schema can close this, so a count must. Closes with this text, in decision 4 and under "What `resume` answered":

> The plain text is `vfs.ask.1 <job id> <interrupt id> <round>`. `round` is how many times this question has been put in this exchange, from 1, and it begins at 1 again for another question. After `ASK_ROUNDS`, 3, the same question is not put again: `ask` is false, and the reply is the complete refusal with the reason the last answer did not fit. The job waits, and the host may answer it from its own code. The number is under the 10 rounds after which the SDK's client raises. Reason: a type may refuse every value JSON can carry, as a strict `date` does, and its schema does not show it.

And a test: `test_a_question_no_answer_fits_is_put_three_times`: a strict model with a `date`; three questions, then an error that begins "Not approved"; one job waits.

**M3. A client that draws the message as Markdown can hide a line of the change** ([decision 2](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#2-the-question-shown-is-the-interrupts-own-text)). "Not checked" says that a changed line may be shown as a list. It can be worse. A preview was put through a CommonMark reader. The line `+ [30 days]: http://x.example` was drawn as an empty bullet with its text gone, and `+ ![](http://x.example/a.png)` was drawn as an image to be fetched (EXECUTED). The text is the agent's, and the agent is the party that must not decide (The problem, 2). So the plan's promise, that what was shown is what is carried out, fails in such a client. With four more spaces before each line of the preview, the whole of it was drawn as a literal block, each sign and character in place (EXECUTED). In a client that draws plain text it is only an indent. Closes with this text in place of the sentence on `message`:

> Its `message` is made of two parts with a blank line between. The first is `str` of the interrupt without its preview. The second is `str(interrupt.preview)` with four spaces before each line that is not blank. A reader of Markdown draws lines so indented as they stand, and a reader of plain text shows an indent. Without them a line of the new text in the shape of a link definition is not drawn at all, so the writer of a change could hide a part of it. The message of a policy is its author's own, and is sent as part 2 escapes it: one that quotes a file's text in it takes that on itself, and the how-to says so.

`test_a_stopped_edit_is_shown_and_the_same_call_finishes` then compares the message with that text, and gains a changed line of that shape. The example under "The outcome wanted" gains the indent, and the line of "Not checked" on Markdown goes.

**L1. `as_served` gives a line the verb of the step inside it** ([decision 8](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#8-the-answer-goes-to-the-reply-as-the-calls-own-type-and-under-the-calls-own-bounds)). `run_of(refused("write", ...))` has the verbs `("write",)`, and `run_of` of a bare outcome has none, where a line's answer has `("cli",)` (EXECUTED). The structured reply sends that field. Fix text: "**`as_served(op, answer)`** gives an answer as the type the tool answers with, and `carried` puts every answer it returns through it. One that is an instance of `ANSWERS[op]` and names `op` as its verb is returned as it is. Any other becomes `refused(op, *answer.errors)`, with its job kept by `with_job`, for a verb, for `exec` and for `cli` alike. `run_of` is not used, since it keeps the verb of the step a line stopped at."

**L2. A call made anew after a process died in a resume is refused until the job lapses** ([decision 6](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#6-a-call-that-carries-a-state-never-makes-the-call-anew)). A client that loses its connection hands its agent an error, and the agent's next call has no state. It meets a `running` row, which refuses it whether or not the lease is over, for the lease and the job's lifetime (READ, part 3, decisions 7 and 10; part 4, decision 8). Only a request with the old state, or the host, ends that. Fix text, after the reason of the running row, and for the how-to's section on several processes: "Only the client's own retry, with its state, does this. A call made anew with no state reads `vfs.unavailable` for as long as the job is kept, since it names no job and answers nothing. A host ends such a job from its own code, once its lease of 300 seconds is over, by `fs.resume(job.id, Cancel("its process ended"), authority=...)` for a job of `fs.jobs(state="running")`. The same call is then a new job and is asked about."

**L3. The terminal image has no place between `run` and `reply`** ([decision 8](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#8-the-answer-goes-to-the-reply-as-the-calls-own-type-and-under-the-calls-own-bounds)). `call_cli` hands the captured row to `to_call_tool_result` in one function (READ, `src/vfs/mcp/line_tool.py`), and `ServedCall.reply` takes the answer alone. Fix text: "`LineCall` is made for one request and is not frozen. `run` keeps the captured row in its private field `_terminal_row` and puts the wire's `stdout` on the answer it returns, and `reply` passes that row on. A `LineCall` whose `run` was not awaited passes none."

**L4. A stored result sent again has no image** ([decision 6](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#6-a-call-that-carries-a-state-never-makes-the-call-anew), the row of a finished job). Nothing is captured when the answer is read from the row. Fix text: "A stored result of a line is answered with its text, and an image it showed the first time is not sent again. The agent may run the `cat` once more."

**L5. An integer with an `enum` is a form by the text and none by the probe** ([decision 3](../part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md#3-form_of-turns-a-flat-question-into-a-form-and-gives-none-for-any-other)). The list of fields names `enum` for a string alone, and a later sentence leaves out "a rule the form cannot say". A builder may so drop the list of `Literal[1, 2]` and show a free number. The probe gives no form. Fix text, after the list: "An `enum` or a `const` with a value that is no string makes the question no form. It is not a rule to leave out, since the user would not see what may be chosen."

## Checked and found clean

- What the code does today: the cited lines of `serve.py`, `url.py`, `authority.py` and of the SDK that were read say what is claimed (READ). No name of elicitation is in `src/vfs`.
- The sealed state: the saved probe gave the same answers again (EXECUTED), among them the renewed token, the borrowed state and the week that had passed.
- A state sent on an older revision is bound to the same caller. The answer is carried out, and a job that still waits is the complete refusal, since that client cannot be asked.
- A state outlives its job or not without harm: a lapsed job is a conflict that names no path, and a state that has expired is refused while the job waits.
- The words of the lapsed row are told from a missing path by the absence of a job, and every answer after part 5's table holds one (READ, part 5, decision 9).
- The decline of a question that is no approval ends the job, as the plan rules.
- Buildable as written but for M1's `interrupt=`, L1's caller of `as_served`, and L3.
- Note: the owner key also leaves out how an authority was proved. An attested member and the same person's own token through a client of that service's name share it. The job runs as the authority it was stored with, so this is part 3's rule on scopes and no new one.
- Note: `retryable` is a field a producer sets, and `classified(ErrorKind.unavailable)` leaves it false (EXECUTED). The rule of H1 and part 5's rest on that field, so a storage that does not set it ends the job with its failure.

## Disposition

Awaits the answers.

## Verdict

Not yet: H1, a new question hidden behind a mount that is away, and M1 to M3, a `None` that may stand as an answer, a question asked without an end, and a line of the change that a client can hide. On the draft `02d3d5b7390f` over `0b0dbfda`.
