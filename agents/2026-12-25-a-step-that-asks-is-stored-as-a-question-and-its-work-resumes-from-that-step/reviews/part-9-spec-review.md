# Spec review: a tool and a connected server ask from inside a run

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 9](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md) whole, as an uncommitted draft over `0b0dbfda`, SHA-256 beginning `2f8f4c14f6ed`, with [the plan](../plan.md) whole, [part 5](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md) and [part 4](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) at every decision, [part 2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) and [part 3](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) at the decisions part 9 quotes, decisions 38 and 41 of the job source, rulings 61 to 69, and the tree at the lines cited. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes and every step was reached inside it. The four saved outputs were read. Two probes were run again and gave their saved output: bodies and rounds. Three throwaway probes were run: a server that goes on with a default when no form is declared, and a tool that acts and then answers `-32602`; a capability declared for one call and not for the next on one connection; and the digest of decision 4 over reads with narrowed columns, a graph and a list of grants. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **The digest of what was read, beneath a line or a tool.** It holds. The place is joined by part 4, the interrupt's id is over the place and both digests (part 5, decision 4), and the digest needs nothing stored beside it, so the recorded and the given answers are found the same way at any depth (INFERRED from part 5, decisions 4 and 8). A narrowed read still carries its vid, and a changed grant and a changed graph each move the digest (EXECUTED). Three things are missing: what `ask` does where a stand-in or a call that is not the run's stands around it (L1), what reads never settle (L5), and a claim about `search` that is not true (L6).
2. **The set of started tools.** The rule is right in all three cases. A tool that asks stands in the stack and is not counted; one ended inside a line of the outer tool is counted; a sibling is counted. Two moments are not stated: a plain tool must be added on the loop, and a tool a policy ran must not be added (L2).
3. **Work outside vfs done twice.** Yes, in three cases beside the limit of decision 11. A server that answers `-32602` after it has acted is made to act again, with nobody asked (M1, EXECUTED). A person is told to make a call again that a lost resume may already have carried out (M2). A nested server call sends every earlier round again, and a body may skip its question for a reason vfs did not see change (L5).
4. **The claim before each round.** It agrees with part 5. A claim taken with no answer passes `None`; a later stop writes the old answers and the used one (part 5, decision 12); an answer that does not fit then goes the road of decision 7's put-back, with `answers=None`; a run that dies is in doubt, since the kind is not `call` (READ). That a finished job then names nobody is stated.
5. **Starting again after `-32602`.** Not safe as written, since the code alone does not say that the state was refused (M1). The claim row tells the truth about what was sent where a round was sent. Where a later round was not sent, the row would stay in doubt (L3).
6. **The two checks of the fingerprint.** Not on every road. On a second claim they stand in front of the answer in doubt (M2). For a connected server they read a list that may be old, and a tool the server no longer lists ends the job (M3). For a job of the kind `call` on a first claim with a registered tool they hold.

## Decisions, one line each

- 1, `interrupt` on both contexts: holds, on rulings 65, 66 and 69.
- 2, `ask`: holds in its order; L1 for which run it reads.
- 3, the signal and the look: holds (EXECUTED, bodies run again: 13 of 13).
- 4, the place and the digests: holds. The departure from `answer_holds` is named. L5 and L6.
- 5, no question after a change or a started tool: holds; L2.
- 6, nobody to ask: holds for a tool, on ruling 7. For a server it meets H1.
- 7, `approval=True`: holds; asked after the policies, as the plan rules.
- 8, `version=`: holds, on ruling 63 and the plan.
- 9, the fingerprint: does not hold on two roads (M2, M3).
- 10, `RunningTool`: holds; L4 for a connected server's saved part.
- 11, the claim: holds; its limit is stated too narrowly (L5).
- 12, declaring forms: does not hold (H1). The way of declaring on the new revision alone holds (EXECUTED).
- 13, the server's name and the form: holds.
- 14, the rounds: holds; L3.
- 15, one more start: does not hold as written (M1).
- 16, no stop after a result: holds.
- 17, reading arguments: holds.
- 18, admission inside a `Run` and the journal: holds, and names the part that lands second.

## Acceptance criteria, countable as written

