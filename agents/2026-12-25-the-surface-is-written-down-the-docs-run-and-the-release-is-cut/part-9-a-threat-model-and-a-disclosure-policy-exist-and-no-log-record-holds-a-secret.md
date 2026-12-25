# A threat model and a disclosure policy exist and no log record holds a secret

Written on 2026-12-25 against `dev` at `0b0dbfda`, reviewed twice on 2026-12-25; every finding is answered in the text ([the review](reviews/part-9-spec-review.md)). Nothing is built. It is part 9 of [the plan](plan.md), which writes out spec 10 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories R8 and X7 (criterion 2, and criterion 3 in a new place) of [the roadmap](../../context/standards/roadmap.md), both gate b. Its sources are those two stories; [the YoloFS memo](../../context/research/2026-09-04-yolofs-agent-native-filesystem-threat-model.md), which R8 names, supplies the list of incidents. It rests on nothing that is not on `dev`. READ marks a fact read in the tree, EXECUTED a fact a probe or a command answered, INFERRED reasoning. A claim about the tree with no mark is READ.

## The outcome wanted

- **Someone who finds a hole** opens `SECURITY.md`, learns where to report it privately, and knows that an answer comes within seven days.
- **A host developer, or whoever reviews the host's security,** opens `THREAT_MODEL.md` and reads, in a few minutes, where VFS is a wall and where it is a convention, what it does not defend against, and which test holds each claim.
- **An operator** can send the `vfs` loggers to a shared log store. No record holds a file's body, a caller's token or a server's credential. A tool that fails while it holds one is logged by the type of the exception and the line that raised it.

```
ERROR vfs.tools: tool fetch_note failed:
Traceback (most recent call last; each exception's message is left out):
  File "/srv/app/tools.py", line 12, in fetch_note
    reply.raise_for_status()
  File "/srv/app/.venv/lib/python3.13/site-packages/httpx/_models.py", line 829, in raise_for_status
    raise HTTPStatusError(message, request=request, response=self)
httpx.HTTPStatusError
```

Today the last line of that record is the message, and the message is `Client error '401 Unauthorized' for url 'https://api.example/v1?key=...'` with the key in it.

## Builds on

- **The loggers of X7, built.** Each module logs on `logging.getLogger(__name__)`, no module prints, and a lint test holds both (`tests/lint/test_code_shape.py:853`).
- **The engine's code under `vfs.engine_error`, built** (`src/vfs/storage/backends/database/failures.py:80`, `src/vfs/result_errors.py:45`). It is read from the driver's error and never from its text.
- **The filter on the MCP client's loggers, built** (`src/vfs/mcp_servers/carrier.py:67-86`, `:295-317`). It drops the records of the HTTP library and of the MCP client made inside a credentialed connection.
- **Part 7 of the plan**, not built. It moves `vfs-does-not-authenticate.md` to `documentation/explanation/`, and its test runs the Python blocks of every page. Either part may land first; decision 14 says what changes for the link, and decision 11 for the runner of a page's blocks.
- **Part 10** links the three documents from the README, and **part 11** writes the release's steps. Both land after this part.

## Terms

- *A record*: one `logging.LogRecord` of a logger named `vfs` or beneath it, as a handler formats it, its traceback included.
- *An exception's words*: its message, its notes, and what `str()` or `repr()` of it prints.
- *A secret*: a file's body, a token a caller sent, a credential a server is sent, a database password, or an argument of a tool.
- *A name*: a path, or the name of a tool, a policy, a server, a session, a mount or a file on the host. A name is not a secret here, and records hold names.
- *A planted secret*: a string a test puts where a secret goes, and then looks for.

## What the code does today

The probes are under [probes/part-9/](probes/part-9/).

**There are 71 calls that write a record, in 21 modules**: 45 warnings, 13 errors, 1 exception, 2 infos and 10 debugs (EXECUTED, [every place VFS writes a log record](probes/part-9/part_9_every_place_vfs_writes_a_log_record_output.md)). Most hold names, counts and type names. The places that hold more:

| Place | What it writes | Whose words they are |
|---|---|---|
| `src/vfs/catalogue.py:507, 577, 581, 931, 935, 955` | `traceback.format_exc()` of a tool's body, its validator or its return (`:1162`) | The host's tool, which holds the caller's arguments |
| `src/vfs/decisions.py:228`, from `src/vfs/judging.py:127` | A traceback, for a policy that raised | The host's policy, which holds the step and so the body |
| `src/vfs/programs/limits.py:429` | `exc_info=` of a run that failed | VFS or wasiverse, with a file call's data in reach |
| `src/vfs/programs/words.py:313` | The first fault's type and message, from `src/vfs/programs/door.py:565` or from wasiverse's `FileFault.error` | The same |
| `src/vfs/kernel_store/behind.py:594, 604`, `src/vfs/kernel_store/destroy.py:232` | The message of a failed flush or pass | The database driver |
| `src/vfs/call_log.py:320, 559, 709` | `exc_info=True` | VFS, while it holds a call's arguments and output |
| `src/vfs/base.py:6828`, called from `:6795`, `:6808`, `:6812` | The message of a refused write of `/bin`, or an exception's type and message | The database driver |
| `src/vfs/programs/image.py:121, 134, 155`, `src/vfs/programs/store.py:110, 129` | The message of a failure to load or make the image of Python, or to find a program | wasiverse and the operating system, before any caller's data is read |

**Five failures were made with a planted secret, and all but SQLite's put it in a record** (EXECUTED, [which records carry a planted secret](probes/part-9/part_9_which_records_carry_a_planted_secret_output.md)):

| Failure | Record | Holds the secret |
|---|---|---|
| A tool raises with its argument in the message | `vfs.tools` ERROR | Yes |
| A tool validates its argument with pydantic, and it fails | `vfs.tools` ERROR | Yes: `input_value='planted-...'` |
| A tool's HTTP client names the URL that failed, and the key is in the URL | `vfs.tools` ERROR | Yes |
| A policy raises with the body of a `write` in its message | `vfs.decisions` ERROR | Yes |
| On Postgres, a typed line's row in the call log breaks a `CHECK` constraint | `vfs.kernel_store.behind` ERROR | Yes: `DETAIL: Failing row contains (...)`, the line's text in it |
| On SQLite, a trigger refuses the same row | `vfs.kernel_store.behind` ERROR | No: SQLite's message holds no value |

The second and third need no careless code. A validation error and an HTTP error print their input by default.

**The tests miss this.** `tests/base/test_tools.py:1737-1738` checks a failing tool whose message has no argument in it. `tests/test_decisions.py` and `tests/test_judging.py` read `getMessage()`, which leaves a traceback out. Three tests assert that the words `a secret` are in the record (`tests/programs/test_door.py:722`, `:744`, `tests/programs/test_words.py:792`), and `tests/programs/test_door_runs.py:292` does so where Perl is downloaded.

