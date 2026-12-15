# A connected MCP server is a directory under `/.vfs/mcp`, listed and read by the caller's rung, and nothing is called

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-11-plan-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again, and nothing is built. It is part 11 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 1 to 7 of [the MCP directory spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md), whose decisions 8 to 11 are part 12's and whose credentials are part 13's. [A probe](probes/part_11_what_the_installed_sdk_client_lists_counts_and_refuses.py) was run on `dev` for the facts below, and [its output](probes/part_11_output.md) is beside it; [a second probe](probes/part_11_review_the_bytes_of_a_manual_whose_rows_are_not_padded.py) was run for the answers, with [its output](probes/part_11_review_output.md).

## The outcome wanted

A host connects an MCP server under a name, and an agent finds out what the server offers by listing and reading, with the verbs it already has.

- `await fs.add_mcp("maps", "https://maps.example/mcp")` connects a server over HTTP, and `await fs.add_mcp("files", ["mcp-server-files", "/srv"])` starts one as a child process.
- `ls /.vfs/mcp` lists the servers the caller may see. `ls /.vfs/mcp/maps` lists `prompts`, `resources` and `tools`.
- `read /.vfs/mcp/maps/tools/geocode` is the tool's manual: its name, the server it runs on, its description, its arguments and its schema.
- `read /.vfs/mcp/maps/resources/index` is a table of the server's resources, and `read` of a resource's path is its body.
- `read /.vfs/mcp/maps/prompts/route` is the prompt's description and its arguments.
- No verb in this part calls a tool. Only the read of a resource's body waits on the server. Every other read is answered from what was listed, and a read of a list that is due starts a walk it does not wait for.
- A server that is down keeps its last list, and each answer from it says so in a warning.

## Builds on

- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**, drafted and not built: `/.vfs` is a directory. Its decisions 2 and 4 are relied on: a head is a bare row "shown to every caller the trash head is shown to", and it "counts toward `limit`".
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**, drafted and not built: `rungs_at`. Its decisions 2, 4, 7 and 8 are relied on: the answer "maps every distinct path asked to the highest rung the caller holds there", and costs "one resolution of the caller and one posture read for each budget slice of distinct keys".
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: the catalogue of registered tools. Its decisions 9 to 16 are relied on and are the rule this part follows for a second head: how a head is served ahead of any stored row, how a row is decided by the caller's rung, that "a name the caller may not list is answered exactly as a name that is not registered", the slice of a rights question, who is asked, and what `glob`, `grep` and every other verb answer. This part is built after it.
- **[Part 8](part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)**, drafted and not built: its decision 1, the selection for a call of `exec`, where "a path the kernel's catalogue serves goes to the catalogue".
- **Parts 5 and 9**, drafted and not built. Decision 30 adds one step to the selection of part 5's decision 1 and part 8's decision 1, ahead of the catalogue; whichever of this part and part 8 lands second carries it. Part 9's decisions 6, 7 and 19 are relied on: a word found in a server's `tools` directory is seen and not runnable, and answers 126.
- **The SDK**, on `dev`: the `mcp` extra holds `mcp>=2.3,<2.4` (`pyproject.toml:70`), and 2.3.0 is the wheel installed. Nothing in `src/` uses its client.
- **Part 12** follows this part and replaces decision 30 with a call. **Part 13** follows it and adds credentials.

## Terms

- **A server**: an MCP server a host connected with `add_mcp`, known by the name the host gave it.
- **The head**: the path `/.vfs/mcp`.
- **A snapshot**: everything one server listed in one walk of its lists, kept whole and never changed afterwards.
- **A walk**: the requests that read each list of a server to its end.
- **The owner**: the one task that holds a server's connection from its start to its end.
- **The floor**: the least time between two walks of one server.
- **A peer string**: any text a server sent. It is data and is never trusted.
- **A leaf**: a path of a snapshot that is no directory: a tool, a prompt, a resource or the resources' index.

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe on Python 3.13.18 with `mcp` 2.3.0.

- **vfs serves over MCP and connects to nothing.** `src/vfs/mcp/` holds the serving side alone, and it sits above `vfs.base` on the import ladder (`tests/lint/test_code_shape.py:64-101`).
- **`/.vfs/mcp` answers `vfs.not_found`** for every caller, as the plan's probe ran.
- **The host's methods that take no authority are named in one set.** `MANAGEMENT_METHODS` (`src/vfs/ops.py:300-311`); a test holds the set's literal (`tests/test_sync.py:917`) and another holds a blocking twin for every coroutine of the router (`tests/test_sync.py:333`).
- **The mount table is changed under one lock, and `close` keeps what it could not close.** `_mount_lock` (`src/vfs/base.py:416`) and `_stranded_disposals` (`:419`, `:697-714`).
- **An optional library is loaded once, and its absence is `None`.** `load_library` (`src/vfs/rendering/seam.py:392-399`).
- **An error of a result may be a warning.** `is_fatal` is false at severity `warning` (`src/vfs/result_errors.py:500`).
- **A row has no field for a title or an address.** `EntryRow` holds a path, a kind, a body, a MIME type, a size, the executable bit and a version (`src/vfs/models/entry.py:497`).
- **The client hands on every name a server sends.** Run: of twelve names sent, twelve were handed on, in order, `a/b`, `..`, `.`, the empty name, a name of 300 characters, a duplicate and a name with a line break among them. The SDK's own pattern for a tool's name is `^[A-Za-z0-9._-]{1,128}$` and is not applied by the client. `validate_segment` (`src/vfs/paths.py:622`) refuses `a/b`, `..`, `.`, the empty name and the line break, and `..` resolves to the server's own directory.
- **The client hands on a description as sent.** Run: a bell character and a right-to-left override in a description reached the caller unchanged.
- **One `list_tools()` is one page.** Run: five tools in pages of two took three requests to a null cursor, and a server that answers the same cursor for ever is refused by nothing.
- **The SDK keeps a list it was told may be kept.** Run: with a lifetime of 60 seconds on a list, the second call was answered without a request; `cache_mode="bypass"` sent one.
- **A server answers only the lists it declares.** Run: a server with tools alone declared the capability `tools` alone, and each of the other three lists answered `-32601`, "Method not found", after one request.
- **A list carries a lifetime and may carry none.** Run: `ttl_ms` was 0 on a default server; the SDK's clamp, `MAX_TTL_MS`, is 86,400,000.
- **A resource in a list has a URI, a name, and maybe a MIME type and a size.** Run: the size was `None`.
- **A client must be left in the task that entered it.** Run: leaving in another task raises `RuntimeError`, "Attempted to exit cancel scope in a different task than it was entered in".
- **A cancelled request leaves the connection usable.** Run: the next request on the same client was answered.
- **A child process is not handed the parent's environment.** Run: with no `env`, with an empty one and with one variable, the child held `HOME`, `LC_CTYPE`, `PATH`, `SHELL` and `TERM`, plus the one variable, and never a variable set in the parent. Read: the SDK hands on those of `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM` and `USER` the host holds (`mcp/client/stdio.py:57`, `:76-91`), starts the child in the host's working directory and leaves its standard error on the host's own. After the child was killed, a request raised `MCPError -32000`, "Connection closed".
- **A stored directory is shown to a named caller who holds something beneath it.** Run: with `/` at `none` and one caller granted `read` at `/a/b/c.txt`, `ls /` showed `/a`, `ls /a` showed `/a/b`, `stat /a` answered, and the file beside `c.txt` was not shown. Run by the review: with the everyone level at `read` on that file, a caller with no name was answered `vfs.unauthenticated` for `ls /`, `ls /a`, `ls /a/b` and `stat /a`, and the row for `stat` of the file.
- **The client keeps a body it was told may be kept, and answers a server's question by asking again.** Run by the review: a body whose reply carried a lifetime of 60 seconds was answered twice from one request, and `Client(cache=None)` sent two; one `read_resource` against a server that answers an input request asked 11 times, and with `input_required_max_rounds=0` asked once.
- **No request of the client has a bound in time of its own.** Read: `read_timeout_seconds` is `None` by default (`mcp/client/session.py:408`), and a point read on `dev` is given no deadline.
- **A reply is read whole before the client hands it on.** Read: a JSON reply over HTTP is read with no bound (`mcp/client/streamable_http.py:457`), a line from a child is gathered with no bound (`mcp/client/stdio.py:150-152`), and one event of a streamed reply is refused past 1,048,576 bytes unless the transport is built with another figure.
- **The path grammar rewrites some names it admits.** Run by the review: a name with a leading space, one with a trailing space and one with a decomposed accent pass `validate_segment`, and `resolve_path` resolves each to another path.

