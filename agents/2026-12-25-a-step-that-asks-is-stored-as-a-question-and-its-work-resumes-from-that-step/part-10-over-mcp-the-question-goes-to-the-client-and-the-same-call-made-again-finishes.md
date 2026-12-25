# Over MCP the question goes to the client, and the same call made again finishes

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 10 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain H, story M3, "`pending` on the wire", of [the roadmap](../../context/standards/roadmap.md). It is converted from decisions 1 to 4 of [the MCP source](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md). It rests on [part 5](part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md), which is not built, and through it on [part 2](part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md), [part 3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) and [part 4](part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md).

EXECUTED names one of three probes, each run with the MCP SDK 2.3.0: [state](probes/part-10/a_sealed_state_on_the_server_serve_builds.py) ([output](probes/part-10/a_sealed_state_on_the_server_serve_builds_output.md)), over the app `http_app` builds, with a stand-in for the tool; [forms](probes/part-10/a_question_as_a_form.py) ([output](probes/part-10/a_question_as_a_form_output.md)); and [older](probes/part-10/what_an_older_client_brings.py) ([output](probes/part-10/what_an_older_client_brings_output.md)). READ was read at the place named; a path that begins `mcp/` is in the SDK. INFERRED follows from the others.

## The outcome wanted

An agent makes one call. Its client shows its user the question. The user answers, the client makes the same call again with the answer, and that call returns what the first would have returned.

- **The agent** sees one call and one result. It never sees the question's machinery, an id of a job, or a way to answer.
- **The user** reads the message and the change itself, in the client they already use, and fills in a short form.
- **A client that cannot ask its user** gets a complete refusal: this edit was not approved and nothing was changed. The job waits, and the host may still answer it from its own code.
- **A user who dismisses the question** decides nothing. The job waits.
- **A host** changes nothing in how it serves. A host with several processes gives them one secret, by `state_keys=`.
- **The record** says that the user answered, as itself, and that the client's actor made the call.

```python
fs = AsyncVirtualFileSystem(storage=store, policies=[contracts_need_a_person])
await serve(fs, transport="http", token_verifier=verifier, state_keys=[secret])
```

```text
the agent   edit /contracts/acme.md "30 days" -> "45 days"
the client  shows   A change to a contract needs a person.
                    Asked by contracts_need_a_person, for ann.
                    edit would change: 1 file
                      /contracts/acme.md
                      - Payment is due in 30 days.
                      + Payment is due in 45 days.
            Approve [x]   Reason [            ]
the client  makes the same call again, with the answer
the agent   reads   Edited /contracts/acme.md
```

## Builds on

**On `dev`.** `serve`, `http_app` and the two transport values (READ, `src/vfs/mcp/serve.py:150-337`); one low-level `Server` for each surface, from `_build_server` (`:781-845`); the authority of a request (`:505-544`); `VerbCall` with its `parse`, `run` and `reply` (`src/vfs/mcp/verb_tool.py`); `call_cli` (`src/vfs/mcp/line_tool.py`); `to_call_tool_result` (`src/vfs/mcp/reply.py`); `owner_key` (`src/vfs/authority.py:653`).

**In the SDK.** `RequestStateBoundary`, `RequestStateSecurity` and `AESGCMRequestStateCodec` (READ, `mcp/server/request_state.py:94-440`). vfs writes no cipher.

**Part 5**, specified and not built:

- Decision 1: `resume(job_id, answer, *, authority, interrupt=None) -> Outcome`. It "answers every refusal by an `Outcome` and raises none".
- Decision 3: who may answer. The people of the job may, as themselves. "An authority whose actor is the job's actor, when that actor is no person of the job" may not. "Anyone else" reads `vfs.not_found`, as an id that lapsed does.
- Decision 4: "`interrupt=` names the question the answer is for, and an answer to another is not used".
- Decision 5: `src/vfs/jobs/resuming.py`, its `ResumeKernel`, and the table of what each state answers.
- Decision 7: an answer that does not fit is `vfs.invalid`, and nothing is recorded.
- Decision 9: "A failure that may pass keeps the approval." "Every answer that follows decision 3's table carries the job", and one whose job still waits is `interrupted`, "with the fact `vfs.interrupted` first and the reason after it".
- Decision 13: a `Cancel` ends the whole job.

