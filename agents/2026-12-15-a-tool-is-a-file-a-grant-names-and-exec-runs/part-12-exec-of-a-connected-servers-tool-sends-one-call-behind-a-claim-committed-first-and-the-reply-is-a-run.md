# `exec` of a connected server's tool sends one call, behind a claim committed first, and the reply is a `Run`

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 12 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 8 to 11 of [the MCP directory spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md), as changed by rulings 10 and 14 of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), which are rulings 56 and 60 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md). [A probe](probes/part_12_what_one_call_of_a_servers_tool_sends_and_what_comes_back.py) was run on `dev` for the facts below, and [its output](probes/part_12_output.md) is beside it.

## The outcome wanted

An agent runs a connected server's tool the way it runs anything else, and a host can always tell which calls may have reached a server.

- `exec /.vfs/mcp/maps/tools/geocode --query paris`, from Python, over MCP or as a command of a line, sends the server one `tools/call` and answers a `Run`.
- The text a tool returned is on standard output. An image or a sound it returned is a file in the session's folder, named on standard output by one line.
- A tool that reports its own failure exits 1 with its words on standard error, as a program does.
- Every other failure has one answer and one status, and each says whether the server may have acted.
- A call is never sent twice. Before it is sent, a row that says so is committed; a row with no answer is a call whose outcome is not known.

## Builds on