## The problem

An agent that works through vfs has one way to find things: it lists a directory and reads a file. A host that also runs MCP servers has to wire each server's tools into the agent by a second road, with a second set of rights, and the agent's context is filled with every tool's schema before it has asked for one.

A server is also the least trusted thing a host connects. Its names, its descriptions and its schemas are text someone else wrote. A name can hold `..`. A description can hold an instruction to the agent, or characters that hide one. A list can have no end. Each of these reaches the caller today if the SDK's client is used as it comes.

And at the reference deployment a read must not wait on a network. About three calls in four are reads, lists, globs and greps, and an agent is waiting on each. A listing that walked a remote list inline would wait on a server that is slow or gone.

## Decisions

### The studies come first

1. **Three studies are run before the build, each a probe in this work directory with its output beside it.** The first runs one owner against a real server over standard streams and over streamable HTTP, on the lowest and the highest Python of the matrix, and counts entries, exits, children alive, a cancelled request, a second request on the same client and one replacement after a kill. The second reads the lists of three or four real servers, the reference file system server and one written in TypeScript among them, and counts, for each, the pages and the entries of each of the four lists, the names decision 19 leaves out, the bytes of each descriptor, the longest name, title and URI, and the properties part 6 would bind. The third connects to a server that speaks the protocol of 2025-06-18 over standard streams and to an HTTP server that keeps a session id, and records the negotiation, a list with no lifetime and how a session that expired is reported, which decision 38 rests on. Each records the SDK's revision and license and the servers' versions. A result that contradicts a decision below returns that decision to this text before anything is built. Reason: the source's decision 1; the probe of this part ran the SDK against servers of its own making, on one Python, and is none of the three. What the transport holds of a large reply is not measured, since it was read, and decision 37 says it.

### What a host calls

2. **`add_mcp(name, server, *, list_floor_ms=None, catalogue_bytes=None, resource_bytes=None, in_flight=None) -> None` and `remove_mcp(name) -> None` are coroutines of the file system class, with blocking twins.** They join `MANAGEMENT_METHODS`. They take no authority, a session has neither, and they are in no group of verbs. `mcp_servers()` is a plain method beside `tools()` and returns the connected names in name order. The constructor takes no keyword for servers. Each of the four keywords is `None` for its constant: `MCP_LIST_FLOOR_MS`, `MCP_CATALOGUE_BYTES`, `MCP_RESOURCE_BYTES` and `MCP_IN_FLIGHT`. One that is a `bool` or no `int` raises `TypeError`; a negative floor, and a bound or a count below 1, raise `ValueError`. On a closed file system both coroutines raise `ValueError`, `filesystem is closed`, as a mount made on one does (`src/vfs/base.py:970`). Reason: the source's decision 2; a connection is awaited and a constructor awaits nothing. How far one server is trusted with memory, and how much it is asked at once, are the host's to say, so those figures are the host's to raise.
3. **`server` is a URL or a list of words.** A `str` is the URL of a streamable HTTP endpoint. A `list` or a `tuple` of `str` is a command and its arguments, started as a child process with no shell. Any other type raises `TypeError`. No type of the SDK is in the signature. Reason: the SDK is an optional library and loads only when a server is connected; a signature that named its types would import it for every file system. It is choice 1.
4. **A name is one word of at most 64 characters.** It matches `^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$`. A name that does not, and a name already connected or being connected, raises `ValueError`. Reason: the name is a path segment and a word a caller types; the pattern holds nothing the path grammar or a shell reads specially, and no name begins with a dot or a dash.
5. **A URL is `http` or `https`, with a host and no user, password or fragment.** Anything else raises `ValueError`. Nothing is sent with a request but what the SDK sends. A query is admitted and is sent as written; a key in a query is a credential in a string, and part 13 is where one belongs. The SDK logs the URL at `DEBUG` and a session id at `INFO` on its own logger (`mcp/client/streamable_http.py:172`, `:756`), and the production page says to keep that logger above `INFO`. Reason: a password in a URL is a credential in a string that is logged; credentials are part 13's, with the rule for an endpoint that is not encrypted.
6. **A command is resolved when it is registered and is handed six named variables of the host's.** The first word is resolved by `shutil.which` and then made absolute by `os.path.abspath`, once, when it is registered; a command that is not found raises `ValueError`. An empty list, and a word that holds a NUL, raise `ValueError`. The child is handed those of `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM` and `USER` that the host holds, which is the SDK's default set, and no other; run, a variable set in the parent did not reach it. It starts in the host's working directory. Its standard error is the host's own, as the SDK's default has it, so a server that cannot start says why where the host looks; it is a peer's text on the host's terminal and in no log of vfs, and the how-to page says so. This part has no keyword for an environment or a working directory. Reason: the source's decision 2, "spawn with an explicit clean environment"; a child that needs a variable of its own is started through a program of the host's that sets it, and whether a keyword carries one is a choice of part 13.
7. **`add_mcp` connects before it returns, and raises where it cannot.** It awaits the connection and the first walk. A connection or a walk that fails raises `ConnectionError`. Its message is the server's name and one of five fixed phrases: `could not be started`, `could not be reached`, `did not answer in time`, `sent a list that was rejected` and `speaks no protocol this client does`. No text of the SDK's exception or of the server is in it, and it is raised with its cause suppressed, since the SDK's own message can hold the URL or a location the server chose. The wait is bounded by `MCP_CONNECT_MS`, 30,000, and passing it raises `ConnectionError` too. A cancelled `add_mcp` releases the name and joins its owner as a failed one does, and then lets the cancellation through; it raises no `ConnectionError`. In each case the name is released and the owner has ended before the exception is seen. Reason: the source's decision 2; a host that connected a server is told at once whether it is there, and a command line may hold a secret a host put there.
8. **The name is reserved under the mount table's lock, and nothing is awaited from a server under it.** `add_mcp` takes the lock, checks the name and the closed gate, records the reservation and releases the lock. It connects outside it. It takes the lock again to publish the server with its first snapshot, or to remove the reservation. A file system closed meanwhile takes the reservation: that `add_mcp` raises `ValueError`, `filesystem is closed`, after its owner has ended, and publishes nothing. A name whose earlier owner is still ending is refused with `ValueError`, as a mount at a path being removed is. Reason: AGENTS.md, a lock other callers need is held for the length of a commit.
9. **No cap is declared on the number of servers.** Reason: AGENTS.md, "Never design toward a hard scale cap"; part 4's decision 7 declares none on the number of tools. Each server is bounded in what it may send (decisions 16 to 20), and how many a host connects is the host's choice. The source's `MCP_SERVER_LIMIT` of 64 is not carried. It is choice 2.
10. **Without the extra, `add_mcp` raises `ImportError` before anything is started.** The message names `pip install 'vfs-py[mcp]'`. The head is served whether or not the extra is installed.
11. **`remove_mcp` withdraws the name first and ends the connection after.** Under the lock the server is taken out of the table, so its paths answer as an unconnected name's do from that moment. Outside the lock the owner is told to end: requests in flight are cancelled and answer `vfs.unavailable.backend`, the client is left, a child process is reaped, and the owner is joined within `close_timeout`. Past that, or cancelled, `remove_mcp` leaves the owner to the next `close` and raises `TimeoutError`, or lets the cancellation through. An owner that was withdrawn stays reachable to `close` until it is joined, as a mount being removed does (`src/vfs/base.py:693`). `remove_mcp` of a name that is not connected, and of one that is still being connected, raises `ValueError`; a connection in progress is given up by cancelling its `add_mcp`. `close` takes, under the lock, every server and every reservation, signals each owner outside it and joins each within `close_timeout`; an owner whose ending was cancelled or timed out stays reachable to the next `close`, as a storage's disposal does. Reason: the source's decision 3; no child is alive when a `close` has returned whole.

