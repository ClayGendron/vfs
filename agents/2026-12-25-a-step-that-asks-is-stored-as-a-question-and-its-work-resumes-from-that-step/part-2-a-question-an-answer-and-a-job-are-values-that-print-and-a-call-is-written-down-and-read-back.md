# A question, an answer and a job are values that print, and a call is written down and read back

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`, [reviewed](reviews/part-2-spec-review.md) twice on 2026-12-25; every finding is answered in the text. Nothing is built. It is part 2 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain B and story H1, "the interrupt record", of [the roadmap](../../context/standards/roadmap.md). It is converted from decisions 10, 12, 15 and 27, and the values of decisions 13, 29 and 31, of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), and from decision 6 of [the ask source](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md). It rests on the tree alone and waits for no other part.

EXECUTED names one of four probes: [what a call holds](probes/part-2/what_a_call_holds.py) ([output](probes/part-2/what_a_call_holds_output.md)), [a call written and read back](probes/part-2/a_call_written_and_read_back.py) ([output](probes/part-2/a_call_written_and_read_back_output.md)), [what a job on an answer meets](probes/part-2/what_a_job_on_an_answer_meets.py) ([output](probes/part-2/what_a_job_on_an_answer_meets_output.md)) and [what a resumed call digests as](probes/part-2/what_a_resumed_call_digests_as.py) ([output](probes/part-2/what_a_resumed_call_digests_as_output.md)). READ was read at the place named. INFERRED follows from the others.

## The outcome wanted

A question, an answer and a job are values every face prints, and a public call is written as bytes and read back as an equal call. No call is stopped yet.

- **A host** imports `Approval`, `Choice`, `Cancel`, `Interrupt`, `Job`, `JobPage` and `StepPreview` from `vfs`. It reads `result.interrupted` and `result.job` on any answer. Until part 4 lands the first is always `False`.
- **A person** who is shown `str(job)` reads who asks, what is asked and what would change. A file's text cannot hide or reorder what the preview shows.
- **An agent** that is handed the text of an interrupted answer reads that the step was not approved and was not done. The text names no job and no way to resume one. An MCP reply and the answer a program is handed name none either.
- **Part 3** is handed bytes to store and `call_digest` to join on. **Part 4** stores `step_digest` of the step it showed. **Part 5** is handed back the same call, in exact types, makes it, and holds a recorded answer to that `step_digest`.

```python
job = answer.job
job.state                       # "interrupted"
job.interrupt.asked_for         # ("ann",)
str(job.interrupt)
# Change the contract?
#
# Asked by ask_about_contracts, for ann.
#
# edit would change: 1 file
#
#   /contracts/acme.md
#   - Payment is due in 30 days.
#   + Payment is due in 45 days.

saved = SavedCall.of("edit", call)          # what _admit holds
decode_call(encode_call(saved)) == saved    # True
```

## Builds on

- **The parameter table**, `PARAMS`, and its guard `require_all_param_kinds` (READ, `src/vfs/params.py:157`, `:382-390`). Built.
- **`_admit`**, which holds every argument of a public call (READ, `src/vfs/base.py:4675-4767`). Built.
- **The kind table and its one constructor** (READ, `src/vfs/result_errors.py:228-420`, `:636-682`). Built.
- **The canonical JSON and the digest fed one element at a time** (READ, `src/vfs/storage/request_keys.py`, `canonical_json`, `digest`, `plain`). Built.
- **`vfs.authority.printed_name`**, part 3 of [spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md). Not built and not waited for. Whichever lands second makes the call; decision 9 names the one place.

## Terms

The plan's terms hold. Three more are used here.

- **Fact**: one `ResultError` of an answer.
- **Record**: the small mapping a fact of these kinds carries at `data["vfs.interrupt"]`, from which its words are composed.
- **Body**: the content of a file as a call carries it: `content`, `data`, or the `stdin` of an `exec`.

## What the code does today

- **Every verb hands `_admit` its whole call.** All 28 verbs reached it. Every key of every call has a row in `PARAMS`, and no row was missing from any call (EXECUTED, what a call holds). The defaults are already filled in, so a call that leaves an argument out and one that gives its default hold the same mapping.
- **The values are as the caller gave them, and not exact.** A path is a `str` such as `w//a.txt`, a range is a plain tuple, a sequence is a list or a tuple (EXECUTED, what a call holds). A subclass of `str` or of `int` arrives as itself.
- **An `exec` of a tool refuses an argument that is no JSON type before `_admit`**: a tuple was refused as `value_type` and the call never arrived (READ, `src/vfs/tool_input.py:93-160`; EXECUTED, what a call holds).
- **An answer is an open pydantic model.** `merge` builds a new one from `ops` and `errors`, `model_copy` keeps every field, and `run_of` keeps only a `Run`'s own fields and the extras (READ, `src/vfs/results/envelope.py:170-577`, `src/vfs/results/execution.py:523-549`). So a declared `job` is kept by `model_copy` and by a mount's rebase, and lost by `merge`, `merge_branches`, `filter`, the set algebra and `run_of` (EXECUTED, what a job on an answer meets).
- **The store of kept answers reads every field of every answer at import**, and raises `TypeError` for one it has no rule for (READ, `src/vfs/storage/backends/database/replays.py:532-610`). A `job` that is a dataclass is such a field (EXECUTED, the same probe). So `job` cannot be added without a word there.
- **The MCP output schema is built from the answers' JSON schemas** (READ, `src/vfs/mcp/schemas.py:585-618`), so a new field is advertised to every client. A prototype with fewer fields than decision 2's added 1,215 bytes to 9,255 (EXECUTED, the same probe). The structured reply is built by hand in each `_project_*` (READ, `src/vfs/mcp/reply.py`), so the field would be advertised and never sent.
- **A program is handed the payload of every verb it calls** (READ, `src/vfs/programs/door.py:563`, `:707-709`), so a declared `job` would reach it, id and all (EXECUTED, what a resumed call digests as).
- **One command of a line may be several verb calls.** `rm` of three paths removed the first two and was refused the third (EXECUTED, the same).
- **Layers are linted.** Every module of `src/vfs` has a rung in `LAYERS`, and an import of either kind points down (READ, `tests/lint/test_code_shape.py:74-120`, `:585-590`).

## The problem

The later parts pass values to each other: a question to a person, an answer back, a job to a caller, a call to a store. None has a type in the tree. Three things go wrong if each part makes its own.

- **What was approved is not what is done.** A call kept loosely comes back with a list for a tuple, a path spelt another way, or a value whose class lies. The person approved one thing and the resume does another.
- **An agent is told how to get round a person.** The words of a refusal are the only control over what an agent tries next. They must say the step was not done, and must not name a job.
- **A preview can be forged.** A person reads text that came from a file an agent wrote. A control character or a bidirectional override in that text can hide a line.