**The libraries log bodies when a host turns them up** (EXECUTED, the same probe, one `write` and one `read` on SQLite). `sqlalchemy.engine.Engine` holds the body at `INFO` and at `DEBUG`. With SQLAlchemy's `hide_parameters=True` it no longer does at `INFO`, and still does at `DEBUG`, which prints rows. `aiosqlite` holds it at `DEBUG` either way. VFS does not set `hide_parameters` (`src/vfs/storage/backends/database/core.py:154`).

**So do the libraries of two extras, at `DEBUG`** (EXECUTED, [which library loggers hold a body](probes/part-9/part_9_which_library_loggers_hold_a_body_output.md)). `openai._base_client` holds the text that VFS's `OpenAIEmbeddingProvider` sends to be embedded, and a reply's headers. `httpcore.http11`, beneath it, holds a reply's headers. `sse_starlette.sse`, which the `mcp` extra brings, holds the body of a file that `serve()` answers with. At `INFO`, `httpx` holds the URL, and `mcp.server.streamable_http` and `mcp.server.streamable_http_manager` hold a session's id. No record held the API key or the caller's token. On the client's side, `mcp.client.streamable_http` writes each message sent and received at `DEBUG` (`mcp/client/streamable_http.py:191`, `:635` of mcp 2.3.0). A reply that it cannot parse is logged there at `ERROR` with the validation error (`:462`), which prints part of the reply. A notification that it cannot parse is logged at `WARNING`, in the same way, on a logger named `client`, which is not beneath `mcp` (`mcp/client/session.py:71`, `:1477`). Both hold what the server sent, and neither is written inside a credentialed connection (EXECUTED, [what the SDK's client writes at `WARNING`](probes/part-9/part_9_what_the_sdks_client_writes_at_warning_output.md)).

**A database password has its guard.** A record's place is a label and never a URL (`src/vfs/storage/protocol.py:1197-1204`).

**A traceback can be printed without words** (EXECUTED, [a traceback with no words still says where](probes/part-9/part_9_a_traceback_with_no_words_still_says_where_output.md)). For a chain, the standard text held the planted secret three times. The frames and the type names alone held it zero times, and still named every file, line and function. For a group, the members' own frames have to be walked as well (EXECUTED, [a group needs its members' frames](probes/part-9/part_9_a_group_needs_its_members_frames_output.md)). When a task of an `asyncio.TaskGroup` fails, the group's own frames never name the function that raised. With each member walked they do, nested groups included, and no words appear.

**What a writer with the database's password can do** (EXECUTED on SQLite, [the probe](probes/part-9/part_9_what_a_writer_with_the_database_password_can_do_output.md)):

| Changed with plain SQL | What a verb answers |
|---|---|
| A body, its hash left | A `read` of the whole file refuses with `vfs.unavailable.integrity` |
| The same | A `read` of a byte range serves the changed bytes with no error |
| The same | `grep` for a new word finds nothing |
| A body and its hash | A `read` serves the changed text with no error |
| A file's `owner_id`, set to a caller who held nothing | That caller reads the file |

**The documents.** `SECURITY.md` and `THREAT_MODEL.md` do not exist, and no page of `documentation/` lists the loggers. **Private vulnerability reporting is off on the repository** (EXECUTED on 2026-12-25: `gh api repos/ClayGendron/vfs/private-vulnerability-reporting` answers `{"enabled":false}`). The form that the plan names is not there until it is turned on.

## The problem

The claim "governed" is read first by someone who asks where to report a hole, what the thing defends against, and whether its logs may leave the machine. There is no answer to the first two. The honest answer to the third is no today: a failing tool, a failing policy or a refused row writes what a caller stored or sent into the host's log, where no access level applies. At the reference deployment callers make 150,000 calls a day, and one tool that fails on one input in a thousand logs its arguments all day.

## Decisions

### The records

#### 1. No record holds an exception's words, whoever wrote the exception

VFS writes the type of each exception and the frames it passed through. It leaves the message and the notes out. The rule covers a host's tool and a host's policy as well as VFS's own code and the driver's, because the probe shows that ordinary libraries put their input in the message, and VFS cannot tell a message that does from one that does not.

The precedent is the call log. It already drops the message of an internal, unsupported, unavailable or engine error and keeps the class name of a raised exception (`documentation/reference/call-log.md:49`).

What an operator loses is the message. What is left names the file, the line and the function that raised, and the source line. A tool's author who wants the words catches the exception in the tool and logs it on a logger of the host's own. The page of decision 12 says so. This side is listed under Choices to confirm.

#### 2. A new internal module, `src/vfs/failure_text.py`, holds the three functions that put a failure in words

```python
def failure_name(exc: BaseException) -> str: ...
def failure_trace(exc: BaseException) -> str: ...
def refusal_code(error: ResultError) -> str: ...
```

- **`failure_name`** answers the type's qualified name, with its module before it unless the module is `builtins`: `ValueError`, `httpx.HTTPStatusError`. It never calls `str()` or `repr()` on the exception. For an exception group it adds ` of ` and the names of the first 16 members, joined by `, `. A member that is itself a group is named by its type alone, so the name never grows with the depth.
- **`failure_trace`** answers several lines. The first is `Traceback (most recent call last; each exception's message is left out):`. Then, for the exception and each one behind it, come `traceback.format_tb(link.__traceback__, limit=-64)` and the link's `failure_name`. The last line is a name, the last member's where the last link is a group, with no newline after it. Links are joined by a line that reads `raised while handling:`, the newest first. The next link is `__cause__`, or `__context__` where there is no cause and `__suppress_context__` is false. Where a link is a group, each of its first 16 members follows the group's name and comes before the group's own next link. A line that reads `a member of the group:` comes before each member, and then the member's own frames, name and links by the same walk. That line and the member's text are indented by two spaces more than the group, so that a nested group and a cause are each read under what they belong to. The walk stops at 16 links, or at one it has met. The bound is for the whole text, members and links counted together, and so is the set of those met. The text is encoded with `errors="backslashreplace"` and decoded, as `_format_safe_traceback` does today, so a lone surrogate never breaks a handler.
- **`refusal_code`** answers the error's kind and, where `error.data` holds `vfs.engine_error`, the dialect and the first of `sqlstate`, `name` and `code` that is there: `vfs.internal (postgresql 23514)`, `vfs.unavailable (sqlite SQLITE_BUSY)`. A storage that is not VFS's may put anything in `data`. So a member is used only when it has the form `failures.py` gives it: a `dialect` of letters, digits and `_`, a `sqlstate` of five characters of `[0-9A-Z]`, a `name` that matches `SQLITE_[0-9A-Z_]+`, a `code` that is an `int` and no `bool`. With no lawful member it answers the kind alone.

The module is on the rung of `vfs.authority` in `LAYERS` (`tests/lint/test_code_shape.py:74`), above `vfs.result_errors`, which it imports. It is in no `__all__`, so it is not the surface.

A source line is shown because it is code and not data. A secret written as a literal in the source is shown with its line; the page says so.

#### 3. The traceback is text in the message, and no record carries `exc_info`