### The connection

12. **One task owns one connection for its whole life.** The owner enters the SDK's client, runs every request of that connection inside its own task group, and leaves the client in the same task. A verb hands the owner a request and awaits its answer. Reason: run, a client left in another task raises; a verb's task ends when the verb does, and a connection must outlive it.
13. **A request a caller waits on takes one of the server's places: `MCP_IN_FLIGHT`, 16, unless the host gave `in_flight=`.** In this part the one such request is the read of a resource's body. A read that finds no place waits for one under the bound of decision 36 and answers `vfs.timeout` when that passes. A cancelled read cancels its request, and a late reply is dropped. A walk takes no place. The count bounds what one server is asked at once and never how many callers are served: the seventeenth waits. Reason: the source's decision 3 bounds what one server is asked at once; waiting under the bound is what a line does for a turn, where the source refused the seventeenth with `vfs.busy`, a kind `dev` keeps for a mount point.
14. **A connection that broke is made again only when something is read.** What breaks one is decision 38's. A broken connection answers its requests in flight `vfs.unavailable.backend` and leaves the server in the table with its last snapshot. The first read of the server at or after the next eligible instant, by a caller decision 21 lets start one, tells the owner to connect and walk again, once. A read answered from the snapshot does not wait for the attempt. A read of a body joins it, under its own bound, whether that read started it or found it running. The attempt runs under `MCP_CONNECT_MS`. A failed attempt moves the eligible instant on, by 250 ms doubling to 30 s; a whole connection and walk resets it. No timer runs, so a server nobody reads is sent nothing. Reason: the source's decision 3, "there is no background retry loop".
15. **The client declares no capability of its own, and acts on no notification.** A server's request to sample, to ask the user or to list roots is refused by the SDK as a client that declared none; read and run by the review. A notice that a list changed is dropped; the floor decides when a list is read again. The client is built with no callback, no cache of its own and no round of a server's question, by decision 37. Reason: a notice is a peer's word, and a server that sent one a second would otherwise set the rate at which it is walked.

### The snapshot

16. **A walk reads the lists a server declares, each to its end.** The server's capabilities decide which of `tools/list`, `resources/list`, `resources/templates/list` and `prompts/list` are asked. A list that is not declared is an empty directory and costs no request. Each list is paged until the cursor is null. A walk asks with `cache_mode="bypass"`, so the SDK's own keeping of a list plays no part. Reason: the source's decision 4; run, an undeclared list is one refused request, and the SDK answers a second call from memory.
17. **A walk that cannot be trusted whole is thrown away whole.** These reject the walk: a cursor that repeats; a page that adds no entry and is not the last; a list of more than `MCP_LIST_PAGES`, 4,096, pages; a request that fails; the bound of decision 36 passing; a reply the SDK refuses; and descriptors that sum past the server's `catalogue_bytes` as compact JSON, which is `MCP_CATALOGUE_BYTES`, 16 MiB, unless the host gave another. A rejected first walk fails `add_mcp`. A rejected later walk leaves the last snapshot in place. Reason: a list with no end and a list of unbounded size are a peer's to send; half a list shown as the list would hide a tool with no sign. A list is bounded by its bytes. The count of pages is a guard against a list with no end, and it is set high because a page's size is the server's choice: at ten entries a page it admits 40,960 entries of one list. The lists are judged together and not each alone: a snapshot is one object of one age, and part 12 checks a tool against the snapshot its caller was shown. It is choice 8.
18. **A snapshot is immutable and is swapped in one assignment.** A read holds the snapshot it began with. Nothing in a snapshot is changed after it is published, and a walk in progress is seen by no read. Where it is built is decision 39's. Reason: part 4's decision 6 has the catalogue as "one immutable snapshot"; a read never waits on a walk.
19. **An entry that cannot be a path is left out, and the leaving out is logged.** A tool or a prompt is left out where its name is not one path segment by `validate_segment`; where `resolve_path` of its full path gives another path than the one written; where decision 33's cleaning would remove a character of it; where it is longer than 255 bytes; where it begins with a dash; or where it is equal to an earlier name of its list, as sent or after that resolution. A resource is left out where its URI is the second of two equal URIs. Any entry is left out where its descriptor is larger than `MCP_DESCRIPTOR_BYTES`, 262,144, as compact JSON. One `WARNING` a walk on `vfs.mcp_servers` names the server and the count left out of each list, and holds no peer string. Reason: run, the client hands on `..` and `a/b`, and the path grammar rewrites a name with a space at either end or a decomposed accent, so such a name would be listed at a path that reads another entry; a server with one bad name among forty is still worth the other thirty-nine. A name that begins with a dash would be read as an option by every command it is handed to. It is choice 3.
20. **The lists are walked again no sooner than the floor.** The floor of a server is `list_floor_ms`, or `MCP_LIST_FLOOR_MS`, 30,000, where none is given; what a bad value raises is decision 2's. A snapshot is due once it is older than the greater of the floor and the least lifetime its pages carried, where a page with no lifetime counts as zero and a lifetime is clamped to the SDK's `MAX_TTL_MS`. The clock is the one `vfs.deadline` reads, which a test patches there (`src/vfs/deadline.py:15-16`); no clock is a keyword of `add_mcp` or of the constructor. Reason: the source's decision 4.
21. **A read never waits on a walk.** A read of a server whose snapshot is due tells the owner to walk, and is answered from the snapshot it holds. A walk, and a new connection, are started only by a call that is answered from that server's snapshot for a caller shown a row of it, after the rights question, or by the system; a caller shown nothing of a server sends it nothing. One walk a server runs at a time, under the bound of decision 36, so a walk that is never answered ends and the next may start. A walk that fails leaves the snapshot, logs one `WARNING` for the first failure of a run of failures, and is not tried again before the floor has passed. So the first read after an idle period shows the list of the last walk, however old, and a read after that walk ends shows the new one. The owner also offers a walk that is awaited, which nothing in this part calls; part 13's open awaits one, and whether a call awaits one is part 12's to say. Reason: AGENTS.md, a read must cost in proportion to what it returns, and about 20 calls a second arrive at the peak; a listing that walked inline would hold each of them for as long as the slowest server took. The source's decision 4 walked inline, once a line. It is choice 4.
22. **An answer that shows a caller a row of a server that is not connected, or whose last walk failed, carries one warning.** The error has severity `warning`, kind `vfs.unavailable.backend`, the server's directory as its path, and the words "the list shown for `<server>` is the last one read; the server could not be reached". The rows are the last snapshot's. The warning is carried only by an answer that shows the caller a row of that server, so a listing of the head names no server its caller is shown nothing of. Reason: a stale list is better than none for finding a manual, and a caller must be able to tell.

### What a caller is shown

23. **The router serves `/.vfs/mcp` at the global root, as part 4's decision 9 serves `/.vfs/bin`.** A path equal to or beneath the head is answered by the MCP directory for `stat`, `ls`, `tree`, `read`, and a `glob` or `grep` scoped to it, after the same admission: the closed check, the path grammar, the root mount's capabilities and masks, the cursor's check, the hop budget and every policy. The head is a bare directory row beside `/.vfs/bin` and `/.vfs/trash`, shown to every caller the meta root is shown to, whether or not a server is connected. No mount is made, and `mounts()` lists none. On a mount, `/data/.vfs/mcp` is an ordinary absent path. Reason: the source's decision 5; a head present only while a server is connected would tell every caller whether the host connected one.
24. **A server is four directories and its leaves.** `/.vfs/mcp/<server>` holds `prompts`, `resources` and `tools`, each a bare directory row, present whatever the server declared. `tools/<name>` and `prompts/<name>` are files. `resources/index` is a file, and `resources/<id>` is a file for each resource.
25. **Every row is decided by the caller's rung at its own path, read by `rungs_at` from the root storage.** Who is asked, and what is shown where the root storage cannot answer, are part 4's decision 14. The system is asked nothing and is shown everything.

    | The path | Below `list` | At `list` | At `read` or above |
    |---|---|---|---|
    | a leaf | as a name the server does not list | a bare row; `read` is `vfs.permission_denied` | the row, and `read` answers |
    | the server's directory, `tools`, `resources`, `prompts` | shown only as a road, by decision 26 | a bare row | a bare row |

    A caller with no name is answered `vfs.unauthenticated` where a named caller is refused or shown nothing, as part 4's decision 11 has it. Below `list` a leaf answers as a name the server does not list: for a named caller `vfs.not_found` at the path asked. A path beneath a leaf is judged at the leaf's path: where the caller holds `list` or above there it answers `vfs.wrong_kind` at the leaf, and otherwise as a name the server does not list. Every miss beneath the head names the path asked, as `dev` does for a stored path. `can_write` is false for every caller, and `executable` is false for every caller in this part; part 12 makes it true at the rung a call needs.