At the reference deployment a stopped call can be a batch of 10,000 files, 40 MB at the median. Its form must hold that without growing it by a third, and equal calls must digest alike, although each `Entry` is stamped with a new time.

## Decisions

### The values

### 1. The values are frozen, keyword-only dataclasses in one leaf module, `src/vfs/jobs/values.py`

`Cancel`, `Interrupt`, `Job`, `PreviewedEntry` and `StepPreview` are stdlib dataclasses with `frozen=True` and `slots=True`. All but `Cancel` are `kw_only=True`, so that a later field moves none, as `Rewind` is (READ, `src/vfs/session_records.py`, `class Rewind`). `Approval` is a frozen pydantic model, because it checks an answer, and `Choice` is a frozen dataclass; both are in `src/vfs/jobs/schemas.py`. `JobPage` is in `src/vfs/jobs/listing.py`.

`src/vfs/jobs/__init__.py` holds a docstring and imports nothing. The envelope imports `vfs.jobs.values`, so that module may import only what lies beneath the envelope: `vfs.paths` and `vfs.shown` (decision 7).

Reason: a pydantic model cannot hold a field named `schema` without shadowing an attribute of `BaseModel` (EXECUTED, what a job on an answer meets). Pydantic checks and prints a stdlib dataclass held by a model, and the whole job came back equal from a payload, its path a `Path` (EXECUTED, the same).

The rungs, in `LAYERS`: `vfs.shown` and `vfs.once` join the second rung, with `vfs.paths`. `vfs.jobs` joins the rung of `vfs.grammar`. `vfs.jobs.listing` joins the rung of `vfs.exceptions`. `vfs.jobs.saved_call` joins the rung of `vfs.session_ids`, above `vfs.params`.

### 2. A `Job` says what work waits, and it holds an `Interrupt` exactly while it waits

| Field of `Job` | Type | Holds |
|---|---|---|
| `id` | `str` | 32 hexadecimal characters |
| `state` | `JobState` | `interrupted`, `running`, `finished` or `cancelled` |
| `kind` | `JobKind` | `call`, `line`, `tool` or `program` |
| `started_by` | `str` | the id of the actor that made the call |
| `verb` | `str` | the verb of the step it stopped before |
| `path` | `Path \| None` | the first path that step names |
| `paths_count` | `int` | how many paths it names |
| `turn` | `str \| None` | the id of the turn it stopped in, `None` outside a session or a turn |
| `interrupt` | `Interrupt \| None` | the question it waits on |
| `created_at`, `expires_at` | `datetime` | when it was stored and when it lapses, with a zone, in UTC |

`turn` and `interrupt` default to `None`; every other field is required. `JobState` and `JobKind` are `Literal` aliases of the four words each. `__post_init__` raises `ValueError` when `state` is `interrupted` and `interrupt` is `None`, or the other way round.

`program` is in the alias from the start, although spec 6's part 14 makes the first such job, because the plan settles the four kinds and a stored kind must be readable by the build that lists it.

Reason for the check: the words of an interrupted answer come from the question, so a waiting job with none could not be printed.

### 3. An `Interrupt` holds the question, whom it was asked for and the preview, and it does not hold the step

| Field of `Interrupt` | Type | Holds |
|---|---|---|
| `id` | `str` | 32 hexadecimal characters |
| `job_id` | `str` | the job it belongs to |
| `message` | `str` | the text for the person |
| `schema` | `dict[str, Any]` | the JSON Schema of the answer |
| `raised_by` | `str` | the name of the policy or tool that asked |
| `asked_for` | `tuple[str, ...]` | the ids of the people who may answer, sorted |
| `preview` | `StepPreview \| None` | what the step would do; `None` when it could not be worked out |
| `details` | `dict[str, Any] \| None` | what the asker attached |
| `expires_at` | `datetime` | when the job lapses |

`preview` and `details` default to `None`. One property, `asks_approval`, is `True` when `schema` equals the constant schema of `Approval`.

Two fields differ from the job source. `asked_for` is new: ruling 6 says that a `user` subject of the call answers, and a host must know whom to show the question to. It is never longer than `MAX_SUBJECTS`, 64.

`step` is dropped. Decided 2026-12-25: the plan gives `Step` no JSON form, and a step holds the caller's authority and every body of a batch. A listed job would then carry one or both. The verb, the path and the count are on the `Job`. What the arguments were is the preview's to show, for every verb and not only for the seven of the job source: a person asked about `grant` or `exec` must see the level or the words. Part 4 builds that preview, and decision 6 gives it the form.

### 4. `Approval`, `Choice` and any type pydantic can check are read through one class, `AnswerSchema`

`AnswerSchema.of(schema)` in `src/vfs/jobs/schemas.py` is not exported. Part 4's `interrupt` makes one, and part 5's check uses it. It has three members.

- `json_schema`: the `dict` stored and shown. For `Approval` it is `APPROVAL_SCHEMA`: `{'title': 'Approval', 'anyOf': [{'type': 'boolean'}, {'type': 'object', 'properties': {'approved': {'type': 'boolean'}, 'reason': {'type': ['string', 'null']}}, 'required': ['approved']}]}`. For a `Choice` it is `{'title': 'Choice', 'type': 'string', 'enum': [...]}`. For any other type it is pydantic's.
- `check(answer) -> bytes`: checks a value in pydantic's Python mode, writes it as JSON, reads that JSON back, and returns the JSON. It raises `ValueError` for a value that does not fit, one that JSON does not give back, such as an infinity, and one over `ANSWER_BYTES`.
- `read(stored: bytes) -> object`: the value in pydantic's JSON mode. It is what `interrupt` returns, on every run, so a policy never sees one form of the answer first and another later.

`of` raises `TypeError` for an instance of `Approval`, for a `Cancel`, for `None` and for a mapping, and `ValueError` for a type pydantic cannot check or describe and for a schema over `SCHEMA_BYTES`. Pydantic's own errors there are neither (EXECUTED, what a job on an answer meets), so `of` catches `PydanticUserError` and `pydantic_core.SchemaError`.

The words of a mismatch are `the answer does not fit the question's schema: ` and pydantic's message for the first error, with the place before it when it has one, as `approved: Input should be a valid boolean`. The answer is never repeated.

The constants are in `src/vfs/jobs/values.py`: `APPROVAL_SCHEMA`, which `asks_approval` compares with, `MESSAGE_CHARS` 2,000, `REASON_CHARS` 2,000, `CHOICE_OPTIONS` 100, `CHOICE_CHARS` 255, and `SCHEMA_BYTES`, `DETAILS_BYTES` and `ANSWER_BYTES` 65,536 each. The checks of a message and of details are part 4's, by these constants.