**Part 2**: decision 4, `APPROVAL_SCHEMA` and `REASON_CHARS`; decision 7, `shown_text`; decision 8, `str(interrupt)`; decision 10, `with_job`; decision 11, the words "Not approved"; decision 15, a reply holds the waiting fact and no job. **Part 3**: decision 20, `fs._job_lifetime`. **Part 4**: decision 10, `people_of`; decision 8, a call that is made again joins the job that waits.

**Order.** This part follows part 5. It may be built beside parts 6, 8 and 9. Until part 8 lands, a line that a policy asks about is refused as one that cannot be stopped, so nothing is asked at `/mcp`. The code here is the same for both endpoints. Whichever of parts 8 and 10 lands second adds the test of a line stopped and finished over MCP, and whichever of parts 9 and 10 lands second the test of a tool that asks.

## Terms

- **The client**: the program that speaks MCP for an agent, such as a desktop app. **Its user**: the person in front of it.
- **Elicitation**: MCP's word for a server's question to the client's user. In its *form* mode the client draws a form from a small JSON Schema.
- **Input required**: the result of the revision 2026-07-28 by which a server answers a call with questions and an opaque *state*. The client makes the same call again with its *responses* and the state. Nothing is held open between.
- **The state**: the text vfs seals into that result. Only a holder of the key can read it or make one.
- **To ask**: to answer a call with input required.
- **The complete refusal**: the ordinary reply for an interrupted answer, an error whose text begins "Not approved" (part 2, decision 11).

## What the code does today

- **`on_call_tool` answers with a `CallToolResult` and nothing else** (READ, `src/vfs/mcp/serve.py:812-838`). It reads neither the request's state nor its responses. No name of elicitation is in `src/vfs`.
- **The low-level server lets a handler answer that input is required** (READ, `mcp/server/lowlevel/server.py:155`), and `Server.middleware` is a list to append to (`:451`).
- **The sealing middleware works on the server `serve` builds.** Bound to the owner key, it refused other arguments, another tool, another person, the same person through another client, a changed character, a state a week and a second old, and one of another process. The handler never ran for any of them. A renewed token with other scopes was accepted, and so was a state sealed under a key that stood second in the other process's list (EXECUTED, state).
- **The refusal is a JSON-RPC error**, -32602, `Invalid or expired requestState`. The true reason goes to the server's log alone (READ, `mcp/server/request_state.py:259-268`).
- **A client of an older revision cannot be asked.** Input required sent to one became `-32603 Handler returned an invalid result`, on 2025-03-26, 2025-06-18 and 2025-11-25. A state sent by one still reaches the handler (EXECUTED, older).
- **A client that declares no elicitation, asked all the same, raises an error at its agent**, `Elicitation not supported` (EXECUTED, state).
- **The stored schema of an `Approval` is no form.** The SDK refused it, since a form is a flat object (EXECUTED, forms).
- **The actor of a served call is a service**: the token's `act` claim, else its `client_id`, else `service:mcp`, and `service:mcp` over stdio (READ, `src/vfs/mcp/serve.py:495-502`, `:695-720`). The source's ruling 2 and ruling 4 are built.
- **`vfs serve` opens a store with no policy** (READ, `src/vfs/url.py:31-40`). So the command never has a question to ask.

## The problem

After part 5 a served call that a policy stops answers "Not approved". The person it was made for is sitting in front of the client, and hears nothing. The host would have to build a second road to that person.

The road through the client has four dangers.

1. **The state and the answer come from outside.** A client could change them, keep them, or send them for another call.
2. **The agent stands beside the user.** What it reads must give it no way to answer for them.
3. **A client may ask badly or not at all.** A question sent to one that cannot show it breaks the call.
4. **A call made again must not be a second call.** If the answer is lost or late, making the call anew could do the change twice, or do a change its user just dismissed.

## Decisions

### Who is asked, and what

### 1. A served call that stops is asked about when four things hold, and is refused completely otherwise