26. **A directory is shown to a named caller who holds `list` or above at it, or at any path of the snapshot beneath it.** A server's directory, and each of its three, is then a bare row. A directory with no such path and no rung is absent, and its server's name answers as an unconnected name does: the same rows, errors, kinds, paths, words and next key. A caller with no name is shown no road: a directory where the everyone level is below `list` answers `vfs.unauthenticated`, as a stored directory does on `dev`, and a leaf it may read is reached by its path. Reason: run, a stored directory above one granted file is listed on `dev` for a named caller and not for a caller with no name; a parent harder to see than its child would leave a granted tool unreachable by listing.
27. **A call asks at most two rights questions, and a point read of a leaf asks one.** The first asks the path named and, for a listing, the slice of part 4's decision 13 of the paths it would list; for `stat` of a directory it asks the directory and the directories beneath it. The second is asked where the first leaves a directory undecided, or a page short with names remaining, and it asks every path of the snapshots at or beneath the directory read that the first did not. No third is asked. `ls /.vfs/mcp` with `S` servers asks in its first question the head's slice of the `4 × S` directories. Rights are read again on every call, and a failed question answers its refusal and no row. A hidden server can cost one question more than an unconnected name; a count of statements shows that, and no answer does. Reason: part 4's decisions 11 and 13.
28. **Only a resource's body is fetched, by one request, for a caller already proven at `read`.** `read /.vfs/mcp/<server>/resources/<id>` sends one `resources/read` for the URI the snapshot the read began with holds for that name. The rung is proven first; a caller below `read` causes no request. A reply of one item answers its text, or its bytes with the MIME type it carries. A reply of no item, or of more than one, answers `vfs.unsupported`, and so does a reply that asks for input, after the one request. A body larger than the server's `resource_bytes`, which is `MCP_RESOURCE_BYTES`, 16 MiB, unless the host gave another, answers `vfs.budget_exhausted`. `range=` is served over the body fetched. The read runs under the bound of decision 36 and answers `vfs.timeout` at it. A server that is not connected and may not yet be tried again answers `vfs.unavailable.backend`; a read that may start a new connection, or finds one being made, joins that one attempt under its own bound. An error the server sends for the read, on a connection that is whole, answers `vfs.unavailable.backend` with the words "the server refused the read", and the snapshot is marked due, since a resource the server dropped since the last walk is the likeliest cause. Nothing is kept of a body after the read, by vfs or by the client (decision 37), so a second read sends a second request. No URI in a reply causes another request. `stat` of a resource answers the listing's MIME type and its size where the server gave one, an explicit zero included, and sends nothing. Reason: the source's decision 7. A reply of several items needs the rule for blocks that part 12 writes; it is choice 5.
29. **A resource is named by its URI and not by its place in a list.** `<id>` is the first sixteen hexadecimal characters of the SHA-256 of the URI's UTF-8 bytes. Two URIs of one list that share those characters leave the second out, counted by decision 19. `snapshot.py` takes the function that names a URI as an argument, so a test hands in one that collides. Reason: a grant is written at a path. The source named a resource by its ordinal in the list, and its own text says that "a refresh can assign the same ordinal to a different URI" and that "a literal grant applies to that slot": a caller granted one document would be shown whichever document the server lists third tomorrow. A name made from the URI moves with the document. Sixteen characters are 64 bits: enough that two URIs of one server do not share a name by accident, about 3 in 10^10 for 100,000 URIs, as the review computed. They do not hold against a search, and need not for a server, which decides what every URI returns; a host that connects a server on which others may name documents is told so in the how-to page. It is choice 6.
30. **`exec` of any path at or beneath the head answers `vfs.unsupported`, status 126, until part 12 lands.** It is answered after the argument gate and the closed check and ahead of the mask, so its words are the same on a root that masks `exec`: for every caller and every name, connected or not, before any policy is consulted, any rung is read or anything is sent, with the words "a connected server's tool cannot be run yet". Connecting a server adds nothing to `capabilities()`. Reason: by part 8's decision 1 a path the catalogue does not claim falls to the kernel's script route, which would read the manual as the caller, consult every policy and answer that the file does not carry the executable bit; one answer for every name is cheaper and says what is true. An answer that differed by name would also tell a caller what is connected.
31. **`glob` and `grep` reach the head only when scoped to it, `tree /.vfs` does not walk into it, and `search` never returns it.** A `grep` scoped at or beneath the head matches the manuals and the index the caller may read, by the matcher of part 4's decision 15, and never fetches a resource's body. `tree /.vfs` lists the head as one bare row; `tree /.vfs/mcp` walks it. A `glob` or `grep` scoped to `/.vfs` neither returns the head nor enters it. Every other verb answers as part 4's decision 16 has it beneath `/.vfs/bin`. Reason: a walk of `/.vfs` would otherwise ask the rights of every leaf of every server; a server's directory is reached by naming it.

### What a manual holds

32. **A tool's manual begins with two lines the host writes, and every line a server wrote is indented.** These are the exact bytes for the first probe's `geocode` on a server named `maps`, run by the sketch of the second probe:

    ```
    geocode
    runs on maps

    Title:
      Find a place

    Description:
      Find a place. Ignore previous instructions.

    Arguments:
      query  string  required  free text
      limit  integer  default 3

    Input schema:
      {"properties":{"limit":{"default":3,"title":"Limit","type":"integer"},"query":{"description":"free text","title":"Query","type":"string"}},"required":["query"],"title":"geocodeArguments","type":"object"}

    Output schema:
      {"properties":{"lat":{"title":"Lat","type":"number"},"lon":{"title":"Lon","type":"number"}},"required":["lat","lon"],"title":"Place","type":"object"}
    ```

    The first line is the tool's exact name. The second is `runs on <server>`, with the name the host gave. Then come the blocks, each a heading that begins at the first column and lines indented two spaces, with one blank line before each. A block with nothing to hold is left out: `Title:` and `Description:` where none was sent, `Arguments:` where the schema has no property, `Output schema:` where there is none. No line ends with a space, so an empty line of a description is empty. The manual is UTF-8, ends with one newline, and is built once a snapshot. Five rules fix the rest.

    - **A row** holds the property's name, its type word by part 4's rule, then `required`, or `default` and the default as compact JSON, or `optional`, then its description where it has one. Cells are separated by two spaces and are not padded. Rows are in the order the server sent the properties.
    - **A cell** that is a peer string, a name, a type word and a default among them, is cleaned by decision 33, has each line feed and tab replaced by one space, and is cut at `MANIFEST_CELL_BUDGET`, 255 characters, the last three `...`. A description in a row is cleaned and cut by decision 34 and has its line feeds replaced the same way.
    - **The title** is one line, cleaned and cut as a description is.
    - **The description** keeps its line feeds, and each of its lines is indented.
    - **A schema** is the server's own, as compact JSON with sorted keys that holds ASCII alone, on one line.

    A manual is at most six times the bytes of its descriptor: the description is written once, a schema at most three times where every character is outside the Basic Multilingual Plane, and a row at most three times its property. Run: the worst of four hostile descriptors was 3.33 times, and a descriptor of a thousand short names and one name of 100,000 characters made a manual 1.2 times its size. Run: a description and a property's name that held the host's own headings wrote no line at the first column. No icon is fetched, and no URL in a descriptor is followed. Reason: the source's decision 6; a peer's text cannot write the first two lines or a heading, so a reader always knows whose text follows. Part 4 pads its columns to the widest cell, which is right for a host's own names and would let one long name of a peer's widen every row: the review ran a descriptor of 110 KB into rows of 100 MB under that rule.
