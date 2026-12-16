# `exec` of a connected server's tool sends one call, behind a claim committed first, and the reply is a `Run`

A draft, written on 2026-12-15 against `dev` at `c279eb26`. `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: "Builds on" and "What the code does today" where they name the session spec, the kernel store's format and a `Run`; decision 7, whose digest reuses the canonical writer now on `dev`; decision 11, whose table gains `session_owner_id`; decision 12, which reads `current_session`; decision 17, which moves the format from 7 to 8; decision 22, whose save is a second save beside the one built, and whose line for a call with no folder has new words; decision 23; and the Cost of a saved block. The probe of this part was run again on the merged tree and printed what it printed before but for one line, which now reads "the kernel store's format is 7, and its tables begin with ('vfs_kernel_', 'vfs_session', 'vfs_job', 'vfs_call', 'vfs_audience')". The restated decisions have not been reviewed. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-12-plan-review.md)); this text answered every finding of that review. It was reviewed a second time that day, "Not yet" ([the second review](plan-reviews/part-12-plan-review-2.md)), and this text answers every finding of the second, as the section "Answers to the second review of 2026-12-15" names. It has not been reviewed a third time, and nothing is built. The two rulings its "Choices to confirm" asked for were made on 2026-12-15, each for the side this part took, and are recorded there. It is part 12 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 8 to 11 of [the MCP directory spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md), as changed by rulings 10 and 14 of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), which are rulings 56 and 60 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md). [A probe](probes/part_12_what_one_call_of_a_servers_tool_sends_and_what_comes_back.py) was run on `dev` for the facts below, and [its output](probes/part_12_output.md) is beside it.

## The outcome wanted

An agent runs a connected server's tool the way it runs anything else, and a host can always tell which calls may have reached a server.

- `exec /mcp/maps/tools/geocode --query paris`, from Python, over MCP or as a command of a line, sends the server one `tools/call` and answers a `Run`.
- The text a tool returned is on standard output. An image or a sound it returned is a file in the session's folder, named on standard output by one line.
- A tool that reports its own failure exits 1 with its words on standard error, as a program does.
- Every other failure has one answer and one status, and each says whether the server may have acted.
- A call is never sent twice. Before it is sent, a row that says so is committed; a row with no answer is a call whose outcome is not known.

## Builds on

- **[Part 11](part-11-a-connected-mcp-server-is-a-directory-listed-and-read-by-the-callers-rung-and-nothing-is-called.md)**, drafted and not built: the servers, the owner, the snapshot and the rows. Relied on by number: decision 12, "one task owns one connection for its whole life"; 13, the `MCP_IN_FLIGHT` places; 14, how a broken connection is made again; 18, the immutable snapshot; 25 to 27, the rows and the rights questions; 33, the cleaning of a peer string. This part replaces its decision 30 and the last sentence of its decision 25.
- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**, drafted and not built: a call of a tool. Relied on: decision 2, a root's mask; 3, the rung `contribute`, proven first; 5, the three spellings of an object; 11, the one `ExecStep`; 12, the call log's row; 17, where a deadline starts; 21, `TOOL_OUTPUT_BYTES`; 22, "a failure of the tool is an exit status and not an error of the call".
- **[Part 6](part-6-the-words-of-a-call-are-bound-to-the-tools-schema-by-one-table.md)**, drafted and not built: decision 1, "one pure function binds words for every tool that has a schema", and decisions 4, 11 and 12.
- **[Part 10](part-10-a-served-vfs-lists-exec-and-serve-names-the-tools-a-nameless-caller-could-call.md)**, drafted and not built: decision 8, `callable_by`.
- **The kernel store**, built on `dev`: `commit` and `record_after` (`src/vfs/kernel_store/store.py:256`, `:268`), and the format number, which is 7 at `29591618` (`src/vfs/models/kernel_rows.py:46`).
- **The session spec**, built on `dev` at `29591618`, with its text under [its work directory](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md). Its part 3, decision 4, has the authority of a call through a session carry the session's folder: `Authority.session_folder` (`src/vfs/authority.py:291` at `29591618`), set only by `Authority.in_session` (`:366`), which only `src/vfs/base.py:1201` calls, as `tests/lint/test_code_shape.py:700` holds. Its part 4, decision 8, saves by one `write` with `if_absent=True` and `parents=True` as the call's own authority (`src/vfs/base.py:3100` at `29591618`). Three decisions of its part 4 are against decision 22 here, as the review read them: decision 14 says "No block is saved as a file of its own kind. How a block that is no text reaches a `Run`, as a line of a stream or not at all, is the spec of the MCP directory's"; decision 1 saves "only when the kernel cut its reply" and "only at the outermost call"; and decision 12 has `Run.saved` name the saved streams, set by the kernel alone. Each of the three is built at `29591618`. `_with_saved_output` (`src/vfs/base.py:3076-3117`) returns a reply unchanged where the call has no folder or is made inside a line (`:3084-3086`), and where nothing was cut (`:3087-3088`). `Run.saved` is a tuple of `SavedStream` (`src/vfs/results/execution.py:121`, with `SavedStream` at `:67`), and `exec` empties a `saved` its route set (`src/vfs/base.py:3196`). This part reverses the first two for a block of bytes and adds to the third, on the words of the `exec` spec's ruling 14, "with a session they are normal files". The first ruling of 2026-12-15, under "Choices to confirm", is for this part's reading: a block of bytes is saved as a file. The reversal now changes built code and its tests, which decision 22 names. Its pull request also amends the text of that spec's part 4 at the three decisions named, and widens `Run.saved` to hold a `SavedStream` or a `SavedBlock`. The second review found `new_output_stem`, `session_folder` and `SavedStream` nowhere under `src/` on `dev` at `c279eb26`. Each is built at `29591618`: `new_output_stem` at `src/vfs/session_folders.py:104`, and the other two at the paths above.
- **Part 11's first study**, a gate of this part, was run for streamable HTTP by the second review. After one posted `tools/call`, a 502, a 503 and a 504 raise the code `-32603`, a 202 and a 200 of another content type raise `-32600`, and a JSON body cut short raises `-32700`; none breaks the connection, and an error `-32603` the server sent raises the same code. A POST whose connection is lost raises no `MCPError`: every request in flight on the client is cancelled, and the client's context leaves with an `ExceptionGroup`. So over HTTP no code tells a reply that was not read from an error the server sent, and decision 20 reads the transport's own record of each posted request. Over standard streams a lost connection raises `-32000`, run by the first review. A third transport returns decision 20 to this text before the build.
- This part is built after parts 5, 6 and 11. The session spec's parts 3 and 4 are built at `29591618`.

## Terms

- **A call**: one `exec` of a server's tool that passed every check and was handed to the server.
- **A claim**: the row committed before a call is sent.
- **Answered**: the server sent a reply to the call, of any kind.
- **In doubt**: the call was sent, or may have been, and no reply was read.
- **A block**: one item of a reply's `content`: a text, an image, a sound, an embedded resource or a link.

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe on Python 3.13.18 with `mcp` 2.3.0.

- **One `call_tool` is one `tools/call`.** Run: thirteen calls sent thirteen requests, a timed-out call and a cancelled one among them, and no function ran more often than it was called.
- **The session's `call_tool` checks a successful reply against the tool's output schema, on the event loop, and may list the tools.** It raises `RuntimeError` after the reply was read, and the reply is not handed on (`mcp/client/session.py:1101-1102`, `:1125-1154`). Where its last list does not hold the tool it sends a `tools/list` of its own, after the reply is read and before it is handed on; run, the probe counted `tools/call` and then one `tools/list`. Run by the review: an output schema whose `pattern` is `^(a+)+$`, against a value of 25 `a` and a `b`, held `call_tool` and the event loop for 1.0 second, and a deadline of 0.5 seconds fired only when the match had ended.
- **The session's `send_request` sends one request and checks no schema.** Run by the review: `session.send_request(types.CallToolRequest(...), types.CallToolResult)` sent the one `tools/call`, sent no `tools/list`, ran no schema, and returned the content and the structured value.
- **A lost connection and an error the server sent can be the same exception.** Run by the review over standard streams: a child that exits or is killed during a call raises `MCPError` with the code `-32000`; a server that answers an error of the code `-32000` raises the same; and the next call on a dead client raises it too and writes nothing. `-32001` is the SDK's own code for its read timeout and a code a server may send.
- **A cancelled request tells the server.** Run by the review: a cancelled request, and one ended by an outer deadline, each sent `notifications/cancelled` with the request's id.
- **A reply with a block of a kind the SDK does not know is refused whole.** Run by the review: `pydantic.ValidationError`, and the reply is not handed on. The SDK does not check that a block's `data` is base64.
- **The client's own `call_tool` may send more than one request.** It answers a tool's question and sends again, and on a connection of the 2026-07-28 protocol it sends once more after a mismatch of headers (`mcp/client/client.py:769-786`, `:824-837`). The probe called the client's `call_tool`, which calls the session's once where no question is asked.
- **A reply holds blocks in order and maybe a structured value.** Run: a function that returns a string answered one text block and the value `{'result': ...}`; one that returns a model answered the model as JSON text and as the value; one answered a text, an image, a sound, an embedded resource, a link and a text, in that order; one that returns nothing answered no block.
- **A tool's failure is a reply, and so are a bad argument and an unknown name.** Run against the SDK's own server: `ToolError` answered `is_error` true with the text "Error executing tool fails: no such place"; an exception answered `is_error` true with no word of the exception; a missing argument, an argument of the wrong type and a name that is not a tool each answered `is_error` true and no JSON-RPC error. An argument the tool does not declare was dropped without a word, and the tool ran.
- **A timed-out call raises, and the server's function runs on.** Run: `MCPError -32001`, and a cancelled call left the client usable.
- **The kernel store's format is 7 at `29591618`**, and its tables begin with `vfs_kernel_`, `vfs_session`, `vfs_job`, `vfs_call` or `vfs_audience` (`src/vfs/models/kernel_rows.py:46`, `:49`). The probe, run again on the merged tree, prints both facts. A store that finds another number refuses, naming the remedy (`src/vfs/kernel_store/store.py:923`, `:985-996` at `29591618`).
- **Every call has an id, whether or not the call log is on.** `current_call()` holds it (`src/vfs/call_ids.py:83-125`), and "every call still receives a `call_id`" with `log=False` (`src/vfs/base.py:324`).
- **The call log is written behind and may drop a row.** `put_behind` "adds it to a buffer and returns" (`src/vfs/kernel_store/store.py:39-45`), and the row of a call is made when the call ends.
- **A `Run` holds text.** "The streams are text, decoded as UTF-8", and it "holds no rows" (`src/vfs/results/execution.py:55-91`). At `29591618` it also holds `saved`, the files the kernel saved for it (`src/vfs/results/execution.py:121`).
- **`vfs.unavailable.in_doubt` is a kind on `dev`**: "the commit did not answer; the change may or may not have landed" (`src/vfs/result_errors.py:152`).

## The problem

A tool of a connected server acts somewhere vfs cannot see. It may send a message or start a deployment. When the reply does not come, nobody on this side knows whether it did.

Three things follow. The call must never be sent twice by vfs, since a second send may be a second deployment. A record that the call was about to be sent must be durable before it is sent, since the call log's row is written after the call, behind, and a process that dies between the send and the row leaves nothing. And each failure must say which side of the send it fell on, since "it failed" and "it may have happened" ask different things of an agent.

A reply is also not a `Run`. It holds blocks, some of them bytes, and every word of it is a peer's.

## Decisions

### Which call is admitted

1. **`exec` of `/mcp/<server>/tools/<tool>` is served by the MCP directory.** This replaces part 11's decision 30. The selection is part 8's decision 1, and a root that masks `exec` answers `vfs.unsupported`, 126, for every path beneath the head before any rung is read, by part 5's decision 2. Reason: ruling 48, one design runs all four kinds of thing, and the `exec` spec's ruling 3, one verb.
2. **The caller's rung at the path is proven first, and a call needs `contribute`.** One `rungs_at` of the one path is asked, connected or not, by part 5's decision 3. The call holds the snapshot it began with.

    | The rung, and what the path is in the snapshot | The answer | The status |
    |---|---|---|
    | below `list`, or no leaf and no directory of that path | `vfs.not_found` | 127 |
    | `list` or `read` | `vfs.permission_denied` | 126 |
    | `contribute` or above, and no tool: a prompt, a resource, the index or a directory | `vfs.unsupported`, "only a tool is run" | 126 |
    | `contribute` or above, a tool | the call goes on | |

    A caller with no name who holds less than `contribute` is answered `vfs.unauthenticated`, 126. The system is asked nothing. A tool's row is `executable` where the caller holds `contribute`, which replaces the last sentence of part 11's decision 25. Reason: rulings 52 and 58; and part 4's decision 12, an `x` is shown where the call will be admitted.
3. **`--help` as the first word prints the manual at `read` and sends nothing**, by part 6's decision 4.
4. **The arguments are one object, made as for any tool.** The three spellings are part 5's decision 5. Words are bound by part 6's function against the tool's input schema as the snapshot holds it, with connected input by its decision 11 and `@path` by its decision 12. The text of the object is bounded by `TOOL_INPUT_BYTES`.
5. **Before the send, the object is checked for three things and no more.** It is a JSON object that `json.dumps` writes with `allow_nan=False`. Every name in the schema's `required` is a key of it. And where the schema's `additionalProperties` is `false`, it holds no key outside `properties`. A refusal is `vfs.invalid`, status 2, names the key and never the value, and sends nothing. Everything else is the server's to check. Reason: a tool of a server has no model of vfs's, and its schema is a peer's text: a `pattern` in it is a regular expression a peer wrote, and running a peer's schema in full on the host hands the peer the host's processor. Decision 18 sends by a road that runs no schema on the reply either. Run: the SDK's own server answers a wrong type itself, and drops an undeclared key in silence, which the third check catches where the schema forbids it.
6. **An admitted call is one `ExecStep` and one row of the call log, as part 5's decisions 11 and 12 have a tool's.** The policies are asked after the object is checked and before anything below.
7. **The tool must be the tool the caller was shown.** A snapshot holds, for each tool, the SHA-256 of its descriptor as compact JSON with sorted keys. The text is written by `canonical_json` and hashed by `digest` (`src/vfs/storage/request_keys.py:82-87` at `29591618`), and no second writer of canonical JSON is added. Where the server's snapshot is due when the policies have admitted the call, the call awaits one walk, by the awaited walk of part 11's decision 21, under its deadline; calls that arrive together share it, and a walk that fails refuses the call `vfs.unavailable.backend`, 126, unsent. Where the snapshot is due and no walk may be started yet, the call is refused `vfs.unavailable.backend`, 126, unsent, with the words "the server's list could not be read again; the call was not sent", until a walk has succeeded. So a server one of whose lists fails has every tool refused for as long as it fails, which the how-to page says. It is choice 7. The digest is then read last: after the place is held and the connection stands, and with no await between the read and the start of the claim's commit. A tool that is gone answers `vfs.not_found`, 127. A tool whose descriptor changed answers `vfs.conflict`, 126, "the tool changed while the call was prepared; read its manual again". Nothing is sent. What is left is the length of that commit and of the write, during which a server may change its own tool as it may at any moment. Reason: the source's decision 5, "a changed descriptor requires a fresh decision", and its decision 4, which admits no call from a list known to be stale; a policy that admitted a call judged the tool it could read. A call waits on the server in any case, so the walk costs it nothing a read would be spared, and at most one walk a floor is awaited this way.

### The deadline and the place

8. **A call has a deadline, made when the policies have admitted it.** It is the file system's ceiling for a line, 30 seconds by default, or the running line's own deadline where that is sooner, by part 5's decision 17. The awaited walk of decision 7, the wait for a place, the wait for a connection, the claim's commit and the server's answer all spend it. It ends at the reply: the save of the blocks and the settle of the claim are under no deadline of the call's, and the `Run` is returned whatever either took. The SDK's own read timeout is not set, so the code `-32001` is always the server's. Reason: one clock for a call, the one every tool has; a reply that was read is not thrown away for a slow store.
9. **A call takes one of the server's places for calls, and a read of a body never waits on one.** A server has two counts of the same size, `MCP_IN_FLIGHT` or the host's `in_flight=`: one for reads of a body, by part 11's decision 13, and one for calls. A call waits for a place of its own count under its deadline. A deadline that passes before the claim's commit is begun answers `vfs.timeout`, 124, with no claim written. The place is given back when the reply is read or the call ends without one, before the blocks are saved and the claim is settled. Reason: AGENTS.md, a read never waits on a writer; sixteen tools that each ran to their deadline would otherwise hold every place a read of a resource needs.
10. **A server that is not connected is connected first, or the call is refused unsent.** A call tells the owner to connect where a read would, by part 11's decision 14, and waits for that one attempt, the connection and its walk, under its deadline, as part 11's decision 28 has a read of a body wait. Where no attempt may be made yet, or the attempt fails, the call answers `vfs.unavailable.backend`, status 126, with no claim written.

### The claim

11. **A claim is committed before the call is handed to the server.** It is one row of a new table of the kernel store, written by one `commit` that has ended before the request is handed to the owner. No store transaction is open while the server is awaited. The table is `vfs_call_claims`, a field `call_claims` of `KernelTables`, dropped before `vfs_calls`. Its columns are these, and it has no index but its key.

    | Column | Type | What it holds |
    |---|---|---|
    | `call_id` | `ULIDKey`, the primary key | the call's own id |
    | `claimed_at` | `DateTime(timezone=True)`, not null | the store's clock at the commit |
    | `server` | `BytewiseString(64)`, not null | the name the host gave |
    | `tool` | `BytewiseString(255)`, not null | the tool's name |
    | `actor` | `BytewiseString(MAX_PRINCIPAL_ID_LENGTH)`, not null | the actor's name |
    | `actor_kind` | `String(16)`, not null | its kind |
    | `session_owner_id` | `BytewiseString(MAX_PRINCIPAL_ID_LENGTH)`, null where there is none | the session's owner id |
    | `session_id` | `BytewiseString(MAX_LABEL_LENGTH)`, null where there is none | the session's id |
    | `answered_at` | `DateTime(timezone=True)`, null until the settle | when a reply was read |
    | `exit_code` | `Integer`, null until the settle | the status answered |
    | `error_kind` | `String(MAX_ERROR_KIND_LENGTH)`, null until the settle and for a `Run` with no fatal error | the kind answered |

    At `29591618` a session is named by its owner id and its id together (`src/vfs/models/kernel_rows.py:259`), and `vfs_calls` keeps both (`:157`). So a claim keeps both, with the types `vfs_calls` gives them. The turn is not kept in a claim. It holds no argument. The calls in doubt are `WHERE answered_at IS NULL`, a scan, read by hand. Reason: rulings 32 and 56, "a call to an MCP server keeps its claim, so a call whose outcome is unknown is recorded as in doubt"; the arguments are the call log's to keep, under its own rules for text. Hosts read the table with SQL, so its names are public and are fixed here.
12. **The id is the call's own.** It is `current_call().call_id`, read in `exec` on the caller's task before the request is handed on, since the owner's task holds none of the caller's context. It is the id of the call log's row for the same `exec`, so the two tables join on it. Where `current_call()` is `None` or is another kernel's, which is a file system that is closing, the call is refused `vfs.unavailable`, 126, and nothing is sent. The session's owner id and id are the `owner_id` and `id` of `current_session(kernel)`, a `SessionLabel` (`src/vfs/call_ids.py:103-113`, `:177` at `29591618`), since a `Call` made with the log off carries none (`src/vfs/call_log.py:561-566` at `29591618`). `current_session_id`, which this decision named first, is not on `dev` at `29591618`. Reason: the source's decision 11.
13. **A claim that cannot be committed refuses the call, and nothing is sent.** A store that cannot be reached or written answers `vfs.unavailable`, status 126, and so does a store of another format, whose kind is `vfs.unavailable.schema`. An id already claimed answers `vfs.conflict`, status 126. A commit that was cancelled, timed out or did not answer may have left the row, and the call is never answered the kind `vfs.unavailable.in_doubt`. Where the caller was cancelled during the commit, `CancelledError` leaves `exec`. Where the call's deadline passed during it, the answer is `vfs.timeout`, 124, "the call was not sent". Where the store did not answer, it is `vfs.unavailable`, 126, with the same words. In each the row may stand and nothing was sent. The row then reads as in doubt, and is a call that was not sent. Reason: a call sent with no record is the case the claim exists to end; a row for a call that was not sent errs toward the truth that cannot be disproved.
14. **A claim is written for every caller and on every root.** The system, a caller with no name, a file system built with `log=False` and a root in memory each write one; a root in memory keeps it in its store in memory. Reason: the claim is not the call log's. Each of these callers can make a server act. The source wrote none for them because its claim also named a place where output was kept, which ruling 60 retired.
15. **A claim is settled when a reply is read, and only then.** One `record_after` sets `answered_at`, `exit_code` and `error_kind` on the row. A claim with no `answered_at` is a call in doubt: the request was handed to the server, or may have been, and no reply was read. It is also what a refused or abandoned call leaves when its commit landed (decision 13). The blocks are saved first and the claim is settled after, and the `Run` is returned whatever either took. A settle that fails adds the store's warning to the `Run` and changes nothing else; the row then reads as in doubt. A caller cancelled during the settle is raised its cancellation when the try in hand ends. Nothing reads a claim to decide anything, and nothing sends a call again because of one.
16. **A claim lives as long as a row of the call log, and is removed in the same pass.** No expiry is stored. The destroyer removes claims whose `call_id` is below the floor ULID of now less `log_lifetime`, by a key range of at most `DESTROY_CHUNK`, as `calls_destroyer` does (`src/vfs/kernel_store/calls.py:133-178`), so a claim is removed in the pass that removes its call's row. `None` removes none. It is registered with the store whether or not the call log is on. Reason: a stored expiry would part from the call log's as soon as a host changed `log_lifetime`, and would need an index or a scan.
17. **The store's format moves by one from the number `dev` holds when the part is built, 7 to 8 at `29591618`, and no row is migrated.** A store made at the earlier number answers the refusal it answers today, which names the remedy (`src/vfs/kernel_store/store.py:985-996` at `29591618`). This decision first read "from 3 to 4", the number at `c279eb26`. Reason: the design is not released, and part 2's decision 18 migrates nothing either.

### Sent once

18. **One admitted call sends one `tools/call`, and vfs never sends it again.** Not after a deadline, a cancellation, a lost connection, a new connection, a mismatch of headers or any error. The owner sends by the SDK session's `send_request`, with one `types.CallToolRequest` and a result type the owner builds once, `TypeAdapter(types.CallToolResult | types.InputRequiredResult)`, so no private name of the SDK is read, and never by the session's or the client's `call_tool`: the client's loop sends again, and the session's `call_tool` runs the tool's output schema on the host and may send a `tools/list`. The structured value is checked against nothing. The adapter returns an `InputRequiredResult` for a tool's question, and the owner tells it by its type; no message of the SDK is read to classify an end, and over HTTP no code the transport made is read either, by decision 20. Reason: ruling 56, "a call of `exec` sent twice runs twice"; a second send is the caller's to make, by a second `exec`. Run by the review: that send is one request, no list and no schema, where a `pattern` in an output schema held the event loop for a second on a value of 26 characters.
19. **A call sends no `tools/list` of its own; the walk decision 7 awaits is the owner's.** `send_request` sends the one request it is handed, so no list follows a call beside a walk, after a rejected walk or for a tool the session does not know. Reason: run by the review; the session's `call_tool` lists after the reply where its last list lacks the tool.
20. **Each end has one answer, one status and one state of the claim.**

    | What happened | The answer | The status | The claim |
    |---|---|---|---|
    | a reply with `is_error` false | a `Run` of its blocks | 0 | settled |
    | a reply with `is_error` true | a `Run` with its text on standard error, `success` true, no fatal error | 1 | settled |
    | a tool's question, on a connection of the 2026-07-28 protocol; on an earlier one the SDK refuses such a reply, and it is the row for a reply that could not be read (run) | `vfs.unsupported`, "the tool asked a question, and no answer can be carried yet" | 126 | settled |
    | the server's error `-32602` | `vfs.invalid` | 2 | settled |
    | the server's error `-32601` | `vfs.not_found` | 127 | settled |
    | an error whose code is `-32000`, which the SDK also raises for a closed connection and which cannot be told from it | `vfs.unavailable.in_doubt`, "the call was sent and no reply was read; the tool may have run" | 1 | in doubt |
    | over HTTP, a request that was posted and answered by a status of 500 or above, by a 202, by a body of another content type or by a JSON body that cannot be parsed, which the SDK raises as the codes `-32603`, `-32600` and `-32700` and which cannot be told by the code from an error the server sent | `vfs.unavailable.in_doubt`, "the call was sent and no reply was read; the tool may have run" | 1 | in doubt |
    | over HTTP, a request that was posted and answered by a status from 400 to 499 with no JSON-RPC error in its body, a lost session's 404 among them | `vfs.unavailable.backend`, "the server refused the request" | 1 | settled |
    | any other error the server sent | `vfs.unavailable.backend`, with the server's message cleaned and cut to 200 characters | 1 | settled |
    | a reply the SDK refuses as malformed, one that holds a block of an unknown kind among them, and a reply with a block whose bytes do not decode | `vfs.unavailable.backend`, "the server's reply could not be read" | 1 | settled |
    | a reply past the bound of decision 26 | `vfs.budget_exhausted` | 137 | settled |
    | the connection was lost after the request was entered; over HTTP that is the owner's client leaving its context while the call was in flight, where the request is cancelled and no `MCPError` is raised | `vfs.unavailable.in_doubt`, "the call was sent and no reply was read; the tool may have run" | 1 | in doubt |
    | the deadline passed after the request was entered | `vfs.timeout`, with the same last clause | 124 | in doubt |
    | the caller cancelled after the request was entered | `CancelledError` leaves `exec` | | in doubt |
    | the owner had not yet entered `send_request` for the call when the deadline passed, the caller cancelled or the connection was found broken | `vfs.timeout`, 124; `CancelledError`; or `vfs.unavailable.backend`, 126; each with the words "the call was not sent" | | in doubt, a row for a call that was not sent, as decision 13 has it |

    The owner marks a request as entered with no await between the mark and its call of `send_request`. Every end after the mark is a row above and says the tool may have run, whatever the SDK raised: the dispatcher raises one error before its write and after it. The owner's transport records, for each request it posts, the status and the content type of the answer, as part 13's decision 31 has the carrier record a redirect. An end over HTTP is classified from that record and from whether the owner or the caller cancelled the request, never from a code the transport made and never from a message. Part 11's decision 38 and part 13's decision 37 are amended to read the same record.

    A refusal before the send answers the status of its kind, which is 126 for decisions 10, 12 and 13. After the send the directory sets status 1 itself for `vfs.unavailable.backend` and `vfs.unavailable.in_doubt`, a departure from `exit_status`, whose 126 says "found and not run" where the tool may have run. A lost connection, and the code `-32000`, mark the connection broken by part 11's decision 38; a server that uses that code for its ordinary failures is therefore connected again after each, and each is recorded in doubt, which errs the safe way. The code `-32001` is always the server's, since the client's read timeout is not set, and is settled. On a deadline or a cancellation the request is cancelled, the server is sent the SDK's notice of it, and a late reply is dropped. Reason: the source's decision 9. The kind `vfs.unavailable.in_doubt` is the one `dev` has for a change that may or may not have landed. A reply the SDK refuses was still a reply, so the claim is settled and its content is lost.

### The reply as a `Run`

21. **The blocks are written in the order sent, each as text on one stream.** The stream is standard output, or standard error where `is_error` is true. Every peer string is cleaned by part 11's decision 33 first, which removes U+001B among the controls, so no escape sequence reaches a terminal.

    | The block | What is written |
    |---|---|
    | a text | its text, and a newline where it ends with none |
    | an image, a sound, or an embedded resource that holds bytes | one line, by decision 22 |
    | an embedded resource that holds text | its text, and a newline where it ends with none |
    | a link | `[link: <uri> <name>]`; nothing is fetched |

    Where a reply holds no block and a structured value, the value is written as compact JSON and a newline. Otherwise the structured value is not written: run, the SDK's server sends it beside the same content as text. Run: a function of the SDK's server that returns nothing answers no block and the value `{'result': None}`, and its `exec` prints `{"result":null}`; the value is written as it came, since vfs cannot tell a wrapper the SDK added from a value the tool meant. A line feed or a tab in a link's `uri` or `name` is written as one space, as part 11's decision 33 has every peer string but a description. Reason: the plan's choice 4; ruling 60.
22. **A block of bytes is a file in the session's folder, named by one line and by one entry of `Run.saved`.** The save is the kernel's. It is a second save beside `_with_saved_output` (`src/vfs/base.py:3076-3117` at `29591618`), made at any depth of call and whether or not any text was cut. It is made after `exec` empties `saved` (`src/vfs/base.py:3196` at `29591618`), since a `saved` a route set is dropped there. Where the call's authority carries a session's folder, `Authority.session_folder` at `29591618`, every such block of one reply is saved by one `write`, with `if_absent=True` and `parents=True`, as the call's own authority, at `<folder>/output/<stem>.<i>.<ext>`. The line is `[<media type>, <n> bytes, saved in <path>]`. `Run.saved` gains one entry a saved block, a `SavedBlock` of `index`, `media_type`, `bytes` and `path`, set by the kernel alone beside `SavedStream` (`src/vfs/results/execution.py:67` at `29591618`); a text block that prints a line of the same shape adds no entry, so a reader that must not be misled reads `Run.saved` and not the text. With no folder the line is `[<media type>, <n> bytes, not kept: this call has no session folder]`. That one line serves two cases: a call through no session, and a call through a session on a root that keeps no folders, whose authority carries none at `29591618` (`src/vfs/base.py:1196-1197`, `src/vfs/session.py:156-164`). These words replace "call through a session to save it", which was false in the second case and gave advice a caller on such a root cannot follow. The line is against the last clause of ruling 60; the second ruling of 2026-12-15, under "Choices to confirm", reverses that clause. The one `write` is whole or nothing: where it fails, every block of the reply prints `[<media type>, <n> bytes, not kept: the save failed]`, and the write's error is added as a warning. These fix the rest.

    - **`<i>`** is the block's index in `content`, from 0, in decimal with no padding.
    - **`<stem>`** is one `new_output_stem()` (`src/vfs/session_folders.py:104` at `29591618`) made for the reply, and is not the stem of the call's cut streams.
    - **`<ext>`** is read from this table and is `bin` for any other type: `image/png` `png`, `image/jpeg` `jpg`, `image/gif` `gif`, `image/webp` `webp`, `image/svg+xml` `svg`, `audio/wav` `wav`, `audio/mpeg` `mp3`, `audio/ogg` `ogg`, `application/pdf` `pdf`, `application/json` `json`.
    - **The media type** is lower-cased, cut at its first `;` and stripped, and is written as `application/octet-stream` unless `re.fullmatch` of `[a-z0-9!#$&^_.+-]{1,63}/[a-z0-9!#$&^_.+-]{1,63}` accepts it. An embedded resource with bytes and no media type is `application/octet-stream`.
    - **The bytes** are decoded by `base64.b64decode(data, validate=True)`, since the SDK does not check them. A block that does not decode makes the whole reply one that could not be read, by decision 20, with nothing saved and the claim settled.
    - **The path** is built from `OUTPUT_DIRECTORY` (`src/vfs/session_folders.py:33` at `29591618`) by a function beside `output_path` (`:113`), which names a saved stream `<folder>/output/<stem>.stdout.txt` or `<stem>.stderr.txt`. The two cannot give one name, since `<i>` is digits.
    - **The longest path** is 516 bytes of folder, 8 of `/output/`, 26 of stem and at most 10 of `.<i>.<ext>`: 560 of the 1,024 a path may hold (`MAX_PATH_LENGTH`, `src/vfs/paths.py:41`). The folder is `/tmp/<owner's segment>/<id>` (`session_temp_path`, `src/vfs/session_folders.py:85` at `29591618`). Its 516 bytes are 5 of `/tmp/`, a segment of at most 255 (`MAX_SEGMENT_LENGTH`, `src/vfs/paths.py:42`), 1 of `/`, and an id of at most 255 (`SESSION_ID_MAX_BYTES`, `src/vfs/session_ids.py:29` at `29591618`).

    The save is made whether the call is a line's or direct, and whether or not the reply's text was cut, since a `Run` cannot carry the bytes onward. For a command of a line the answer of `exec_streams` carries the saved blocks beside its errors, and the line's `Run.saved` holds them after its own streams' entries, in the order the commands ran. A text block of one command that prints the line of a saved file adds none. Reason: ruling 60, "the blocks a tool call returns are normal files in the session's folder"; this is the one thing `exec` saves, against part 5's decision 23, because a `Run` holds text. The session spec's part 4 reads the same ruling another way, and "Builds on" names where.

    The save changes built code and its tests at `29591618`. The type of `Run.saved` (`src/vfs/results/execution.py:121`) becomes a tuple of `SavedStream` or `SavedBlock`. `reply_cut` and `with_cut` (`:288`, `:314`) keep an entry that is not a stream. The early return for a call made inside a line (`src/vfs/base.py:3084-3086`) does not pass over a reply's blocks. Three tests of `tests/base/test_saved_output.py` change for a reply that holds a block of bytes: `test_a_call_made_inside_a_line_is_neither_cut_nor_saved` (`:231`), `test_a_line_within_the_reply_writes_nothing` (`:182`) and `test_a_root_that_keeps_no_folders_cuts_and_saves_nothing` (`:221`).
23. **The text of the streams is cut and saved by the session spec's rule, with no rule of this part.** That rule is built at `29591618` in `_with_saved_output` (`src/vfs/base.py:3076`), with `REPLY_CHARACTERS` (`src/vfs/results/execution.py:32`). The `Run` leaves `exec` as any `Run` does.
24. **A tool's own failure is an exit status.** `is_error` true answers status 1, `success` true and no fatal error, by part 5's decision 22. Run: against the SDK's own server a bad argument and an unknown name arrive this way too, as the server's words on standard error.
25. **The server's words are the server's.** Nothing in a reply is read as an instruction, a path to open, or a URI to fetch. A link's URI and a resource's URI are printed and never followed. Reason: the source's decisions 7 and 11.
26. **A reply is bounded as a whole.** At most `MCP_BLOCK_LIMIT`, 1,024, blocks; and the text of the streams with the decoded bytes of every block within `TOOL_OUTPUT_BYTES`, 16,777,216. A reply past either answers `vfs.budget_exhausted`, 137, with no part of it, and saves nothing. The bound is on what vfs keeps: by part 11's decision 37 the SDK has read a JSON reply or a child's line whole before any bound is applied, and a streamed event is bounded there. Reason: part 5's decision 21; a peer chooses the size of what it sends.

### What else changes

27. **`callable_by` names a server's tools, and three decisions of part 10 are amended for it.** Part 10's function answers the tools of every connected server the caller holds `contribute` at, beside the registered tools, by one more `rungs_at`. So `serve` refuses, or logs, a server's tools that a caller with no name could call, in the same clause and the same records. Part 10's decision 11 reads "no tool is registered and no server is connected". Its decision 12 names every tool of every connected server beside the registered ones. Its decision 13 compares the registrations alone: the tools of a server are read from the snapshot each server holds when the question is put, `callable_by` starts no walk, and a snapshot swapped during the question raises nothing. A tool a server adds after the start is open under a posture that covers its `tools` directory and is reported by nothing, which the how-to page says. `capabilities()` holds `exec` while a server is connected and the root does not mask it.
28. **A line runs a server's tool as it runs any file.** Part 9's lookup finds the tool where a caller put `/mcp/<server>/tools` on its `PATH`, since its row is `executable` at `contribute`, and starts it by the one call of `exec`. The catalogue's question, `exec_takes_input`, answers for a server's tool what part 6's decision 11 gives its schema. No server's directory is on the default `PATH`.
29. **A server's tool is handed no context and no credential.** It runs elsewhere. Nothing of the caller is sent by vfs but the arguments. The SDK adds the trace context of an active span to `_meta`, and mirrors the tool's name, and on a connection of the newest protocol its annotated arguments, into headers (`mcp/shared/jsonrpc_dispatcher.py:392-393`, `mcp/client/session.py:565-571`, read by the review); a host that must keep its trace ids from a peer runs the owner outside a span. Reason: a credential for the caller is part 13's.

## Cost

- **A call** is per verb call, and only the calls that run a server's tool. It is one `rungs_at` of one path; one commit of one row in the kernel store, about 20 a second at most if every call at the peak were one; one request to the server; and one `record_after` of one row. The first call past each floor also awaits one walk, up to four lists read to their end, before its own request; walks stay at most one a floor a server, so the count of requests a server is sent does not grow with calls. On SQLite the claim's commit takes the file's one writer for the length of a commit, as the store's docstring says of every store write.
- **No lock is held across the server's answer.** The claim's transaction has ended before the request is handed on, and the settle begins after the reply is read.
- **A read never waits on a call.** A call takes a place of the count for calls, and a read of a body a place of the count for reads (decision 9), so sixteen calls held to their deadlines leave every read's place free. A server is asked at most twice its `in_flight` at once.
- **A claim behind a batch on SQLite waits, holding its place.** On SQLite a claim's commit behind a 10,000-file batch on the same file waits the store's four tries, about 20 seconds, and is then refused with nothing sent; a settle behind a batch delays a reply that was read by as much. Postgres takes a row and waits on no batch.
- **The first call on a file system made with `log=False`** touches the kernel store for the first time and makes its tables, unless a session was made on it first, since `fs.session` opens the store at `29591618`; so a role that may not make them is refused every call of a server's tool.
- **The table** grows by one row a call and is cut by `destroy` in key ranges of `DESTROY_CHUNK`, in the pass that cuts the call log. At 150,000 verb calls a day, if one in ten ran a server's tool, a year is about 5,500,000 rows of a few hundred bytes. No statement reads the table but the settle and the destroyer, each by its key.
- **A saved block** is one `write` a reply for all its blocks. Through a session that write is filed as the session's change at `29591618`: a handle binds its label around each call (`src/vfs/session.py:63`), and a changing call with a label is filed (`src/vfs/base.py:4695-4702`, `_filing` at `:4714`). Filing adds the kernel store's reads of the session's life, one by `query` and one by `query_once`, and one note of the change on the mount. The session spec measured 19 statements on Postgres and 23 on SQLite for such a write, whatever the size, before filing existed. The count with filing was not measured.
- **Memory** is one reply at a time a place: at most 16 MiB of decoded content is kept, sixteen at once a server. What the transport reads before that bound is applied is part 11's decision 37: a JSON reply and a child's line whole, a streamed event to its bound.

## Left as it is

- **The call log.** A call's row is written by the wrapper `exec` has, with what the log keeps for `exec` today.
- **Part 11's rows, walks and rights questions**, but for the two sentences named under Builds on.
- **The session spec's cut and save of a stream**, built at `29591618`.
- **A registered tool.** Parts 5 to 7 are unchanged, and a registered tool writes no claim: it runs in the host's own process.

## Tests

Each is written and seen failing before the code. The server is the SDK's own, in the test's process, with every request counted by method and every run of a function counted.

- `tests/mcp_servers/test_call.py::test_the_refusals_before_a_send`: one case for each row of decision 2 and for decisions 3, 5, 7, 9 and 10, for a named caller, a caller with no name and the system; each sends zero `tools/call` and writes no claim.
- `tests/mcp_servers/test_call.py::test_a_hidden_tool_answers_as_an_absent_one`: the leak test. Two file systems that differ by one tool the caller cannot list; equal answers, statuses and statements.
- `tests/mcp_servers/test_call.py::test_one_exec_is_one_tools_call_and_no_list`: counted on a snapshot that is not due, for a direct call, a call over the served verb and a command of a line.
- `tests/mcp_servers/test_call.py::test_nothing_is_sent_again`: a deadline, a cancellation, a connection killed after the send and a new connection; the function ran once and one request was counted in each; and the same four over the HTTP transport.
- `tests/mcp_servers/test_call.py::test_a_tool_that_asks_a_question_is_unsupported_and_sent_once`.
- `tests/mcp_servers/test_call.py::test_each_end_has_one_answer`: one case for each row of decision 20, asserting the kind, the status, the stream and the state of the claim. Over the HTTP transport it holds a 502, a 202, a 200 of another content type, a JSON body cut short, a 404 and a connection lost on the POST, each asserting one POST and the state of the claim. The row for a call that was not sent holds one case for each of its three causes, a deadline, a cancellation and a connection found broken before `send_request` is entered, each asserting zero requests.
- `tests/mcp_servers/test_call.py::test_a_tool_that_changed_under_a_policy_is_a_conflict`: a policy that awaits while a walk publishes another descriptor; zero `tools/call`.
- `tests/mcp_servers/test_call.py::test_the_three_checks_of_an_object`: a missing required key, an undeclared key where the schema forbids one and where it does not, and a value JSON cannot hold; the refusal names the key and not the value; a schema with a `pattern` is never compiled.
- `tests/mcp_servers/test_claim.py::test_the_claim_is_committed_before_the_request_is_handed_on`: a server that reads the table when the request arrives finds the row, and a spy on the store finds no transaction open while the server is awaited.
- `tests/mcp_servers/test_claim.py::test_a_claim_that_cannot_be_committed_sends_nothing`: a store that raises, and an id already claimed.
- `tests/mcp_servers/test_claim.py::test_every_caller_and_every_root_writes_a_claim`: the system, a caller with no name, `log=False` and a root in memory.
- `tests/mcp_servers/test_claim.py::test_the_claim_and_the_call_log_row_share_an_id`, and `test_a_claim_holds_no_argument`.
- `tests/mcp_servers/test_claim.py::test_a_process_that_ends_after_the_send_leaves_a_claim_in_doubt`: the owner is ended before the reply; a second file system opened on the same database reads a row with no answer time.
- `tests/mcp_servers/test_claim.py::test_a_failed_settle_is_a_warning_and_the_run_is_whole`.
- `tests/mcp_servers/test_claim.py::test_destroy_removes_expired_claims_in_chunks`, on a moved clock, with `log=False` too.
- `tests/kernel_store/test_store.py::test_the_format_moves_by_one_and_a_store_at_the_last_refuses`.
- `tests/mcp_servers/test_reply.py::test_blocks_are_written_in_order`: the six blocks of the probe; a text with no final newline gains one; a reply of no block and a structured value prints the value, and a function that returns nothing prints `{"result":null}`; `is_error` writes to standard error with status 1 and `success` true.
- `tests/mcp_servers/test_reply.py::test_a_block_of_bytes_is_saved_in_the_sessions_folder`: through an authority that carries a folder, one `write` for two blocks, the lines name the paths, and the files hold the bytes; with no folder nothing is written and the line says so; a refused write gives the third line and a warning.
- `tests/mcp_servers/test_reply.py::test_a_peers_words_are_cleaned_and_nothing_is_fetched`: an escape sequence, a right-to-left override, a media type with a line break, and a link; counted requests show no fetch.
- `tests/mcp_servers/test_reply.py::test_a_reply_past_a_bound_is_137_and_saves_nothing`: 1,025 blocks, and bytes past the bound.
- `tests/mcp/test_serve.py::test_serve_names_a_servers_tools_a_nameless_caller_could_call`, and `tests/base/test_tools.py::test_callable_by_reads_one_rule_of_who_is_asked_and_one_rung` gains a connected server.
- `tests/shell/test_lookup.py::test_a_servers_tool_on_path_runs_by_one_exec`: with the server's `tools` directory on `PATH`; and not on the default `PATH`.

These were added by the answers to the review.

- `tests/mcp_servers/test_call.py::test_an_output_schema_is_never_run`: a tool whose output schema holds a `pattern` and whose reply does not match it answers status 0 with its content, and a spy on `jsonschema` counts zero validators built.
- `tests/mcp_servers/test_call.py::test_a_call_beside_a_walk_sends_no_list`: a walk that drops the tool from the session while the call is in flight; the lists counted are the walk's alone.
- `tests/mcp_servers/test_call.py::test_the_code_minus_32000_is_in_doubt_whoever_sent_it`: a server that answers the code, and a connection killed; each is `vfs.unavailable.in_doubt` with the claim unsettled.
- `tests/mcp_servers/test_call.py::test_a_due_snapshot_is_walked_before_the_digest_is_read`: one walk for three calls that arrive together; a walk that publishes another descriptor while the call waits for a place is a conflict; a failed walk refuses the call unsent; and a call that arrives after a failed walk and before the floor has passed is refused unsent in the words of decision 7, and is sent once a walk has succeeded.
- `tests/mcp_servers/test_call.py::test_the_deadline_starts_at_admission_and_ends_at_the_reply`: counted by the timeout the dispatcher is handed, which is none; a slow settle does not turn a reply into a timeout.
- `tests/mcp_servers/test_call.py::test_a_read_of_a_body_is_answered_while_sixteen_calls_are_held`.
- `tests/mcp_servers/test_call.py::test_a_mask_beneath_the_head_and_a_policys_denial_send_nothing`: zero requests and no claim in each.
- `tests/mcp_servers/test_call.py::test_the_refusals_before_a_send` asserts status 126 for decisions 10, 12 and 13.
- `tests/mcp_servers/test_call.py::test_what_the_request_carries`: the arguments, and no word of the caller in `_meta` or a header outside a span.
- `tests/mcp_servers/test_claim.py::test_a_commit_that_did_not_answer_refuses_with_the_call_was_not_sent`: the kind is `vfs.unavailable`, the request count is zero, and the row may stand; a caller cancelled during the commit sees `CancelledError`, and a deadline that passes during it answers `vfs.timeout`, 124.
- `tests/mcp_servers/test_claim.py::test_the_blocks_are_saved_before_the_claim_is_settled`, and `test_a_closing_file_system_refuses_the_call`.
- `tests/mcp_servers/test_claim.py::test_a_claim_is_removed_in_the_pass_that_removes_its_calls_row`, with `log_lifetime=None` removing none.
- `tests/mcp_servers/test_claim.py::test_the_columns_of_the_table`: names, types and nullability, on both engines.
- `tests/mcp_servers/test_reply.py::test_a_saved_block_is_an_entry_of_run_saved_and_a_forged_line_is_none`: a text block that prints the line of a saved file adds no entry.
- `tests/mcp_servers/test_reply.py::test_bytes_that_are_no_base64_lose_the_reply_and_settle_the_claim`, and `test_a_block_of_an_unknown_kind_loses_the_reply`.
- `tests/mcp_servers/test_reply.py::test_the_extension_of_each_media_type`, row by row, with a trailing line feed and a parameter after `;`.
- `tests/mcp_servers/test_reply.py::test_a_lines_call_saves_its_blocks`: the line's `Run.saved` holds the block's entry after the entries of its own streams, and a text block of a command that prints the line of a saved file adds none; and `test_a_failed_write_keeps_no_block`.
- `tests/mcp_servers/test_reply.py::test_a_line_feed_in_a_links_name_is_a_space`.
- `tests/mcp/test_serve.py::test_a_server_with_no_registered_tool_is_checked`, `test_every_tool_of_a_server_is_named_on_a_root_that_keeps_no_grants`, and `test_a_walk_during_the_question_stops_nothing`.
- `tests/base/test_tools.py::test_capabilities_holds_exec_while_a_server_is_connected`, and `tests/shell/test_lookup.py::test_a_servers_tool_takes_connected_input`.

These were added by the answers to the second review.

- `tests/mcp_servers/test_call.py::test_the_step_a_policy_is_shown_holds_the_object_and_no_words`.
- `tests/mcp_servers/test_call.py::test_a_lines_sooner_deadline_ends_the_call`, counted by the deadline handed on.
- `tests/base/test_tools.py::test_capabilities_holds_no_exec_on_a_root_that_masks_it_with_a_server_connected`.
- `tests/mcp_servers/test_call.py::test_a_place_is_given_back_at_the_reply`: with one place and a store whose settle is held, a second call is sent while the first is still saving.

These were added when the text was read again against `29591618`.

- `tests/mcp_servers/test_claim.py::test_the_claim_names_the_sessions_owner_and_id`: a call through a session of one principal and one of an audience; each claim holds the owner id and the id of `current_session`, and a call through no session holds neither.
- `tests/mcp_servers/test_reply.py::test_a_block_is_saved_inside_a_line_and_in_a_reply_that_was_not_cut`: a block of bytes is saved and named by `Run.saved` for a command of a line and for a reply within `REPLY_CHARACTERS`, and a `saved` a route set is dropped.
- `tests/mcp_servers/test_reply.py::test_a_call_with_no_session_folder_prints_one_line`: through no session, and through a session on a root that keeps no folders, the line reads "not kept: this call has no session folder" and nothing is written.
- The three tests of `tests/base/test_saved_output.py` that decision 22 names gain a reply that holds a block of bytes.

The Postgres leg runs `test_claim.py`, since the claim is a table of the store.

## Scope

In: `src/vfs/mcp_servers/directory.py` (the admission, the table of decision 2, `executable`); `src/vfs/mcp_servers/snapshot.py` (the descriptor's digest); `src/vfs/mcp_servers/owner.py` (the one send and the classification of what the SDK raises); a new `src/vfs/mcp_servers/reply.py` (the blocks as a `Run`, with no import of the SDK); a new `src/vfs/kernel_store/claims.py` (the claim, its settle and its destroyer); `src/vfs/models/kernel_rows.py` (the table and the format number); `src/vfs/base.py` (the selection for `exec`, the save of a reply's blocks, `capabilities()`); `src/vfs/catalogue.py` (`callable_by` and `exec_takes_input`); the documentation named below; and the tests named. `scripts/docs.sh check` is run beside `scripts/ci.sh`, and the Postgres leg is run.

Also in, by the answers to the review: `SavedBlock`, beside `SavedStream` in `src/vfs/results/execution.py`; `src/vfs/mcp/serve.py`, for the three amended decisions of part 10; and the second count of places in `owner.py`.

Also in, by the answers to the second review: the record of each posted request's status and content type in the owner's transport, and the mark of a request entered; the saved blocks in the answer of `exec_streams`; and the amendment of the session spec's part 4 with the widening of `Run.saved`. The session spec's parts 3 and 4 are built at `29591618`.

Also in, by the reading against `29591618`: `Run.saved`, `reply_cut` and `with_cut` in `src/vfs/results/execution.py`; the save of blocks after `exec` empties `saved` in `src/vfs/base.py`; the function beside `output_path` in `src/vfs/session_folders.py`; and the three tests of `tests/base/test_saved_output.py` that decision 22 names.

Out:

- A credential for the caller, and a connection for each caller: part 13.
- An answer to a tool's question, and a call that waits for a person: the job spec.
- A request key that makes a repeat return the first result: not in 0.1.0, by ruling 56.
- A verb or a method that lists the claims. They are read with SQL, as the call log is.
- A structured value beside content, and a block of a kind the SDK does not know.
- Progress notices from a server.

## What the docs must say

- The how-to page "Connect an MCP server": how a tool is run, by each of the three spellings; what each status means; that a call is never repeated and what "the tool may have run" asks of the reader; where an image is saved, that `Run.saved` names it, and what is printed for a call with no session folder; that a tool which returns nothing prints `{"result":null}`; and that a server one of whose lists fails has every tool refused for as long as it fails. It says that a tool a server adds after `serve` started is open under a posture that covers the server's `tools` directory and is reported by nothing; that on SQLite a call behind a batch waits about 20 seconds and is then refused unsent; that the first call with `log=False` makes the kernel store's tables; and that the SDK adds an active span's trace context to a request.
- `documentation/reference/call-log.md`: the table `vfs_call_claims`, column by column; the query that lists the calls in doubt; that it is written with `log=False` too, and who may read it.
- `documentation/reference/shell.md`: a server's tool on `PATH`, and the line a block of bytes prints.
- `documentation/how-to/expose-over-mcp.md`: an open posture opens a connected server's tools too, and the refusal names them; and a call over MCP uses no session, so an image or a sound a connected server's tool returns is named by one line and not kept.
- `documentation/how-to/take-vfs-to-production.md`: a server's tool acts outside vfs; grant `contribute` at a tool's path as a deployment key is granted.
- The docstring of `exec`: a path beneath `/mcp`.

## Earlier decisions this reverses

- **The source's decision 8**, where the raw reply is captured on the transport before the SDK checks it. The SDK's session reads the reply. A structured value is checked against nothing and the content is kept, which is the source's side without its warning (decision 18). The source also kept a block of an unknown kind as opaque data; a reply that holds one is refused whole by the SDK and answers as a reply that could not be read, by decision 20.
- **The session spec's part 4, decisions 1 and 14**, for a block of bytes: it is saved as a file of its own kind, where no reply was cut and at a line's inner call; and its decision 12 gains `SavedBlock` (decision 22). Ruled on 2026-12-15 for this part's reading. The three decisions are built at `29591618`, so the reversal changes the code and the tests decision 22 names.
- **Ruling 60's last clause**, "with no session the caller has them in the reply": a block of bytes with no session is named by a line and not kept (decision 22). Ruled on 2026-12-15: the clause is reversed, and the line is built with the part.
- **Part 10's decisions 11, 12 and 13**, which said "registered" (decision 27).
- **Part 11's decision 13**, one count of places a server: a server has a second count for calls (decision 9). And **part 11's decision 21** for a call: a call awaits a walk that is due (decision 7).
- **The source's decision 9**, where a lost connection is `vfs.unavailable.backend` and a mismatch of headers is `vfs.conflict`. A reply not read after a send is `vfs.unavailable.in_doubt`, and a mismatch is whatever error the server sent (decision 20).
- **The source's decision 11**, the run store's blocks at `/.vfs/run/<id>/<i>`, with an owner, a quota and an expiry, and no claim for the system, a caller with no name or a root in memory. Ruling 60 retired the path; a block is a file in the session's folder, and every caller writes a claim (decisions 14 and 22).
- **The source's decision 5**, where a tool is run at `read`. It is `contribute`, by ruling 52.
- **Part 5's decision 23**, "`exec` saves nothing", for a block of bytes alone (decision 22).
- **Part 11's decision 30 and the last sentence of its decision 25** (decisions 1 and 2).
- **Part 11's decision 38**, where a lost session over HTTP is told by the SDK's message, and **part 13's decision 37**, where an error the SDK made itself is told by its code and message. Both read the transport's record of the posted request (decision 20).
- **Part 9's decision 17**, where the answer of `exec_streams` is the writes, the status and the errors. It also carries the blocks a reply saved (decision 22).

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-12-plan-review.md) said "Not yet", with four High findings, ten Medium and eleven Low. Each is answered here. No decision was renumbered. The choices were: the old choice 1 is now two rulings asked for, and the old choices 2 to 5 are 3 to 6.