Reason: the job source's decision 10. JSON Schema is what a form is built from, and a class cannot cross a database.

### 5. `Approval` takes a yes, a no or a mapping, refuses everything else, and has no truth value

`Approval(approved: bool, reason: str | None = None)` accepts `True`, `False`, an `Approval`, and a mapping with those two keys. It refuses `"yes"`, `1`, `0`, `None`, `{"approved": 1}` and an unknown key (EXECUTED, what a job on an answer meets). A reason is at most `REASON_CHARS` characters, and a blank one becomes `None`.

`bool()` of an `Approval` raises `TypeError` with "the truth of an approval is ambiguous: use .approved". Decided 2026-12-25: without it `if await interrupt(...)` lets a denial through, since a denied `Approval` is true in a test (EXECUTED, the same). An answer raises for the same reason (READ, `src/vfs/results/envelope.py`, `Outcome.__bool__`).

`Choice(options)` takes a list or a tuple of 1 to 100 distinct strings, each of 1 to 255 characters, and keeps a tuple. A bare `str` and any other type is a `TypeError`; a broken bound is a `ValueError`. Its answer is one of the options.

`Cancel(reason=None)` answers any interrupt and has no schema. Its reason follows the rule of `Approval`'s, by `ValueError`, and a reason that is no string is a `TypeError`.

### 6. A `StepPreview` prints its first line from its verb, then each entry with its lines beneath

`StepPreview` holds `verb`, `entries` (a tuple of `PreviewedEntry`) and `count`, the paths of the whole step, which may exceed the entries listed. `PreviewedEntry` holds `path`, `to` (a `Path` or `None`, where a move or a copy goes), `note` (a `str` or `None`, such as `new`), `lines` (a tuple of `str`) and `more_lines` (an `int`, 0 by default). Only `path` is required.

`str(preview)` is, in this order:

1. The first line, `{verb} {would}: {count} {noun}`. The count is written with thousands separators. With a count of 0 the line ends after `{would}`.
2. A blank line, when an entry is listed.
3. For each entry, two spaces and the path, then ` -> {to}`, then ` ({note})`. Then each of its lines after two spaces, then `  ... and {n} more lines` when `more_lines` is above 0, with `line` for one.
4. `  ... and {n} more`, when `count` exceeds the entries listed.

| Verb | `would` | noun |
|---|---|---|
| `write`, `edit` | `would change` | `file`, `files` |
| `delete` | `would remove` | `path`, `paths` |
| `move` | `would rename` | the same |
| `copy`, `mkdir` | `would create` | the same |
| `restore` | `would bring back` | the same |
| any other | `would run` | the same |

A line is stored as it is to be printed. A changed line is its sign, a space and the text: `- Payment is due in 30 days.` An argument of a call is `name: value`, so `grant` prints `principal: bob` and `level: read` beneath its path. The bounds on entries, lines and characters are the builder's, in part 4.

Decided 2026-12-25: a space after the sign, as the plan's example prints, where the guide and the planned page print none. A line of a file that itself begins with `-` is then still read as one line and its sign.

`PreviewedEntry`, `JobState` and `JobKind` are exported from `vfs` beside the names the plan lists. The docs gate refuses a public signature that names a type no exported name reaches (READ, `scripts/docs_export.py:565-585`), and `ChangeStatus` is exported for the same reason.

### 7. What a person is shown is escaped, so text from a file cannot hide a line of it

`shown_text` escapes control characters but the tab, and format characters such as a bidirectional override (READ, `src/vfs/results/execution.py:469`, `:599-607`). It moves, with `_shown`, to a leaf module, `src/vfs/shown.py`, and `src/vfs/results/execution.py` and `src/vfs/shell/scripts.py` import it from there. It also escapes the line separator and the paragraph separator, `\u2028` and `\u2029`, which it lets through today.

The text of a preview, an interrupt, a job and a page passes every string that a caller or a file gave through it: each line of a message, each name, note and preview line. A newline inside a preview line is escaped like any other control character. The fields themselves hold the text unchanged, for a host that draws its own form.

Reason: the plan's outcome is that what was shown is what is carried out. A path is safe already: one with a control or a bidirectional character is refused (EXECUTED, what a call holds).

### 8. An `Interrupt`, a `Job` and a `JobPage` print as text a person can act on

`str(interrupt)` is three blocks with a blank line between them:

1. The message.
2. `Asked by {raised_by}, for {people}.` Without people it is `Asked by {raised_by}.`
3. The preview's text, when there is one.

`str(job)` is `{verb} {path}: {state}, started by {started_by}, job {id}`, then a blank line and the interrupt's text when it waits. A job with no path prints the verb alone. With more than one path, `{path}` is followed by ` and {n} more`. This text is for a host and names the id. It is not the text of an answer, which decision 11 gives.

`JobPage(rows: tuple[Job, ...], next_after: str | None)` is iterated, indexed and measured as its tuple. `str(page)` is a table with the columns `id`, `state`, `started_by`, `verb`, `path`, `message` and `expires_at`, then `more: after=<key>` when `next_after` is set. A message is cut to 80 characters, the last of them `…`. The time is `isoformat(timespec="seconds")`. An empty page prints `(no jobs)`. The table is drawn by `_markdown_table` of `src/vfs/results/render.py:1159`, which is renamed `markdown_table`, since another module now calls it.

### 9. A principal is printed by its id, and two are named at most

`named(names)` in `src/vfs/shown.py` gives `ann`, `ann and bob`, `ann, bob and 1 other`, `ann, bob and 3 others`. The bound is `NAMED_PRINCIPALS`, 2. It is what prints `{people}` in decision 8 and *who* in decision 13.

Decided 2026-12-25 by the plan: ids are printed. This reverses the job source's rule that a principal's id is in no message. When spec 10's `printed_name` lands, it is called where the values are made, in `answerer_of` (decision 13) and in part 3's reading of a row, and `named` does not change. An error whose sentence then prints a name carries the id under `data`, and a sentence written later from a stored record prints the id, unless the first sentence was kept.

### An answer that waits

### 10. An answer has a `job`, and it is interrupted when that job is

`Outcome` gains `job: SkipJsonSchema[Job | None] = None` and the property `interrupted`, true exactly when `job` is set and its state is `interrupted`.