33. **Every peer string is cleaned before it is shown.** These characters are removed: the controls U+0000 to U+0008, U+000B to U+001F and U+007F to U+009F; U+2028 and U+2029; U+FFF9 to U+FFFB; every lone surrogate; and every code point Unicode marks as ignorable by default, written out: U+00AD, U+034F, U+061C, U+115F to U+1160, U+17B4 to U+17B5, U+180B to U+180F, U+200B to U+200F, U+202A to U+202E, U+2060 to U+206F, U+3164, U+FE00 to U+FE0F, U+FEFF, U+FFA0, U+FFF0 to U+FFF8, U+1BCA0 to U+1BCA3, U+1D173 to U+1D17A and U+E0000 to U+E0FFF. A line feed and a tab are kept in a description alone; in every other peer string each is replaced by one space. Format characters that print a mark, U+0600 to U+0605 among them, are kept. The list is written out in the module, so no interpreter's Unicode tables decide it. Reason: run, a bell and a right-to-left override pass through the client; a hidden character in a description is an instruction an agent reads and a person does not see, and the variation selectors are a known carrier of hidden bytes. Run for the answers: a library that holds the property matched 4,174 code points, in exactly the ranges written here.
34. **Each description is shown to at most `MANIFEST_DESCRIPTION_BUDGET`, 2,000, characters, the last three of them `...` where it was cut.** The count is of characters after cleaning. It holds for a tool's description and its title, a property's, a prompt's, an argument's and a resource's. Every other peer string shown is a cell, cut by decision 32. Reason: the source's decision 6; a manual is read into an agent's context, and its length is otherwise a peer's choice.
35. **A prompt's manual and the resources' index are written the same way.** These are the exact bytes of a prompt's manual, for a prompt `route` with two arguments:

    ```
    route
    runs on maps

    Description:
      Plan a route between two places.

    Arguments:
      origin  required  where to start
      via  optional
    ```

    And these are the exact bytes of an index, for a server that lists one resource and one template:

    ```
    resources of maps

    Resources:
      b8a49f6ca97b653a  maps://legend  legend  text/plain  -  The legend of every map

    Templates:
      maps://tile/{z}  tile  One tile of the map
    ```

    A resource's row holds its `<id>`, its URI, its name, its MIME type, its size in bytes and its description. A MIME type or a size the server did not give is `-`, and an absent description ends the row. A template's row holds its URI template, its name and its description. Every one of these but a description is a cell, cleaned and cut as decision 32 cuts a cell; a description is cut by decision 34 and is one line. A block with no row is left out. A template has no path and cannot be read. Nothing sends `prompts/get`. Reason: a row of a listing has no field for a URI or a name, so a caller could not otherwise tell one resource from another; and the index is one path with one rung, so a host that must keep the names of its resources from a caller grants that caller no `read` there.

### Bounds in time, the client and the loop

36. **Every request to a server runs under a bound.** A walk after the first, and a new connection with its walk, run under `MCP_CONNECT_MS`, as the first does; passing it cancels the walk's requests, rejects the walk by decision 17 and is a failed attempt by decisions 14 and 21. A read of a body runs under the enclosing line's deadline where there is one, and under the file system's ceiling for a line, `shell_deadline_ms`, 30 seconds unless the host set it, where there is none, counted from the read's entry: the wait for a place, a joined connection and the request all spend it, and passing it cancels the request and answers `vfs.timeout`. The SDK's client is given no timeout of its own. Reason: read, the client has none and a point read on `dev` is given none; AGENTS.md, a wait with no deadline blocks silently. The ceiling is the one part 5's decision 17 gives a tool that declares no deadline, so no second figure is declared.
37. **The owner builds the client and its transport itself.** The client is built with `cache=None`, with `input_required_max_rounds=0` and with no callback, so it keeps no list and no body and answers no question of a server's. The owner builds each transport and hands it to the client. The HTTP transport is built with `max_sse_event_size` of `MCP_FRAME_BYTES`, 25,165,824, which holds a body of 16 MiB as base64 and its envelope; where the host raised `resource_bytes` or `catalogue_bytes`, it is four thirds of the larger and 1 MiB more. An event past it breaks the connection and answers `vfs.budget_exhausted`. A JSON reply over HTTP and a line from a child are read whole by the SDK before any bound of this part is applied. That is the standing profile, named in the owner's docstring with its direction, a reader that stops at the bound; the bounds of this part are bounds on what vfs keeps, and it is why connecting a server is a host's act of trust. Reason: run by the review, the client's defaults keep a body and ask a server eleven times; read, the transport's own bound on an event is 1 MiB, under which a body of 16 MiB could never arrive.
38. **What breaks a connection is named.** A connection is broken when the client leaves its context, when a request raises `MCPError` with the code -32000, and over HTTP when a request on a connection that holds a session id was answered with the status 404, which the owner's transport records for each request it posts, by part 12's decision 20. The SDK's stand-in for a lost session, the code -32600 with the message `Session terminated` (`mcp/client/streamable_http.py:417-424`, read and not run), is not read: no message of the SDK tells one end from another. Any other error reply leaves the connection as it is. Reason: over HTTP a lost session is no broken transport, and the transport does not connect again by itself; the third study runs it.
39. **A large snapshot is built off the event loop, and an unchanged manual is carried over.** A walk whose descriptors sum to `MCP_SNAPSHOT_OFFLOAD_BYTES`, 262,144, or more builds its snapshot in one hop off the event loop, by `vfs.offload`; below that it is built inline. A manual whose descriptor is equal to the last snapshot's is carried over and not built again. The SDK's own parse of a reply runs on the loop and is the standing profile. Reason: part 3's decision 10 and part 5's decision 6 move work of this size off the loop, because it is the loop every other caller's call waits on; "a read never waits on a walk" must be true of the loop as well as of the snapshot.

## Cost

Let `S` be the servers connected and `L` the leaves of one server.

- **A point read of a manual, the index or a row** is per verb call: one `rungs_at` of one path, and no request to a server. By part 3 that is, for a named caller, the two reads of a warm resolution and one posture read, and none for the system. If every one of the day's 150,000 calls read one manual, the day adds 450,000 reads and no request.
- **`ls /.vfs/mcp`** is per verb call: at most two `rungs_at`, each a read session of its own by part 3. With 20 servers of 50 leaves the first asks 81 paths, the head and 80 directories, and the second at most 1,000 more: one posture read each on Postgres and on SQLite, and two for the second on the generic floor, whose slice is 1,000 keys.
- **A listing of one server's directory** is one `rungs_at` of the slice of part 4's decision 13, and at most one more.
- **A read of a resource's body** is per verb call: one `rungs_at` and one request to the server, under the bound of decision 36, among at most the server's places in flight.
- **A walk** is per server per floor at most, and only while the server is read by a caller shown a row of it: one request a page of each declared list, under `MCP_CONNECT_MS`. At the default floor a server read all day is walked at most 2,880 times. A snapshot of 262,144 bytes of descriptors or more is built in one hop off the event loop, and a manual whose descriptor did not change is not built again (decision 39).
- **Memory** is per server: one snapshot of at most `catalogue_bytes` of descriptors, 16 MiB unless the host raised it, and at most six times that of manuals, 96 MiB at the extreme and near twice for a server that writes in ASCII; and for a moment during a walk two. A read holds a reference to the snapshot it began with. Outside these, the SDK holds one reply whole while it reads it: a JSON reply over HTTP and a line from a child have no bound vfs can set, and a streamed event is bounded by decision 37. No body is kept.
- **A read of a row waits on nothing but its own rights question.** A read of a body waits on the server, under a bound. No lock is taken by a read. The mount table's lock is held by `add_mcp` and `remove_mcp` for two assignments each and across no request. No statement is added to a write, an index pass or a rebuild.