- **H1, a peer's schema run on the host.** Decision 18 sends by the session's `send_request`, which runs no output schema and lists nothing; decision 19 follows from it; the old choice on a structured value is settled.
- **H2, a lost connection that reads as a server's error.** Decision 20 gains a row: the code `-32000` is in doubt whoever sent it, and marks the connection broken as part 11's decision 38 has it. The review proposed that the code alone should not break the connection; part 11 breaks on it, which costs a server that uses the code for ordinary failures a new connection each time and errs the safe way. Part 11's first study is a gate, under "Builds on".
- **H3, three decisions of the session spec.** "Builds on" quotes them whole and names the reversals; decision 22 gives a saved block an entry of `Run.saved`; the first ruling asked for says which reading stands.
- **H4, a table described and not specified.** Decision 11 gives the columns, and decision 16 removes a claim by its key in the pass that removes its call's row, with no stored expiry.
- **M1, between the commit and the write, and after the reply.** Decisions 8, 9, 13, 15 and 20 hold the text given.
- **M2, a list after the reply.** Closed by H1; the bullet under "What the code does today" says when the list is sent.
- **M3, where the digest is read.** Decision 7 reads it last. It also awaits a walk that is due, which the review of part 11 asked of this part.
- **M4, a ruling put as a choice.** The second ruling asked for, and the entry under "Earlier decisions this reverses", with the three facts.
- **M5, statuses of refusals that send nothing.** 126 before the send, in decisions 10, 12 and 13; decision 20 says where the directory sets 1 itself and why.
- **M6, a read behind sixteen calls.** Decision 9 gives calls a count of their own.
- **M7, part 10's three decisions.** Decision 27.
- **M8, promises with no test.** Each has one under Tests.
- **M9, a line a peer can write.** `Run.saved` is the kernel's word, in decision 22; a line feed in a link is a space, in decision 21.
- **M10, what the SDK held.** Decision 26 and the Cost cite part 11's decision 37, which now says what is read whole.
- **L1 to L11.** The citation and what the probe called; four lines of "Not checked" replaced by what was run; the media type and base64, and the five details of a saved block, in decision 22; a call with no id and the session's id, in decision 12; ruling 48, in decision 1; the join, in decision 10; a tool's question by its type, in decisions 18 and 20; three costs, under Cost and on the page; an unknown block, under the reversals; and what the SDK adds to a request, in decision 29.