- **A waiting job and its fact stand together.** A validator that runs after the model is built puts the fact of decision 11 first in `errors` when the job waits and no fatal error of the kind `vfs.interrupted` is there. So `success` is still derived from the errors and nothing else, and a consumer that reads `failures[0]` finds it.
- **`with_job(answer, job)`**, exported from `vfs.results` as `refused` is, gives a copy of any answer with the job set and the same rule kept. It is how parts 4, 5 and 8 set a job. `merge` drops one, so a stop that also carries the refused parts of a batch sets the job after the merge, on the whole answer.
- **A `Run` that gains a waiting job never reports status 0.** `with_job` passes a `Run` through `run_of`, which reads the status from the first fatal error, so it is 126 unless the run already had another.
- **Kept** by `model_copy`, by a mount's rebase in either direction, which changes no path of the job since those are the caller's already, and by `run_of`, which passes `job=answer.job` to the `Run` it makes.
- **Cleared** by `merge`, `merge_branches`, `filter` and the set algebra, as they are built today. `Outcome._demoted` and `Versions._demoted`, which each copy the answer, clear it too, and `Rows._demoted` builds anew and so drops it (EXECUTED for the three as they are, what a resumed call digests as): an answer whose fatal facts became warnings is not waiting. The fact stays in each, so the joined answer is a plain failure.
- **A payload** carries the job and gives it back equal. One that does not validate becomes `None` with one `vfs.internal` fact, a warning on every answer but a `Run`, where it is an error (EXECUTED for the warning, what a job on an answer meets). The fact still fails the answer.

**A kept answer never holds a job.** The replay codec leaves the field out by name: `_plans` skips a name in `_UNKEPT = frozenset({"job"})`, `encode_answer` dumps with `exclude=_UNKEPT` and raises `UnkeptAnswerError("a job", ["job"])` when one is set. The record's format stays 4 and its bytes do not change. Reason: a storage makes the kept answer, and a job is set after the storage has answered.

### 11. The text of an interrupted answer reads "Not approved", and says what was and was not done

`awaiting_answer(job)` in `src/vfs/result_errors.py` builds the fact: the kind `vfs.interrupted`, fatal, the job's path, the message `Not approved`, and the record `{"verb": ..., "message": ..., "approval": ..., "kind": ...}`. `approval` is the interrupt's `asks_approval` and `kind` the job's kind. The record holds no id of a job or an interrupt.

The renderer composes the hint from the record, in `_error_hint` (READ, `src/vfs/results/render.py:942-961`), which already specialises one kind:

- For an approval: `This {verb} needs approval before it can run ("{message}"), and it has not been approved, {ending}`
- For any other schema: `This {verb} needs an answer before it can run ("{message}"), and none has been given, {ending}`

Where the verb is `exec` and the job's kind is not `call`, `before it can run` reads `before it can go on`. Such a question may come from inside a body that has begun.

| The job | The ending |
|---|---|
| of the kind `line` | `so this step was not done. What ran before it stays done, and that may include a part of the same command. Do not run it again or do it another way.` |
| of another kind, its verb in `WRITE_GATED_OPS` | `so nothing was changed. Do not retry it or make the change another way.` |
| of the kind `tool` or `program`, its verb `exec` | `so it was not finished, and no file was changed. Do not retry it or do it another way.` |
| any other | `so it was not run. Do not retry it or do it another way.` |

So the plan's edit prints:

```text
ERROR /contracts/acme.md: Not approved — This edit needs approval before it can run ("Change the contract?"), and it has not been approved, so nothing was changed. Do not retry it or make the change another way. (retry: never)
```

A record that is missing, or whose fields are of other types, falls back to the table's hint, since a peer's fact can hold anything.

Four things differ from the job source. A question that is no approval no longer says "has not been approved", which was not what was asked. The ending of a line no longer says "in the line", because `exec` of a stored script is a job of the kind `line` too. It no longer says that the command was not run: `rm a b c` makes one `delete` for each path, so a stop at the third follows two that removed their files (EXECUTED, what a resumed call digests as). A question from inside the body of a tool or a program has words of its own, since that body ran up to it. "Nothing was changed" and "no file was changed" are true of either: neither may be stopped after it changed a file, by the plan's seam `refusal()`.

### 12. The first interrupted answer turned into text in a process logs one `WARNING`

`to_str` of an interrupted answer logs, on the logger `vfs.results.envelope` and once in a process: `an interrupted result was turned into text; handle it with result.interrupted and resume its job, since an agent that reads this text learns only that the step was not approved`.

`to_str` is defined six times (READ, `src/vfs/results/envelope.py:462` and `:921`, `execution.py:196`, `grants.py:168`, `versions.py:277`, `graph.py:157`). Each calls `note_as_text(self)` of the envelope first. `to_payload` and `to_json` log nothing, and neither does an MCP reply, which renders the errors and not the answer: a served agent is meant to read that text.

The latch is `_Once` of `src/vfs/decisions.py`, which moves to `src/vfs/once.py` as `Once` and is used by both. The module holds it as `_QUESTION_AS_TEXT`, so a test can put a fresh one there.

### 13. The three kinds are members of the vocabulary, and a denial and a cancel name who answered

| Member | Value | Phrase | Hint with no record | `path` means |
|---|---|---|---|---|
| `interrupted` | `vfs.interrupted` | `Not approved` | This step needs approval, and it has not been approved, so it was not done. Do not retry it or do it another way. | the first path the stopped step names |
| `interrupt_denied` | `vfs.interrupt.denied` | `Denied` | This step needed approval, and the principal that answered denied it. | the first path the denied step names |
| `interrupt_cancelled` | `vfs.interrupt.cancelled` | `Cancelled` | This job was waiting for an answer, and the principal that answered cancelled it. | the first path of the step the job was stopped before |

All three have the retry class `never`. No member `vfs.interrupt` is added, by the ruling that lists three. A consumer that wants every decision against the work matches the prefix `vfs.interrupt.`, with its dot.

`denied_by(path, who, reason)` and `cancelled_by(path, who, reason)` stand beside `classified`. `who` is an `Answerer`, a `NamedTuple` of `names`, `others`, `through` and `system`. It is defined in `src/vfs/result_errors.py`, beside `denied_by`, and `src/vfs/authority.py`, which stands above it, imports it from there. `answerer_of(authority)` in `src/vfs/authority.py` makes one: the first two subject ids in sorted order, how many more there are, the actor's id when it is not a subject, and whether it is the system. The record is `{"names": [...], "others": 0, "through": None, "system": False, "reason": None}` with the values filled in.

- The message is the phrase, ` by {who}`, and ` (through {actor})` when `through` is set. The system is `the system`.
- The hints are `This step needed approval, and {who} denied it.` and `This job was waiting for an answer, and {who} cancelled it.`, each followed by ` Reason: {reason}` when there is one.

```text
ERROR /contracts/acme.md: Denied by ann (through desk) — This step needed approval, and ann denied it. Reason: Still in force. (retry: never)
ERROR /contracts/acme.md: Cancelled by the system — This job was waiting for an answer, and the system cancelled it. Reason: The turn was removed. (retry: never)
```