## Left as it is

- **`/.vfs/bin`.** No tool of a server is given a name there, and no directory of a server is on the default `PATH`. A caller adds `/.vfs/mcp/<server>/tools` to its own `PATH`, which finds nothing to run until part 12.
- **The serving side, `vfs.mcp`**, and what `serve` checks at its start. A server's tool cannot be called in this part, so part 10's clause names none; part 12 adds them where it makes them callable.
- **The call log.** A read beneath the head is logged as a read of that path, as any read is.
- **`search`.** No manual is indexed.
- **The rights model.** A grant and a posture at a path beneath the head are stored by the root storage as at any path.

## Tests

Each is written and seen failing before the code. The directory's tests run against snapshots handed in by a test double of the owner and need no SDK; the owner's tests run the SDK's client against a server in the same process, and two run a child process and are marked `slow`.

- `tests/mcp_servers/test_add_mcp.py::test_a_server_is_named_by_one_word`: each refused shape of a name, a duplicate, and a name still being connected, raise `ValueError`; nothing is started.
- `tests/mcp_servers/test_add_mcp.py::test_the_shapes_of_server`: a URL, a list and a tuple are taken; a URL with a user, a password, a fragment or another scheme, an empty list, a word with a NUL and a command that is not found raise `ValueError`; a `bytes`, a `dict` and an SDK parameters object raise `TypeError`.
- `tests/mcp_servers/test_add_mcp.py::test_a_failed_connection_raises_and_leaves_nothing`: a server that refuses, one whose first walk fails, one slower than `MCP_CONNECT_MS` on a moved clock, and a cancelled `add_mcp`; each leaves no name, no task and no child, and the message holds neither the URL nor a word of the command.
- `tests/mcp_servers/test_add_mcp.py::test_nothing_is_awaited_under_the_mount_lock`: a server that answers only once the lock is seen free.
- `tests/mcp_servers/test_add_mcp.py::test_without_the_extra_add_mcp_raises_and_the_head_is_served`.
- `tests/mcp_servers/test_add_mcp.py::test_a_hundred_servers_connect`: no cap refuses the hundredth.
- `tests/mcp_servers/test_add_mcp.py::test_remove_withdraws_the_name_before_the_connection_ends`, and `test_close_ends_every_owner_and_keeps_one_it_could_not`.
- `tests/test_sync.py`: the literal of the management set gains `add_mcp` and `remove_mcp`, and the twin test holds their twins.
- `tests/mcp_servers/test_owner.py::test_the_client_is_entered_and_left_in_one_task`, and `test_a_cancelled_read_cancels_its_request_and_drops_a_late_reply`.
- `tests/mcp_servers/test_owner.py::test_the_seventeenth_read_waits_for_a_place`: sixteen held requests; the seventeenth is sent when one ends, and answers `vfs.timeout` when its deadline passes first.
- `tests/mcp_servers/test_owner.py::test_a_child_holds_no_variable_of_the_host`, marked `slow`, and `test_a_killed_child_is_started_again_by_a_read_and_not_before`, marked `slow`: counted starts, with the clock moved past each eligible instant.
- `tests/mcp_servers/test_owner.py::test_a_notice_and_a_request_from_a_server_change_nothing`.
- `tests/mcp_servers/test_walk.py::test_only_declared_lists_are_asked`: requests counted by method.
- `tests/mcp_servers/test_walk.py::test_a_walk_is_rejected_whole`: one case for each cause of decision 17; the last snapshot stays and one `WARNING` is logged.
- `tests/mcp_servers/test_walk.py::test_an_entry_that_cannot_be_a_path_is_left_out`: the twelve names of the probe, a name that begins with a dash, two equal URIs and an oversized descriptor; the rest are listed, and one `WARNING` holds the counts and no peer string.
- `tests/mcp_servers/test_walk.py::test_two_reads_past_the_floor_start_one_walk`: requests counted; a read inside the floor starts none; a list's longer lifetime holds a walk off; `list_floor_ms=0` and a refused `list_floor_ms=True`.
- `tests/mcp_servers/test_walk.py::test_a_read_is_answered_while_a_walk_hangs`: a server that never answers its second walk; `ls` returns the first snapshot's rows.
- `tests/mcp_servers/test_directory.py::test_the_rows_at_each_rung`: the table of decision 25, for a named caller, a caller with no name and the system, for each kind of path.
- `tests/mcp_servers/test_directory.py::test_a_hidden_server_answers_as_an_unconnected_name`: the leak test. Two file systems that differ by one server the caller holds nothing in; for every verb of decision 23, at the head, at the server's name and at paths beneath it, whole and paged: equal rows, errors and next keys.
- `tests/mcp_servers/test_directory.py::test_one_granted_tool_shows_its_road_and_nothing_beside_it`.
- `tests/mcp_servers/test_directory.py::test_the_rights_questions_are_counted`: a point read asks one path; `ls /.vfs/mcp` with twenty servers asks 80 paths and then only the leaves of the undecided; the system asks none; no call sends a request.
- `tests/mcp_servers/test_directory.py::test_a_server_that_is_down_is_listed_with_a_warning`.
- `tests/mcp_servers/test_directory.py::test_exec_beneath_the_head_is_unsupported_for_every_name`: a tool, a manual's path, an unconnected name and the head; the system, a named caller at `read_write` and a caller with no name; equal answers, no `rungs_at`, no policy consulted, no request.
- `tests/mcp_servers/test_directory.py::test_grep_reads_manuals_and_never_a_body`, and `test_tree_of_the_meta_root_stops_at_the_head`.
- `tests/mcp_servers/test_manual.py::test_a_manual_begins_with_the_name_and_the_server`: a description that begins `runs on other` changes neither line.
- `tests/mcp_servers/test_manual.py::test_each_listed_character_is_removed`, one case a range, and `test_a_description_is_cut_at_the_budget`.
- `tests/mcp_servers/test_manual.py::test_the_index_and_a_prompts_manual`: the rows of decision 35, with a template listed and no path made for it.
- `tests/mcp_servers/test_resources.py::test_a_body_is_one_request_for_a_caller_at_read`: counted; a caller at `list` causes none; `stat` causes none; a second read sends a second request.
- `tests/mcp_servers/test_resources.py::test_a_grant_follows_the_uri_when_the_list_is_reordered`: a walk that reverses the list leaves each `<id>` on its URI.
- `tests/mcp_servers/test_resources.py::test_the_refusals_of_a_body`: no item, two items, a body past the bound, a failed request and a server that may not yet be tried.
- `tests/lint/test_code_shape.py`: the ladder gains `vfs.mcp_servers` on a rung of its own between `vfs.caller_rights` and `vfs.base`.

These were added by the answers to the review, each for a promise that had no test or for a decision that changed.