`asking.py`, a new module in `src/vfs/mcp/`, holds the exchange. It asks when all of these hold:

| What | How it is read |
|---|---|
| The revision is 2026-07-28 | `ASKING_REVISIONS = frozenset({"2026-07-28"})`, beside `STRUCTURED_REVISIONS` in `reply.py` |
| This request declares form elicitation | `ctx.session.client_capabilities.elicitation` is set, and its `form` is set or its `url` is not |
| The request's authority names exactly one person | `len(people_of(authority)) == 1` |
| The question can be put as a form | `form_of(schema)` of decision 3 |

A declaration with neither mode, `elicitation: {}`, counts as form, as the SDK's own rule has it (READ, `mcp/server/mcpserver/resolve.py:673-684`). The capabilities of 2026-07-28 come with each request, so they are read each time and never kept.

Where one does not hold, the reply is what `to_call_tool_result` makes of the interrupted answer today: the complete refusal. No code is added for it. The job waits its lifetime, and `fs.jobs` and `fs.resume` answer it.

Reason for one person: of a room of several nobody can be named as the one who answered. This is the plan's choice 8. Leaving out older revisions is its choice 9, because the older form holds the call open.

### 2. The question shown is the interrupt's own text

The input-required result holds one request under the key `answer` (`ANSWER_KEY`): an `ElicitRequest` of the form mode. Its `message` is `str(job.interrupt)`: the message, who asks and for whom, and the preview, already escaped by part 2.

- **When a round has carried an answer and the job still waits**, up to three facts of the answer, other than `vfs.interrupted`, stand above that text, one line each, by their `message` through `shown_text`, and then a blank line. So a user whose answer did not fit reads why, and one who is asked again because the step changed reads that.
- **`details` are not sent.** Part 4 says that what bears on the answer belongs in the message. They may hold what a host put there for its own form.
- **No id of the job or the interrupt is outside the sealed state.**

### 3. `form_of` turns a flat question into a form, and gives `None` for any other

`form_of(schema: Mapping[str, Any]) -> Form | None`. `Form` is a frozen value of `requested`, the `requestedSchema`, and `whole`, true when one field stands for the whole answer. `Form.value(content)` reads an answer back.

| The question's schema | The form | The answer handed to `resume` |
|---|---|---|
| equals `APPROVAL_SCHEMA` | `approved`, a boolean titled `Approve`, required; `reason`, a string titled `Reason`, at most `REASON_CHARS` | the two fields that are there |
| an object with at least one property, each a field below, and no schema in `additionalProperties` | its properties and its `required` | the form's fields that are there |
| one field below by itself, such as a `Choice` or an `int` | that field, named `answer`, required | the value of `answer`, or `None` where it is missing |
| any other | `None` | |

**A field** is one of these, with its title, description and default kept:

- a `boolean`;
- an `integer` or a `number`, with `minimum` and `maximum`;
- a `string`, with `minLength`, `maxLength`, `enum` where every value is a string, and `format` where it is `date`, `date-time`, `email` or `uri`. A `const` that is a string is an `enum` of one;
- an `array` whose items are a string with an `enum`, with `minItems` and `maxItems`.

A `$ref` into the schema's own `$defs` is followed once. An `anyOf` of one schema and `null` is that schema, and its `null` default is dropped. Where such a field is also required, or stands for the whole answer, the question is no form, because the form has no way to say `null`.

A rule the form cannot say, such as a pattern, is left out of it. The answer is checked by the question's own schema in part 5 all the same, and one that breaks the rule is asked again with the reason.

**Reading an answer back** takes the form's own field names and no other, and leaves out a field whose value is `null`.

17 questions were put through this rule. Ten gave a form, and each was accepted by the SDK's model of a field and by its surface for the revision. The answers that fit came back as the question's type: a `date`, an `Enum`, a whole model. One broke a pattern the form had left out, and the question's own check refused it. Seven gave no form (EXECUTED, forms).

Reason for `approved` as a field, and not an empty form whose acceptance is the yes: a client may accept a form by a default key press. See choice 1.

### The state

### 4. The state names the job and the question, and the SDK seals it to the caller and the call