## Answers to the second review of 2026-12-15

[The second review](plan-reviews/part-12-plan-review-2.md) read the text above at `f093edf6` and ended "Not yet", with one finding ranked High, four Medium and nine Low. It found seven of the first review's fourteen High and Medium findings closed and seven closed in part. Each finding is answered in the text above, and none is left open. No decision was renumbered.

- **H1, the ends of a call over streamable HTTP.** Decision 20 gains two rows for a posted request's answer, and its row for a lost connection says how one arrives over HTTP. The owner's transport records the status and the content type of each answer, and an end is read from that record and never from a code the transport made. "Builds on" says what the gate showed when it was run. Part 11's decision 38 and part 13's decision 37 are amended to the same record, and are listed under the reversals.
- **M1, a call that was not sent.** The last row of decision 20 is the review's: it is told by a mark the owner sets with no await before `send_request`, and it answers the status of its kind. Every end after the mark says the tool may have run.
- **M2, a snapshot that is due and no walk may start.** Decision 7 refuses the call unsent until a walk has succeeded, which is choice 7; the Cost counts the awaited walk; decision 19's title says whose list it is.
- **M3, the saved block of a line's command.** Decision 22: the answer of `exec_streams` carries the saved blocks, and the line's `Run.saved` holds them. Part 9's decision 17 says the same.
- **M4, names that are not on `dev`.** This part is built after the session spec's parts 3 and 4, under "Builds on" and Scope, and the sentence that let it land first is removed.
- **L1 to L9.** The three sentences that waited on rulings; a cancelled commit and a deadline during it (decision 13); a tool that returns nothing (decision 21, docs); the peak of 20 a second (Cost); the three tests that counted every request (Tests); the adapter the owner builds, and a tool's question by protocol (decisions 18 and 20); three tests (Tests); the page a served host reads (docs); and when a place is given back (decision 9), with a test of it.

