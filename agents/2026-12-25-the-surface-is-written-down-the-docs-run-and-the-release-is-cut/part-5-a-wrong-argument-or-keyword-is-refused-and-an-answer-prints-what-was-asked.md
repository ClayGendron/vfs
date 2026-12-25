# A wrong argument or keyword is refused and an answer prints what was asked

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`, reviewed twice on 2026-12-25: every finding of [the review](reviews/part-5-spec-review.md) is answered in the text. Nothing in it is built. It is part 5 of [the plan for the surface, the docs and the release](plan.md), which is the tenth of the ten specs that 0.1.0 waited for. It serves roadmap story K9 at gate b, criterion 3 ([the roadmap](../../context/standards/roadmap.md)): a frozen surface has to refuse what it does not take. It is converted from four drafts and one finding: [`cli`'s arguments](../2026-12-07-a-line-refuses-a-wrong-typed-argument-as-every-verb-does/spec.md), [keywords](../2026-12-07-a-row-or-an-answer-built-in-code-refuses-a-keyword-it-does-not-have/spec.md), [sequences](../2026-12-07-a-sequence-argument-takes-what-its-annotation-admits/spec.md), [a read of bytes](../2026-12-13-a-read-of-a-bytes-file-returns-its-body-when-no-columns-are-named/spec.md), and [the count that is not printed](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), which had no spec. It rests on part 4 of the plan, which lands before it. EXECUTED means a probe printed it, and the probe is named; READ cites `path:line` at `0b0dbfda`; INFERRED is reasoning and says so.

## The outcome wanted

A caller who makes a mistake is told so, and a caller who asks for something is shown it:

```pycon
>>> fs.cli(3, authority=SYSTEM).errors[0].message
'Invalid: cli line must be a string, got int'
>>> fs.stat(paths=deque(["/a.md", "/b.md"]), authority=SYSTEM).success
True
>>> print(fs.grep("ship", paths=["/a.md"], output_mode="count", authority=SYSTEM))
/a.md:2
>>> fs.read("/raw.bin", authority=SYSTEM).one().data
b'\x80\x81'
>>> Entry(path="/a.md", contents="ship")
ValidationError: 1 validation error for Entry
  Value error, Entry has no field named 'contents'; it has content, content_hash, ...