These two do not go through `classified`, whose message is always the phrase, a colon and a detail. They are in its module, so the module still owns every word of a `vfs.*` error.

### 14. Each table keyed by kind gains its rows

| Table | `interrupted` | `interrupt_denied` | `interrupt_cancelled` |
|---|---|---|---|
| `_EXIT_STATUS`, `src/vfs/results/execution.py:51` | 126, by the default | 126, by the default | 130, a new row |
| `ERRNO_OF`, `src/vfs/programs/caller_files.py:98` | `EACCES` | `EACCES` | `ECANCELED` |
| `_HOST_ERROR_TABLE`, `src/vfs/shell/invocation.py:57` | `Permission denied` | `Permission denied` | `Permission denied` |
| `_KIND_TO_EXC`, `src/vfs/exceptions.py` | none | none | none |

126 and 130 are the plan's. A shell command would print `Invalid argument` for a kind the third table does not hold, which is false; `Permission denied` is what it prints for a policy's denial. `raise_if_failed` raises a plain `VFSError` with the answer on it: a question that waits is not a conflict of a write, and a host reads `error.result.job`.

### 15. An MCP reply and the answer a program is handed say a step was not approved, and carry no job

The structured form of a reply holds the fact with its record in `errors`, as it holds every fact, and no field `job`. `SkipJsonSchema` leaves the field and its types out of the one output schema, which stays at 9,255 bytes, while the payload of the answer still round-trips (EXECUTED, what a job on an answer meets). The `_project_*` functions are not changed.

Decided 2026-12-25: a served reply is read by an agent, and an id would be an invitation to look for a way to use it. The same call made again joins the waiting job without any id, and a host that serves vfs lists the jobs in its own process. This corrects the plan's row for this part, which names the reply's structured form as changed.

**A program reads the same way**, since an agent writes a program and reads what it prints. `_payload` of `src/vfs/programs/door.py` clears the job, by `answer.model_copy(update={"job": None})`, before it makes the payload, and the fact stays. The payload leaves out what is `None`, so a program is handed the same keys as today (EXECUTED, what a resumed call digests as).

**No fact of any kind carries a job's id in its `data` or its words**, since a reply and a payload send a fact whole. This corrects the plan's sentence on the join, by which a call that meets a running job is refused "with the job's id in its data": the refusal holds no id. Part 3 answers the word `running` with the job, and part 4, which makes the refusal from it, follows this.

### A call written down

### 16. A `SavedCall` is a verb and its arguments in exact types, with no authority

`SavedCall` in `src/vfs/jobs/saved_call.py` is a frozen dataclass of `op: Op` and `arguments: dict[str, object]`. `SavedCall.of(op, call)` makes one from the mapping `_admit` holds. The module is internal and nothing of it is exported from `vfs`.

- **`authority` is left out.** Whom the call is for is a column of the job's row, in part 3. `via`, the line that made a step, is not an argument and is not kept.
- **Every other argument is kept, `None` and defaults with it.** The mapping already holds the defaults. A default that a later release changes then does not change a call that waits. An argument that a later release adds is absent and takes its default.
- **Each value is made exact by its parameter kind**, by one table with a function for each of the 20 kinds, held whole by `require_all_param_kinds`, as the table of value checks is (READ, `src/vfs/params.py`, `_VALUE_CHECKERS`). The function for `authority` raises.

| Kinds | The exact form |
|---|---|
| `path`; `path_seq`; the keys of `vids` | `Path`, by the routes' own resolution; a tuple of them |
| `str`, `vid`, `request_key`, `version_key` | an exact `str`, by `plain` |
| `str_seq`, `str_set`, `str_map` | a tuple, a `frozenset`, a `dict`, of exact strings; a `str_seq` named `paths` is a tuple of `Path` |
| `bytes`, `int`, `bool`, `range` | `bytes`, `int`, `bool`, `ByteRange` |
| `dict` | JSON's own types in `dict` and `list`, exact |
| `entries`, `edits`, `edges`, `pairs` | a tuple of `Entry`, `EditOperation`, `Edge`, `TwoPathOperation`, each made anew from the fields of the one given |

`Entry` is rebuilt by its own validators, so its hash is measured from the body and not taken from the caller. A relative spelling that an `Entry` or an `Edge` remembers is not kept, since the kernel routes by the absolute path.

A path whose type is exactly `Path` is kept. Any other is made plain text first and then resolved by `resolve_path` of `src/vfs/paths.py`, so a subclass is not kept. `_canonical_path` of `src/vfs/steps.py:901` is not used: it keeps a subclass, and it holds by an `assert` that a path resolves, which here would make an `assert` refuse bad input.

`UnsavableCallError(ValueError)` is raised for what has no exact form, with the shape and the place and never the value: a value in an `exec`'s `arguments` that is not of JSON's types, a tuple among them; a key there that is no string; nesting past what the interpreter recurses; and an entry of bytes that holds no bytes. It is raised as well for a path that does not resolve, for an `Entry` or an `Edge` that its own validators refuse, as one changed after it was built may be, and for an integer, in any argument, too long for JSON's text. Python's own errors there are a `ValidationError`, a plain `ValueError` and a `RecursionError` (EXECUTED, a call written and read back, and what a resumed call digests as). `SavedCall.of`, `encode_call`, `call_digest` and `step_digest` each turn them into this one, so a caller of any of the four catches one class. A tool's call of the first two kinds was refused before `_admit`, so they are met only on a storage with an `exec` of its own. A NaN is kept. It reads back as a NaN and digests alike, though it is equal to nothing. Part 4 turns the error into its refusal that this call cannot be stopped.

### 17. A saved call is a small JSON head followed by the raw bodies

`encode_call(call) -> bytes` and `decode_call(data: bytes) -> SavedCall`. The layout:

1. The tag `vfs.call.1` and a newline.
2. The length of the head, eight bytes, most significant first.
3. The head: ASCII JSON of `op`, `arguments` and `bodies`, the list of the bodies' lengths.
4. The bodies, one after another.

A body is the `content` argument of a `write`, every value of the kind `bytes`, and the text or bytes of each entry. The head holds its position in the list. A text body is UTF-8 with lone surrogates kept. Every other value is in the head: a set as a sorted list, a pair, a range, an edit and an edge as a list of their fields in order, an entry as an object of its fields that are not `None`, but for `parent_dir`, which is computed.

Reason for raw bodies: base64 adds a third to a bytes body, and JSON's escapes double or triple text that is not ASCII. A write of 10,000 files of 4 KiB took 43,946,767 bytes, of which 40,960,000 are the bodies, so a file costs 298 bytes beside its body (EXECUTED, a call written and read back).