The plain text is `vfs.ask.1 <job id> <interrupt id>`, 75 bytes. The sealed form is about 400 characters: 403 for a plain text of 88 bytes (EXECUTED, state). The SDK encrypts it, so a client cannot read it.

`_build_server` appends one `RequestStateBoundary` to `server.middleware`. Its `RequestStateSecurity` is given:

- `codec`: decision 5's;
- `ttl`: `fs._job_lifetime.total_seconds()`, the life of a job;
- `bind_principal`: `owner_key(resolve_authority(ctx))`, the authority the call itself runs as, an attested member's included. The SDK's default is not used: it reads the SDK's own sign-in, which `serve` does not run;
- `default_audience`: `STATE_AUDIENCE`, the constant `dev.vfs`.

The SDK binds the method, the tool's name and a digest of the arguments itself.

Reason for the owner key: it is the actor and the subjects, and not the scopes, so a token renewed while the question stood open still matches. Reason for a constant audience: it parts vfs from another server that was given the same secret. A name of the file system would refuse the answers of replicas that are named apart.

A room of one member is bound to that member. The client must send the same `dev.vfs/members` again. Without it, with another member, or with a list that is not lawful, the state is refused (EXECUTED, state).

**A state that opens to another text** is refused by vfs with the SDK's own code, words and data. It can come only from another version of vfs under the same secret. So is a state whose request names no one person, which the owner key does not rule out, since it does not count the kind of a subject.

### 5. `state_keys=` is a setting of both transports, and without it each process has a key of its own

`serve` gains the keyword `state_keys`, and `StdioTransport` and `HttpTransport` the field `state_keys: Sequence[bytes | str] | None = None`, last, made with `field(default=None, repr=False)`. So no log and no traceback prints a secret by printing the value.

- The first seals, and every one opens. A key is replaced by adding the new one second, then moving it first, then dropping the old one after a job's lifetime. Each step is rolled out whole before the next.
- `checked_state_keys` in `asking.py` is called by `__post_init__` of both values, which keep the tuple of `bytes` it gives. A `str`, a `bytes` or anything else that is no list or tuple is a `TypeError`: `state_keys must be a list of secrets, each bytes or str`. So is an item of another type, named by its place. A `str` is taken as UTF-8.
- The rest is the SDK's rule, met by making a codec once in the same check, at construction: an empty list, a secret under 32 bytes and one given twice are each a `ValueError`. Its words give places and lengths, and never a secret (READ, `mcp/server/request_state.py:201-233`).
- `state_codec(keys)` makes the codec: `AESGCMRequestStateCodec(keys)`, or one over 32 random bytes where there is none. `_build_http_app` makes one and hands it to both servers; `_serve_stdio` makes its own. `_build_server` takes it as `state_codec=None`, and makes one when it is not given.

**With no key given**, a restart or another worker refuses the client's answer as an invalid state. The job still waits. The agent's next call, the same one, joins it and the user is asked again. The documentation says to set the keys wherever more than one process serves. The start does not warn, since one process needs none and `serve` cannot see the others. The SDK logs a warning for each refusal.

`vfs serve` gains no option, since a store it opens has no policy.

### The call made again

### 6. A call that carries a state never makes the call anew

It is about the job the state names, and about nothing else. This is the rule that meets danger 4.

`carried(fs, call, exchange) -> Carried` in `asking.py` does it. `Exchange` is a frozen value of what the request brought: `authority`, `client_can_ask` (the first two rows of decision 1), `state` and `responses`. `Carried` is a `NamedTuple` of `answer` and `ask`, whether the user may be asked about it. With no state, `carried` awaits `call.run(fs)`, and `ask` is true.

With one, it looks at the job first (decision 7), as the person: `Authority.of(Principal(person))`.