## Not checked

- Nothing of the design was built. The probe ran the SDK's client against a server in its own process, over no transport a deployment uses.
- Run by the review over standard streams, and no longer open: the list a `call_tool` sends, a cancellation's notice, what a killed child raises, and a block of an unknown kind. Not run: a second Python. Streamable HTTP was run by the second review against one server in its own process, for the outcomes "Builds on" lists.
- The transport's record of a posted request's answer was not prototyped: that the HTTP library's hooks show the owner the status and the content type of each answer, for the request it belongs to, was read and not run.
- Whether a server behind a real gateway answers a lost upstream with one of the statuses run was not surveyed.
- That `send_request` with the session's adapter returns an `InputRequiredResult` for a tool's question, and raises nothing, was read by the review and not run.
- Whether a real server answers a bad argument with `-32602` or with `is_error`, as the SDK's own does, was not surveyed.
- `SavedBlock` was written against `Run.saved` as built at `29591618`. The widening of `reply_cut` and `with_cut` to keep an entry that is not a stream was read and not prototyped.
- The claim's commit on SQLite beside a 10,000-file batch waits its four tries and can fail; how often was not measured.
- The statements of a block saved through a session, which is filed as the session's change at `29591618`, were not counted.
- Whether an authority inside a line through a session carries the session's folder to the line's inner `exec` was read and not run; the save of blocks at any depth rests on it.
- The Postgres leg was not run.
- That `send_request` takes a `TypeAdapter` of the two result types was read by the second review and not run by this part.
- The text as revised for the second review has not been reviewed a third time.
- The text as read again against `29591618` has not been reviewed.