Every verb was called with the shapes it takes, 34 calls over all 28. Each read back equal, digested alike, and gave the same answer when the decoded call was made on a second file system seeded the same way (EXECUTED, the same).

### 18. A record that is not what was written is refused, and a changed body is found by the digest

`decode_call` raises `SavedCallError(ValueError)`, with no text of the record in its words, for:

- another tag;
- a head that is not JSON, or lengths that do not add up to the record's own;
- a verb or an argument the table does not hold, or an `authority`;
- a value its type refuses, or a call that `param_violation` refuses.

A record cut short, made longer, of another format, of another verb, with a path that is not valid or a number for a path was refused each time (EXECUTED, the same). Part 5 answers this as `vfs.internal`.

A body whose bytes changed but whose length did not is read, and its digests differ (EXECUTED, the same, and what a resumed call digests as for the body of an entry). No checksum is added to the record. Part 5 compares the `step_digest` of the step with the stored one before it uses an answer, so changed content is asked about again and never written on an old approval.

There is one format and no reader of an earlier one, as the store of kept answers has. A job lapses in 7 days, so a later format may add a reader for that long.

### 19. `call_digest` is over the whole call, `step_digest` leaves out the request key, and each has a body as its hash and no time in it

`call_digest(call) -> str` is `digest(["vfs.call.1", op, arguments])`, 64 hexadecimal characters. The arguments are the exact ones of decision 16, with these spelt otherwise:

- A body is `["text", sha256]` or `["bytes", sha256]`, so a text and the same bytes are two calls.
- An entry is every field but the stamps, the counts and the body. Its measured hash stands for the body. This is the rule of the keyed store, `_UNFINGERPRINTED` (READ, `replays.py`). The set moves to `src/vfs/models/entry.py` as `STAMPED_FIELDS`, exported from `vfs.models`, and both read it.
- An edge is the list of its five fields, an edit of its three.
- A float that is not finite is `["float", "nan"]` or its like. Every other number is JSON's, so `1` and `1.0` differ.

What follows was run (EXECUTED, a call written and read back): a batch built twice, with other times on its entries, has one digest; a changed body changes it; `/a` and `a/` are one path and one digest; two request keys are two digests.

The request key is in `call_digest` because the plan joins on the whole public call, and because a caller that sends two keys has said that it means two calls.

**`step_digest(call) -> str`** is the same digest with the argument `request_key` left out, whether it holds a key or `None`. The two have two uses, and neither can stand in for the other.

| | Over | Used by |
|---|---|---|
| `call_digest` | the public call, before any part was refused | part 3's join, and a running thing's `inputs_digest()` |
| `step_digest` | the call the policies were shown, cut down to the parts that were left | a recorded answer: part 4 stores it, and part 5 compares it |

Reason: the plan sends a resumed call that had no key one made from the job's id. A digest that held the key would then never match, and an approved change would be asked about for ever. Of 34 calls stopped, saved and made again, 14 were given such a key: none of the 14 kept its `call_digest`, and all 34 kept their `step_digest` (EXECUTED, what a resumed call digests as). A policy is shown no key, so nothing that was shown is lost. Every other argument stays, as the columns of a `read` do, which a policy is not shown either: a resume does not change them. A release that adds an argument to a verb does change both digests of a call that waits. Its question is then asked once more, and not for ever, since the new question is stored with the new digest (INFERRED).

A batch of which one mount refused has one `step_digest` for the parts left, equal with and without a key, and another for the whole call (EXECUTED, the same). So part 4 makes `SavedCall.of(op, ...)` a second time over the narrowed call where `narrow` gave one, for this digest alone. What is stored is the whole call.

`digest` feeds the hash one element at a time, so the memory of each does not grow with the batch beyond the canonical form of the entries. Neither reads the body of an entry again, since the entry holds its measured hash.

### 20. The codec is plain functions that a caller sends to the offload pool

`SavedCall.of`, `encode_call`, `decode_call`, `call_digest` and `step_digest` are synchronous and touch no loop. The docstring of each says that a call with bodies is handed to `call_offloaded(offload_pool(), ...)`, as a keyed call's two digests are (READ, `replays.py`, `ReplayStore.prepare`). Nothing in this part calls them outside its tests.

## Cost

| What | Rides on | Arithmetic | Bound |
|---|---|---|---|
| The validator and the field `job` | every answer built, a few a verb call | one comparison with `None` | none needed |
| A verb call that is not stopped | 150,000 a day | no saved call is made | nothing |
| `of`, `encode_call` and the two digests | a stop: 1,500 a day at the plan's 1%, 37,500 at its ceiling | one pass of SHA-256 over the bodies of entries and one copy; a body given as `content` or `data` is hashed once for each digest, and a batch of which a mount refused a part has a second pass over the parts left | the call's own size, which is in memory already |
| `step_digest` at a resume | 1,500 a day; ceiling 37,500 | one pass of SHA-256 over the bodies, since `of` measures each entry anew | the same |
| A program's verb call | the program's own calls | one shallow copy of the answer | the same |
| A stopped write of 10,000 files | a batch that is stopped | 40 MB of bodies and 3 MB of heads | one copy held; no cap is declared |

No statement is added and no lock is taken, so nothing differs between the two engines.

The honest limit: `encode_call` returns one `bytes`, so a stopped batch is held twice while it is written, 5 GB more at the mean file of 0.5 MB. The layout allows better. The head is complete before the first body, so an encoder that yields pages, and holds one at a time, can replace the join without a new format. It is not built, because nothing measured needs it.

## Left as it is

- **`Step`** gains no JSON form, by the plan.
- **`fingerprint_of`** of the keyed store keeps its own form. A changed fingerprint would make a caller's resend read "sent before with other arguments". Only its set of field names is shared.
- **`Principal`** gains no name. That is spec 10's.
- **The MCP reply** and its output schema (decision 15).
- **`vfs.Run`** keeps its name. The plan's `Run` of `src/vfs/jobs/running.py` is another class, made by part 4.

## Tests

Each is written first and seen failing. New files: `tests/jobs/__init__.py`, `test_values.py`, `test_schemas.py`, `test_listing.py`, `test_saved_call.py` in `tests/jobs/`, and `tests/test_shown.py`.

`tests/jobs/test_values.py`:

- `test_a_job_holds_a_question_exactly_while_it_waits`: `ValueError` both ways, and each other state is built with none.
- `test_a_preview_prints_its_verb_its_entries_and_what_it_left_out`: one case for each row of decision 6's table, a move with `to`, a note, `more_lines` of 1 and 3, a count above the entries, a count of 0.
- `test_text_from_a_file_cannot_hide_a_line_of_a_preview`: a line with a newline, an escape, a bidirectional override and `\u2028` prints as one line with the four escapes, and the field is unchanged.
- `test_a_question_prints_its_message_who_asked_for_whom_and_its_preview`: 0, 1, 2 and 5 people.
- `test_a_job_prints_what_waits_and_who_started_it`: with and without a path, a question and more paths.