- **[Part 11](part-11-a-connected-mcp-server-is-a-directory-listed-and-read-by-the-callers-rung-and-nothing-is-called.md)**, drafted and not built: the servers, the owner, the snapshot and the rows. Relied on by number: decision 12, "one task owns one connection for its whole life"; 13, the `MCP_IN_FLIGHT` places; 14, how a broken connection is made again; 18, the immutable snapshot; 25 to 27, the rows and the rights questions; 33, the cleaning of a peer string. This part replaces its decision 30 and the last sentence of its decision 25.
- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**, drafted and not built: a call of a tool. Relied on: decision 2, a root's mask; 3, the rung `contribute`, proven first; 5, the three spellings of an object; 11, the one `ExecStep`; 12, the call log's row; 17, where a deadline starts; 21, `TOOL_OUTPUT_BYTES`; 22, "a failure of the tool is an exit status and not an error of the call".
- **[Part 6](part-6-the-words-of-a-call-are-bound-to-the-tools-schema-by-one-table.md)**, drafted and not built: decision 1, "one pure function binds words for every tool that has a schema", and decisions 4, 11 and 12.
- **[Part 10](part-10-a-served-vfs-lists-exec-and-serve-names-the-tools-a-nameless-caller-could-call.md)**, drafted and not built: decision 8, `callable_by`.
- **The kernel store**, built on `dev`: `commit` and `record_after` (`src/vfs/kernel_store/store.py:256`, `:268`), and the format number (`src/vfs/models/kernel_rows.py:41`).
- **The session spec**, on the branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read`, fit to build and not built. Its part 3, decision 4, has the authority of a call through a session carry the session's folder. Its part 4, decision 8, saves by one `write` with `if_absent=True` and `parents=True` as the call's own authority, and its decision 14 says: "How a block that is no text reaches a `Run` ... is the spec of the MCP directory's". This part and that one may land in either order (decision 22).
- This part is built after parts 5, 6 and 11.

## Terms

- **A call**: one `exec` of a server's tool that passed every check and was handed to the server.
- **A claim**: the row committed before a call is sent.
- **Answered**: the server sent a reply to the call, of any kind.
- **In doubt**: the call was sent, or may have been, and no reply was read.
- **A block**: one item of a reply's `content`: a text, an image, a sound, an embedded resource or a link.

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe on Python 3.13.18 with `mcp` 2.3.0.

- **One `call_tool` is one `tools/call`.** Run: thirteen calls sent thirteen requests, a timed-out call and a cancelled one among them, and no function ran more often than it was called.
- **The session's `call_tool` checks a successful reply against the tool's output schema and raises where it fails.** It raises `RuntimeError` after the reply was read, and the reply is not handed on (`mcp/client/session.py:1101-1102`, `:1125-1154`). Where it does not know the tool it sends a `tools/list` of its own first; run, the first call of the probe sent one.
- **The client's own `call_tool` may send more than one request.** It answers a tool's question and sends the call again, for up to ten rounds; the session's `call_tool` sends one and raises on a question (`mcp/client/session.py:1062`, `:1073-1084`).
- **A reply holds blocks in order and maybe a structured value.** Run: a function that returns a string answered one text block and the value `{'result': ...}`; one that returns a model answered the model as JSON text and as the value; one answered a text, an image, a sound, an embedded resource, a link and a text, in that order; one that returns nothing answered no block.
- **A tool's failure is a reply, and so are a bad argument and an unknown name.** Run against the SDK's own server: `ToolError` answered `is_error` true with the text "Error executing tool fails: no such place"; an exception answered `is_error` true with no word of the exception; a missing argument, an argument of the wrong type and a name that is not a tool each answered `is_error` true and no JSON-RPC error. An argument the tool does not declare was dropped without a word, and the tool ran.
- **A timed-out call raises, and the server's function runs on.** Run: `MCPError -32001`, and a cancelled call left the client usable.
- **The kernel store's format is 3**, and its tables begin with `vfs_kernel_`, `vfs_session`, `vfs_job` or `vfs_call`. A store that finds another number refuses, naming the remedy (`src/vfs/kernel_store/store.py:796`, `:858-869`).
- **Every call has an id, whether or not the call log is on.** `current_call()` holds it (`src/vfs/call_ids.py:83-125`), and "every call still receives a `call_id`" with `log=False` (`src/vfs/base.py:324`).
- **The call log is written behind and may drop a row.** `put_behind` "adds it to a buffer and returns" (`src/vfs/kernel_store/store.py:39-45`), and the row of a call is made when the call ends.
- **A `Run` holds text.** "The streams are text, decoded as UTF-8", and it "holds no rows" (`src/vfs/results/execution.py:55-91`).
- **`vfs.unavailable.in_doubt` is a kind on `dev`**: "the commit did not answer; the change may or may not have landed" (`src/vfs/result_errors.py:152`).

## The problem

A tool of a connected server acts somewhere vfs cannot see. It may send a message or start a deployment. When the reply does not come, nobody on this side knows whether it did.

Three things follow. The call must never be sent twice by vfs, since a second send may be a second deployment. A record that the call was about to be sent must be durable before it is sent, since the call log's row is written after the call, behind, and a process that dies between the send and the row leaves nothing. And each failure must say which side of the send it fell on, since "it failed" and "it may have happened" ask different things of an agent.

A reply is also not a `Run`. It holds blocks, some of them bytes, and every word of it is a peer's.

## Decisions

### Which call is admitted

1. **`exec` of `/.vfs/mcp/<server>/tools/<tool>` is served by the MCP directory.** This replaces part 11's decision 30. The selection is part 8's decision 1, and a root that masks `exec` answers `vfs.unsupported`, 126, for every path beneath the head before any rung is read, by part 5's decision 2. Reason: ruling 47, one verb runs the thing at a path.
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
5. **Before the send, the object is checked for three things and no more.** It is a JSON object that `json.dumps` writes with `allow_nan=False`. Every name in the schema's `required` is a key of it. And where the schema's `additionalProperties` is `false`, it holds no key outside `properties`. A refusal is `vfs.invalid`, status 2, names the key and never the value, and sends nothing. Everything else is the server's to check. Reason: a tool of a server has no model of vfs's, and its schema is a peer's text: a `pattern` in it is a regular expression a peer wrote, and running a peer's schema in full on the host hands the peer the host's processor. Run: the SDK's own server answers a wrong type itself, and drops an undeclared key in silence, which the third check catches where the schema forbids it.
6. **An admitted call is one `ExecStep` and one row of the call log, as part 5's decisions 11 and 12 have a tool's.** The policies are asked after the object is checked and before anything below.
7. **The tool must be the tool the caller was shown.** A snapshot holds, for each tool, the SHA-256 of its descriptor as compact JSON with sorted keys. After the policies and before the claim, the server's current snapshot is read once more. A tool that is gone answers `vfs.not_found`, 127. A tool whose descriptor changed answers `vfs.conflict`, 126, "the tool changed while the call was prepared; read its manual again". Nothing is sent. A snapshot that is due is walked as part 11's decision 21 has it for a read, and the call does not wait for the walk. Reason: the source's decision 5, "a changed descriptor requires a fresh decision"; a policy that admitted a call judged the tool it could read.

### The deadline and the place

8. **A call has a deadline, made when the policies have admitted it.** It is the file system's ceiling for a line, 30 seconds by default, or the running line's own deadline where that is sooner, by part 5's decision 17. The wait for a place, the wait for a connection, the claim's commit and the server's answer all spend it. The SDK's own read timeout is not used. Reason: one clock for a call, the one every tool has.
9. **A call takes one of the server's `MCP_IN_FLIGHT` places**, and waits for one under its deadline as part 11's decision 13 has a read wait. A deadline that passes before the call is sent answers `vfs.timeout`, 124, with no claim written.
10. **A server that is not connected is connected first, or the call is refused unsent.** The call joins the one attempt part 11's decision 14 allows, under its deadline. Where no attempt may be made yet, or the attempt fails, the call answers `vfs.unavailable.backend`, status 1, with no claim written.

### The claim

11. **A claim is committed before the call is handed to the server.** It is one row of a new table of the kernel store, `vfs_call_claims`, written by one `commit` that has ended before the request is handed to the owner. No store transaction is open while the server is awaited. The row holds the call's id as its key, the server's name, the tool's name, the actor and its kind, the session's id where there is one, the time, and the time after which `destroy` may remove it. It holds no argument. Reason: rulings 32 and 56, "a call to an MCP server keeps its claim, so a call whose outcome is unknown is recorded as in doubt"; the arguments are the call log's to keep, under its own rules for text.
12. **The id is the call's own.** It is `current_call().call_id`, read in `exec` on the caller's task before the request is handed on, since the owner's task holds none of the caller's context. It is the id of the call log's row for the same `exec`, so the two tables join on it. Reason: the source's decision 11.
13. **A claim that cannot be committed refuses the call, and nothing is sent.** A store that cannot be reached or written answers its own classified failure, `vfs.unavailable`, status 1. An id already claimed answers `vfs.conflict`, status 1. Reason: a call sent with no record is the case the claim exists to end.
14. **A claim is written for every caller and on every root.** The system, a caller with no name, a file system built with `log=False` and a root in memory each write one; a root in memory keeps it in its store in memory. Reason: the claim is not the call log's. Each of these callers can make a server act. The source wrote none for them because its claim also named a place where output was kept, which ruling 60 retired.
15. **A claim is settled when a reply is read, and only then.** One `record_after` sets the time, the exit status and the error's kind on the row. A claim with no such time is a call in doubt: the request was handed to the server, or may have been, and no reply was read. A settle that fails adds the store's warning to the `Run` and changes nothing else; the row then reads as in doubt, which errs toward the truth that cannot be disproved. Nothing reads a claim to decide anything, and nothing sends a call again because of one.
16. **A claim lives as long as a row of the call log.** Its last day is the time of the claim plus the file system's `log_lifetime`, and `None` keeps it. `destroy` of the root's trash removes expired claims in chunks, through a destroyer registered with the store, whether or not the call log is on.
17. **The store's format moves from 3 to 4, and no row is migrated.** A store made at 3 answers the refusal it answers today, which names the remedy. Reason: the design is not released, and part 2's decision 15 migrates nothing either.

### Sent once

18. **One admitted call sends one `tools/call`, and vfs never sends it again.** Not after a deadline, a cancellation, a lost connection, a new connection, a mismatch of headers or any error. The owner sends by the SDK session's `call_tool` and never by the client's, whose loop answers a tool's question and sends again. A tool that asks a question answers `vfs.unsupported`, 126, "the tool asked a question, and no answer can be carried yet", and the claim is settled, since the server answered. Reason: ruling 56, "a call of `exec` sent twice runs twice"; a second send is the caller's to make, by a second `exec`. Run: thirteen calls, thirteen requests.
19. **A call sends no `tools/list`.** A walk has listed every tool on the session before any call is admitted, so the session knows each tool's output schema and asks for none. Reason: run, a session that does not know a tool lists them all before it answers.
20. **Each end has one answer, one status and one state of the claim.**

    | What happened | The answer | The status | The claim |
    |---|---|---|---|
    | a reply with `is_error` false | a `Run` of its blocks | 0 | settled |
    | a reply with `is_error` true | a `Run` with its text on standard error, `success` true, no fatal error | 1 | settled |
    | the server's error `-32602` | `vfs.invalid` | 2 | settled |
    | the server's error `-32601` | `vfs.not_found` | 127 | settled |
    | any other error the server sent | `vfs.unavailable.backend`, with the server's message cleaned and cut to 200 characters | 1 | settled |
    | a reply the SDK refuses: malformed, or a structured value that fails the tool's own output schema | `vfs.unavailable.backend`, "the server's reply could not be read" | 1 | settled |
    | a reply past the bound of decision 26 | `vfs.budget_exhausted` | 137 | settled |
    | the connection was lost after the claim | `vfs.unavailable.in_doubt`, "the call was sent and no reply was read; the tool may have run" | 1 | in doubt |
    | the deadline passed after the claim | `vfs.timeout`, with the same last clause | 124 | in doubt |
    | the caller cancelled after the claim | `CancelledError` leaves `exec` | | in doubt |

    A lost connection marks the connection broken, by part 11's decision 14. On a deadline or a cancellation the request is cancelled and a late reply is dropped. Reason: the source's decision 9. The kind `vfs.unavailable.in_doubt` is the one `dev` has for a change that may or may not have landed. A reply the SDK refuses was still a reply, so the claim is settled; its content is lost, which is choice 2.

### The reply as a `Run`

21. **The blocks are written in the order sent, each as text on one stream.** The stream is standard output, or standard error where `is_error` is true. Every peer string is cleaned by part 11's decision 33 first, which removes U+001B among the controls, so no escape sequence reaches a terminal.

    | The block | What is written |
    |---|---|
    | a text | its text, and a newline where it ends with none |
    | an image, a sound, or an embedded resource that holds bytes | one line, by decision 22 |
    | an embedded resource that holds text | its text, and a newline where it ends with none |
    | a link | `[link: <uri> <name>]`; nothing is fetched |

    Where a reply holds no block and a structured value, the value is written as compact JSON and a newline. Otherwise the structured value is not written: run, the SDK's server sends it beside the same content as text. Reason: the plan's choice 4; ruling 60.
22. **A block of bytes is a file in the session's folder, and one line names it.** Where the call's authority carries a session's folder, every such block of one reply is saved by one `write`, with `if_absent=True` and `parents=True`, as the call's own authority, at `<folder>/output/<stem>.<i>.<ext>`. `<stem>` is the 26 characters the session spec's part 4 makes for a saved stream, `<i>` is the block's place in the reply, and `<ext>` is read from a fixed table of media types, `bin` for any other. The line is `[<media type>, <n> bytes, saved in <path>]`. With no folder the line is `[<media type>, <n> bytes, not kept: call through a session to save it]`. A save that fails writes `[<media type>, <n> bytes, not kept: the save failed]` and adds the write's error as a warning. The bytes are decoded from base64 strictly, and a block that does not decode is a reply the SDK refuses, by decision 20. A media type that does not match `^[a-z0-9!#$&^_.+-]{1,63}/[a-z0-9!#$&^_.+-]{1,63}$` is written as `application/octet-stream`. The save is made whether the call is a line's or direct, since a `Run` cannot carry the bytes onward. Until the session spec lands no authority carries a folder, and every block of bytes is "not kept". Reason: ruling 60, "the blocks a tool call returns are normal files in the session's folder"; this is the one thing `exec` saves, against part 5's decision 23, because a `Run` holds text. What the ruling says of a call with no session is choice 1.
23. **The text of the streams is cut and saved by the session spec's rule, with no rule of this part.** The `Run` leaves `exec` as any `Run` does.
24. **A tool's own failure is an exit status.** `is_error` true answers status 1, `success` true and no fatal error, by part 5's decision 22. Run: against the SDK's own server a bad argument and an unknown name arrive this way too, as the server's words on standard error.
25. **The server's words are the server's.** Nothing in a reply is read as an instruction, a path to open, or a URI to fetch. A link's URI and a resource's URI are printed and never followed. Reason: the source's decisions 7 and 11.
26. **A reply is bounded as a whole.** At most `MCP_BLOCK_LIMIT`, 1,024, blocks; and the text of the streams with the decoded bytes of every block within `TOOL_OUTPUT_BYTES`, 16,777,216. A reply past either answers `vfs.budget_exhausted`, 137, with no part of it, and saves nothing. Reason: part 5's decision 21; a peer chooses the size of what it sends.

### What else changes

27. **`callable_by` names a server's tools.** Part 10's function answers the tools of every connected server the caller holds `contribute` at, beside the registered tools, by one more `rungs_at`. So `serve` refuses, or logs, a server's tools that a caller with no name could call, in the same clause and the same records. `capabilities()` holds `exec` while a server is connected and the root does not mask it.
28. **A line runs a server's tool as it runs any file.** Part 9's lookup finds the tool where a caller put `/.vfs/mcp/<server>/tools` on its `PATH`, since its row is `executable` at `contribute`, and starts it by the one call of `exec`. The catalogue's question, `exec_takes_input`, answers for a server's tool what part 6's decision 11 gives its schema. No server's directory is on the default `PATH`.
29. **A server's tool is handed no context and no credential.** It runs elsewhere. Nothing of the caller is sent with a call but the arguments. Reason: a credential for the caller is part 13's.

## Cost

- **A call** is per verb call, and only the calls that run a server's tool. It is one `rungs_at` of one path; one commit of one row in the kernel store, about 30 a second at most if every call at the peak were one; one request to the server; and one `record_after` of one row. On SQLite the claim's commit takes the file's one writer for the length of a commit, as the store's docstring says of every store write.
- **No lock is held across the server's answer.** The claim's transaction has ended before the request is handed on, and the settle begins after the reply is read.
- **A read never waits on a call.** A call takes a place of its own server's sixteen and nothing a read needs but a place for a resource's body.
- **The table** grows by one row a call and is cut by `destroy` in chunks, with the call log's lifetime. At 150,000 verb calls a day, if one in ten ran a server's tool, a year is about 5,500,000 rows of a few hundred bytes. No statement reads the table but the settle, by its key, and the destroyer, by its time.
- **A saved block** is one `write` a reply for all its blocks, by the session spec's count: 19 statements on Postgres and 23 on SQLite, whatever the size.
- **Memory** is one reply at a time a place: at most 16 MiB of decoded content, sixteen at once a server.

## Left as it is

- **The call log.** A call's row is written by the wrapper `exec` has, with what the log keeps for `exec` today.
- **Part 11's rows, walks and rights questions**, but for the two sentences named under Builds on.
- **The session spec's cut and save of a stream.**
- **A registered tool.** Parts 5 to 7 are unchanged, and a registered tool writes no claim: it runs in the host's own process.

## Tests

Each is written and seen failing before the code. The server is the SDK's own, in the test's process, with every request counted by method and every run of a function counted.

- `tests/mcp_servers/test_call.py::test_the_refusals_before_a_send`: one case for each row of decision 2 and for decisions 3, 5, 7, 9 and 10, for a named caller, a caller with no name and the system; each sends zero requests and writes no claim.
- `tests/mcp_servers/test_call.py::test_a_hidden_tool_answers_as_an_absent_one`: the leak test. Two file systems that differ by one tool the caller cannot list; equal answers, statuses and statements.
- `tests/mcp_servers/test_call.py::test_one_exec_is_one_tools_call_and_no_list`: counted, for a direct call, a call over the served verb and a command of a line.
- `tests/mcp_servers/test_call.py::test_nothing_is_sent_again`: a deadline, a cancellation, a connection killed after the send and a new connection; the function ran once and one request was counted in each.
- `tests/mcp_servers/test_call.py::test_a_tool_that_asks_a_question_is_unsupported_and_sent_once`.
- `tests/mcp_servers/test_call.py::test_each_end_has_one_answer`: one case for each row of decision 20, asserting the kind, the status, the stream and the state of the claim.
- `tests/mcp_servers/test_call.py::test_a_tool_that_changed_under_a_policy_is_a_conflict`: a policy that awaits while a walk publishes another descriptor; zero requests.
- `tests/mcp_servers/test_call.py::test_the_three_checks_of_an_object`: a missing required key, an undeclared key where the schema forbids one and where it does not, and a value JSON cannot hold; the refusal names the key and not the value; a schema with a `pattern` is never compiled.
- `tests/mcp_servers/test_claim.py::test_the_claim_is_committed_before_the_request_is_handed_on`: a server that reads the table when the request arrives finds the row, and a spy on the store finds no transaction open while the server is awaited.
- `tests/mcp_servers/test_claim.py::test_a_claim_that_cannot_be_committed_sends_nothing`: a store that raises, and an id already claimed.
- `tests/mcp_servers/test_claim.py::test_every_caller_and_every_root_writes_a_claim`: the system, a caller with no name, `log=False` and a root in memory.
- `tests/mcp_servers/test_claim.py::test_the_claim_and_the_call_log_row_share_an_id`, and `test_a_claim_holds_no_argument`.
- `tests/mcp_servers/test_claim.py::test_a_process_that_ends_after_the_send_leaves_a_claim_in_doubt`: the owner is ended before the reply; a second file system opened on the same database reads a row with no answer time.
- `tests/mcp_servers/test_claim.py::test_a_failed_settle_is_a_warning_and_the_run_is_whole`.
- `tests/mcp_servers/test_claim.py::test_destroy_removes_expired_claims_in_chunks`, on a moved clock, with `log=False` too.
- `tests/kernel_store/test_store.py::test_the_format_is_four_and_a_store_at_three_refuses`.
- `tests/mcp_servers/test_reply.py::test_blocks_are_written_in_order`: the six blocks of the probe; a text with no final newline gains one; a reply of no block and a structured value prints the value; `is_error` writes to standard error with status 1 and `success` true.
- `tests/mcp_servers/test_reply.py::test_a_block_of_bytes_is_saved_in_the_sessions_folder`: through an authority that carries a folder, one `write` for two blocks, the lines name the paths, and the files hold the bytes; with no folder nothing is written and the line says so; a refused write gives the third line and a warning.
- `tests/mcp_servers/test_reply.py::test_a_peers_words_are_cleaned_and_nothing_is_fetched`: an escape sequence, a right-to-left override, a media type with a line break, and a link; counted requests show no fetch.
- `tests/mcp_servers/test_reply.py::test_a_reply_past_a_bound_is_137_and_saves_nothing`: 1,025 blocks, and bytes past the bound.
- `tests/mcp/test_serve.py::test_serve_names_a_servers_tools_a_nameless_caller_could_call`, and `tests/base/test_tools.py::test_callable_by_reads_one_rule_of_who_is_asked_and_one_rung` gains a connected server.
- `tests/shell/test_lookup.py::test_a_servers_tool_on_path_runs_by_one_exec`: with the server's `tools` directory on `PATH`; and not on the default `PATH`.

The Postgres leg runs `test_claim.py`, since the claim is a table of the store.

## Scope

In: `src/vfs/mcp_servers/directory.py` (the admission, the table of decision 2, `executable`); `src/vfs/mcp_servers/snapshot.py` (the descriptor's digest); `src/vfs/mcp_servers/owner.py` (the one send and the classification of what the SDK raises); a new `src/vfs/mcp_servers/reply.py` (the blocks as a `Run`, with no import of the SDK); a new `src/vfs/kernel_store/claims.py` (the claim, its settle and its destroyer); `src/vfs/models/kernel_rows.py` (the table and the format number); `src/vfs/base.py` (the selection for `exec`, the save of a reply's blocks, `capabilities()`); `src/vfs/catalogue.py` (`callable_by` and `exec_takes_input`); the documentation named below; and the tests named. `scripts/docs.sh check` is run beside `scripts/ci.sh`, and the Postgres leg is run.

Out:

- A credential for the caller, and a connection for each caller: part 13.
- An answer to a tool's question, and a call that waits for a person: the job spec.
- A request key that makes a repeat return the first result: not in 0.1.0, by ruling 56.
- A verb or a method that lists the claims. They are read with SQL, as the call log is.
- A structured value beside content, and a block of a kind the SDK does not know.
- Progress notices from a server.

## What the docs must say

- The how-to page "Connect an MCP server": how a tool is run, by each of the three spellings; what each status means; that a call is never repeated and what "the tool may have run" asks of the reader; where an image is saved and what is printed with no session.
- `documentation/reference/call-log.md`: the table `vfs_call_claims`, column by column; the query that lists the calls in doubt; that it is written with `log=False` too, and who may read it.
- `documentation/reference/shell.md`: a server's tool on `PATH`, and the line a block of bytes prints.
- `documentation/how-to/expose-over-mcp.md`: an open posture opens a connected server's tools too, and the refusal names them.
- `documentation/how-to/take-vfs-to-production.md`: a server's tool acts outside vfs; grant `contribute` at a tool's path as a deployment key is granted.
- The docstring of `exec`: a path beneath `/.vfs/mcp`.

## Earlier decisions this reverses

- **The source's decision 8**, where the raw reply is captured on the transport before the SDK checks it, and a structured value that fails the tool's schema keeps the content with a warning. The SDK's session reads the reply, and one it refuses is `vfs.unavailable.backend` (decision 20, choice 2).
- **The source's decision 9**, where a lost connection is `vfs.unavailable.backend` and a mismatch of headers is `vfs.conflict`. A reply not read after a send is `vfs.unavailable.in_doubt`, and a mismatch is whatever error the server sent (decision 20).
- **The source's decision 11**, the run store's blocks at `/.vfs/run/<id>/<i>`, with an owner, a quota and an expiry, and no claim for the system, a caller with no name or a root in memory. Ruling 60 retired the path; a block is a file in the session's folder, and every caller writes a claim (decisions 14 and 22).
- **The source's decision 5**, where a tool is run at `read`. It is `contribute`, by ruling 52.
- **Part 5's decision 23**, "`exec` saves nothing", for a block of bytes alone (decision 22).
- **Part 11's decision 30 and the last sentence of its decision 25** (decisions 1 and 2).

## Not checked

- Nothing of the design was built. The probe ran the SDK's client against a server in its own process, over no transport a deployment uses.
- That the session's `call_tool` sends no `tools/list` after a walk made with `cache_mode="bypass"` was read at `mcp/client/session.py:1125-1127` and `:1317-1327` and not run.
- What the SDK raises for a connection lost between the claim and the write, on each transport, was not run; decision 20 reads every such end as in doubt. It is the first study of part 11's decision 1.
- That the SDK sends the server a cancellation when a request is cancelled was not read.
- Whether a real server answers a bad argument with `-32602` or with `is_error`, as the SDK's own does, was not surveyed.
- What a reply with a block of an unknown kind does in the SDK was not run.
- The claim's commit on SQLite beside a 10,000-file batch waits its four tries and can fail; how often was not measured.
- The session spec is on another branch and not built; decision 22 was written from its text.
- The Postgres leg was not run.
- No spec review was run on this part.

## Choices to confirm

1. **A block of bytes with no session.** The side taken: one line that names its media type and size and says it was not kept (decision 22), which is the plan's choice 4. Ruling 60 says that with no session the caller "has them in the reply". The other side carries the bytes in the `Run`, as base64 under one key of its data, so that a host or the wire adapter can hand them on, at the cost of a second place in a `Run` that every reader must know.
2. **A reply whose structured value fails the tool's own schema.** The side taken: `vfs.unavailable.backend`, status 1, the claim settled, the content lost, since the SDK's session raises before it hands the reply on (decision 20). The other side is the source's: keep the content, drop the value and warn, which needs a send that goes around the SDK's check and which part 11's first study would have to show.
3. **Whether a deadline that passes after the send is `vfs.timeout` or `vfs.unavailable.in_doubt`.** The side taken: `vfs.timeout`, 124, with words that say the tool may have run, so a line's `timeout` and `$?` read as they do for any command (decision 20). The other side uses the one kind for every call in doubt.
4. **How much of a peer's schema is checked before the send.** The side taken: three things (decision 5). The other side validates the whole object against the schema with the validator the SDK already depends on, which refuses more before a send and runs a peer's `pattern` on the host.
5. **Whether every caller writes a claim.** The side taken: yes, the system, a caller with no name and `log=False` included (decision 14). The other side is the source's, where those write none.

## One line

`exec` of a connected server's tool proves `contribute`, commits a claim, sends one `tools/call` and never a second, and answers a `Run` whose text is the reply's and whose bytes are files in the session's folder, with every end marked as answered or in doubt.