```

- A misspelled keyword is an error at the line that holds it. Today it is lost, and the file is written empty.
- An answer from a newer peer that holds a key this version lacks still reads, and the key is still there.

## Builds on

- **[Part 4](part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md)**, specified and not built. It lands first and moves whole methods within `src/vfs/base.py`, `sync.py`, `session.py`, `sync_session.py` and `src/vfs/storage/protocol.py`. Its decision 3 says "No row of a parameter changes, which leaves part 5's rows as the plan gives them." The line numbers below are those of `0b0dbfda`, so a method is found by its name after part 4 lands.
- **The parameter table**, landed: `PARAMS` (`src/vfs/params.py:157`), `param_violation` (`src/vfs/params.py:343`) and the gate every verb calls, `_gate_params` (`src/vfs/base.py:6323`).
- **The lenient reader of a payload**, landed: `Outcome.from_payload` (`src/vfs/results/envelope.py:386`).
- **Validation context as a private door**, landed: `Entry` already reads a private key, `MEASURED_BODY`, from pydantic's validation context (`src/vfs/models/entry.py:88`).

Parts 2, 3, 6 and 7 land after this one. Part 2 relies on decision 8 for `entry_id`.

## Terms

- **A front** is a public method that is no op: it runs other verbs and has no storage of its own. `cli` is the only one (`FRONT_METHODS`, `src/vfs/ops.py:321`).
- **A row** is a subclass of `Row`. **An answer** is `Outcome` or a subclass. **A part of an answer** is a small model that a row or an answer holds, such as `GrepLine` or `Grant`.
- **Built in code** means by the constructor, or by `model_validate` or `model_validate_json` called with no more than the data. **Read from a payload** means by `from_payload`, or by another of the readers decision 9 names.
- **The rendering** of a bytes file is the text vfs extracted from it. It is served in `content`; the bytes are served in `data`.
- **The mask** of a row is its `populated` set: the fields the read fetched.

## What the code does today

[The first probe](probes/part-5/what_each_case_answers.py) ran every case below on the tree and on a scratch copy that holds this change; [its output](probes/part-5/what_each_case_answers_output.md) shows both. [The change that was tried](probes/part-5/the_change_tried_in_a_copy.diff) is kept as evidence of what works, not as the code to land: it has no docstrings and its names are not the ones decided here. Decisions 6, 18 and 19 were amended after it, and [a second diff](probes/part-5/the_amended_read_tried_in_a_copy.diff), on top of the first, holds what was tried for them; [the fourth probe](probes/part-5/what_a_read_over_mcp_loads.py) ran it ([output](probes/part-5/what_a_read_over_mcp_loads_output.md)).

- **`cli` raises.** A wrong `line`, `cwd` or `stdin` reaches the Rust extension, which raises `TypeError`; one message is ``Can't extract `str` to `Vec` ``. A wrong `authority` raises `AttributeError`. A wrong `limits` is already refused as `vfs.invalid`. Both `fs.cli` and a session's `cli` do this. EXECUTED.
- **A sequence that is no list or tuple is refused.** `paths` is annotated `Sequence[str] | None`, and a `deque` or a `UserList` answers `vfs.invalid`. The check is `isinstance(value, (tuple, list))` (`src/vfs/params.py:477`). EXECUTED. The call log counts such a batch as no path at all: `path_count` 0 (`src/vfs/call_log.py:923`). EXECUTED.
- **A keyword that a model lacks is dropped or kept, and never refused.** A row, a part of an answer, an `Entry` and an `Edge` drop it. An answer keeps it as an extra, because `Outcome` is open (`src/vfs/results/envelope.py:193`). `Rows(row=[...])` is an answer with no rows. EXECUTED.
- **One test already makes the mistake.** `tests/base/test_session_guard.py:612` builds `Rows[Change](op="write", ...)`, where the field is `ops`. [The second probe](probes/part-5/who_builds_a_model_with_a_key_it_lacks.py) read 4,154 constructions of these models in `src/`, `tests/` and the docs' examples, and 32 literal mappings given to `model_validate`. No construction in `src/` names a keyword its model lacks. EXECUTED, [output](probes/part-5/who_builds_a_model_with_a_key_it_lacks_output.md).
- **A count is not printed.** `_render_grep` prints the bare path of a hit that has no lines (`src/vfs/results/render.py:1303`), and a count answer's hits have none. `projection=("lines",)` prints only the note that `lines` is not populated. EXECUTED.
- **A read of a bytes file with no `columns` has no body.** The docstring of `read` promises "the authoritative body column (`content` for text, `data` for bytes)" (`src/vfs/base.py:2106`). `effective_columns` adds `content` alone (`src/vfs/storage/backends/database/reads.py:158`). A read of an earlier version, and a read of a resource under `/mcp`, already return `data` (`src/vfs/storage/backends/database/version_reads.py:689`, `src/vfs/mcp_servers/directory.py:600`). EXECUTED for the version, READ for the resource.

## The problem

Each of the five is a place where the public surface says one thing and does another. An agent's harness that catches `vfs.invalid` for every verb meets a `TypeError` from one method. A type checker passes a `deque` that the call then refuses. A typed-out keyword is lost with no word. A caller that asks for counts prints paths. A caller that reads a bytes file cannot tell an empty answer from a missing one.

The surface is frozen by this plan. After the freeze, turning an accepted keyword into an error breaks a caller, and so does a new column in a default answer. The change is cheap now and costly later.

## Decisions

### The arguments of `cli`

### 1. `cli` is checked against a table of its own, `CLI_PARAMS`, and answers `vfs.invalid`

`src/vfs/params.py` gains `CLI_PARAMS: Final[tuple[ParamSpec, ...]]`, directly under `PARAMS`, with four rows:

| Name | Kind | Required | Nullable | Refusal of a wrong value |
|---|---|---|---|---|
| `line` | `str` | yes | no | `cli line must be a string, got int`; `None` is `cli line is required` |
| `cwd` | `str` | no | no | `cli cwd must be a string, got int` |
| `stdin` | `bytes` | no | no | `cli stdin must be bytes, got str` |
| `authority` | `authority` | no | yes | `cli authority must be an Authority, got str` |

Beside `param_violation` stands `cli_violation(params: Mapping[str, object]) -> str | None`. It walks the rows in order, skips a name `params` does not hold, and returns the first problem that `_check_value` finds. `_check_value` and the checkers take an `op: Op`; their annotation becomes `Op | Literal["cli"]`, and no checker changes for it.

The table is not a key of `PARAMS`. `PARAMS` is keyed by `Op` and is walked by the call log, the wire schemas and the drift tests, and `cli` is deliberately no op (`src/vfs/ops.py:15`). Decided by the plan: "Through a table of its parameters, as the verbs do".

### 2. The check runs first in both bodies of `cli`, before the caller is judged and before any statement

`_run_cli_call` (`src/vfs/base.py:3702`) and `_session_cli` (`src/vfs/base.py:3733`) each call `cli_violation` as their first statement, and answer `refused_line(classified(ErrorKind.invalid, detail=problem))`. The answer is a `Run` with exit status 2 and empty streams, as every line that never started answers (`src/vfs/shell/host.py:272`). The first place is the rule every verb follows: a wrong argument is `invalid` even on a closed kernel (`src/vfs/base.py:6326`). So `cli(3, authority=SYSTEM)` names the line, and not the system actor.

The two bodies serve every face: `VirtualFileSystem`, both sessions and both tool contexts reach one of them.

### 3. `cwd=None` is refused on the file system and means "the session's directory" on a session

`_session_cli` leaves `cwd` out of what it checks when it is `None`, because its signature admits `None`. `fs.cli` does not admit it, and `None` there is `cli cwd must be a string, got NoneType`.

### 4. `limits` and the tool context's `env` are not rows of the table

`ShellBudgets.lower` already refuses a `limits` that is no mapping, an unknown name and a value that is no count, with the names a caller may use (`src/vfs/shell/budgets.py:135`). It refuses them as `vfs.invalid` before the line starts. A second check would say less. `env` is an argument of the private `_tool_cli` alone, and a tool context passes the environment of the call it runs in, which `exec` judged (`src/vfs/tool_context.py:963`, INFERRED).

### 5. A `bytearray` given as `stdin` is refused

It runs today, because the extension reads any buffer. The annotation is `bytes`, and `exec` refuses a `bytearray` for the same argument (`src/vfs/params.py:437`, READ). One rule for one argument name is kept. It is listed under "Choices to confirm".

### The sequences

### 6. Any `Sequence` of strings is taken, and is made a tuple once, before the gate judges it

`src/vfs/params.py` gains two functions beside `normalize_columns`:

- `is_sequence(value: object) -> TypeGuard[Sequence[object]]`: true for a `collections.abc.Sequence` that is no `str`, `bytes`, `bytearray` or `memoryview`. It is the second half of today's `_is_str_set_container` (`src/vfs/params.py:483`), which then calls it.
- `as_tuple(value)`: `tuple(value)` where `is_sequence(value)`, and otherwise the value as it came, so that the gate names its type. It is overloaded: `Sequence[str]` gives `tuple[str, ...]`, and `Sequence[str] | None` gives `tuple[str, ...] | None`.

Each verb reads its sequence arguments through `as_tuple` directly before it builds the `call` mapping that the gate is handed. The gate, the router and the storage then see one value, read once. `_exec_core` already does this for `args`, with the reason in a comment (`src/vfs/base.py:4146`). The arguments:

| Verb | Arguments |
|---|---|
| `read`, `stat`, `versions`, `ls`, `edit`, `delete`, `restore`, `chmod` | `paths` |
| `glob` | `paths`, `ext`, `ext_not`, `globs_not` |
| `grep`, `search` | `paths`, `ext`, `ext_not`, `globs`, `globs_not` |
| `traverse` | `paths`, `edge_types`, `edge_types_not` |
| `exec` and its three siblings (`exec_streams`, `exec_takes_input`, `_exec_core`) | `args` |

In `traverse` this comes before `kwargs` is built, since `kwargs` is what the storage is handed (`src/vfs/base.py:3556`). EXECUTED: the storage is then handed a tuple for a `deque` of `edge_types`.

Two places read the sequence before the verb does, and each takes `as_tuple` too:

- The session guard's `edit` and `delete` (`src/vfs/session_guard.py:390`, `:423`) read `paths` through it as their first statement, since the guard looks up what the session holds for the same paths the verb then changes.
- `_join_path_seq` (`src/vfs/tool_context.py:2269`) does the same before it looks for a relative path. It returns that tuple where every path is absolute, and the list of joined paths otherwise, as today.

EXECUTED: a sequence that counts its walks is walked once by `edit` on the file system, and once by `edit` and by `delete` on a session.

`exec_takes_input` has no gate and answers a yes or no, so there an `args` that is no sequence is still read as no words (`src/vfs/base.py:4024` and `:4045`).

In `src/vfs/params.py`, `_check_str_seq` tests `is_sequence`, and so do the four later tests for a tuple or a list, in `_check_value_rule` (three) and `_present` (one). Its message becomes `{op} {name} must be a sequence of strings, got {type}`, because "a tuple" would now be false. The two comments on `ParamKind` that say "tuple or list of str" (`src/vfs/steps.py:67` and `:70`) say "a sequence of str; a str, bytes, a set and an iterator are refused".

A set, `dict.keys()` and a generator are refused, as the plan rules: the order of the answer follows the order of the argument, and an iterator can be read once only. `entries`, `edits`, `edges` and the pairs of `move` and `copy` already take any iterable and do not change.

### 7. The annotations say `Sequence[str]`, and three neighbours follow the rule

The arguments in the table that are annotated `tuple[str, ...]` or `tuple[str, ...] | list[str]` become `Sequence[str]`, with the same defaults. This is done on `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession`, `Session`, the session guard, `VerbHost` and both tool contexts, and on the shell's `Router` protocol. The storage protocols keep `tuple[str, ...]`, since a storage is always handed a tuple.

Three places outside the table make the same mistake against a `Sequence[str]` annotation, and take `is_sequence`:

- `people_of` (`src/vfs/session_records.py:420`), which reads the `audience` of `fs.session` and the `principals` of `set_members`. Its messages do not change.
- `add_mcp`'s `server` (`src/vfs/mcp_servers/transport.py:370`). Its message (`:398`) says "or a sequence of command words" in place of "or a list/tuple of command words", and it still raises `TypeError`, as every argument of that method does. The docstring at `src/vfs/base.py:1841` says "a non-empty sequence of strings" in place of "a non-empty list or tuple of strings".
- `_summarize_paths` in the call log (`src/vfs/call_log.py:923`), which sees the argument as the caller passed it. It reads the first paths with `itertools.islice`, because a `deque` has no slice.

### The keywords

### 8. One rule refuses a keyword that a model lacks, and it names the keyword

A new module, `src/vfs/models/unknown_keys.py`, holds one function and one constant, neither exported from `vfs`:

- `refuse_unknown_keys(model, data, *, context=None, dropped=frozenset()) -> Any`. Data that is no `dict` is returned as it is, and so is data whose `context` holds the mark of `FROM_PAYLOAD`. A key that is in `dropped` is taken out of a copy. When any other key is no field of `model`, it raises `ValueError`. When every key is a field, `data` itself is returned.
- `FROM_PAYLOAD: Final[dict[str, bool]] = {"vfs.from_payload": True}`, the validation context that marks data as read from a payload.

The message is `{Model} has no field named 'x', 'y'; it has a, b, c`, with both lists sorted. Pydantic wraps it in a `ValidationError`, which is a `ValueError`. Naming what the model has turns a misspelling into its own answer.

Each model calls it from a validator that runs before the fields are read. The models are the 30 that `vfs` exports beside `ResultError`:

- `Entry` and `Edge`, each with a validator of its own that passes no context, so that nothing makes them lenient. For these two, `dropped` is `model_computed_fields`, which today is `parent_dir` for `Entry` and nothing for `Edge`.
- `Row`, inherited by the eight other rows.
- `Outcome`, inherited by the eight other answers. The call is the last line of `_drop_stored_verdict` (`src/vfs/results/envelope.py:202`), after `success` is dropped and `observations` is refused in its own words; that validator gains the `ValidationInfo` argument that holds the context. `Graph`'s own refusal of `rows` still comes first.
- `GrepLine`, `SearchRegion`, `Grant`, `Membership`, `RelabelReport`, `RenderingReport`, `EmbeddingReport`, `RetentionReport`, `SavedStream` and `SavedBlock`, each with the same short validator.

Pydantic's own `extra="forbid"` was not taken. Its message says "Extra inputs are not permitted", and `validation_message` (which `write` answers with) prints the message without the place, so the key would be lost. And the answers need their extras when they are read from a payload. A per-call `extra=` arrived in pydantic 2.12, and the floor of `pyproject.toml` is 2.0.

### 9. A payload is read leniently through four doors, and each passes `FROM_PAYLOAD`

A row then drops the unknown key and an answer keeps it, which is what each does today. The doors:

1. `Outcome.from_payload`, both strict and lenient: `cls.model_validate(payload)`, the envelope in `from_payload_indexed`, and each item in `_validated_indexed` (`src/vfs/results/envelope.py:407`, `:445`, `:1150`). *Strict* there means "raise on a bad value", and a key from a newer peer is no bad value.
2. The reader of an answer kept for a `request_key` (`src/vfs/storage/backends/database/replays.py:692`), because a newer version may have written it.
3. `run_of` (`src/vfs/results/execution.py:549`), which moves the extras of one answer into a `Run`. It becomes `Run.model_validate({...}, context=FROM_PAYLOAD)`.
4. The three constructions in `src/vfs/mcp/testing.py` that spread `**extras` (`:807`, `:835`, `:1109`), changed in the same way. They read a foreign server's reply. With the rule in place and this left out, `test_foreign_is_error_returns_run_with_joined_stderr` failed in the copy. EXECUTED.

`Entry` and `Edge` have no such door.

The context reaches the rows and parts inside an answer, because pydantic hands it to every nested validator. EXECUTED: the row inside a payload keeps to its fields and the envelope keeps `vfs.new`, on both settings of `strict` and through a kept answer.

### 10. A storage that sends a field of its own declares it, or reads it in as a payload

An answer that a storage builds as `Rows[EntryRow](..., trace_token="x")` now raises in the storage. A storage has two ways left. A subclass of the answer that declares the field works for every call with no `request_key`; `run_of` already honours one. An answer built by `Rows[EntryRow].from_payload({...}, strict=True)` keeps the extra and is of the exact type that a kept answer must have (`encode_answer` refuses a subclass, READ in `src/vfs/storage/backends/database/replays.py`). The keywords draft asked for a test that a kept answer may be a subclass; it cannot be, so that test is not carried over. The docstring of `Outcome` says this in two sentences.

### 11. `write` lets the error of a caller's own generator through, and stores nothing

`fs.write(entries=generator)` builds nothing itself when the generator builds the `Entry`. A `ValidationError` raised there is raised out of `write`, as any exception of the caller's own code is today, and no entry of the batch is stored. EXECUTED in the copy: the error is raised and the good entry before it is not there. Where vfs builds the entry from the arguments of a call, the answer stays `vfs.invalid` (`src/vfs/base.py:2465`).

### 12. `ResultError` stays open, and `model_construct` and `model_copy` stay unchecked

`ResultError` keeps an unknown key as an extra (`src/vfs/result_errors.py:488`). It is made by `classified`, whose arguments Python checks, and its extras are how a newer peer's fact rides through a hop. `model_construct` and `model_copy(update=...)` run no validator in pydantic. The hot readers build rows with the first and the rebase uses the second, and both name their fields from the model or from one place. `Version` and `Chunk` are exported by `vfs.models` alone and are built by the storage; they do not change.

### The count

### 13. A hit that has a count and no lines prints `path:count`

In `_render_grep`, a hit with no lines and a `count` prints:

- `path:count` when both `path` and `lines` are in the projection, which is the default;
- the count alone when `lines` is in the projection and `path` is not;
- the path alone when `lines` is not in the projection, as today.

The plan rules the form, "as GNU `grep -c` prints for several files, for one file as for many". It prints in the order of the answer. A projection that names `count` still draws the table. A hit with neither lines nor a count, which is what `output_mode="files"` gives, still prints its path. A hit with both prints its lines.

A file with no match has no line, where GNU prints `path:0`. The answer holds one row for each file that matches, and the text prints what the answer holds.

`_field_unpopulated` counts a hit's `count` as `lines` being present (`src/vfs/results/render.py:1006`), so the note "lines not populated" no longer stands beside a count.

The same function prints a reply over MCP. EXECUTED: a count answer prints `/txt/0.md:1` in the text of a tool's reply ([the third probe](probes/part-5/what_a_read_with_no_columns_costs.py), [output](probes/part-5/what_a_read_with_no_columns_costs_output.md)).

### The read of bytes

### 14. A whole read with no `columns` fetches `data` too, and the choice is made in `read_rows`

`read_rows` (`src/vfs/storage/backends/database/point_reads.py`) is the one place where a database storage picks the columns of a `read` that names none. Over MCP the kernel names them first (decision 19). When `columns` is `None` and there is no `range`, it adds `data` to what `effective_columns` returns. The change is not made in `effective_columns`, because `grep` calls that function with a projection of its own. Its docstring stops saying that only an explicit projection fetches the bytes, and says that `read` adds them.

`content` stays in the answer. For a bytes file it holds the rendering, which callers read today, and dropping it would take something away. So a default read of a rendered bytes file has both.

`stat`, `ls`, `tree`, `glob`, `grep` and `search` never fetch the bytes, and do not change.

### 15. The mask of a text file does not name `data`

`read_rows` takes `data` out of the mask of each row whose `source` is not `bytes`, when it added the column itself. A read that names `data` still has it in the mask, with `None`, as today. This keeps every default answer for a text file exactly as it is. EXECUTED.

### 16. The notes about a rendering stay

A bytes file that waits for its rendering still answers with the `vfs.unavailable` warning beside its bytes. The warning is about the text, and the text is still missing.

### 17. The bytes a default read returns are checked against their hash

`BodyCheck` hashes whichever body a row's `source` names, when it was fetched (`src/vfs/storage/backends/database/integrity.py:493`). So a damaged bytes file is now refused by a default read as `vfs.unavailable.integrity`, as a damaged text file is, and `verify=False` still serves it with a warning. This is what the docstring of `verify` already says of "every whole body". No code is added for it.

### 18. A ranged read with no `columns` still cuts the text

A range cuts one body, and its docstring asks for `columns` naming one (`src/vfs/base.py:2118`). With none named it cuts `content` today, and that stays. Two places cut a whole read, and each must not cut, or even load, the bytes that a default read now holds. Each asks for the text columns by name:

- In `read_rows`, for a profile with no `body_slice`, the inner whole read is asked for `effective_columns(None, content=True)` by name when `columns` is `None` (`src/vfs/storage/backends/database/point_reads.py:102`).
- `read_through` (`src/vfs/storage/slicing.py:103`), for a storage that cuts nothing itself, asks for `TEXT_COLUMNS` when `columns` is `None`.

`TEXT_COLUMNS: Final[frozenset[str]]` stands under `RANGE_FIELDS` in `src/vfs/storage/slicing.py`. It is every field of `EntryRow` but `data`, `populated`, `can_read`, `can_write` and the three range fields, worked out from `EntryRow.model_fields`, so a field added later joins it. `EntryRow` is then imported when the module runs, which makes no cycle (EXECUTED).

The bytes are never loaded, hashed or charged to a byte ceiling, so a range of a rendering is served as today even where the file's own bytes are damaged. EXECUTED on a profile with no `body_slice`, through the kernel: the range of a damaged document's rendering is served with `range_verified` false, and ten rendered documents of 128 KiB under a ceiling of 512 KiB answer ten rows and load no bytes. The rows, masks and errors are those of a read that names no column (EXECUTED in the review, for a text file and a bytes file).

Programs read by range, under a byte ceiling of their own (`src/vfs/programs/door.py:560`, `:596`), so what a program is handed does not change.

### 19. Over MCP a `read` with no `columns` keeps the columns it has today

A reply holds the bytes of an image or a sound within the media budget, and of no other file. Loading any other body costs the call and tells the caller nothing. It would also cut a batch short: the review ran the first form of this decision, and ten rendered documents of 1 MiB in one batch answered three rows, where they answer ten today (EXECUTED there). So the default differs over MCP:

- `VerbCeilings` (`src/vfs/deadline.py`) gains `default_data: bool = True`, which says whether a read that names no column fetches the bytes too. `verb_ceilings` takes the same argument, and a nested block may only turn it off. The class docstring says that this one is a switch and no bound.
- `wire_ceilings()` in `src/vfs/mcp/verb_tool.py` turns it off. The verb tools and the `cli` tool both run under it.
- `read_through` asks for `TEXT_COLUMNS` (decision 18) when a whole read has no `columns` and no `version` and `default_data` is false. A ranged read already cuts the text. Every `read` that the kernel sends to a storage passes there (`src/vfs/storage/dispatch.py:39`), so a storage of any kind is spared the load. EXECUTED: a storage that is no database was handed the 14 names, `data` not among them. `read_rows` needs no test of the switch.

What does not change:

- A caller over MCP that wants an image or a sound names `data` in `columns`, as today.
- A read of a `version` returns its body, one file at a time, as today. Its reply shows no image even now, because a version's row names no media type. EXECUTED: one text block.
- A read of an `/mcp` resource never reaches `read_through`, and still shows its image (`src/vfs/mcp_servers/directory.py:600`, READ).
- A tool that takes a context makes its calls under `no_reply_ceilings` (`src/vfs/catalogue.py:533`), which lifts the switch with the ceilings. It reads as any caller in process does.

EXECUTED in the copy: over MCP, ten rendered documents answer ten rows with their text, load no bytes, and send no statement that names `vfs_blobs`; an image shows when `data` is named; and a tool called under the wire's ceilings is handed the bytes. An image shown by default is what is given up. It can be added later, and could not be taken away. It is listed under "Choices to confirm".

### 20. The printed form of a default read does not change

It is the placeholder, `[binary /raw.bin application/octet-stream 2B v1]`, followed by the rendering where there is one. No byte is printed. EXECUTED.

### 21. The storage contract says it

The docstring of `SupportsRead` (after part 4, `SupportsFileRead`) gains: "With no ``columns`` and no ``range``, each row carries its file's own body: ``content`` for text, and ``data`` for bytes beside any rendering in ``content``." It gains a second sentence: "With a ``range`` and no ``columns``, the slice is of ``content``." A test in the shared storage contract holds each backend to both.

## Cost

Figures are those of the reference deployment in `AGENTS.md`.

- **The tuple.** Per verb call: one pass over the argument. A batch of 10,000 paths copies 10,000 references once. A verb called with a tuple copies nothing.
- **The keyword check.** Per model built in code: one comparison of the mapping's keys with the model's. The multiplier is the file write, 1,050,000 to 1,100,000 a day, and 10,000 in one batch. No statement and no hop. The rows of `read`, `grep`, `search` and `traverse` come from `model_construct` and pay nothing.
- **The default read, in statements.** None is added. The one select that fetches the bodies joins one more table, `vfs_blobs`, by its key. EXECUTED on SQLite and on Postgres 16, as the system actor and as a named caller: one file and 10,000 files each send as many selects as before, and one of them reads a body table. The largest bind count for 10,000 files went from 10,005 to 10,007 on SQLite, and stayed 10,005 on Postgres. The chunking is `membership_budget`, as before.
- **The default read, in bytes.** Per verb call: a read of a bytes file carries 0.3 to 0.7 MB at the mean. INFERRED: if 6,000 of the 150,000 calls a day are such reads made in process, that is about 3 GB a day over all callers. A caller that wants no body names its columns. A default read over MCP loads none (decision 19).
- **The bound.** Over MCP a default read loads no bytes body, and its text is bounded as today. In process nothing bounds a batch, as nothing does for text, and the sum is larger: 10,000 bytes files at 0.3 to 0.7 MB are 3 to 7 GB held at once, where their renderings alone were held before. A pipeline that wants the text names `columns`, or reads in smaller batches, and the docstring of `read` says so.
- **The guard that keeps unreadable bodies in the database.** `_read_body_guard` spends its binds once for each body table (`src/vfs/storage/backends/database/reads.py:1257`). With two tables it stops when the caller's grants cover more than about 127 of the batch's paths and not all of them, where it stopped at about 255. EXECUTED: 150 readable files beside 150 unreadable keep the guard with one body table, at 152 binds, and lose it with two; 150 unreadable files alone cost four binds and keep it. Past that, the body of a file the caller may not read is fetched and dropped before any row is built, as a read that names both columns does today. It is a cost and not a leak.
- **Locks.** None is taken, held longer or waited on.

## Left as it is

- `columns` keeps its own rule: a set or a sequence of strings.
- `validate_projection` keeps a tuple or a list, which is what its annotation says.
- `range` keeps its own check, a tuple or a list of two integers. It is no sequence of strings.
- `Outcome` stays open: an extra read from a payload is served, printed on the wire and kept, as today.
- The shell's own `grep -c` prints from the rows by itself and follows GNU for one file.
- `run_line` and `run_cli` of `vfs.shell` are below the gate and are not checked twice.
- No schema changes: `SCHEMA_FORMAT_VERSION` stays 45.

## Tests

Each is written first, and seen failing but for those named next. Tests 12, 13, 14, 24 and 25 pass today, and so do the first two cases of 26 and all of 22 but `test_a_storage_that_cuts_nothing_serves_the_text_of_a_range_with_no_columns`; they hold what the change must not break. A test written in `tests/support/storage_contract.py` is run as `tests/storage/test_conformance.py::TestSqliteConformance::<name>`, and as `TestPostgresConformance` and `TestPostgresPsycopgConformance` where `VFS_TEST_POSTGRES_URL` is set.

**`cli`**

1. `tests/shell/test_host.py::test_a_wrong_argument_of_cli_is_refused_and_nothing_runs`, new, over `fs`, a session and a tool context, for a wrong `line`, `cwd`, `stdin` and `authority`: a `Run` with exit status 2 and one `vfs.invalid` whose message names the argument. A session and a context give their own authority, so that case is on `fs` alone.
2. `tests/shell/test_host.py::test_a_wrong_line_is_named_before_the_system_actor_and_on_a_closed_kernel`, new.
3. `tests/shell/test_host.py::test_a_wrong_argument_of_a_sessions_cli_sends_no_statement`, new: a spy on the engine counts none.
4. `tests/test_params.py::test_cli_params_match_the_signature_of_cli_but_limits`, new: the drift test of the table, for name, requirement and default.

**Sequences**

5. `tests/test_params.py::test_any_sequence_of_strings_is_taken_and_no_set_or_iterator`, new, over every row of kind `str_seq` and `path_seq`: a `deque` and a `UserList` pass; a set, `dict.keys()`, a generator, a `str` and `bytes` are refused, and so is a `deque` that holds an `int`.
6. `tests/base/test_dispatch.py::test_a_storage_is_handed_a_tuple_read_once`, new: over every argument of the table in decision 6, on the file system, and for `edit` and `delete` on a session. A sequence that counts its iterations is read once, and the recorder storage received a tuple. A second case makes `ls` from a tool context with an absolute path in such a sequence.
7. `tests/base/test_dispatch.py::test_a_generator_of_paths_is_refused_and_never_silently_dropped`, changed: the message says "a sequence of strings". EXECUTED: it fails with the change.
8. `tests/test_params.py::test_every_sequence_of_strings_is_annotated_alike_on_every_face`, new, after `test_columns_is_annotated_alike_on_every_face`.
9. `tests/test_call_log.py::test_a_batch_in_a_deque_is_counted_and_its_paths_are_logged`, new.
10. `tests/base/test_session_make.py::test_an_audience_may_be_any_sequence_and_never_a_set`, new, and one case for a `deque` of command words beside the present tests of `add_mcp`'s `server`.

**Keywords**

11. `tests/models/test_models.py::test_every_model_a_caller_builds_refuses_a_keyword_it_lacks`, new, over the 30 models, for the constructor, `model_validate` and `model_validate_json`: a `ValidationError` whose message holds the model's name and the key. The list is read from `vfs.__all__`, less `ResultError`, so a model exported later must join.
12. `tests/models/test_models.py::test_an_entrys_own_dump_validates_back`, new: `parent_dir` is taken and dropped.
13. `tests/results/test_results.py::TestWireContract::test_a_newer_peers_key_rides_through_from_payload`, new: strict and lenient, on the envelope, on a row and on a `GrepLine`, with no error added.
14. `tests/storage/database/test_replays.py::test_a_kept_answer_with_a_key_this_version_lacks_reads_back`, new.
15. `tests/base/test_dispatch.py::test_a_generator_that_builds_a_bad_entry_raises_out_of_write_and_stores_nothing`, new.
16. Changed: 25 places in tests that build an answer with an extra or a misspelled key, all listed in [the second probe's output](probes/part-5/who_builds_a_model_with_a_key_it_lacks_output.md). The list also holds five that need no change: `tests/ranking/metrics.py:36` is another library's `Run`, two lines name `success`, and two expect the present refusal of an old shape. In `tests/base/test_session_guard.py:612`, `op="write"` becomes `ops=("write",)`. Each of the others becomes `Model.model_validate({...}, context=FROM_PAYLOAD)`. The end of `test_a_stored_answer_reads_back_as_its_verbs_type`, which reads rows of `Change` as bare rows, passes the same context.

**The count**

17. `tests/results/test_render.py::test_a_count_prints_its_path_and_its_count`, new: two files, one file, `("lines",)`, `("path",)` and `("path", "count")`, and no note.
18. `tests/results/test_rows.py::test_a_count_is_a_count_and_never_a_score`, extended: `str()` of the answer is `/a.md:2`.
19. `tests/mcp/test_reply.py::test_a_count_answer_prints_its_counts_over_the_wire`, new.

**Bytes**

20. `tests/support/storage_contract.py::test_a_read_with_no_columns_returns_the_body_each_file_is_stored_as`, new, on both engines: a bytes file and a text file, alone and in one batch; `data` is in the mask of the first alone.
21. `tests/support/storage_contract.py::test_a_rendered_bytes_file_reads_with_its_bytes_and_its_text`, new.
22. `tests/support/storage_contract.py::test_a_range_with_no_columns_cuts_the_text`, new, and `tests/storage/test_slicing.py::test_a_storage_that_cuts_nothing_serves_the_text_of_a_range_with_no_columns`, new, for `read_through`. The second also sees that the storage was handed `TEXT_COLUMNS`. Two more, in `tests/storage/database/test_ranged_reads.py`, run through the kernel on a profile with no `body_slice`: `test_a_range_of_a_rendering_is_served_where_the_bytes_are_damaged`, with `range_verified` false, and `test_a_ranged_batch_is_charged_for_its_renderings_alone`, a batch under a read ceiling that its renderings fit, which is not cut and loads no bytes.
23. `tests/storage/database/test_integrity.py::test_a_damaged_bytes_file_is_refused_by_a_read_with_no_columns`, new, and served with a warning under `verify=False`.
24. The leak test, `tests/storage/database/test_grants_read.py::test_a_default_read_of_an_unreadable_bytes_file_carries_no_byte`, new, on both engines: a caller who may only list it, and one who may not see it, alone, and in a batch of 150 files the caller may read beside 150 it may not, which turns the guard off. No row, no byte in the payload, and the refusal of a text file in the same place.
25. `tests/storage/database/test_reads.py::TestBytesReads::test_a_read_with_no_columns_sends_the_statements_it_sent`, new: a count of statements for 1 and for 10,000 files. It is marked `slow`.
26. `tests/mcp/test_tools.py::test_a_batch_of_rendered_documents_reads_whole_and_loads_no_bytes`, new: ten rendered documents whose bytes pass a lowered `WIRE_READ_BYTES` answer ten rows with their text, and no statement of the call names `vfs_blobs`. A second case names `data` and shows an image. A third reads through a storage that is no database, and sees that it was handed `TEXT_COLUMNS`.
27. Changed, both seen failing in the copy: `tests/storage/database/test_reads.py::TestBytesReads::test_reading_a_pending_binary_warns_and_the_projection_fetches_its_bytes` (the default row now has its bytes) and `tests/storage/database/test_integrity.py::test_many_small_renderings_hop_once_together` (three hashes in place of none, still one hop).
28. `tests/test_deadline.py::test_the_default_body_switch_is_only_ever_turned_off_and_no_reply_ceilings_lifts_it`, new.
29. `tests/base/test_tools.py::test_a_tool_called_over_the_wire_reads_the_bytes_with_no_columns`, new.

Standing unchanged, EXECUTED in the copy: `test_the_bytes_column_is_never_fetched_unless_projected`, which tests `effective_columns` and is renamed `test_the_shared_column_choice_never_adds_the_bytes`; `test_a_default_read_of_a_binary_renders_the_whole_placeholder`; `test_ranged_batch_read_and_column_specific_sizing_under_wire_read_bytes`, which fails under the first form of decision 19 and passes with the amended one; and 18 of the 21 tests that write bytes and read with no `columns`.

## Scope

In:

- `src/vfs/params.py`, `src/vfs/steps.py` (two comments), `src/vfs/call_log.py`, `src/vfs/session_records.py`, `src/vfs/mcp_servers/transport.py`.
- `src/vfs/base.py`, `sync.py`, `session.py`, `sync_session.py`, `session_guard.py`, `tool_context.py`, `src/vfs/shell/invocation.py`.
- `src/vfs/models/unknown_keys.py` (new), `src/vfs/models/entry.py`, `src/vfs/models/edge.py`.
- `src/vfs/deadline.py`, `src/vfs/mcp/verb_tool.py`, `src/vfs/mcp/schemas.py` (one description).
- `src/vfs/results/envelope.py`, `execution.py`, `grants.py`, `maintenance.py`, `render.py`; `src/vfs/mcp/testing.py`.
- `src/vfs/storage/protocol.py` (docstring), `src/vfs/storage/slicing.py`, `src/vfs/storage/backends/database/point_reads.py`, `reads.py` (docstring and the comment on `BODY_FIELDS`), `replays.py`.
- `documentation/reference/python-api/results.md`, `documentation/how-to/expose-over-mcp.md`, and the tests above.

Out:

- The owner on a row, and the test that `entry_id` is refused: part 2.
- The display name in any printed form: part 3.
- The order of methods and the storage families: part 4.
- The list of frozen names and their arguments: part 6, which lands after this and lists what it finds.
- Every other page: part 7.
- A bound on the size of one file read alone over MCP. It is as open for text today, and belongs with the served ceilings in `src/vfs/mcp/verb_tool.py`.
- A typed `limits`, and a check of `add_mcp` that answers instead of raising: no work needs either.

## What the docs must say

- The docstring of `cli` gains "An argument of the wrong type is refused with ``invalid``, and nothing runs."
- The docstring of `grep`: "``output_mode`` picks what comes back for each file: its matching ``lines``, only its path (``files``), or how many matches it has (``count``), which prints as ``path:count``."
- The docstring of `_render_grep` says that a hit of the mode `files` prints its path, and one of the mode `count` prints `path:count`.
- The docstring of `read` is now true of `data`. It gains: "A bytes file also carries its rendering, where it has one, in ``content``." And for `range`: "With no ``columns``, a range cuts ``content``." And for memory: "A batch holds every body it returns in memory; name ``columns`` to leave the bytes out."
- The description of the MCP tool `read` (`src/vfs/mcp/schemas.py:149`) gains: "With no `columns` the raw bytes of a file are left out; name data in `columns` to be shown a supported image or sound." It promises no more than that, because a row on the wire never holds `data` (`src/vfs/mcp/schemas.py:575`, READ).
- `documentation/how-to/expose-over-mcp.md`, after the table of the section on inline images (line 184), gains: "Over `/mcp/verbs`, a `read` with no `columns` leaves the raw bytes of a file out. Name `data` in `columns` to be shown a supported image or a sound: within the budget it comes as an image or audio block. The bytes of any other file are never in a reply."
- The docstring of `Outcome` says that a keyword an answer lacks is refused when it is built in code and kept when it is read by `from_payload`, and what a storage does to send a field of its own. Its class docstring stops saying the model is open with no condition.
- The class docstrings of `Entry` and `Edge` each say that a keyword the model lacks raises.
- `documentation/reference/python-api/results.md`: the example at line 87 prints the count answer itself, `print(counted)`, and its output becomes `/docs/b.md:1`.

## Earlier decisions this reverses

- Decision 11 of [the draft on the row's owner](../2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id/spec.md), which refused `entry_id` on an `Entry` and kept ignoring every other unknown key. The plan reverses it.
- The sequences draft proposed no change to the call log; decision 7 adds it, because a batch would be logged as no path.
- The bytes draft put ranged reads out of scope. Decision 18 keeps their behaviour, and it takes a change in two places to keep it. Decision 19 keeps the default of a read over MCP, where the draft made no difference between callers.

## Not checked

- The whole suite was not run with the change in place. Named tests were run, one process at a time: the ones above, the 118 cases of four tests that touch the gate and the count, and the tests of `tests/mcp/test_inverse.py` that read a foreign reply. The build runs the suite, and it is what shows a keyword passed through `**fields`. Of the 33 constructions that spread a mapping, the eight under `src/` were read: four are decision 9's, and the other four pass only fields.
- The Postgres run was version 16 alone.
- The amended decisions 18 and 19 were run on SQLite alone. With them in the copy, `tests/test_deadline.py`, `tests/storage/test_slicing.py`, `tests/base/test_salvage_read.py`, the tests of `tests/base/test_dispatch.py` that name a read, a range or a slice, three of `tests/mcp/test_tools.py` and three of `tests/storage/database/test_ranged_reads.py` passed, but for the one message that test 7 changes.
- A third-party storage that treats a named column set in some other way than no columns was not looked for. It is handed names today by any caller that gives them.
- The docs site was not built, and `ty` was not run on the overloads of `as_tuple`.
- The share of reads that name a bytes file is not measured anywhere; the 3 GB a day is arithmetic on an assumed count.

## Choices to confirm

- **A default read over MCP leaves the bytes out.** Options: the wire keeps today's default columns, or a default read carries the bytes there too, so that an image shows with no `columns` named. Taken: the wire keeps today's. Reason: a reply holds no byte of any file but an image or a sound, and loading the rest cuts a batch of documents short. What is given up is the image by default, which can be added later and could not be taken away. The plan rules that `read` returns the bytes, and names MCP only in its row of costs.
- **A default read of a bytes file keeps its rendering in `content`.** Options: both bodies, or the bytes alone. Taken: both, because dropping the text would break a caller that reads a PDF's text today.
- **A ranged read with no `columns` still cuts the text.** Options: keep it, or cut the bytes of a bytes file. Taken: keep it, since one range means one thing whatever the file is.
- **`cli` refuses a `bytearray` as `stdin`, which runs today.** Options: refuse, or take any buffer. Taken: refuse, as `exec` does. Taking more later breaks no one.
- **The parts of an answer follow the rule too.** Options: the ten small models refuse an unknown keyword, or only rows and answers do. Taken: all ten, since the plan says one rule for every model a caller builds.
- **A file with no match prints no line in a count.** Options: nothing, or GNU's `path:0`. Taken: nothing, since the answer holds no row for it.

## One line

`cli` refuses a wrong argument as every verb does, any sequence of strings is taken, a keyword a model lacks raises in code and rides through from a payload, a count prints `path:count`, and a read of a bytes file returns its bytes to a caller in process.