`tests/jobs/test_schemas.py`:

- `test_an_approval_takes_a_yes_a_no_or_a_mapping_and_nothing_else`: the eleven values of the probe, and a blank reason read as none.
- `test_an_approval_has_no_truth_value`.
- `test_a_choice_and_a_cancel_check_their_bounds`: 0, 1, 100 and 101 options, a repeated one, 255 and 256 characters, a bare string; a reason of 2,000 and 2,001.
- `test_the_two_shipped_schemas_are_the_constants_the_guide_prints`.
- `test_an_answer_reads_back_as_the_value_its_schema_checked`: `Approval`, `Choice`, a model, a `TypedDict`, `datetime`, `list[int]` given `["1", 2]`.
- `test_an_answer_that_does_not_fit_is_refused_without_being_repeated`: a wrong type, an infinity, 65,537 bytes; a marker in the answer is in no message.
- `test_a_schema_that_is_no_type_is_refused`: an `Approval` instance, a `Cancel`, `None`, a mapping, a class pydantic cannot check.

`tests/jobs/test_listing.py`: `test_a_page_is_its_rows_and_prints_as_a_table`: length, index, iteration, a message of 81 characters, the last line with and without a key, an empty page.

`tests/jobs/test_saved_call.py`:

- `test_every_verbs_call_reads_back_equal_and_does_the_same`: the calls of the second probe, captured by a policy-bearing file system at `_admit`, for every key of `STEPS`; each is made again on a second file system and the answers are equal. It fails for a verb with no case.
- `test_a_saved_call_holds_exact_types_and_no_authority`: a `str` whose `__str__` names another path, an `IntEnum`, a `list`, subclasses of `Path`, `Entry` and `Edge`; `type(value) is` for each; no `authority` in the bytes.
- `test_a_shape_with_no_exact_form_is_refused_by_its_place`: a set, a tuple, a key that is an int, deep nesting, an entry of bytes with none, a path that does not resolve, an entry changed after it was built, an integer of 5,000 digits in `arguments` and as a `limit`. Each is an `UnsavableCallError`, and no message holds the value.
- `test_a_nan_reads_back_as_a_nan_and_digests_alike`.
- `test_a_record_that_was_changed_is_refused_or_digests_otherwise`: the eight cases of the probe, and an `authority` added to the head.
- `test_equal_calls_have_one_digest_and_another_call_another`: two batches with other stamps; `/a` and `a/`; an omitted default and the default given; then a changed body, order of entries, verb, request key, text for bytes, and `1` for `1.0`.
- `test_a_key_changes_the_call_digest_and_not_the_step_digest`: over every verb whose rows hold `request_key`: no key, one key and another key give three `call_digest`s and one `step_digest`; for a `write`, changing any other argument changes both.
- `test_a_call_made_again_with_a_key_of_its_own_keeps_its_step_digest`: the calls of `test_every_verbs_call_reads_back_equal_and_does_the_same`, each made again with a key where it takes one and had none; what the second `_admit` holds has the first one's `step_digest`.
- `test_every_field_of_an_entry_is_in_the_digest_or_named_as_left_out`: over `Entry.model_fields`, so a new field is met.
- `test_ten_thousand_files_are_encoded_with_each_body_once` (`slow`): the length is the bodies' and at most 512 bytes a file more; `content_digest` is called once a file in `of`, `call_digest` and `step_digest` together, since the digest reads the hash the entry measured.

`tests/test_shown.py`: `test_a_separator_a_control_and_a_format_character_are_escaped_and_a_tab_is_not`, and `test_two_are_named_and_the_rest_are_counted`.

`tests/results/test_outcome.py`:

- `test_an_answer_with_a_waiting_job_is_interrupted_and_failed`: over every type of `ANSWERS`; one fact, first; not added twice.
- `test_a_copy_a_rebase_and_a_lift_keep_the_job_and_a_merge_drops_it`: `model_copy`, `with_mount`, `without_mount`, `run_of`, `with_job`; `merge`, `merge_branches`, `filter`, the three signs, and `_demoted` of `Outcome`, `Rows` and `Versions`; a `Run` given a waiting job has status 126.
- `test_a_job_survives_the_payload_and_a_malformed_one_is_dropped_and_said`: with and without `exclude_none`.
- `test_the_first_interrupted_answer_turned_into_text_logs_once`: each of the six `to_str`, two calls, one record; `to_payload` and `to_json` none.

`tests/results/test_render.py`:

- `test_an_interrupted_answer_says_what_was_not_done`: the four endings, over every kind of job with `edit`, `read` and `exec`; `go on` for an `exec` of the kinds `line`, `tool` and `program` alone; the ending of a line says that a part of the same command may have run; the two forms of question, a message with a newline on one line, a broken record; the text holds neither the job's id, the interrupt's, nor the word `resume`.
- `test_a_denial_and_a_cancel_name_who_answered`: one, two and three people, an actor, the system, with and without a reason.

`tests/storage/database/test_replays.py`: `test_a_job_is_in_no_kept_answer`: `answer_rules` names none, a kept answer's bytes hold no `"job"`, and an answer with one is refused by its place. `tests/mcp/test_schemas.py`: `test_the_output_schema_names_no_job`. `tests/mcp/test_reply.py`: `test_an_interrupted_reply_names_no_job`: both revisions, neither id in the whole reply, and the record in `errors`. `tests/programs/test_door.py`: `test_a_program_is_handed_no_job`: a router that answers with a waiting job; neither id is in the payload, there is no key `job`, and the fact with its record is in `errors`. `tests/shell/test_refusal_words.py`: `test_a_step_not_approved_prints_permission_denied`. `tests/test_authority.py`: `test_who_answered_is_told_by_ids`. `tests/test_package.py`: `test_the_values_of_a_job_are_exported_from_the_package`.

Existing tests that change, because they count the kinds or name what moves:

- `tests/programs/test_caller_files.py:564` holds 31 and 31: 34 and 34.
- `tests/results/test_execution.py:74` holds 31: 34, with `interrupt_cancelled: 130` in `_EXPECTED`.
- `tests/results/test_outcome.py:59` and `:69` hold the fields of `Run` and of `Outcome`, and `tests/results/test_graph.py:55` those of `Graph`: each gains `job`.
- `tests/documentation/test_programs_page.py`, `test_the_page_gives_each_kind_the_errno_a_program_sees`, needs the three kinds on the page.
- `tests/lint/test_code_shape.py` needs the rungs of decision 1.