- `tests/base/test_tools_that_ask.py`, `test_tool_approval.py`, `tests/jobs/test_tool_job.py` and the two tests of `test_schemas.py`: countable. Each names starts, rows, writes or claims, and each would fail before its code, since no name of it is in the tree.
- `tests/mcp_servers/test_asking.py`: countable. It lacks a caller who cannot be asked (H1), a `-32602` that is not about the state (M1), and a server whose list changed since it was walked (M3).
- `test_another_tool_of_that_name_does_not_take_the_answer`: countable; it lacks the second claim (M2).
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end. It is wide, two askers over one function, and the second is the first one's test at depth. No cut is proposed.
- Dependencies: parts 2 to 5, unbuilt and named so, each by decision. The quoted decisions say what is relied on (READ). The crossings with parts 6, 7 and 8 name who carries them.

## Scale and the production posture

- An `exec` of a tool that asks nothing adds no statement. A context call adds one hash over rows already in memory, and 32 bytes a tool stand, whatever the batch.
- A stop is 3 statements, a resume 5, and a server's `exec` one claim row before and one update after, at 1,500 stops a day and 37,500 at the ceiling. No statement grows with a batch.
- The body's reads are made *k* + 1 − *i* times, which is named and rides on a person's acts.
- No lock is held past a commit and no read waits. Nothing differs between the engines.

## Constitution and AGENTS.md checks

The part composes the namespace's verbs and a record of the kernel, and adds no sixth primitive. No numpy, no designed cap, no assertion that validates, no clock in a test, no document named in a docstring. The new rung of `vfs.jobs.tool_job` fits between `vfs.mounts` and `vfs.tool_context` (READ, `tests/lint/test_code_shape.py:101-102`).

## Premortem

1. After the upgrade a nightly job that runs as the system starts to fail on a connected tool that worked the day before. H1.
2. A person answers, and a server sends the mail twice. M1.
3. An answer given the next morning ends its job because the server's list had changed overnight, though the page says that the job waits. M3.

## Findings, most severe first