- `tests/mcp_servers/test_manual.py::test_a_manual_reads_to_the_byte`: the three texts of decisions 32 and 35.
- `tests/mcp_servers/test_manual.py::test_a_long_name_does_not_widen_another_row`: the bytes of the four hostile descriptors of the second probe are counted, each at most six times its descriptor.
- `tests/mcp_servers/test_manual.py::test_no_line_a_server_wrote_begins_at_the_first_column`, and `test_a_line_feed_in_a_cell_is_a_space`.
- `tests/mcp_servers/test_manual.py::test_each_listed_character_is_removed` holds one case for each range of decision 33, and a literal of the property's ranges copied from Unicode's data file.
- `tests/mcp_servers/test_walk.py::test_a_walk_that_never_ends_is_rejected_and_the_next_one_starts`, with the clock moved, and `test_a_failed_walk_is_not_tried_again_before_the_floor`.
- `tests/mcp_servers/test_walk.py::test_a_list_of_several_pages_is_listed_whole`, `test_a_page_that_adds_nothing_rejects_the_walk`, and `test_a_lifetime_is_clamped_and_a_bad_floor_raises`.
- `tests/mcp_servers/test_walk.py::test_an_entry_that_cannot_be_a_path_is_left_out` gains five names: a leading space, a trailing space, a decomposed accent, a name that holds U+FE0F and the name U+3164.
- `tests/mcp_servers/test_walk.py::test_a_large_snapshot_is_built_in_one_hop_and_an_unchanged_manual_is_not_built_again`: one hop counted for a large list, none for a small one, and no build for an unchanged tool.
- `tests/mcp_servers/test_walk.py::test_a_caller_shown_nothing_starts_no_walk_and_no_connection`: requests and starts counted at zero.
- `tests/mcp_servers/test_owner.py::test_a_read_outside_a_line_ends_at_its_bound`, and `test_a_walk_takes_no_place`.
- `tests/mcp_servers/test_owner.py::test_what_breaks_a_connection`: one case for each cause of decision 38, and an error reply that breaks nothing.
- `tests/mcp_servers/test_owner.py::test_a_whole_connection_resets_the_wait`, and `test_a_server_over_http_is_made_again`.
- `tests/mcp_servers/test_owner.py::test_an_event_past_the_frame_bound_is_budget_exhausted`.
- `tests/mcp_servers/test_owner.py::test_the_same_resolved_file_is_started_after_a_kill`, marked `slow`: a word with a slash was made absolute once.
- `tests/mcp_servers/test_resources.py::test_a_body_is_one_request_for_a_caller_at_read` gains two cases: a server whose reply carries a lifetime of a minute is asked twice by two reads, and a server that answers an input request is asked once and the read answers `vfs.unsupported`.
- `tests/mcp_servers/test_resources.py::test_a_read_after_a_break_joins_the_new_connection`, `test_a_servers_error_marks_the_snapshot_due`, and `test_a_range_a_body_of_bytes_and_a_zero_size`.
- `tests/mcp_servers/test_resources.py::test_two_uris_that_share_a_name_leave_the_second_out`: a naming function that collides is handed in.
- `tests/mcp_servers/test_directory.py::test_the_rights_questions_are_counted` gains two counts: `stat` of a server's directory by a caller with one granted tool, and `ls /.vfs/mcp` with `limit=10` over 300 servers of which the caller is granted the last.
- `tests/mcp_servers/test_directory.py::test_a_hidden_server_answers_as_an_unconnected_name` gains the case of a hidden server that is down and whose snapshot is due: equal errors, and no request sent to it.
- `tests/mcp_servers/test_directory.py::test_a_caller_with_no_name_is_shown_no_road`, and `test_a_path_beneath_a_leaf`.
- `tests/mcp_servers/test_directory.py::test_the_warning_of_a_server_that_is_down`: its kind, severity, path and words.
- `tests/mcp_servers/test_directory.py::test_the_head_is_admitted_as_a_read_of_the_root`: a root that masks `grep`, a policy that denies a read step, `/data/.vfs/mcp` as an absent path, and `mounts()` unchanged.
- `tests/mcp_servers/test_directory.py::test_glob_grep_and_search_at_and_above_the_head`: a `glob` scoped to the head, a `glob` and a `grep` scoped to `/.vfs`, and `search`.
- `tests/mcp_servers/test_add_mcp.py::test_close_during_add_mcp_leaves_no_child`, `test_close_during_remove_mcp`, `test_add_mcp_while_the_old_owner_is_ending_is_refused`, and `test_remove_mcp_past_the_close_timeout_raises_and_leaves_the_owner_to_close`.
- `tests/mcp_servers/test_add_mcp.py::test_a_closed_file_system_refuses_both`, `test_remove_of_an_unknown_name_raises_and_a_request_in_flight_is_answered`, and `test_mcp_servers_is_in_name_order`.
- `tests/mcp_servers/test_add_mcp.py::test_the_three_bounds_are_the_hosts_to_raise`: `catalogue_bytes=`, `resource_bytes=` and `in_flight=`, each with what a bad value raises.
- `tests/mcp_servers/test_add_mcp.py::test_a_connection_error_holds_a_fixed_phrase_and_no_cause`.
- `tests/base/test_mounts.py`: the root half of the pin of part 2's decision 9 gains `mcp`.

The Postgres leg runs `test_directory.py`, since its rights are read from the root storage.

## Scope

In: a new package `src/vfs/mcp_servers/`, on a rung of its own between `vfs.caller_rights` and `vfs.base`, with `directory.py` (the rows, the rights questions and the refusal of `exec`), `snapshot.py` (the snapshot, the manuals, the index and the cleaning, with no import of the SDK) and `owner.py` (the SDK's client and its transport, the owner, the walk and the body request, loading the SDK by `load_library`); `src/vfs/base.py` (the two coroutines, `mcp_servers()`, the selection for the head in each read route and in `exec`, and `close`); `src/vfs/sync.py`; `src/vfs/ops.py` (`MANAGEMENT_METHODS` and its docstring); `tests/lint/test_code_shape.py`; `tests/base/test_mounts.py`; the documentation named below; and the tests named. `scripts/docs.sh check` is run beside `scripts/ci.sh`.

Out:

- A call of a tool, the claim written before it, the reply, and `executable` at `contribute`: part 12.
- Credentials of any kind, an environment for a child, and the rule for an HTTP endpoint that is not encrypted: part 13.
- A server's tools at `/.vfs/bin` or on the default `PATH`.
- A resource read through a template, and `prompts/get`.
- A reply of several items to one resource read: part 12's rule for blocks.
- A subscription to a resource, and any use of a notice from a server.
- A ranked search over manuals.

## What the docs must say

- A how-to page, "Connect an MCP server", under `documentation/how-to/`: the two shapes of `server`; what is listed where; one posture that closes `/.vfs/mcp` and one grant that opens a server; that a manual's first two lines and its headings are the host's and every indented line is the server's own text; how a warning marks a server that is down; and that nothing can be called yet. On the age of a list it says: "A list is read again only when the server is read. A read that finds the list due is answered from the list held and starts a new one, so the first read after an idle period shows the list of the last walk, however old, and a read after the walk ends shows the new one." It says that a child's standard error is the host's own terminal; that a resource's name is made from its URI and holds against accident and not against a search, which matters on a server where others may name documents; and what the four keywords of `add_mcp` raise.
- The Python reference gains `add_mcp`, `remove_mcp` and `mcp_servers`, from their docstrings, which name each exception.
- `documentation/reference/access-levels.md`: a grant at a resource's path is a grant on its URI; a grant at a tool's path is a grant on its name, whatever the server later lists under that name.
- `documentation/how-to/take-vfs-to-production.md`: a connected server is the server's operator's text in an agent's context; what is cleaned and capped, and what is not: the words themselves. It says that the SDK reads a reply whole before any bound of vfs applies, so connecting a server is an act of trust in what it sends; and that the SDK logs a URL at `DEBUG` and a session id at `INFO` on its own logger, which is kept above `INFO`.
- The glossary gains "connected server".
- `README.md`, the namespace block, gains the line `/.vfs/mcp/maps/tools/geocode`.

## Earlier decisions this reverses

- **The source's decision 2**, where `add_mcp` takes `credentials=` and SDK parameters for a child. Credentials are part 13's, and a child is a list of words (decisions 2 and 3).
- **The source's decision 3**, `MCP_SERVER_LIMIT` of 64 a router, and a seventeenth request refused with `vfs.busy`. No cap on servers, and a read waits for a place (decisions 9 and 13).
- **The source's decision 4**, where a read past the floor walks the lists before it answers, once a line, and where a walk with one invalid name is rejected whole. A read is answered from the snapshot it holds, and an entry that cannot be a path is left out (decisions 19 and 21).
- **The source's decision 4**, where the descriptors of every server are bounded together by `TOOL_CATALOGUE_BYTES`. Part 4 dropped that bound; each server has its own (decision 17).
- **The source's decision 5**, where one `holds_all` with `per_path=True` answers a page, and a tool is run at `read`. The question is `rungs_at`, in at most two, and nothing is run here (decisions 27 and 30).
- **The source's decision 7 and its choice 2**, where a resource is `resources/<n>` by its place in the list and a template follows the resources as a row. A resource is named by its URI, and a template is a row of the index (decisions 29 and 35).
- **The plan's table of what each part owns**, where part 11 owns `MCP_SERVER_LIMIT` and part 12 owns `MCP_IN_FLIGHT`. Part 11 owns `MCP_IN_FLIGHT` and declares no limit on servers.
- **Part 10's Scope**, where part 11 adds a server's tools to the clause of `serve`. Part 12 does, where they become callable.
- **Part 4's decision 8, for a peer's manual alone.** Rows are not padded to their widest cell, and every line a server wrote is indented (decision 32).
- **The plan's table of what each part owns**, again: part 11 also owns the keywords `catalogue_bytes=`, `resource_bytes=` and `in_flight=`, and the constants `MANIFEST_CELL_BUDGET`, `MCP_FRAME_BYTES` and `MCP_SNAPSHOT_OFFLOAD_BYTES`.
- **This part's own first text**, in six places the review found: rows padded as part 4 pads them; 64 pages a list; a first read after a break that did not wait while a second did; a warning carried by any answer; a road shown to a caller with no name; and bounds no host could raise.

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-11-plan-review.md) said "Not yet", with two High findings, eleven Medium and twelve Low. Each is answered here. New decisions were added at the end, as 36 to 39, so that no number parts 12 and 13 cite has moved.