No test names `_Once`, `_markdown_table` or `shown_text`, so what moves or is renamed breaks none (READ, by a search of `tests/`).

No Postgres leg is named: no statement and no row changes. No right changes, so there is no leak test of rights; three tests stand in its place, that no id is in the text, in an MCP reply or in what a program is handed.

## Scope

**In.**

- New: `src/vfs/jobs/__init__.py`, `values.py`, `schemas.py`, `listing.py`, `saved_call.py`; `src/vfs/shown.py`; `src/vfs/once.py`; the tests above; `documentation/reference/python-api/jobs.md`.
- Changed: `src/vfs/__init__.py`; `src/vfs/result_errors.py` (`Answerer` with the rest); `src/vfs/authority.py` (`answerer_of`); `src/vfs/decisions.py` (`Once`); `src/vfs/models/entry.py` and `models/__init__.py` (`STAMPED_FIELDS`); `src/vfs/results/__init__.py`, `envelope.py`, `execution.py`, `render.py`, `kinds.py`, `grants.py`, `versions.py`, `graph.py`; `src/vfs/shell/invocation.py` and `scripts.py`; `src/vfs/programs/caller_files.py` and `door.py` (`_payload`); `src/vfs/storage/backends/database/replays.py`; `tests/lint/test_code_shape.py`; the pages below.

It is one pull request, green at its end.

**Out.**

- Storing a job, the caller's authority as a column, and pages: part 3.
- `interrupt`, `require_approval`, the interrupt's id, the question's digest, the checks of a message and of details, the builder of a preview and its bounds, every use of `with_job`, and the refusal, with no job id, of a call that meets a running job: part 4.
- `resume`, `jobs`, `AnswerRefused`, and the answer a damaged record is given: part 5.
- What the shell says of a stopped command beyond the word of decision 14: parts 7 and 8.
- A question whose schema arrives as JSON Schema from a connected server, which `AnswerSchema.of` refuses: part 9.
- Asking an MCP client: part 10.

## What the docs must say

- **`documentation/reference/python-api/jobs.md`**, new, titled "Jobs": one block for each of `Approval`, `Cancel`, `Choice`, `Interrupt`, `Job`, `JobKind`, `JobPage`, `JobState`, `PreviewedEntry` and `StepPreview`. Its first lines say that these are the values of a design being built, that no call is stopped yet, and link [the planned page](../../documentation/reference/planned-api/jobs-and-interrupts.md). It is needed now because an exported name on no page fails the docs gate (READ, `scripts/docs_export.py:548-562`). Part 5 moves the planned page's text into it.
- **`python-api/index.md`** lists the ten names. **`python-api/results.md`** says what `job` and `interrupted` are.
- **The planned page** is corrected where this part decides: the kind `call`, `tool` and `program`; no `step`; `asked_for`; the space after a sign; ids in place of names in "Denial and Cancel" and in the example lines; no `name` on `Principal`; `Choice` and `Approval` as here; `started_by` is the actor; under "What an Agent Reads", what decision 11 says of a line, of a tool and of a program, and that a program is handed no job; the row on a question that is not an approval, which has words of its own.
- **`planned-api/index.md`**: where [part 7 of spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) has landed, the names this part exports leave the row of `jobs-and-interrupts.md` in the index's table in the same commit, since `test_no_name_of_the_planned_index_is_built` refuses a built name there.
- **[The programs page](../../documentation/reference/programs.md)** adds the first two kinds to `EACCES` and the third to `ECANCELED`. **[The shell page](../../documentation/reference/shell.md)** adds the three to the row `Permission denied`.
- **Docstrings**: `ErrorKind` describes the record of each kind, as it does for the others. The module docstring of `saved_call.py` shows the round trip.
- The how-to is not changed. Parts 4 and 5 make it true, and part 8 its step 7, whose sentence that the command was not run is wrong for a command of several calls.

## Earlier decisions this reverses

- The job source's decision 12: `Interrupt.step` is dropped, and its kind `step` is `call`. `asked_for` is added.
- The job source's decision 15: the words for a question that is no approval, the ending of a line, and the words for a tool's or a program's own question.
- The job source's decision 27: ids are printed, `a principal` is never printed, and the record of a waiting job holds no id.
- [The plan](plan.md): the MCP reply's structured form is not changed, and the refusal of a call that meets a running job holds no id (decision 15).
- The ask source's decision 6: `to_payload`, `from_payload` and `canonical` of a step. The codec of a call takes their place, by the plan.

## Not checked

- Nothing was built in the tree. The codec and the values were run as prototypes in the probes, and the renderer, the validator, `with_job` and the move of `shown_text` were not run.
- That a tool or a program asks from inside its body, and what is then true of its files, is the plan's word, from its parts 4 and 9. No such question can be asked today.
- The existing tests that break were found by reading for tests that count kinds, hold the fields of an answer or import what moves. No suite was run.
- The docs gate was read and not run. How the page shows an annotation written with `SkipJsonSchema` was not seen.
- The probe's `exec` of `/bin/true` reached `_admit` and then ran out its line's deadline on a busy machine; that was not looked into.
- An `exec` of a storage's own, with arguments that are not JSON, was not called.
- Every probe ran on SQLite in memory. No storage behaviour changes, so none ran on Postgres.
- The share of calls that a policy stops is the plan's assumption.

## Choices to confirm

1. **An MCP reply and the answer a program is handed carry no job and no job id.** The other side sends `job` in both, so that a client's or a program's own code can show the question. Taken because an agent reads both, and a field can be added later.
2. **`started_by` is the actor's id, and `asked_for` the people's.** The other side prints one text for both, such as "ann, through assistant". Taken because a host needs the ids apart, to route a question.
3. **`Interrupt` does not hold the step.** The other side holds a `Step`, for a host that decides by its fields. Taken because it would carry the caller's authority and every body, and a field can be added later.
4. **An interrupted or denied answer raises a plain `VFSError` under `raise_if_failed`.** The other side adds an exception class. Taken because the answer is on the exception, and a subclass can be added later.
5. **`bool()` of an `Approval` raises.** The other side gives it the truth of `approved`. Taken because an error can be turned into a value later, and a value that code relies on cannot be turned into an error.
6. **A request key is part of what makes two calls one.** The other side leaves it out, so that a retry under a new key joins the waiting job. Taken because a key is a caller's own name for one call.

## One line

A job, its question and its answers are frozen values that print safely by id, an interrupted answer reads "Not approved" and tells an agent nothing about resuming, and any verb's call becomes bytes and comes back equal, in exact types, with one digest for equal calls and one for the step an answer was given to.