## Choices to confirm

1. **Ruled on 2026-12-15: a block of bytes is saved as a file.** The side taken, and the side ruled: it is, in the session's folder, for any reply and at any depth of call, with an entry of `Run.saved` (decision 22), on the words of the `exec` spec's ruling 14. The session spec's part 4 reads the same ruling the other way: "No block is saved as a file of its own kind". The ruling is for this part's text, so the session spec's sentence is the one that changes. That spec is built at `29591618`, so this part's pull request changes its built code and tests, as decision 22 names, and amends its text.
2. **Ruled on 2026-12-15: a block of bytes with no session is one line, and the bytes are not kept.** The side taken, and the side ruled: one line that names its media type and size and says it was not kept (decision 22). Ruling 60 says that with no session the caller "has them in the reply", so the ruling of 2026-12-15 reverses that clause of ruling 60. Three facts were put beside the choice and stand as its cost: a call over MCP uses no session, so on the served face every image a server's tool returns would be dropped; the line's first advice, "call through a session", could not be followed there, and its words are now "this call has no session folder", which advise nothing (decision 22); and the wire adapter already writes an image and a sound for a row (`src/vfs/mcp/reply.py:857-868`). Ruling 60's side, which was not taken, gives a `Run` a place for bytes, which the adapter hands on and every reader of a `Run` must then know.
3. **A reply whose structured value fails the tool's own schema.** Settled by the review and no longer a choice: the value is checked against nothing and the content is kept (decision 18).
4. **Whether a deadline that passes after the send is `vfs.timeout` or `vfs.unavailable.in_doubt`.** The side taken: `vfs.timeout`, 124, with words that say the tool may have run, so a line's `timeout` and `$?` read as they do for any command (decision 20). The other side uses the one kind for every call in doubt.
5. **How much of a peer's schema is checked before the send.** The side taken: three things (decision 5). The other side validates the whole object against the schema with the validator the SDK already depends on, which refuses more before a send and runs a peer's `pattern` on the host.
6. **Whether every caller writes a claim.** The side taken: yes, the system, a caller with no name and `log=False` included (decision 14). The other side is the source's, where those write none.
7. **What a call does when the server's snapshot is due and no walk may be started.** The side taken: it is refused unsent until a walk succeeds, so a server one of whose lists fails has no tool that runs (decision 7). The other side sends from the snapshot it holds, which keeps the tools of such a server running and admits a call from a list known to be stale, against the source's decision 4.

## One line

`exec` of a connected server's tool proves `contribute`, commits a claim, sends one `tools/call` and never a second, and answers a `Run` whose text is the reply's and whose bytes are files in the session's folder, with every end marked as answered or in doubt.