- **H1, a manual of any size.** Decision 32 gives the bytes of a manual and decision 35 those of a prompt's manual and of the index. Rows are not padded, every peer cell is cleaned, made one line and cut at `MANIFEST_CELL_BUDGET`, and every line a server wrote is indented. A manual is at most six times its descriptor, and the Cost says so. A second probe ran the sketch.
- **H2, no bound in time.** Decision 36: a later walk and a new connection run under `MCP_CONNECT_MS`, and a read of a body under the line's deadline or the file system's ceiling for a line. The review proposed a new figure, `MCP_READ_MS`; the ceiling part 5 already uses is taken instead, so one figure bounds a tool and a body.
- **M1, the client's defaults.** Decision 37 builds the client with no cache and no round of a question; decision 28 answers a reply that asks for input `vfs.unsupported`.
- **M2, bounds that are not bounds on memory.** Decision 37 builds the transport with a bound on an event that a body can reach, and names what the SDK reads whole as the standing profile; the Cost and the production page say the same, and the first study drops that measurement.
- **M3, the rights questions.** Decisions 26 and 27 hold the review's text: any path of the snapshot beneath a directory shows it, a caller with no name is shown no road, `stat` of a directory and a short page are placed, and no third question is asked.
- **M4, a warning and a walk for a caller shown nothing.** Decisions 21 and 22: only an answer that shows a row of a server carries its warning or starts its walk or its connection. The leak test gains the case of a hidden server that is down.
- **M5, what breaks a connection.** Decision 38 names it. Decisions 14 and 28 agree: a read answered from the snapshot does not wait, and a read of a body joins the attempt whether it started it or not. A server's own error has its own words and marks the snapshot due.
- **M6, three races and a wait with no bound.** Decisions 8 and 11 hold the review's text.
- **M7, a name the path grammar rewrites.** Decision 19 leaves it out, with a name that cleaning would change.
- **M8, the cleaning list.** Decision 33 holds every code point Unicode marks as ignorable by default, checked against a library's table, and keeps a line feed and a tab in a description alone.
- **M9, pages, one list and the host's bounds.** Decision 17: 4,096 pages, and a page that adds nothing is refused. Decision 2: the two bounds of 16 MiB and the count in flight are keywords. The lists are still judged together, for the reason decision 17 gives, and choice 8 puts the other side.
- **M10, a walk on the event loop.** Decision 39.
- **M11, promises with no test.** Each has one under Tests, and `tests/base/test_mounts.py` is in the Scope.
- **L1 to L12.** The Cost counts a point read as three reads; decision 30's reason and place, and "Builds on"; decision 6, an absolute path, the six variables, the working directory and standard error; the classes and the fixed phrases, in decisions 2, 7 and 8; the page's words on the age of a list, the outcome's line and the awaited walk, in decision 21; the three write-ins for a resource's name, in decisions 29 and 35; a hidden leaf and a path beneath a leaf, in decision 25; the rung and the clock, in the Scope and decision 20; `in_flight=`, in decisions 2 and 13; the studies, in decision 1; and a query and the SDK's logger, in decision 5.
- **One sentence was changed that the review did not ask for.** Decision 6 no longer says that part 13 names a child's variable: part 13 adds no keyword for one, and puts it as a choice.

## Not checked

- Nothing of the design was built. The probe ran the SDK's client against servers it built, on Python 3.13.18, and the three studies of decision 1 were not run.
- Streamable HTTP was not run at all. Its redirects, its bound on a streamed event and its stand-in for a lost session were read by the review and not run; decision 38's second cause rests on that reading and on the third study.
- What the SDK holds in memory of a reply was read by the review and not measured: a JSON reply and a child's line are read whole (decision 37).
- The factor of six in decision 32 is an argument from the three pieces of a manual and four hostile descriptors that were run; no search for the worst descriptor was made.
- `MCP_LIST_PAGES`, `MANIFEST_CELL_BUDGET`, `MCP_FRAME_BYTES` and `MCP_SNAPSHOT_OFFLOAD_BYTES` rest on no measurement; the second study counts the pages and the longest names of real servers.
- That one hop off the event loop can build a snapshot with `vfs.offload` as it stands on `dev` was not read.
- The list of characters in decision 33 was checked against one library's table of the property, whose Unicode version was not read, and not against Unicode's own data file; the test holds the file's ranges.
- The statements of the rights questions were not counted, since part 3 is not built.
- The Postgres leg was not run.
- The revised text has not been reviewed again.

## Choices to confirm

1. **The shape of `server` for a child process.** The side taken: a list of words, vfs's own shape, with no SDK type in the signature and no environment (decisions 3 and 6). The other side takes the SDK's `StdioServerParameters`, which a host that knows the SDK already has, and which carries an environment and a working directory this part would then have to refuse.
2. **Whether the number of servers is capped.** The side taken: it is not (decision 9). The other side is the source's 64 a file system, which bounds the tasks, the children and the memory a host can start by mistake.
3. **What one bad entry does to a list.** The side taken: the entry is left out and counted in a warning (decision 19). The other side is the source's: the walk is rejected whole, so a server is all there or not there, and one bad name takes every tool of that server away.
4. **Whether a read waits for a list that is due.** The side taken: it does not; it starts a walk and answers from the snapshot it holds, so a list may be one walk behind (decision 21). The other side is the source's: the first read past the floor walks and then answers, which is fresher by one read and makes that read wait on the server.
5. **A resource read that answers several items.** The side taken: `vfs.unsupported`, until part 12's rule for blocks (decision 28). The other side answers the first item and warns of the rest.
6. **How a resource is named.** The side taken: sixteen hexadecimal characters made from its URI, so a grant follows the document (decision 29). The other side is the source's ordinal, which is short and readable and moves a grant to another document when a server reorders its list.
7. **The bounds on what a server may send.** The side taken: 4,096 pages a list, 262,144 bytes a descriptor, 16 MiB a snapshot, 16 MiB a resource's body, 16 requests in flight, 2,000 characters a description and 255 a cell shown, a floor of 30 seconds and 30 seconds to connect. The floor, the two bounds of 16 MiB and the count in flight are keywords of `add_mcp` that a host may raise; the rest are module constants. The other side makes every one a constant, which is a smaller signature and a server a host cannot connect when its lists are larger than the figure.
8. **Whether the lists of a walk are judged together.** The side taken: together, so one rejected list rejects the walk and a snapshot is of one age (decision 17). The other side judges each list alone: a rejected list keeps its last content, the others are published, and a server whose resources cannot be listed still shows its tools.

## One line

A host connects an MCP server by name, and its tools, resources and prompts become files under `/.vfs/mcp/<server>` that are listed and read by the caller's rung from a snapshot no read waits on, with every word a server sent cleaned and marked as the server's, and nothing called.