**H1. Every call is told to a server as one that can be asked, so calls that succeed today will fail** ([decision 12](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md#a-connected-server-that-asks)). `declare_forms` declares the capability for the whole connection, and the connection is shared by all callers. A server may read it and choose: ask where it can, and go on with a default where it cannot. One such server gave its result to the client vfs connects today, and a question to the same client once forms were declared (EXECUTED). Decision 2 then ends the call of the system, of a service, of any session until part 6 and of any line until part 8, and of any tool that has already changed a file. So a pipeline's call that works today fails, and the outcome wanted, that a tool that asks nothing answers as it does today, is not met. On the revision of 2026-07-28 the capabilities travel in each request's `_meta` (READ, `mcp/client/session.py:159-166`), so the choice can be made for each call. Six calls sent at once on one connection, with the stamp of the session wrapped, were each seen with the capability that was meant for them (EXECUTED).

Consequence if built: a release that breaks unattended calls of every server that adapts, with no setting that puts them back. Fix text, to replace the first paragraph of decision 12, whose title becomes "A server is told that vfs carries form questions only for a call that can be stopped, and only on the revision of 2026-07-28":

> The capability is declared for each call and not for the connection. `ServerOwner.call_tool` gains `asks: bool`, and `_run_call_cmd` sends the capability `elicitation: {"form": {}}` in the request's `_meta` when it is true and the client has a `discover_result`. `answer_mcp_exec` works it out before each round: true when `may_stop` gives no fact, which is when the caller names a person, the call is made through no session until part 6, and no running thing around it refuses. In every other call the server is told what it is told today, so it goes on by its own default or refuses, as it does now. The SDK's stamp writes the same capabilities into every request, so `open_mcp_client` wraps `session._stamp`, which is private, and the wrapper reads a context variable that `_run_call_cmd` sets. A server that asks although nothing was declared is answered by decision 2's fact.

It needs a test: `test_a_server_is_told_of_forms_only_where_the_call_can_be_stopped`: a server that asks when it may and otherwise answers with a default; a named caller gets a job; the system, a service and a tool that has written a file each get the default, with 0 rows of jobs; two calls at once on one connection are each told their own.

**M1. The code `-32602` does not say that the state was refused, so a server that has acted is made to act again** ([decision 15](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md#a-connected-server-that-asks)). The text says "It is safe by the protocol". In the SDK's own server an `MCPError` raised inside a tool is sent as it is (READ, `mcp/server/mcpserver/server.py:443`). A tool that did its work in the second round and then raised `-32602` was sent the first round again by the loop of decision 15, and its question was answered from the recorded answer. It did its work twice, and nobody was asked (EXECUTED). The SDK marks the refusal of a state: its error's `data` is `{"reason": "invalid_request_state"}` (READ, `mcp/server/request_state.py:259-268`). Closes with this text, and with a row in `test_a_refused_state_starts_from_the_first_round_once` for a tool that acts and then answers `-32602` with no such data, which gets 2 rounds in all and acts once:

> A round that carried a state and was answered by the JSON-RPC error `-32602` whose `data` is an object with `reason` equal to `invalid_request_state` is followed by a first round without answers and without state. `state_refused` is set from both. The SDK's server gives that data when it refuses a state, before the tool runs. Any other `-32602` is the call's answer, `vfs.invalid` as today, since a tool may raise that code after it has acted.

The entry under "Not checked" about other servers then reads: "A server that refuses an old state without that data ends the job with `vfs.invalid`, and the agent calls again." Choice 4 gains the same sentence.

**M2. On a second claim the check of the fingerprint hides that the call may have been carried out** ([decision 9](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md#the-job-of-a-tool)). A second claim of a job of the kind `call` makes the `exec` again, and `_admit` ends it in doubt (part 5, decisions 8 and 11). The check of decision 9 stands before `_admit`, and its row is the first of the table of ends. So after a resume that died in the body, and a deploy with another version, the answer is `vfs.conflict`, "make the call again", and the job is left `running` (INFERRED from the two texts). The first run may have published already. The person is told to do it twice. The sentence "the job still waits" is false there too. Closes with this text in decision 9, and a row in `test_another_tool_of_that_name_does_not_take_the_answer` for a job whose lease has ended:

> Neither check is made on a second claim. An `exec` takes no key, so part 5 ends it in doubt whatever tool is here now. For a job with a fingerprint `resume` therefore claims, finishes the job in doubt and makes no call, as it does for a kind that is not `call`. A tool that is another, or is not here, does not hide that the first run may have carried the call out.

**M3. For a connected server the check reads a list that may be old, and a tool the server no longer lists ends the job** ([decision 9](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md#the-job-of-a-tool)). `answer_mcp_exec` takes its entry from the snapshot held when the call began. The walk that renews it, `ensure_fresh_snapshot`, comes after admission (READ, `src/vfs/mcp_servers/call.py:186`, `:285-323`), and the send then compares the two digests and refuses with `vfs.conflict` (READ, `src/vfs/mcp_servers/owner.py:486-496`). A resume the next morning in the same process finds yesterday's list. The check passes, the answer is used and the claim is taken, by `_admit` for a job of the kind `call` and by `ask` for one of the kind `tool`. The send is then refused and the job is finished. Decision 9 promises that nothing is claimed and that the job waits. And a server that is connected but no longer lists the tool answers `vfs.not_found` with no claim, which part 5's table claims and finishes, although "a deploy that takes a tool away for an hour loses no approval". Closes with this text in decision 9, and two rows of the test for a connected server, one with a list that changed since it was walked and one with the tool gone, each with the row's revision the same:

> For a connected server, inside the `exec` a first claim was made for, `ensure_fresh_snapshot` is awaited before the entry is looked up and before the `exec` is admitted, and the entry is taken from the snapshot it leaves. A walk that fails is answered as today, with `Run.other` set, so nothing is claimed. A server that is connected and does not list the tool sets `Run.other` to the `vfs.unsupported` of a tool that is not here.

**L1. `ask` does not say which `Run` it reads, and a stand-in has no place** (decision 2). An approved script that starts a tool that asks has a `CannotStop` around the tool until part 8, and that value has no `place()` (part 4, decision 12). Step 2 comes before step 3 and needs the place. Fix text, at the head of step 2: "The `Run` is the one part 5's decision 8 says the step is about: none where a `CannotStop` stands among the things, where the call was made while a policy is asked or inside `within`, or where the outermost running thing was started beneath a call that is not the run's own. With none, no place is worked out here, and `store_stop` is handed no run."

**L2. When a started tool is added is not exact for a plain one, and a policy's tool would be counted** (decision 5). A plain tool is asked in its own thread, where the look and a stop may cross (part 4, decision 6). Fix text, after "Each is added just before its body starts or its call is sent": "It is added on the loop. A plain tool is added before it waits for its place, so a question asked beside it can never miss it. A tool or a server call that a policy starts while it is asked is not added, as part 4 does not tell a thing of a policy's own calls."

**L3. A later round has no rule for the claim row** (decision 14). `call_tool` commits the claim on every send (READ, `src/vfs/mcp_servers/owner.py:502-504`), a second commit under one call id is a `ClaimConflictError` (READ, `src/vfs/kernel_store/claims.py:67-68`), and a refusal before the send says `settled=False`, so the row would stay in doubt for a call whose every sent round was answered. Fix text: "The function handed to `call_tool` as `commit_claim` commits once in an `exec` and answers `None` after that. A later round that `call_tool` answers as not sent, by `CallOutcome.unsent` or before the request entered the session, settles the row with that outcome's status and kind, since every round that was sent has been answered. A round whose reply was lost leaves it unsettled, as today. A question that ends with a fact and no job settles it with status 126 and that fact's kind."

**L4. `KINDS["tool"]` is said to make a `RunningTool`, and a connected server's job needs a `RunningConnected`** (decision 10). Fix text: "Where the head's `rounds` is `null` it makes a `RunningTool`, and otherwise a `RunningConnected` that holds the round, its questions and its state. `answer_mcp_exec` takes `run.thing` as `answer_bin_exec` does. A `RunningConnected` can only be stopped after a round, so its `rounds` is never `null`."

**L5. Three limits are not said** (decisions 4, 11 and 14). Fix text, for "The honest limits" of decision 5, and for the guide: "**A question is asked again for as long as what was read before it differs from run to run.** A line that prints the time, or a read that is started beside the question and may end before or after it, gives another digest each time. A tool awaits its reads and then asks. **A server's call made by a tool or a line starts from its first round at every resume**, so a server that acts before its last question acts again." In decision 11 "whose reads have changed so that it no longer asks" becomes "that no longer asks, because its reads or anything else it looks at have changed".

**L6. An index pass can ask a person again** (decision 4). The text says that it does not, since a search's score is left out. A pass can change which files a `search` returns within its limit, and each row is digested. `search` was not among the 12 reads of the probe (READ, its table `READS`). Fix text: "A search's score is in none of it. An index pass that only moves scores does not ask a person again; one that changes which files the search returns does."

## Checked and found clean

- The citations of the tree: `src/vfs/catalogue.py:380`, `:510-522`, `:846-856`, `:890-907`; `src/vfs/tool_context.py:2162`, `:2184`; `src/vfs/mcp_servers/call.py:163`, `:285`, `:380-388`; `src/vfs/mcp_servers/owner.py:961`, `:985-1070`, `:1016-1023`, `:1236-1253`; `src/vfs/mcp_servers/transport.py:501`; and the two tests of `tests/mcp_servers/test_call.py`, `:593` and `:1421`. Each is as stated (READ).
- The SDK is 2.3.0 and the package pins `mcp>=2.3,<2.4` (READ, `pyproject.toml:75`). Its state lives 600 seconds, and an old one, one of a server started again and one with other arguments are refused before the tool runs (EXECUTED).
- A read with narrowed columns still gives each row its vid, for `read`, `stat`, `ls` and `grep`; a graph and a list of grants are digested by their payload, and both moved when their content did (EXECUTED).
- A job of the kind `call` that becomes a `tool` and is joined by the same later call: agrees with part 3's decision 11 and the plan.
- Two questions of one round, the second a new stop: the used answer is written with the old ones, and the stored round stays the same.
- The entries under "Choices to confirm" name both sides, and each takes the additive one. Choice 4 is narrowed by M1.
- The guide's three rules, its step 9 and its section on the system authority are as the text says, and the changes to each are named.

## Disposition

2026-12-25, after round 1. Two probes were added: [told](../probes/part-9/who_is_told_of_forms_and_what_a_refused_state_says.py) and [list](../probes/part-9/what_a_resume_finds_of_a_servers_list.py).

- **H1**: taken in decision 12, which is written anew under the title asked for, and in The outcome wanted, Cost, Tests, Scope, the docs and Choices to confirm, entry 7. The capability is declared for each call, by `asks`, which `may_ask` works out before each round. Six calls at once on one connection were each told their own, and nothing was told on the older revision (EXECUTED, told). One departure: the stamp is wrapped by the owner just after it opens a client, and not inside `open_mcp_client`, because the tests of this folder replace that function and would never see the wrapper (READ, `tests/mcp_servers/test_call.py:67-97`).
- **M1**: taken in decision 15, choice 4, Not checked and the test, with the text given. The fault and its cure were both seen: 2 acts by the code alone, 1 by the code and its data (EXECUTED, told).
- **M2**: taken in decision 9 with the text given, in Scope and the docs, and in a test of its own, `test_a_second_claim_is_in_doubt_whatever_tool_is_here`, in place of a row of the other test.
- **M3**: taken in decision 9, Cost and two tests, with one departure. `ensure_fresh_snapshot` alone does not close it: on a lost connection it answers `ok`, sends nothing and leaves the old list, and the send then finds the new one after the claim (EXECUTED, list). So it gains `reconnect=True`, which makes the connection again first. The list is read only once the caller's rung is known to reach `exec`. What goes wrong between this look and the send still ends the job, and the text says so.
- **L1**: taken in decision 2, step 2, with a test. `run_thing` keeps the id of the call that set a thing, so that the last case can be told.
- **L2**: taken in decision 5, with two rows of its test.
- **L3**: taken in decision 14, with a test. `CallOutcome` gains `sent`, because its fields do not tell a call that was not sent from one whose reply was lost (READ, `src/vfs/mcp_servers/owner.py:1353-1355`).
- **L4**: taken in decision 10.
- **L5**: taken in decisions 5 and 11, in decision 15 and in the docs.
- **L6**: taken in decision 4, with a row of `test_the_digest_of_what_was_read`.

## Round 2

Dated 2026-12-25, the last round. By a fresh reader that did not write the spec. The amended text was read whole from the working tree, SHA-256 beginning `b7a06fd14858`, against round 1 and its Disposition, with the plan, part 4 and the present text of part 5 at the decisions relied on, part 3 at its decision 7 and part 8 at its decisions 7 and 8. Part 5 was amended after round 1 was held. The tree under `src/` is that of `0b0dbfda`. The two new probes, told and list, were run again and each gave its saved output, line for line (EXECUTED). One throwaway probe printed which kinds of refusal pass by themselves. The box was 45 minutes and every step was reached inside it. The labels are those of the first paragraph.

**The round-1 findings.**

- **H1: closed.** The capability is worked out for each round by the same facts that decide a stop. Six calls at once on one connection were each told their own, and the older revision was told nothing (EXECUTED, told). The wrapper copies the shared capabilities and does not change them.
- **M1: closed.** Both the code and the data are read, and a tool that acted acted once (EXECUTED, told).
- **M2: closed.** No check is made on a second claim, and part 5's decision 11 gives the same end (READ).
- **M3: closed** for the list. The refusals that come before the list are L7.
- **L1 to L6: closed**, each with the text asked for or a stated departure.

**The departures, judged.**

- **`carry_forms` is called by the owner and not inside `open_mcp_client`: sound.** Every client the owner opens passes one place (READ, `src/vfs/mcp_servers/owner.py:841-846`), and a test that replaces the opener still sees the wrapper.
- **`reconnect=True`: sound.** With it a changed tool and one that is gone were seen on a live and on a lost connection, with 1 list and no call (EXECUTED, list). Inside the wait after a failed connection it answers at once that there is none (READ, `:642-649`), so the job waits.
- **`CallOutcome.sent`: sound.** `settled=False` stands today for a call that was not sent and for one whose reply was lost (READ, `:1353-1385`).
- **A test of its own for the second claim: sound.**

**The six questions, on the amended text.**

1. The digest holds at any depth, and part 5's run finds both kinds of answer by it.
2. The set is right in the three cases, now with the moment at which each is added.
3. There is one more case, H3, and it comes from what part 5 now says of a store that fails.
4. The claim before each round agrees with part 5, but for the same case.
5. Starting again is safe now, and the claim row tells the truth: every round that was sent has been answered before a later one settles the row.
6. The checks leave the job waiting on every road. But its waiting then blocks the call the words ask for, H2.

**H2 (new, High, missed by round 1). A tool that changed can never be run by the same call, because that call joins the job that was refused** ([decisions 9 and 10](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md#the-job-of-a-tool)). The refusal says `make the call again` and leaves the job waiting. The join is over the owner, the session, the kind of join and the `call_digest` of the `exec`, and the fingerprint is in none of them (part 9, decision 10; the plan, The join). `store_job` answers `joined` with the job as it was stored and writes nothing (READ, part 3, decision 7). So the call made again gets the old job, with the old fingerprint and the old question. Its answer is refused with the same conflict, and so on until the job lapses after 7 days or somebody cancels it. Part 8 saw this for its own fingerprint: "The words name the cancel because the same line made again would join this very job" (READ, decision 7).

Consequence if built: each deploy that edits a docstring or raises `version=` locks every waiting call of that tool for its caller. A person is asked again and again, and no yes has any effect. An agent over MCP cannot cancel. Fix text, to replace the row `inputs_digest()` of decision 10 and to follow the table of what differs in decision 9:

> **The fingerprint is part of what makes two calls one.** The work of the join is `digest(["vfs.tool.join.1", call_digest, fingerprint])`, for a job of the kind `tool` and for one of the kind `call` that has a fingerprint. One function of `stopping.py`, `exec_work(call_digest, fingerprint)`, makes it, for `stop_call` and for `inputs_digest()` of both running things. With no fingerprint the work is `call_digest`, as part 4 has it. So the call made again after a change stores a job of its own, with the tool as it is now. The old job waits beside it for a process that still holds the old tool, and lapses if there is none.

In decision 10 "So the digest is that of the `exec` when it is itself asked about" stays true, since both take the fingerprint. "Earlier decisions this reverses" gains: "**The plan's join**, for a tool: the work is over the `call_digest` and the fingerprint." Tests, in `tests/base/test_tool_approval.py`: `test_a_call_made_again_after_the_tool_changed_is_a_job_of_its_own`: a changed manual and a changed version, for a job of the kind `tool` and one of the kind `call`. The resume is refused, the same call then gives another id and 2 rows, its answer runs the body once, and the old job takes its answer from a file system that holds the old tool. The same call with nothing changed joins. Mutant: `call_digest` alone. `test_a_server_whose_list_changed_does_not_take_the_answer` gains the same second call.

**H3 (new, High, made by the present text of part 5). When the store fails at the claim, the body goes on with the answer and no claim** ([decisions 2, 11 and 14](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md#2-a-question-returns-its-answer-or-ends-the-tool)). Step 2 says that `run.claim()` is awaited "and the value is returned. A lost claim has set `stopped`, so the signal is raised." Part 5's decision 6 now has a third outcome: "When the store itself fails, `claim()` answers the store's own fact and sets neither `held` nor `lost`". Then `stopped` is not set, no signal is raised, and by the text the value is returned. Decision 14 awaits the claim before a round in the same way and reads no answer from it (READ).

Consequence if built: with the store away for that moment, `approval=True` starts its body, or a tool sends its mail, or a server gets its round, while the job still waits. The next yes does it a second time. This is not the limit decision 11 states. Fix text, to replace "A lost claim sets `stopped`. The body then gets the signal, and its output is dropped." in decision 11:

> **Anything but `None` from `claim()` ends the work there.** `claim_or_stop(fs, run)` in `tool_job.py` awaits `run.claim()`. When that answers an outcome, a lost claim or a store that failed, it sets `stopped` of the outermost running thing to it where it is not set yet, and raises the signal. `ask` and the rounds of a server use it and never `run.claim()` alone. So no value is returned, no body starts and no round is sent without the claim, and the output is dropped. After a store that failed, nothing is claimed and nothing recorded, and part 5's fourth row leaves the job waiting for the same answer.

In step 2 of decision 2, "`run.claim()` is awaited, and the value is returned. A lost claim has set `stopped`, so the signal is raised." becomes "the claim is taken by `claim_or_stop` of decision 11, and only then is the value returned." In decision 14, "`run.claim()` is awaited before any round is sent" becomes "the claim is taken by `claim_or_stop` before any round is sent, and before the row of `vfs_call_claims` is committed". The signal it raises there is caught by `answer_mcp_exec`, which answers what stopped it. Test, in `tests/base/test_tools_that_ask.py`: `test_a_store_that_fails_at_the_claim_starts_nothing`: `claim_job` raises `KernelStoreUnavailable` once, for `ctx.interrupt`, for `approval=True` and for a server's round. The lines after the question run 0 times, 0 bodies start and 0 rounds are sent, the row's revision is the same, and the same answer given again does each once. Mutant: `run.claim()` awaited and its answer not read.

**L7 (new, Low). A server that acts as its caller loses the approval when the caller's sign-in has ended** ([decision 9](../part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md#the-job-of-a-tool)). The amendment sets `Run.other` for a walk that fails. `servers.open` and `owner.ask` come before the walk, and a caller with no credential is `vfs.permission_denied` there (READ, `src/vfs/mcp_servers/pool.py:498-499`). That kind is not one that may pass (EXECUTED), so part 5's seventh row claims and finishes the job. A sign-in that ended overnight is the common case. Fix text, after "A walk that fails is answered as today, with `Run.other` set to that answer.": "So is a refusal of `servers.open` or of `owner.ask`, since the caller may sign in again and the answer still holds. These looks have a deadline of their own, made as that of `servers.open` is, and the rounds have the call's, which begins after the `exec` is admitted." `test_a_server_that_cannot_be_reached_keeps_the_job` gains the row of a caller with no credential.

**L8 (new, Low). "A job with a fingerprint" also names a line** (decision 9, twice). A job of the kind `line` stores the shell's fingerprint in the same column (READ, part 8, decision 3). And the path a job's row names is that of the step that asked, which may be a file a tool was writing. Fix text, in place of "For a job with a fingerprint, `resume` asks `fs` whether a tool is registered at that path, or a server was added by that name.": "For a job of the kind `tool`, or of the kind `call` with a fingerprint, `resume` asks `fs`, once the saved call is decoded, whether a tool is registered at the path of the saved `exec`, or a server was added by the name in it. The row's own path is that of the step that asked." On a second claim, "For a job with a fingerprint `resume` therefore claims" becomes "For a job of the kind `call` with a fingerprint `resume` therefore claims".

Checked and found clean in this round: `settle_claim` for an `exec` that asks again before it sent any round changes no row and is no error (READ, `src/vfs/kernel_store/claims.py:77-96`); part 5's new rule that drops the answers at the place of a stop does no harm to a tool, since each of its questions has a place of its own; the count of 4 rounds for a server that refuses its state each time; `may_ask` for a tool that has called another server before, which is told nothing.

Disposition of round 2, on 2026-12-25: **H2** taken in decision 9 with the text given, in decision 10, Cost, the docs, Earlier decisions this reverses, two tests and Choices to confirm, entry 8. **H3** taken in decisions 2, 11 and 14 with the text given and in its test, with one departure: `claim_or_stop` also sets `Run.other` when the store failed, because part 5's fourth row keeps the job only for a failure that may pass, and a store whose tables another release made is refused as `vfs.unavailable.schema`, which may not (EXECUTED, [refusals](../probes/part-9/which_refusals_may_pass.py)); the row for `Run.other` holds only while the claim is not held. **L7** taken in decision 9 and its test, the kind of the refusal checked by the same probe. **L8** taken in decision 9 and Scope. No third round is held.

## Verdict

Not yet: H1, M1, M2 and M3. On the draft whose SHA-256 begins `2f8f4c14f6ed`, over `0b0dbfda`.

2026-12-25, round 2, the last, on the amended draft whose SHA-256 begins `b7a06fd14858`, over `0b0dbfda`: Not yet: H2 and H3. H1, M1, M2, M3 and L1 to L6 are closed. L7 and L8 carry their text.

2026-12-25, after round 2, with no review held of it: the words of the `vfs.unsupported` of decision 9 no longer say `resume where it is installed`. Over MCP an agent reads that refusal, and the plan rules that text an agent reads never invites it to resume. The sentence this part handed to part 10, on a refusal that would repeat, is written there in decision 6.