| The job | The client's response | What is done |
|---|---|---|
| waits on the state's question | accept | `fs.resume(job_id, form.value(content), interrupt=question, authority=person)` |
| the same | decline, for an `Approval` | the same with `False`: a denial |
| the same | decline, for any other question | the same with `Cancel()`, which ends the job |
| the same | cancel | nothing is recorded. The answer is what was looked at, and `ask` is false: the complete refusal |
| the same | none, or none under `answer`, or one that is no `ElicitResult` | nothing is recorded, and the question is asked again |
| waits on another question | any | nothing is recorded, and the present question is asked |
| runs | accept | `fs.resume` with `None` in place of the answer. Inside the lease it answers `vfs.unavailable`. Once the lease is over, it is part 5's second claim, which uses the answer the job already holds |
| runs | any other | what was looked at |
| finished or cancelled | any | the stored result |
| lapsed | any | `vfs.conflict`: `the question that was answered is no longer kept, so the answer was not used; make the call again if it is still wanted` |

`content` that is missing is read as empty. So an acceptance with nothing filled in is no approval: `approved` is a required field, and part 5 answers that it is missing.

A question the job waits on that is no form cannot have been asked. Where a changed policy made it so, it goes to the complete refusal by decision 1.

Reason for the row of a running job: a process may have died while it carried the answer. The client's own retry then brings the job to its end, and not a second change.

Reason for the lapsed row: `vfs.not_found` would tell the agent that its path is missing. A lapsed job is known by an answer that is `vfs.not_found` and holds no job. The same reading is made of what `resume` answers, since the job may lapse between.

**What `resume` answered**, when it still waits:

- **Where every fatal fact but `vfs.interrupted` has `retryable` true**, and there is one, the job and the fact `vfs.interrupted` are left out of the reply, and `ask` is false. The agent reads that a storage was away and may call again. Part 5 kept the job, so the call joins it and the user is asked. Asking at once would put the same question before the user while the storage is still away.
- **Otherwise it is asked again**, with a new state, by decision 2.

Each round is one request of the client. The server loops over nothing.

### 7. `look_at_job` answers how a job stands and changes nothing

`async def look_at_job(kernel: ResumeKernel, job_id: str, authority: Authority) -> Outcome` in `src/vfs/jobs/resuming.py`. The private method `AsyncVirtualFileSystem._look_at_job(job_id, *, authority)` calls it, as `serve` already calls `_callable_tools` (READ, `src/vfs/mcp/serve.py:471`).

It is steps 1 and 2 of part 5's decision 5, then an answer by the state. `resume` and the look call one private function for those two steps: the checks of the file system, the authority and the id, `find_job`, and `may_answer`. Then:

| The state | The answer |
|---|---|
| `interrupted` | `with_job(refused(job.verb), job)` |
| `running` | `vfs.unavailable`, retryable, `the same call is being carried on; send it again shortly`, with the job. The words are part 4's, since an agent reads them |
| `finished`, `cancelled` | what `resume` answers, with the job |

It is one statement, and the pages of a large result where it has ended. It takes no claim.

Reason for a private look and not `resume` with a value that means none: a public call that answers must always hold an answer. Reason for not using `fs.jobs`: it has no read of one job.

### 8. The answer goes to the reply as the call's own type, and under the call's own bounds

`VerbCall.run(fs, make=None)` and a new `LineCall.run(fs, make=None)` take `make: Callable[[], Awaitable[Outcome]] | None`. `carried` hands the call to `fs.resume` in it. When it is given it is awaited in place of the verb, inside the same ceilings and, for a line, inside the capture of a terminal image. So a read that was approved is bounded for the wire as one that was not asked about is, and an approved `cat` of a picture shows it once part 8 lands. The ceilings are context variables (READ, `src/vfs/deadline.py:47`, `:82`), so they hold for whatever is awaited there.

- **`LineCall`**, in `line_tool.py`, is to `cli` what `VerbCall` is to a verb: `parse`, `run`, `reply`, and `op`, which is `cli`. `call_cli` keeps its signature and its answers and becomes the three in a row.
- **`ServedCall`**, a protocol in `asking.py`, is what the two share.
- **`as_served(op, answer)`** gives an answer as the type the tool answers with. One of the type `ANSWERS[op]` is returned as it is. For `cli` and `exec` another goes through `run_of`. For a verb it becomes `refused(op, *answer.errors)`, with its job kept by `with_job`. Without it an early refusal of `resume` would leave as a bare outcome.