A record with `exc_info` hands the live exception and its frames to every handler. A handler prints the words from it, and some error reporters also send each frame's local variables, which hold the body. So VFS passes no `exc_info` and no `stack_info`, and never calls `.exception()`.

#### 4. Each place that holds words today is changed as this table says

| Place | After |
|---|---|
| `catalogue.py:1162`, `_format_safe_traceback` | It is renamed `_failed_trace` and returns `failure_trace(failure)`, where `failure = sys.exception()` and an `assert` narrows it. Its seven callers, all in `except` blocks, change by the name alone. The six log calls keep their text. |
| `decisions.py:219`, `log_policy_failure` | `raised: bool` becomes `failure: BaseException \| None = None`. With a failure it writes `_log.error(message + "\n%s", *args, failure_trace(failure), stacklevel=2)`; without one, the warning of today. |
| `judging.py:125`, `_raised(item, step, what="")` | It becomes `_raised(item, step, failure, what="")`. The three `except` blocks that call it bind their exception and pass it. |
| `programs/limits.py:429` | `"%s: the run failed with %s:\n%s"`, with `failure_name(failure)` and `failure_trace(failure)`. |
| `programs/door.py:565` | `DoorFault.error` holds `failure_trace(exc)` for the first fault of a run and `failure_name(exc)` for a later one, with no cut. Only the first is ever logged, and a run may make many calls. |
| `programs/words.py:301-315`, `_faulted` | For the door, the message is `"%s: %s failed inside vfs, and %d more:\n%s"` with the trace. For a file call the last part is the type's name alone, as decision 5 says, after `: ` and with no new line. |
| `kernel_store/behind.py:594, 604` | `outcome.held.recorded` and `cause.recorded`, by decision 6, in place of `.error.message`. `_NEVER` (`:66`) becomes `a flush of %d %s records to the kernel store at %s can never land and they are dropped: %s`, so that a trace comes last. |
| `kernel_store/destroy.py:232` | `failure.recorded` where the failure has that attribute, else `failure_name(failure)`. The line before the call sets `told = getattr(failure, "recorded", None) or failure_name(failure)`, and the call takes `told`: the module imports the store for typing alone, and a real import would be a cycle. |
| `call_log.py:320, 559, 709` | The text of today, then `":\n%s"` and `failure_trace(exc)`. Each `except Exception` binds its exception. `_record_defect` takes it as an argument, and its callers pass it. |
| `base.py:6795, 6808, 6812` | `refusal_code(stored)`; `"; ".join(dict.fromkeys(refusal_code(error) for error in written.errors))`; and `failure_trace(exc)`. |

#### 5. A file call's fault is logged by the type name wasiverse gives, and no further

`FileFault.error` is text that wasiverse made, of the form `TypeError: words`, sometimes with the name of the provider's method and `: ` before it. `_faulted` matches the start of it and writes one name. The match is `(?:[a-z_]+: )?(NAME)(?=: |$)`, where `NAME` is `[A-Za-z_]\w*(?:Error|Exception)` or one of the exact names in the constant `_NAMED_AS_THEY_ARE`: `ExceptionGroup`, `KernelStoreUnavailable`, `StaleSnapshot`, `StorageClosed`, `CommitInDoubt`, `WorkerShortage` and `PoolStopped`. The last six are VFS's own types of a failure that end in neither word. `RunRefused` ends in neither as well, and is left out because it carries a refusal and nothing broke. Any other name is left out too, because a first word before a colon may be part of a message. Where nothing matches, it writes `an error of no named type`. The method and the path are written as today.

#### 6. `KernelStoreUnavailable` says what a record may hold of it, in `recorded`

The class takes a second argument, `recorded: str | None = None`, and keeps it as an attribute whose default is `refusal_code(error)`. So a new raise is safe with no thought. A raise whose detail is VFS's own fixed words passes them, because those words tell the operator what to do:

- the late and the closed refusals (`src/vfs/kernel_store/store.py:321`, `:756`, `:766`, `:839`);
- the format's refusal (`:974`), the schema step's (`:994`) and the first touch's (`:1054`);
- the role that may not write, whose words name the grant to give (`:1064-1073`).

`_classify` (`:1064`) is renamed `_failed`, answers a `KernelStoreUnavailable` in place of a `ResultError`, and passes `recorded` in its privilege branch alone. Its two callers, `:907` and `:1062`, use the answer as it is. The detail at `:909`, `raised {exc!r}`, stays in the error, and its `recorded` is `failure_trace(exc)`: a kind's own code broke, and the trace is what finds it.

The error's `message` is not changed anywhere. An answer or an exception that reaches the host in process says what it said.

#### 7. The words of a failure to find or load a program stay, in a closed list

Five calls keep an exception's words: `image.py:121, 134, 155` and `store.py:110, 129`. The image of Python is made from the host's own files before any caller's run starts, and a missing program's message names the command that restores it. No caller's data is in reach of either (INFERRED from `image.py:107-170` and `store.py:101-140`; the image is made by `shared_wasiverse().make_snapshot("python", packages=True, root=True)`, which takes nothing of a caller's).

The list is `RECORDS_WITH_WORDS` in `tests/lint/allowlist.py`: module and function, each with its reason. It has a sixth entry, `kernel_store/store.py`'s first touch (`:973`), whose words are VFS's own refusal of a format.

#### 8. SQLAlchemy is told to hide parameters, unless the host says otherwise

`merge_engine_arguments` (`src/vfs/storage/backends/database/drivers.py:121`) does `merged.setdefault("hide_parameters", True)`. Both engines, a storage's and the kernel's, are built through it. The parameters of a statement are bodies. This takes them out of `sqlalchemy.engine` at `INFO` and out of the text of every SQLAlchemy error, which a host's own handler may print. A host that debugs a statement passes `engine_arguments={"hide_parameters": False}`. The argument is a default and not a requirement, so another value is not refused. The function's docstring gains one paragraph.

#### 9. VFS sets no level and no filter on a library's logger, but for the credentialed connections of today

`aiosqlite`, `sqlalchemy.engine`, `openai`, `sse_starlette` and `mcp.client.streamable_http` hold bodies at `DEBUG`. All are silent unless a host asks for them. The logging configuration is the host's, as `documentation/how-to/take-vfs-to-production.md` step 8 already says of two others. The page names the loggers of the libraries VFS installs, with its extras or without, that were found to hold a body, a URL, a header, a session's id or part of what a server sent. A block on the page keeps nine of them at `WARNING`, and a test runs that block. The tenth, `client`, writes what it holds at `WARNING` itself, so the page names it apart. So the claim the tests of the records hold is about the `vfs` loggers, and each document says that and no more of the rest than which loggers to keep quiet.

### The tests that hold it

#### 10. A lint test refuses a new call that could write words

`test_no_log_record_takes_an_exceptions_words` in `tests/lint/test_code_shape.py` reads the syntax tree of every module of `src/vfs`. A call is a log call when its attribute is one of `debug`, `info`, `warning`, `error`, `exception`, `critical` and `log`, and the name it is called on holds `log` in any case; a call of `log_policy_failure` counts as well. It is a fault when:

1. it is `.exception(...)`, or has the keyword `exc_info` or `stack_info`;
2. its message is an f-string, or is built with `%` or `.format` in the call;
3. an argument holds a name bound by an enclosing `except ... as`, or one of the names `exc`, `error` and `failure`, or an attribute named `message`, `args`, `detail`, `content`, `data`, `stdout` or `stderr`, and that part is not inside a call of `failure_name`, `failure_trace`, `refusal_code` or `type`. The keyword `failure=` of `log_policy_failure` is let through;
4. or any module but `vfs/failure_text.py` imports `traceback`.

An entry of `RECORDS_WITH_WORDS` admits rule 3 for that function, and an entry that admits nothing fails as stale, as the other lists of that file do. The test has a second node that runs the check over small sources, one for each rule and one for each thing let through, so that the check itself is held.

This test cannot follow a string through a variable. The next one is why that is enough.

#### 11. One test drives each place with a planted secret, and the whole suite is watched for one

`tests/test_log_records.py` makes each failure of decision 4 happen with a planted secret in reach, with the `vfs` logger at `DEBUG`, and looks for it in every record as `logging.Formatter().format` prints it. That reads the traceback, which `getMessage()` does not. Each case also asserts that a record of the expected logger and level was written, so a case that logs nothing fails. A trace shows its lines of source, so each case raises its secret through a variable and never as a literal in the `raise`.

The watch is the story's "over the whole suite":

- **`tests/support/planted.py`** holds `MARK = "planted-7c2b91f0"`, `planted(name: str) -> str`, which answers `f"{name}-{MARK}"`, and `RecordWatch`, a `logging.Handler` that formats each record and keeps the name of the logger and the format string of each that holds `MARK` or a value given to `RecordWatch.watch(value)`. It keeps no secret in what it prints.
- **`tests/conftest.py`** puts one `RecordWatch` on the logger `vfs` for the session, at level `NOTSET`. An autouse fixture empties it before each test and fails the test after it if a record was kept, naming the loggers. A fixture `record_watch` hands it to a test whose secret cannot hold the mark, such as a signed token.
- **The logger's level is not changed**, because many tests assert that no record was written and a `DEBUG` level would write some. The watch therefore sees what each test's own level lets through. The ten `DEBUG` calls are held by `tests/test_log_records.py` and by the lint test.
- **The tests that already hold a secret take theirs from `planted(...)`**: `tests/test_credentials.py`, `tests/test_call_log_text.py` (lines 663, 958, 1011), `tests/test_tool_binding.py` (389), `tests/base/test_tools.py` (1432, 1561), `tests/base/test_authority.py` (197), `tests/mcp_servers/test_leaks.py`, `test_carrier.py`, `test_credentials.py` and `test_proxy.py` (28, 29), `tests/storage/test_named_storages.py` (33), `tests/mcp_servers/test_store.py` (36), `tests/mcp_servers/test_pool.py` (515) and `tests/storage/test_record_place.py` (28). `tests/mcp/test_auth.py` (260, 295) and `tests/mcp/test_serve.py` (1746) hand their signed tokens to `record_watch`. A secret keeps its own name and its own test's assertions. `tests/storage/database/test_failures.py` keeps its constant, since it cuts a prefix of it to the length of a code.

A test that plants nothing is watched for nothing. The page and the threat model say "a test plants secrets and looks for them", and not that every record of every run was searched for every body.

`tests/test_log_records.py::test_the_pages_block_keeps_bodies_out_of_the_libraries_records` holds the block that decision 12 puts under "The Libraries' Loggers". It makes three calls, and makes them twice, each time on a new file system: it writes and reads one file on SQLite, embeds one text through `OpenAIEmbeddingProvider` against a server on the loopback, and serves one `read` through `http_app`. The root logger is at `DEBUG` throughout.

1. First each of the nine loggers is set to `DEBUG`, and the calls are made. The test asserts that a record of each of `sqlalchemy.engine`, `aiosqlite`, `openai` and `sse_starlette`, or of a logger beneath it, holds the planted body. So what the page says of the four is held, and the silence after the block means something. The level is set on each name because SQLAlchemy sets `WARNING` on `sqlalchemy` itself, which hides the root's.
2. Then the test takes the block's source from the page with `fences`, runs it with `exec`, and makes the calls again. No record of any logger holds the planted body. The block is not run through `run_python_fences`, which would put the levels back before the calls.