The arguments are parsed again on the second call. They are equal, since the state is bound to their digest, so the columns and the page of the reply are those the first call asked for. No `Entry` of a stopped `write` is built again, since `make` stands in its place.

### 9. `on_call_tool` is the only place that asks

It reads the authority, checks the tool's name as today, parses the call, and then:

```python
exchange = Exchange.of(ctx, params, authority=req_authority)
work = carried(fs, call, exchange)
shielded = exchange.state is not None or surface == "cli" or call.op in _SHIELDED_OPS
answer, ask = await (tracker.run_shielded(work) if shielded else work)
asked = question(answer, exchange) if ask else None
return asked if asked is not None else call.reply(answer, revision=revision, budgets=budgets)
```

A line is always shielded, as today. A call that carries a state is always shielded, whatever its verb: its answer may start a change, and a client that hangs up must not leave the job half carried on.

The check of the name stands first. So a tool that the host has since left out is unknown, with a state or without one.

A call whose arguments are refused by the parse is answered with that refusal, as today.

### 10. The answer is recorded as the person's own

`Authority.of(Principal(person))`, with no scope and no source identity. The call that is carried out runs as the job's stored authority, the client's actor working for the person. So the version row names the actor, and the job names the person who answered, with nobody in between.

Reason: ruling 36. The answer that comes back through the client's own exchange is the one thing over MCP that the person began.

**No tool answers a job**, and `resume` and `jobs` are not served. A tool is what the model calls.

### 11. What this shows, and what it does not, is said plainly

vfs records whom the call was for, which actor made it, and that an answer came back through the client. It does not show that a person saw the question. A client may be set to answer by itself, and a program that holds the person's token can send any response. The how-to and the docstring of `serve` say so in those words. A host that needs more leaves the question to its own page, over `fs.jobs` and `fs.resume`.

## Cost

The plan's figures: 1,500 stops a day and 37,500 at the ceiling, about 5 a second at peak. All of them are taken as served.

| What | Arithmetic | Figure |
|---|---|---|
| A served call nobody asks about | one middleware step that reads one key | no statement |
| A question | one sealing of 75 bytes, and one read of a schema of at most 64 KiB | no statement beside part 4's |
| An answer | 1 look, then part 5's 5 | 6 statements; 9,000 a day; ceiling 225,000, about 30 a second at peak |
| A dismissal, or a retry after the end | 1 look, and a result's pages where it has some | 1 statement |
| The call's arguments, sent twice | the protocol's own form | bounded by the server's cap on a request body |

Nothing is kept in memory between the two calls, and no connection is held. No lock is taken here. A read never waits on a question. The question's text is bounded by part 2's 2,000 characters and part 4's 64 KiB of preview.

## Left as it is

- The complete refusal, its words and its structured form.
- `tools/list`, every tool's description and every schema. A client learns that a call may ask from the protocol.
- The authority of a request, the attested members and the legacy sessions.
- How long a client keeps its question open. After it gives up, the job waits.

## Tests

Each is written first and seen failing. A server is the app of `http_app` over an in-memory store unless it is said to be stdio. A client is the SDK's, with an `elicitation_callback`, or a raw request where a state is to be changed. No test reads a clock; the time of a state is moved by replacing the `time` the SDK's module reads.

**`tests/mcp/test_asking.py`**, new:

- `test_a_stopped_edit_is_shown_and_the_same_call_finishes`: over HTTP and over stdio; one question; its message is `str(job.interrupt)`; the file changed once; the reply equals that of the same edit with no policy, but for the vids; the version row names the client's actor and the job's record names the person alone. Also on the Postgres leg.
- `test_a_client_that_cannot_be_asked_reads_the_complete_refusal`: no elicitation; the `url` mode alone; each older revision; a room of two; a nested schema. In each the reply is an error that begins "Not approved", one job waits, and `fs.resume` then finishes it. With `elicitation: {}` the question is asked.
- `test_each_response_does_what_it_says`: each row of decision 6's table, with the row's revision before and after.
- `test_a_dismissed_question_does_not_make_the_call`: the policy is removed between the question and the dismissal; the file is as before. Mutant: the call is made anew where the response is no answer.
- `test_an_acceptance_with_nothing_filled_in_approves_nothing`: no content, and content with no `approved`; the user is asked again and reads why.
- `test_an_answer_that_does_not_fit_is_asked_again_with_the_reason`: a model with a pattern; the second message begins with the reason; the third call finishes.
- `test_a_second_policys_question_follows_the_first`: two questions, one job, and a state for each; the first state sent again then asks the second question and approves nothing.
- `test_a_call_sent_again_after_the_end_returns_the_stored_result`: the same state and answer twice; the file's version is the count.
- `test_a_job_the_host_answered_meanwhile_returns_its_result`: approved, denied and cancelled through `fs.resume` while the question is open.
- `test_a_clients_retry_carries_on_a_job_whose_process_died`: a claim whose lease has ended by a stepped clock; one change.
- `test_a_lapsed_question_is_a_conflict_that_names_no_job`.
- `test_a_storage_that_is_away_is_not_asked_about_again`: the reply is retryable and holds no fact of the kind `vfs.interrupted`; the next call asks.
- `test_a_changed_or_borrowed_state_reaches_no_storage`, the leak test: other arguments, another tool, another person, another actor, another member, a changed character, a lapsed time and a plain text of another form. Each is -32602 with the same words and data; 0 storage calls; no part of any holds the path or the message.
- `test_no_reply_names_a_job`: every reply of the tests above, raw, holds no id of a job or an interrupt.
- `test_a_shared_key_lets_another_process_take_the_answer`: two apps over one database; with one secret it finishes; with none it is refused, and the same call with no state asks again about the same job; with the keys in the other order it finishes.
- `test_a_client_that_hangs_up_leaves_the_change_finished`: hung up after the claim; the tracker drains; the job is finished.
- `test_an_approved_read_is_bounded_as_any_other`: a `read` and an `ls` over the wire's ceiling; the ceilings seen by the storage are those of the call with no policy.
- `test_a_rooms_only_member_is_asked`: with the members sent again; it guards the binding of the state to the member.

**`tests/mcp/test_question_forms.py`**, new: `test_a_flat_question_is_a_form`, the ten of the probe, each checked by the SDK's surface and read back; `test_any_other_question_is_no_form`, the seven, with a `$ref` to nothing and an `additionalProperties` that is a schema; `test_an_answer_holds_the_forms_fields_and_no_other`.

**`tests/base/test_looking_at_a_job.py`**, new: `test_a_look_changes_nothing`: each state, one statement, the row's revision; `test_a_stranger_looks_at_nothing`, whose answer equals that of an unknown id; `test_a_look_and_a_resume_judge_the_same_people`, over the rows of part 5's decision 3.

**`tests/mcp/test_serve.py`**, new cases: `test_state_keys_are_checked`: a bare `str`, a bare `bytes`, an item of another type, an empty list, 31 bytes, one given twice, for both transports; no message holds the secret. `test_a_transport_value_does_not_print_its_state_keys`.

**`tests/documentation/test_page_fences.py`**: the new page joins `PAGES`.

**Existing tests that change.** `tests/mcp/test_serve.py:508`, `A_SETTING_OF_EACH_KEYWORD`, gains `state_keys`; the tests that go over it then cover the keyword. No test of `call_cli` changes.

**The crossings**, for whichever part lands second: `test_a_line_stopped_over_mcp_goes_on_from_its_answer` with part 8, whose output before the stop is in the one reply and whose earlier commands ran once; `test_a_tools_choice_is_asked_over_mcp` with part 9. Both are in `tests/mcp/test_asking.py`.

## Scope

**In.** One pull request, green at its end.

- New: `src/vfs/mcp/asking.py`, whose rung is that of `vfs.mcp`; the tests above; `documentation/how-to/ask-for-approval-over-mcp.md`.
- Changed: `src/vfs/mcp/serve.py` (the setting, the middleware, `on_call_tool`, the docstrings); `src/vfs/mcp/line_tool.py` (`LineCall`); `src/vfs/mcp/verb_tool.py` (`make`); `src/vfs/mcp/reply.py` (`ASKING_REVISIONS`); `src/vfs/jobs/resuming.py` (`look_at_job`); `src/vfs/base.py` (`_look_at_job`); the pages below.

`asking.py` imports the SDK in the same guarded way as `serve.py`, so a missing extra is named.

**Out.**

- What a line or a tool does when it stops: parts 8 and 9.
- A question that a connected server asks of vfs as its client: part 9.
- Asking a client of an older revision, by the form that holds a call open: the plan's choice 9.
- Asking a room of several: the plan's choice 8. Approvers outside the call: ruling 8.
- A session for a served call: [its own draft](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md).
- A page or a tool that answers a job: rulings 34 to 36.

## What the docs must say

- **`documentation/how-to/ask-for-approval-over-mcp.md`**, "Ask for Approval Over MCP", in `documentation/navigation.json` after `/how-to/expose-over-mcp`. Its sections: serve a file system with a policy that asks; what the user sees; what each response does; which clients can be asked, and what the others read; several processes and `state_keys`, with how a key is replaced; what vfs records, and what it does not show, by decision 11; answer in your own application instead, with a link to the guide on interrupts. Two Python fences run: the server, up to `serve`, which the page test stands in for, and a client's callback with the `Client` that takes it, which connects to nothing until it is entered.
- **`documentation/how-to/expose-over-mcp.md`**: `state_keys=` with the other settings, and a link to the new page.
- **`documentation/how-to/take-vfs-to-production.md`**: more than one process needs `state_keys`.
- **`documentation/reference/planned-api/index.md:54`** says that a session id and a job id "will be ordinary arguments of a call" over MCP. That is false by rulings 34, 42 and 45. The line goes.
- **The docstrings** of the module `serve`, of `serve` and of both transport values: the setting, the four conditions in one sentence, and the limit of decision 11.

## Earlier decisions this reverses

- **Roadmap M3, criterion 1**: the state is encrypted by the SDK and not signed by vfs, and it holds two ids; a changed state is -32602 and not `vfs.invalid`, as is another person's and not `vfs.permission_denied`; the text shown is the interrupt's and not a plan's. **Criterion 3**, two tools that answer and resume: ruling 36. **Criterion 4**, a client that polls a directory: `fs.jobs`. The roadmap is under `context/` and is not edited.
- **The MCP source's decision 1** seals the state for a time of its own. It lives as long as a job does. **Its decision 2** calls `resume` at once. The job is looked at first.
- **The plan's list for this part** gains `look_at_job`, `ServedCall` and `LineCall`.

## Not checked

- Nothing of parts 2 to 5 is built, so the exchange was run with a stand-in for the tool. The join, the claim and the stored result are theirs.
- The state was run over HTTP. Over stdio the same `Server` and the same middleware run (INFERRED), and that a client there may speak 2026-07-28 was not run.
- Which shipping clients answer this form was studied on 2026-12-05 and not again. The SDK's own client was run, and no other.
- How a client draws the message. One that reads it as Markdown may show the signs of a changed line as a list. The text is escaped for control characters and not for Markdown.
- How long a message a client shows whole. A preview may reach 64 KiB.
- The SDK marks the signature of its middleware as provisional within 2.x (READ, `mcp/server/lowlevel/server.py:448`). The project's pin is `>=2.3,<2.4`. The tests of a borrowed state hold it when the pin moves.
- The new statement was counted by reading part 3's `find_job` and not run on either engine.

## Choices to confirm

1. **An approval is a form with a box to tick.** The other side sends an empty form, so that accepting it is the yes and declining it the no: one press fewer. Taken because a client may accept a form by default, and a yes should be said. The other can be had later without a change of any record.
2. **There is no switch by which a host refuses answers that come through the client.** The other side adds one, for a host that has its own approval page. Taken because a switch is additive, and because ruling 34 takes the caller's answer as given. Such a host would want it before it serves clients it does not trust.
3. **A server over HTTP with no `state_keys` starts, and says nothing.** The other side logs a warning at every start. Taken because one process needs none. A deployment of several learns it from the page, or from the SDK's warning at the first refused answer.

## One line

A served call that must be asked about hands its question to the client with a sealed state, and the same call made again with that state carries the answer to the job it names, once, and never makes the call anew.