Both halves were run on a sketch of the block, and answered so (EXECUTED, [what the page's block leaves and quiets](probes/part-9/part_9_what_the_pages_block_leaves_and_quiets_output.md)). The probe shows the shape of the three calls.

**A run of a page puts the libraries' levels back.** A page's block is process-wide, and the runner runs it in the test's own process. After the block has run as `run_python_fences` runs it today, the nine loggers stay at `WARNING`, and of the eight client loggers that `tests/mcp_servers/test_leaks.py` reads, one still writes at `DEBUG` (EXECUTED, the same probe). A test that ran the page would then quiet the loggers that a later test on the same worker reads. So `tests/support/pages.py` gains two names:

- `LIBRARY_LOGGERS`, the nine names in the order of decision 12;
- `library_levels_kept()`, a context manager that saves the level of the root logger and of each of the nine, and puts them back in a `finally`.

The whole body of `run_python_fences` runs inside `library_levels_kept()`, and so does the test of the block. Part 7 moves the inside of `run_python_fences` into `run_cells`. If part 7 has landed first, the body of `run_cells` is what runs inside the helper. If this part lands first, part 7 keeps the helper when it moves the body, and `test_running_the_page_leaves_the_levels_as_they_were` fails if it does not.

### The documents

#### 12. `documentation/reference/logging.md` lists each logger, its levels and what a record holds

It replaces the place X7's criterion 3 names, `docs/reference/storage.md`, because that tree is removed by part 7. The page's title is `Logging`. It is written as prose with one table, by [how we document](../../documentation/maintainers/how-we-document.md). It goes in `documentation/navigation.json` as `/reference/logging`, after `/reference/access-levels` in the same group. Its sections, in order:

1. An opening that says VFS logs on Python's standard loggers beneath `vfs`, adds no handler, sets no level, and that a host which configures nothing still sees warnings on standard error through Python's handler of last resort.
2. **What a Record Never Holds.** A file's body, a token, a credential or a tool's argument. An exception is logged by its type and its frames. The section shows the record at the top of this spec, says that a frame shows its line of source, and says how a tool logs its own words: catch, log on the host's logger, raise again.
3. **What a Record Does Hold.** Paths and names. A path is what a caller typed, so a host that puts a secret in a path has it in its logs.
4. **The Loggers.** The table below.
5. **The Libraries' Loggers.** What each holds and at which level, and a block that keeps the nine at `WARNING`: `sqlalchemy.engine`, `aiosqlite`, `openai`, `httpx`, `httpcore`, `httpx2`, `httpcore2`, `mcp` and `sse_starlette`. The block is one loop over the nine names that calls `logging.getLogger(name).setLevel(logging.WARNING)`, and the page says to run it where the host configures its logging. `openai` holds, at `DEBUG`, the text sent to be embedded. `sse_starlette` holds, at `DEBUG`, each reply that `serve()` streams, file bodies included. `mcp` covers the SDK's server and the client's transport: message bodies and URLs at `DEBUG`, session ids at `INFO`. The section says that `WARNING` does not quiet everything. Outside a credentialed connection, the SDK's client logs a reply it cannot parse at `ERROR` on `mcp.client.streamable_http`, and a notification it cannot parse at `WARNING` on a logger named only `client`. Either record can print part of what the server sent. It says that an embedding client of the host's own has loggers of its own, and to check them. It says that `hide_parameters` is on and how to turn it off, and links step 8 of the production page for the credentialed connections.
6. **The Call Log Is Not a Log File.** The [call log](../../documentation/reference/call-log.md) is a table in the database and does keep what callers typed. One paragraph and a link.

The table, which the test reads:

| Logger | Levels | What its records say |
|---|---|---|
| `vfs.authority` | `DEBUG`, `WARNING` | A call ran as the default authority; the default is the system actor |
| `vfs.base` | `WARNING`, `ERROR` | A session's record could not be ended; an entry of the root is shadowed; a program was run in a forked process |
| `vfs.call_log` | `WARNING`, `ERROR` | The call log failed to record a call, or its clock or its account failed |
| `vfs.decisions` | `WARNING`, `ERROR` | A policy timed out, answered no `Decision`, or raised |
| `vfs.kernel_store.behind` | `INFO`, `WARNING`, `ERROR` | Records written behind are held, dropped, or written again |
| `vfs.kernel_store.destroy` | `WARNING` | A pass that removes old records failed |
| `vfs.kernel_store.sessions` | `WARNING` | Sessions were left closing, or markers were kept |
| `vfs.kernel_store.store` | `WARNING` | Records are kept in memory beside a durable mount, or the tables have another format |
| `vfs.manual_search` | `WARNING` | The tool embedder failed or refused a manual |
| `vfs.mcp.serve` | `WARNING` | An open mount or a tool is served to callers with no name; a caller reached its limit of sessions |
| `vfs.mcp_servers.call` | `DEBUG`, `WARNING` | A thread that checks a server's arguments outlived its call |
| `vfs.mcp_servers.carrier` | `WARNING` | A reply held a credential and was withheld |
| `vfs.mcp_servers.owner` | `WARNING` | A connection was lost, a walk failed, or entries were left out |
| `vfs.mcp_servers.pool` | `WARNING` | The host's credential store failed, or a caller's own token was refused as a credential |
| `vfs.programs` | `WARNING` | The programs' catalogue or files are not right; the variable that trusts copied programs has a wrong value |
| `vfs.programs.image` | `WARNING` | The image of Python was made in memory, or could not be loaded or made |
| `vfs.programs.limits` | `ERROR` | A run of a program failed, or was cancelled and not by VFS |
| `vfs.programs.words` | `ERROR` | A file call or a call through the door failed inside VFS |
| `vfs.storage.backends.database.engine` | `WARNING` | The dialect is not supported, no grammar worker starts, or the stored days differ from the host's |
| `vfs.tool_context` | `DEBUG` | A nested call of a tool raised after its context ended |
| `vfs.tools` | `DEBUG`, `WARNING`, `ERROR` | A tool failed or outlived its call; the tools of `/bin` were not stored |

`tests/documentation/test_logging_page.py` compares the first two columns with the code. It finds each log call as decision 10 does, imports the module, and reads the logger's `name` from the module's attribute. One module logs on a logger it is handed, `vfs.offload`. The test names in one constant the two loggers it is handed, `vfs.tools` and `vfs.mcp_servers.call`, and gives each the levels of the calls in `offload.py`, `DEBUG` and `WARNING`. `log_policy_failure` counts in its own module. The levels a logger may use are documentation and not a promise: `versioning.md` is part 6's, and the wording of messages is outside the surface already.

A second test in that file holds the page's block: `test_running_the_page_leaves_the_levels_as_they_were`. It reads the string constants of the block through `ast` and compares them with `LIBRARY_LOGGERS`. Then it sets the root logger and each of the nine to `DEBUG` with `caplog.set_level`, runs the page through `run_python_fences`, asks for no fault, and asks that each level is still `DEBUG`.

#### 13. `SECURITY.md` is short, and is this text

```markdown
# Security

## Report a vulnerability

Report it privately, through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**, or go to https://github.com/ClayGendron/vfs/security/advisories/new. Please do not open a public issue for it.

If that form does not open for you, open an issue that says only that you have a security report, with no detail, and you will be given a private place to write it.

Say what you did, what happened and what you expected, with the version of `vfs-py`, the version of Python and the database. A short script that shows it is the most useful thing you can send.

## What happens then

- You get an answer within **seven days** that says the report was read. If you hear nothing by then, write again: silence is a mistake and not an answer.
- You are told whether it is accepted as a vulnerability, and why if it is not. No date is promised for a fix.
- The fix is released together with an advisory on GitHub that says which versions are affected. The advisory names you if you want it to.

## Supported versions

From 0.1.0 on, the newest minor release gets security fixes. An older minor release does not, and no 0.0.x release does.

## What counts

[The threat model](THREAT_MODEL.md) says what VFS defends against and what it does not. A way past something it says VFS defends is a vulnerability. If you are not sure, report it.
```

The seven days, the channel and the supported line are the plan's, choice 12 and "What each part rules". The second paragraph is this part's: it covers the time before the setting is on, and a reporter with no GitHub form.

**Turning on private reporting is an act on the repository's settings that a person takes**, under Settings, Security, "Private vulnerability reporting". The pull request's description says so in its first line, and the setting is on before the merge. After it, `gh api repos/ClayGendron/vfs/private-vulnerability-reporting` answers `{"enabled":true}`. No test asks GitHub, because a test does not depend on the network.

#### 14. `THREAT_MODEL.md` says where the wall is, in seven sections and about 1,400 words

It is at the root beside `SECURITY.md`. Its second line reads `Checked against the code on <the day the part is built>.` Its claims are these. Each was read or run at `0b0dbfda`, and the build writes them as prose, a table where one is shown here.

1. **What is protected, and from whom.** The bodies, names and rights of files; the tools a caller may run; the credentials of connected servers. The parties are a caller with some rights who wants more, an agent that acts wrongly, text that tries to steer an agent, a connected server that lies, and a person who holds the database's password.

2. **Three tiers of trust.**

   | Tier | What VFS is | Why |
   |---|---|---|
   | In process | A convention | The host's code names the caller of each call. It can name the system actor, read a private attribute or open the database. VFS judges the caller it is given and does not prove who that is. |
   | On the wire, through `serve()` | A wall | No served tool takes an authority as an argument. Over HTTP the server verifies the token and builds the caller from its claims. A request with no token is refused, unless the host sets `allow_anonymous=True`, and is then a caller with no name. Over stdio the caller is the one the host fixed at the start. The system actor cannot be served. |
   | In a guest: a program or a script run by a line | A wall | A program is WebAssembly with no host folder, network, process or variable. Each file it opens is a verb called as its caller. A stored script runs with the rights of whoever runs it. |

   One scope widens trust. A service whose token holds `vfs:attest-members` may name the members of a room, and the call then runs with only the rights that all of them hold. VFS checks the scope and does not check that those people are in the room, so give that scope only to a service that you trust to say who is there.

   A tool that the host registers is host code, and stands in the first tier whoever calls it. The wall of a guest rests on wasiverse and its WebAssembly engine, and a hole in either is a hole in it. `serve()` speaks plain HTTP, so TLS is put in front of it by the host. It checks open postures once, at the start, and a posture opened later is not noticed.

3. **What is open by default.** A new file system gives everyone `read_write`, a caller with no name included. In process that suits a script. `serve()` refuses to start while a caller with no name could write anywhere or run any tool, unless `allow_open=True`. A mount added with no posture is open under a closed root.

4. **The system actor** passes every rights check and is shown to no policy. It stands for the host's own code. A `default_authority` of the system actor makes every call that names nobody a system call; VFS warns once when such a file system is made, and refuses to serve it.

5. **What VFS does not defend against.**
   - *A person or program that holds the database's password.* It can read every body and change any row, rights included. A `read` of a whole file refuses a body that no longer meets its recorded hash. Nothing notices a body and hash changed together, a changed right, a deleted row, or a `read` of a range of a changed body. Give the password to the host alone, and never to an agent.
   - *Text that steers an agent.* A file's body, a tool's manual and a server's reply are handed to the agent as they are. VFS does not look for instructions in them. What it does is bound the harm: an agent that is steered holds its caller's rights and no more, and each change is judged. Grant an agent the least it needs, above all `read` on a tool, since `read` runs it.
   - *A caller who may read a secret and then tells it.* VFS judges the read and not what is done with the text.
   - *What a tool does outside.* A message sent or a system changed by a host's tool or a connected server's cannot be taken back by VFS.
   - *Data at rest.* Bodies, old versions, the trash and the call log are stored as plain text in the database, and are as safe as it is. A secret written to a file stays in its old versions and in the trash until they are destroyed.
   - *An embedding provider.* It is sent the text that it embeds.
   - *A caller who only wants to be costly.* Lines, programs and tools have budgets, and an HTTP caller has at most 64 older-protocol sessions. VFS has no limit on the rate of calls and no quota on what is stored.
   - *That a mount exists.* Its path is shown to every caller who may list the directory it is in.

6. **What is logged, and what is kept.** No record of a `vfs` logger holds a body, a token, a credential or a tool's argument; paths and names are held. The libraries' loggers are the host's to keep at `WARNING`, and some of them hold file bodies at `DEBUG`. The call log is a table in the database and keeps what callers typed and the first 8,192 characters of what a line printed, unless `log_text=False`. Links to `logging.md` and the call log's page.

7. **The ways agents have damaged files, and which of them VFS closes.** The rows are the causes and the two impacts of the YoloFS study of 290 reports (arXiv 2604.13536), cited by name with no counts.

   | Cause or impact | In VFS |
   |---|---|
   | The model takes a wrong action | In part. It is not prevented. A deleted file is in the trash and a replaced body is a version, each for a stated number of days. |
   | The model does not follow instructions | In part. Rights and policies are enforced by code and not by a prompt. |
   | Text injected into the model | In part, as section 5 says. |
   | Rules on file tools that a shell command goes around | Closed inside VFS: each word of its shell and each program reaches files through the same verbs. An agent that also has the host's shell is outside it. |
   | Filters that read the command and not its effect | Closed inside VFS: what is judged is the operation and the path. |
   | A sandbox that is too tight or too loose | Not addressed for the host's own tools. |
   | A policy fixed before the run | In part. Grants, postures and policies may change while an agent runs. |
   | Approvals a person clicks through, or that do not show the effect | Not closed. VFS does not ask a person yet. |
   | Harm that cannot be undone | In part: a change to a file can be undone until its trash or version is removed, and a tool's act outside cannot. |
   | A leaked secret | In part. A read is judged, and what may be read may be told. |

   The row on approvals is true at `0b0dbfda`: `vfs` exports no `require_approval` (EXECUTED). If spec 3's second part has landed when this part is built, the row says what that part built.

After section 7 comes **What holds each claim**, a table of claims and tests, one row each:

| Claim | Test |
|---|---|
| A hidden file reads as a missing one | `tests/support/grants_contract.py::GrantsContract::test_a_hidden_row_reads_exactly_as_a_missing_one` |
| `grep` never matches inside a hidden file | `tests/support/grants_contract.py::GrantsContract::test_grep_never_matches_inside_a_hidden_row` |
| A call over HTTP with no token is refused by default | `tests/mcp/test_serve.py::test_http_missing_authorization_returns_401` |
| With `allow_anonymous=True` a call with no token is a caller with no name | `tests/mcp/test_serve.py::test_http_allow_anonymous_admits_missing_header_as_anonymous` |
| No served tool takes an authority as an argument | `tests/mcp/test_serve.py::test_tool_schemas_omit_identity_fields` |
| Only a service with the scope may name the members of a room | `tests/mcp/test_serve.py::test_attestation_ineligible_caller_returns_permission_denied` |
| `serve()` refuses an open mount | `tests/mcp/test_serve.py::test_serve_refuses_open_bindings_listing_every_rebased_prefix` |
| `serve()` refuses the system actor as the default | `tests/mcp/test_serve.py::test_serve_rejects_system_default_authority` |
| A served script runs as the caller of the request | `tests/mcp/test_serve.py::test_a_served_exec_runs_a_stored_script_as_the_request_authority` |
| A script runs as whoever runs it | `tests/base/test_exec_scripts.py::test_a_script_with_the_bit_runs_as_its_caller` |
| A program reads and writes as its caller | `tests/programs/test_javascript_runs.py::test_a_stored_program_reads_and_writes_as_its_caller` |
| The system actor is shown to no policy | `tests/base/test_policies.py::test_the_system_authority_is_shown_to_no_policy` |
| A changed body is refused by a whole read | `tests/support/integrity_contract.py::IntegrityContract::test_a_rewritten_body_reads_as_an_integrity_error` |
| A reply that echoes a credential is withheld | `tests/mcp_servers/test_leaks.py::test_a_reply_that_echoes_the_credential_is_withheld` |
| A caller's own token is never forwarded | `tests/mcp/test_serve.py::test_the_token_a_caller_sent_is_not_forwarded` |
| No `vfs` log record holds a planted secret | `tests/test_log_records.py::test_no_record_of_a_failure_holds_a_planted_secret` |

Links go to `documentation/` by relative path. The page on authentication is linked where it stands on the day: `docs/explanation/vfs-does-not-authenticate.md`, or `documentation/explanation/vfs-does-not-authenticate.md` once part 7 has moved it. If this part lands first, part 7 changes the one link; the test below fails until it does.

#### 15. One test holds the links and the named tests, and nothing holds the prose

`tests/documentation/test_security_pages.py` reads the two root files. It checks that every relative link leads to a file, that every test the threat model names is defined in the file named, by reading its syntax tree, and that the threat model has its line `Checked against the code on` with a date. A claim no test can hold, such as what VFS does not defend against, stands on that date. The full security audit in the release's steps reads the page and renews the date.

#### 16. The sentence of the roadmap that calls for a link is left as it is

R8's third criterion asks that the promise of the roadmap's section 1.1 link to the threat model. The plan's choice 7 leaves the roadmap's text unchanged under a dated note. The link goes in the README, by part 10. No line of `context/` changes here.

## Cost

| Added | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| `failure_trace` in place of `format_exc` | Per failed tool, policy or run, a part of 150,000 calls a day | The same walk over the same frames, less the messages; the members of a group are walked as the standard library walks them | 16 links of 64 frames, a group's members counted among the links |
| `failure_trace` kept in a `DoorFault` | Per run, once | One text of the first fault; a later fault keeps a name | One trace a run |
| `refusal_code` | Per failed flush, one a pass | Reads one mapping | None needed |
| `hide_parameters` | Per engine built | A flag. SQLAlchemy formats parameters only for a log record or an error | None needed |
| `RecordWatch` | Per record of the test suite | One format and one search a record. Nothing at run time | None needed |

No statement, table, index, lock or stored column is added, and no read waits on anything new. The two engines get the same records but for the engine's code.

## Left as it is

- **Every answer and every raised exception.** Only records change. A `message` in an answer, `KernelStoreUnavailable`'s text and the call log's rows are as they were.
- **Paths and names in records.** They are what makes a record useful, and the page says they are there.
- **The records of the MCP client and the HTTP library outside a credentialed connection**, which are the host's to set.
- **The `ResourceWarning` of an unclosed store and the `RuntimeWarning` of a foreign loop.** They go through `warnings` and hold a label or a verb.
- **The `INFO` record "written again after 1 failed flushes" that a healthy file system can write with no warning before it** (EXECUTED: the probe saw it in four runs that failed nothing). It holds no secret. Its cause was not looked for.
- **A whole-file `read` is the only one that checks a hash.** Checking a range is a change of cost to `read`, and no part of this.

## Tests

Each is written and seen failing before the code, but for those marked as holding what stands.

| Node | What it pins |
|---|---|
| `tests/test_failure_text.py::test_a_failure_is_named_by_its_type_alone` | A builtin, a library's and a nested type; a group names its members and stops at 16; a member that is a group is named by its type alone; `__str__` and `__repr__` that raise are never called |
| `::test_a_trace_holds_the_frames_and_no_words` | A planted secret in a message, a note, a cause, a context and a group's member is absent; each file, function and type is present, and so is the function that raised inside an `asyncio.TaskGroup`, nested groups included; a suppressed context is left out |
| `::test_a_trace_ends` | A cycle of causes, a member whose cause is its own group, a chain of 100, a group of 100 members, groups nested 100 deep and a recursion of 500 frames give at most 16 links in the whole text and 64 frames a link |
| `::test_a_trace_can_always_be_written_as_utf_8` | A lone surrogate in a type's name |
| `::test_a_refusal_is_told_by_its_kind_and_the_engines_code` | Each member, their order, no data, and a member out of its form, which is left out |
| `tests/test_log_records.py::test_no_record_of_a_failure_holds_a_planted_secret` | One case for each of: a plain tool, an `async` tool, a tool's validator and a tool's return that raise; a policy that raises; a program's run that fails; a fault of a file call; a fault of the door; each of the call log's three defects; a refused and a raised start of `/bin`; a destroy pass that fails; a flush on SQLite that can never land |
| `::test_a_failed_tool_is_logged_with_the_line_that_raised` | The record names the tool, the type and the test's own function, for a plain tool and for an `async` tool that fails in a task of an `asyncio.TaskGroup` |
| `::test_no_record_carries_exc_info` | Over the same cases, `exc_info` and `stack_info` are `None` on every `vfs` record |
| `::test_the_pages_block_keeps_bodies_out_of_the_libraries_records` | Decisions 9 and 12, as said under decision 11: with the nine at `DEBUG`, the four libraries hold the body; after the block, no logger does |
| `tests/programs/test_words.py::test_a_file_calls_fault_is_named_by_its_type_alone` | One case for each form: `TypeError: words`, `read: TypeError: words`, a name with no words, each name of `_NAMED_AS_THEY_ARE`, and `Another: words` and `bad answer: str`, which are `an error of no named type`. The six names of VFS's own are compared with the `__name__` of their classes, so a renamed class fails |
| `tests/kernel_store/test_behind.py::test_a_refused_row_is_logged_by_its_code_and_not_its_text` | On `BOTH_ENGINES`: a row with a planted secret breaks a constraint added to the probe table. The record holds `23514` on Postgres and `SQLITE_CONSTRAINT` within the engine's name on SQLite, and no secret. **This is the Postgres leg**, on asyncpg and psycopg |
| `tests/kernel_store/test_store.py::test_a_store_failure_records_its_code_unless_the_words_are_vfss_own` | `recorded` for a driver's failure, a refused privilege, a wrong format and a closed store |
| `tests/storage/database/test_drivers.py::TestTheEngineArguments::test_parameters_are_hidden_unless_the_host_says_not` | The default on every URL, and `False` kept |
| `tests/storage/database/test_engine.py::test_an_engine_at_info_logs_no_body` | One `write` and one `read` with `sqlalchemy.engine` at `INFO`: some records, none with the planted body |
| `tests/lint/test_code_shape.py::test_no_log_record_takes_an_exceptions_words` and `::test_the_check_of_log_records_finds_each_fault` | Decision 10 |
| `tests/test_suite_guards.py::test_a_record_that_holds_a_planted_secret_fails_its_test` | The watch itself, on a second `RecordWatch` and a logger outside `vfs`, so that this test does not fail by its own record: a record with the mark in its message, one with it in `exc_info`, and one with a watched value are each kept, and the report names the logger and not the secret |
| `tests/documentation/test_logging_page.py::test_the_page_lists_every_logger_and_its_levels` | The table and the code, both ways |
| `::test_running_the_page_leaves_the_levels_as_they_were` | The names in the page's block are `LIBRARY_LOGGERS`, and after `run_python_fences` on the page each level is what it was |
| `tests/documentation/test_security_pages.py::test_every_link_leads_to_a_file`, `::test_every_named_test_exists`, `::test_the_threat_model_says_when_it_was_checked` | Decision 15 |

**Existing tests that change**, each for the reason beside it:

- `tests/test_decisions.py:362-383`: the argument `failure=`, a second part of the message, and no `exc_info`. `tests/test_judging.py:215-244`: the first line of each message is compared, and the types are read from the last.
- `tests/programs/test_limits.py:420`: `HOST_PATH` is the exception's words, so it is asserted absent.
- `tests/programs/test_door.py:722`, `:744`, `tests/programs/test_words.py:792`, `tests/programs/test_door_runs.py:293`: the type is there, and `a secret` is not. `:744` compares the first line of the message and then its last.
- `tests/programs/test_door.py:445-446`: the first fault holds the type and `breaks`, the function that raised, the second is `RuntimeError` alone, and neither holds `a secret`; the bound of 1,000 characters goes.
- `tests/programs/test_door.py:437`, `:735` and `tests/programs/test_door_runs.py:275` raise their words as a literal, which a trace would show as a line of source. Each raises them through a variable.
- `tests/base/test_tools.py:3148`: `RuntimeError` and `__str__`, the function that raised, in place of `no words`.
- `tests/storage/database/test_failures.py:391` and `tests/kernel_store/test_store.py:702-707`: `store._failed(...)`, read through its `.error`. The second also asserts that `recorded` holds the grant's words for the refused privilege, and `vfs.internal (postgresql 42601)` for the defect.
- `tests/base/test_bin_entries.py:228`, `:289`: `vfs.unavailable.backend` in place of the detail. `:274`: `OSError` in place of its words.
- `tests/kernel_store/test_behind.py:521`: `RuntimeError` and `raising`, the function that raised, in place of `this kind's write is broken`. `:390`, which asks for the words of the grant, passes unchanged and holds decision 6.
- `tests/storage/database/test_drivers.py:101`, `:105`, `:113`, `:117`, `:129`, `:172`, `:190`, `:203`: `hide_parameters` joins what is expected.
- `LAYERS` in `tests/lint/test_code_shape.py:74` gains `vfs.failure_text`, and the files of decision 11 take their secrets from `planted`.

## Scope

**In.** `src/vfs/failure_text.py` (new); `src/vfs/catalogue.py`, `decisions.py`, `judging.py`, `call_log.py`, `base.py` (three lines); `src/vfs/programs/limits.py`, `door.py`, `words.py`; `src/vfs/kernel_store/store.py`, `behind.py`, `destroy.py`; `src/vfs/storage/backends/database/drivers.py`; `SECURITY.md`, `THREAT_MODEL.md` and `documentation/reference/logging.md` (new); `documentation/navigation.json` (one line); the pages under "What the docs must say"; the tests above, `tests/support/planted.py`, `tests/support/pages.py` (one constant, one helper and its use), `tests/conftest.py`, `tests/lint/allowlist.py`. One pull request, green at its end. A build order that stays green: the module and its tests, then each group of places with its cases, then the lint test, the watch and the pages.

**Out.**

| Not done | Where it belongs |
|---|---|
| Links from the README | Part 10 |
| The security audit and the renewed date | The release's steps, which part 11 writes |
| Moving the page on authentication | Part 7 |
| A glossary term for a record or a logger | None: the page explains both in place |
| Checking a hash on a `read` of a range, or signing a row so that a changed right shows | No spec. Either is a change to storage with a cost of its own |
| A limit on the rate of calls, or a quota | No spec. The threat model says there is none |
| Asking a person before a step | [Spec 3's second part](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md) |

## What the docs must say

- `documentation/how-to/give-an-agent-a-tool.md:148`: the type and the place of another exception are logged on `vfs.tools`, without its message. Step 7 gains one sentence, that a tool which wants the words in the host's log writes them itself, and a link to the new page. Under "A slow or failed start" (`:357`), the warning has the kind of the failure and the engine's code.
- `documentation/reference/call-log.md:477`: logged once at `ERROR` with where it was raised, and not what it said.
- `documentation/how-to/take-vfs-to-production.md`, step 8: the paragraph on two loggers links the new page, which names the others. The list under "What You Did" is unchanged.
- The docstrings of `log_policy_failure`, `merge_engine_arguments`, `KernelStoreUnavailable`, `DoorFault` and `_faulted`. The parameter `engine_arguments` of the storages says that `hide_parameters` is on by default (`src/vfs/storage/backends/database/backend.py:242`).

## Earlier decisions this reverses

- X7's criterion 3 put the list of levels in `docs/reference/storage.md`. It is a page of its own.
- The words of a tool's, a policy's and a program's failure in the host's log, which the tests named above assert.
- X7's text says one module logs. Twenty-one do.

## Not checked

- No part of the changed code was written, but for the sketch of `failure_trace` in two probes and of `library_levels_kept` in a third. The suite was not run.
- Whether a host's error reporter that reads `exc_info` is in use anywhere. It would stop seeing VFS's failures as exceptions and see them as messages.
- Whether a template or another library that sets a frame's file name can put data in a source line. A frame's line is read from the file named.
- The words `asyncio` writes for a task whose exception nobody read. No such task of VFS's was looked for, and `asyncio` is not a `vfs` logger.
- The probe of SQL written behind VFS's back ran on SQLite alone. The check of a hash is the same code on Postgres.
- What wasiverse's `FileFault.error` holds in every case. Its form is read from its docstring and from what the tests make.
- That no other test of the suite asserts words this part removes. The list was made by reading each use of `caplog`, twice.
- The records of `httpcore2`, and those of the MCP SDK's client at `DEBUG`, were read and not made. `httpcore2` writes them as `httpcore` does, which the probe ran.
- The loggers of the `langchain` and `embed-local` extras. The host hands VFS the client of the first, and the second runs in the process and may download a model.
- Whether a report made through GitHub's form reaches a person: the setting is off, so it was not tried.

## Choices to confirm

1. **Whether a host's own tool and policy are logged without their messages.** Without, so the promise has no exception, or with, since the words are the host's and help it debug. Taken: without. A pydantic or HTTP error prints a caller's input with no careless code, and an option that puts the words back can be added in a patch release, while a promise cannot be narrowed in one.
2. **Whether records carry `exc_info`.** Kept, so an error reporter groups failures by exception, or dropped. Taken: dropped, because a handler prints the words and the locals from it. It can be put back.
3. **Whether SQLAlchemy hides parameters by default.** On, or left to the host. Taken: on, with `engine_arguments` to turn it off. It is a default and one line to undo.
4. **The seven days of `SECURITY.md`.** The plan's choice 12, on the side taken there. Merging this part confirms it.
5. **The way in when GitHub's form is off.** A public issue with no detail, or a mail address. Taken: the issue. No address is on record for the project, and one can be added later.
6. **That private reporting is turned on before the merge.** The setting is off today and only a person can change it. Taken: the pull request waits for it, since `SECURITY.md` names the form.

## One line

`SECURITY.md` says where to report a hole, `THREAT_MODEL.md` says where VFS is a wall and names the test of each claim, and a failure is logged by its type and its place and never by its words.
