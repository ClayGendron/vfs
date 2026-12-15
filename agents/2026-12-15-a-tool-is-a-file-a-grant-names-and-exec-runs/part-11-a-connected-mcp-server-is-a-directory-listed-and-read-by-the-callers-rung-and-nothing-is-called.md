# A connected MCP server is a directory under `/.vfs/mcp`, listed and read by the caller's rung, and nothing is called

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 11 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 1 to 7 of [the MCP directory spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md), whose decisions 8 to 11 are part 12's and whose credentials are part 13's. [A probe](probes/part_11_what_the_installed_sdk_client_lists_counts_and_refuses.py) was run on `dev` for the facts below, and [its output](probes/part_11_output.md) is beside it.

## The outcome wanted

A host connects an MCP server under a name, and an agent finds out what the server offers by listing and reading, with the verbs it already has.

- `await fs.add_mcp("maps", "https://maps.example/mcp")` connects a server over HTTP, and `await fs.add_mcp("files", ["mcp-server-files", "/srv"])` starts one as a child process.
- `ls /.vfs/mcp` lists the servers the caller may see. `ls /.vfs/mcp/maps` lists `prompts`, `resources` and `tools`.
- `read /.vfs/mcp/maps/tools/geocode` is the tool's manual: its name, the server it runs on, its description, its arguments and its schema.
- `read /.vfs/mcp/maps/resources/index` is a table of the server's resources, and `read` of a resource's path is its body.
- `read /.vfs/mcp/maps/prompts/route` is the prompt's description and its arguments.
- No verb in this part calls a tool. Only the read of a resource's body sends the server a request; every other read is answered from what was listed.
- A server that is down keeps its last list, and each answer from it says so in a warning.

## Builds on

- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**, drafted and not built: `/.vfs` is a directory. Its decisions 2 and 4 are relied on: a head is a bare row "shown to every caller the trash head is shown to", and it "counts toward `limit`".
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**, drafted and not built: `rungs_at`. Its decisions 2, 4, 7 and 8 are relied on: the answer "maps every distinct path asked to the highest rung the caller holds there", and costs "one resolution of the caller and one posture read for each budget slice of distinct keys".
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: the catalogue of registered tools. Its decisions 9 to 16 are relied on and are the rule this part follows for a second head: how a head is served ahead of any stored row, how a row is decided by the caller's rung, that "a name the caller may not list is answered exactly as a name that is not registered", the slice of a rights question, who is asked, and what `glob`, `grep` and every other verb answer. This part is built after it.
- **[Part 8](part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)**, drafted and not built: its decision 1, the selection for a call of `exec`, where "a path the kernel's catalogue serves goes to the catalogue".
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
- **A child process is not handed the parent's environment.** Run: with no `env`, with an empty one and with one variable, the child held `HOME`, `LC_CTYPE`, `PATH`, `SHELL` and `TERM`, plus the one variable, and never a variable set in the parent. After the child was killed, a request raised `MCPError -32000`, "Connection closed".
- **A stored directory is shown to a caller who holds something beneath it.** Run: with `/` at `none` and one caller granted `read` at `/a/b/c.txt`, `ls /` showed `/a`, `ls /a` showed `/a/b`, `stat /a` answered, and the file beside `c.txt` was not shown.

## The problem

An agent that works through vfs has one way to find things: it lists a directory and reads a file. A host that also runs MCP servers has to wire each server's tools into the agent by a second road, with a second set of rights, and the agent's context is filled with every tool's schema before it has asked for one.

A server is also the least trusted thing a host connects. Its names, its descriptions and its schemas are text someone else wrote. A name can hold `..`. A description can hold an instruction to the agent, or characters that hide one. A list can have no end. Each of these reaches the caller today if the SDK's client is used as it comes.

And at the reference deployment a read must not wait on a network. About three calls in four are reads, lists, globs and greps, and an agent is waiting on each. A listing that walked a remote list inline would wait on a server that is slow or gone.

## Decisions

### The studies come first

1. **Three studies are run before the build, each a probe in this work directory with its output beside it.** The first runs one owner against a real server over standard streams and over streamable HTTP, on the lowest and the highest Python of the matrix, and counts entries, exits, children alive, a cancelled request, a second request on the same client, one replacement after a kill, and what the transport holds in memory of a reply larger than decision 28's bound. The second reads the lists of three or four real servers, the reference file system server and one written in TypeScript among them, and counts tools, names decision 19 leaves out, the bytes of each descriptor and the properties part 6 would bind. The third connects to a server that speaks the protocol of 2025-06-18 over standard streams and to an HTTP server that keeps a session id, and records the negotiation, a list with no lifetime and a session that expired. Each records the SDK's revision and license and the servers' versions. A result that contradicts a decision below returns that decision to this text before anything is built. Reason: the source's decision 1; the probe of this part ran the SDK against servers of its own making, on one Python, and is none of the three.

### What a host calls

2. **`add_mcp(name, server, *, list_floor_ms=None) -> None` and `remove_mcp(name) -> None` are coroutines of the file system class, with blocking twins.** They join `MANAGEMENT_METHODS`. They take no authority, a session has neither, and they are in no group of verbs. `mcp_servers()` is a plain method beside `tools()` and returns the connected names in name order. The constructor takes no keyword for servers. Reason: the source's decision 2; a connection is awaited and a constructor awaits nothing.
3. **`server` is a URL or a list of words.** A `str` is the URL of a streamable HTTP endpoint. A `list` or a `tuple` of `str` is a command and its arguments, started as a child process with no shell. Any other type raises `TypeError`. No type of the SDK is in the signature. Reason: the SDK is an optional library and loads only when a server is connected; a signature that named its types would import it for every file system. It is choice 1.
4. **A name is one word of at most 64 characters.** It matches `^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$`. A name that does not, and a name already connected or being connected, raises `ValueError`. Reason: the name is a path segment and a word a caller types; the pattern holds nothing the path grammar or a shell reads specially, and no name begins with a dot or a dash.
5. **A URL is `http` or `https`, with a host and no user, password or fragment.** Anything else raises `ValueError`. Nothing is sent with a request but what the SDK sends. Reason: a password in a URL is a credential in a string that is logged; credentials are part 13's, with the rule for an endpoint that is not encrypted.
6. **A command is resolved when it is registered and is given no environment of the host's.** The first word is resolved to an absolute path by `shutil.which`; a command that is not found raises `ValueError`. An empty list, and a word that holds a NUL, raise `ValueError`. The child is handed the variables the SDK hands by default and no other; run, a variable set in the parent did not reach it. This part has no keyword for an environment or a working directory. Reason: the source's decision 2, "spawn with an explicit clean environment"; a host that needs a variable in the child names it in part 13, where a secret has a home.
7. **`add_mcp` connects before it returns, and raises where it cannot.** It awaits the connection and the first walk. A connection or a walk that fails raises `ConnectionError`, whose message holds the server's name and the classified failure and never the URL or the words of the command. The wait is bounded by `MCP_CONNECT_MS`, 30,000, and passing it raises `ConnectionError` too. A cancelled `add_mcp` ends the same way. In each case the name is released and the owner has ended before the exception is seen. Reason: the source's decision 2; a host that connected a server is told at once whether it is there, and a command line may hold a secret a host put there.
8. **The name is reserved under the mount table's lock, and nothing is awaited from a server under it.** `add_mcp` takes the lock, checks the name and the closed gate, records the reservation and releases the lock. It connects outside it. It takes the lock again to publish the server with its first snapshot, or to remove the reservation. A file system closed meanwhile cancels the reservation, so a late connection publishes nothing. Reason: AGENTS.md, a lock other callers need is held for the length of a commit.
9. **No cap is declared on the number of servers.** Reason: AGENTS.md, "Never design toward a hard scale cap"; part 4's decision 7 declares none on the number of tools. Each server is bounded in what it may send (decisions 16 to 20), and how many a host connects is the host's choice. The source's `MCP_SERVER_LIMIT` of 64 is not carried. It is choice 2.
10. **Without the extra, `add_mcp` raises `ImportError` before anything is started.** The message names `pip install 'vfs-py[mcp]'`. The head is served whether or not the extra is installed.
11. **`remove_mcp` withdraws the name first and ends the connection after.** Under the lock the server is taken out of the table, so its paths answer as an unconnected name's do from that moment. Outside the lock the owner is told to end: requests in flight are cancelled and answer `vfs.unavailable.backend`, the client is left, a child process is reaped, and the owner is joined. `remove_mcp` of a name that is not connected raises `ValueError`. `close` does the same for every server, and an owner whose ending was cancelled or timed out stays reachable to the next `close`, as a storage's disposal does. Reason: the source's decision 3.

### The connection

12. **One task owns one connection for its whole life.** The owner enters the SDK's client, runs every request of that connection inside its own task group, and leaves the client in the same task. A verb hands the owner a request and awaits its answer. Reason: run, a client left in another task raises; a verb's task ends when the verb does, and a connection must outlive it.
13. **A request a caller waits on takes one of `MCP_IN_FLIGHT` places, 16 a server.** In this part the one such request is the read of a resource's body. A read that finds no place waits for one under its own deadline and answers `vfs.timeout` when that passes. A cancelled read cancels its request, and a late reply is dropped. A walk takes no place. Reason: the source's decision 3 bounds what one server is asked at once; waiting under the deadline is what a line does for a turn, where the source refused the seventeenth with `vfs.busy`, a kind `dev` keeps for a mount point.
14. **A connection that broke is made again only when something is read.** A broken connection answers its requests in flight `vfs.unavailable.backend` and leaves the server in the table with its last snapshot. The first read of the server at or after the next eligible instant tells the owner to connect and walk again, once, and does not wait for it. A failed attempt moves the eligible instant on, by 250 ms doubling to 30 s; a whole connection and walk resets it. No timer runs, so a server nobody reads is sent nothing. Reason: the source's decision 3, "there is no background retry loop".
15. **The client declares no capability of its own, and acts on no notification.** A server's request to sample, to ask the user or to list roots is refused by the SDK as a client that declared none. A notice that a list changed is dropped; the floor decides when a list is read again. Reason: a notice is a peer's word, and a server that sent one a second would otherwise set the rate at which it is walked.

### The snapshot

16. **A walk reads the lists a server declares, each to its end.** The server's capabilities decide which of `tools/list`, `resources/list`, `resources/templates/list` and `prompts/list` are asked. A list that is not declared is an empty directory and costs no request. Each list is paged until the cursor is null. A walk asks with `cache_mode="bypass"`, so the SDK's own keeping of a list plays no part. Reason: the source's decision 4; run, an undeclared list is one refused request, and the SDK answers a second call from memory.
17. **A walk that cannot be trusted whole is thrown away whole.** These reject the walk: a cursor that repeats; a list of more than `MCP_LIST_PAGES`, 64, pages; a request that fails or times out; a reply the SDK refuses; and descriptors that sum past `MCP_CATALOGUE_BYTES`, 16 MiB, as compact JSON. A rejected first walk fails `add_mcp`. A rejected later walk leaves the last snapshot in place. Reason: a list with no end and a list of unbounded size are a peer's to send; half a list shown as the list would hide a tool with no sign.
18. **A snapshot is immutable and is swapped in one assignment.** A read holds the snapshot it began with. Nothing in a snapshot is changed after it is published, and a walk in progress is seen by no read. Reason: part 4's decision 6 has the catalogue as "one immutable snapshot"; a read never waits on a walk.
19. **An entry that cannot be a path is left out, and the leaving out is logged.** A tool or a prompt is left out where its name is not one path segment by `validate_segment`, is longer than 255 bytes, begins with a dash, or is the second of two equal names in its list. A resource is left out where its URI is the second of two equal URIs. Any entry is left out where its descriptor is larger than `MCP_DESCRIPTOR_BYTES`, 262,144, as compact JSON. One `WARNING` a walk on `vfs.mcp_servers` names the server and the count left out of each list, and holds no peer string. Reason: run, the client hands on `..` and `a/b`; a server with one bad name among forty is still worth the other thirty-nine. A name that begins with a dash would be read as an option by every command it is handed to. It is choice 3.
20. **The lists are walked again no sooner than the floor.** The floor of a server is `list_floor_ms`, or `MCP_LIST_FLOOR_MS`, 30,000, where none is given; a `bool`, a negative number and a number that is no `int` raise. A snapshot is due once it is older than the greater of the floor and the least lifetime its pages carried, where a page with no lifetime counts as zero and a lifetime is clamped to the SDK's `MAX_TTL_MS`. The clock is monotonic and is handed in, so a test moves it. Reason: the source's decision 4.
21. **A read never waits on a walk.** A read of a server whose snapshot is due tells the owner to walk, and is answered from the snapshot it holds. One walk a server runs at a time. A walk that fails leaves the snapshot, logs one `WARNING` for the first failure of a run of failures, and is not tried again before the floor has passed. Reason: AGENTS.md, a read must cost in proportion to what it returns, and about 20 calls a second arrive at the peak; a listing that walked inline would hold each of them for as long as the slowest server took. The source's decision 4 walked inline, once a line. It is choice 4.
22. **An answer from a server that is not connected, or whose last walk failed, carries one warning.** The error has severity `warning`, kind `vfs.unavailable.backend`, the server's directory as its path, and the words "the list shown for `<server>` is the last one read; the server could not be reached". The rows are the last snapshot's. Reason: a stale list is better than none for finding a manual, and a caller must be able to tell.

### What a caller is shown

23. **The router serves `/.vfs/mcp` at the global root, as part 4's decision 9 serves `/.vfs/bin`.** A path equal to or beneath the head is answered by the MCP directory for `stat`, `ls`, `tree`, `read`, and a `glob` or `grep` scoped to it, after the same admission: the closed check, the path grammar, the root mount's capabilities and masks, the cursor's check, the hop budget and every policy. The head is a bare directory row beside `/.vfs/bin` and `/.vfs/trash`, shown to every caller the meta root is shown to, whether or not a server is connected. No mount is made, and `mounts()` lists none. On a mount, `/data/.vfs/mcp` is an ordinary absent path. Reason: the source's decision 5; a head present only while a server is connected would tell every caller whether the host connected one.
24. **A server is four directories and its leaves.** `/.vfs/mcp/<server>` holds `prompts`, `resources` and `tools`, each a bare directory row, present whatever the server declared. `tools/<name>` and `prompts/<name>` are files. `resources/index` is a file, and `resources/<id>` is a file for each resource.
25. **Every row is decided by the caller's rung at its own path, read by `rungs_at` from the root storage.** Who is asked, and what is shown where the root storage cannot answer, are part 4's decision 14. The system is asked nothing and is shown everything.

    | The path | Below `list` | At `list` | At `read` or above |
    |---|---|---|---|
    | a leaf | as an unconnected name | a bare row; `read` is `vfs.permission_denied` | the row, and `read` answers |
    | the server's directory, `tools`, `resources`, `prompts` | shown only as a road, by decision 26 | a bare row | a bare row |

    A caller with no name is answered `vfs.unauthenticated` where a named caller is refused or shown nothing, as part 4's decision 11 has it. `can_write` is false for every caller, and `executable` is false for every caller in this part; part 12 makes it true at the rung a call needs.
26. **A directory is shown to a caller who holds `list` or above at it, or at a leaf beneath it.** A server's directory, and each of its three, is then a bare row. A directory with no such leaf and no rung is absent, and its server's name answers as an unconnected name does: the same rows, errors, kinds, paths, words and next key. Reason: run, a stored directory above one granted file is listed on `dev`; a parent harder to see than its child would leave a granted tool unreachable by listing.
27. **The rights of a listing are asked in at most two questions, and of a point read in one.** A point read of a leaf asks the leaf's path, connected or not. A read of a directory asks the directory's path and the paths it would list, by the slice of part 4's decision 13; where that leaves a directory undecided, a second question asks every leaf beneath the directories still undecided. `ls /.vfs/mcp` with `S` servers asks `4 × S` paths first. Rights are read again on every call, and a failed question answers its refusal and no row. A hidden server can cost one question more than an unconnected name; a count of statements shows that, and no answer does. Reason: part 4's decisions 11 and 13.
28. **Only a resource's body is fetched, by one request, for a caller already proven at `read`.** `read /.vfs/mcp/<server>/resources/<id>` sends one `resources/read` for the URI the snapshot the read began with holds for that name. The rung is proven first; a caller below `read` causes no request. A reply of one item answers its text, or its bytes with the MIME type it carries. A reply of no item, or of more than one, answers `vfs.unsupported`. A body larger than `MCP_RESOURCE_BYTES`, 16 MiB, answers `vfs.budget_exhausted`. `range=` is served over the body fetched. A failed request, and a server that is not connected and may not yet be tried again, answer `vfs.unavailable.backend`; a read while a new connection is being made joins that one attempt under its own deadline. Nothing is kept of a body after the read. No URI in a reply causes another request. `stat` of a resource answers the listing's MIME type and its size where the server gave one, an explicit zero included, and sends nothing. Reason: the source's decision 7. A reply of several items needs the rule for blocks that part 12 writes; it is choice 5.
29. **A resource is named by its URI and not by its place in a list.** `<id>` is the first sixteen hexadecimal characters of the SHA-256 of the URI's UTF-8 bytes. Two URIs of one list that share those characters leave the second out, counted by decision 19. Reason: a grant is written at a path. The source named a resource by its ordinal in the list, and its own text says that "a refresh can assign the same ordinal to a different URI" and that "a literal grant applies to that slot": a caller granted one document would be shown whichever document the server lists third tomorrow. A name made from the URI moves with the document. It is choice 6.
30. **`exec` of any path at or beneath the head answers `vfs.unsupported`, status 126, until part 12 lands.** It is answered where a masked `exec` is answered, for every caller and every name, connected or not, before any policy is consulted, any rung is read or anything is sent, with the words "a connected server's tool cannot be run yet". Connecting a server adds nothing to `capabilities()`. Reason: by part 8's decision 1 a path the catalogue does not claim falls to the kernel's script route, which would read a manual and run it as a script; and an answer that differed by name would tell a caller what is connected.
31. **`glob` and `grep` reach the head only when scoped to it, `tree /.vfs` does not walk into it, and `search` never returns it.** A `grep` scoped at or beneath the head matches the manuals and the index the caller may read, by the matcher of part 4's decision 15, and never fetches a resource's body. `tree /.vfs` lists the head as one bare row; `tree /.vfs/mcp` walks it. A `glob` or `grep` scoped to `/.vfs` neither returns the head nor enters it. Every other verb answers as part 4's decision 16 has it beneath `/.vfs/bin`. Reason: a walk of `/.vfs` would otherwise ask the rights of every leaf of every server; a server's directory is reached by naming it.

### What a manual holds

32. **A tool's manual begins with two lines the host writes.** The first line is the tool's exact name. The second is `runs on <server>`, with the name the host gave. A blank line follows. Then come the title where one was sent, the description, one row for each top-level property of the input schema as part 4's decision 8 writes a row, and the input schema and the output schema, where one was sent, as part 4 writes a schema, in JSON that holds ASCII alone. The manual is UTF-8, ends with one newline, and is built once a snapshot. No icon is fetched, and no URL in a descriptor is followed. Reason: the source's decision 6; a peer's description cannot write the first two lines, so a reader always knows whose text follows.
33. **Every peer string is cleaned before it is shown.** These characters are removed: U+0000 to U+0008, U+000B to U+001F, U+007F to U+009F, U+00AD, U+061C, U+200B to U+200F, U+2028 to U+202E, U+2060 to U+206F, U+FEFF, U+FFF9 to U+FFFB, U+E0000 to U+E007F, and every lone surrogate. A line feed and a tab are kept. The list is written out in the module, so no interpreter's Unicode tables decide it. Reason: run, a bell and a right-to-left override pass through the client; a hidden character in a description is an instruction an agent reads and a person does not see.
34. **Each description is shown to at most `MANIFEST_DESCRIPTION_BUDGET`, 2,000, characters, the last three of them `...` where it was cut.** The count is of characters after cleaning. It holds for a tool's description, a property's, a prompt's, an argument's and a resource's. Reason: the source's decision 6; a manual is read into an agent's context, and its length is otherwise a peer's choice.
35. **A prompt's manual and the resources' index are written the same way.** A prompt's manual holds its name, `runs on <server>`, a blank line, its description, and one row for each argument with its name, whether it is required and its description. The index holds `resources of <server>`, a blank line, one row for each resource with its `<id>`, its URI, its name, its MIME type, its size and its description, and after them one row for each resource template with its URI template, its name and its description. A template has no path and cannot be read. Nothing sends `prompts/get`. Reason: a row has no field for a URI or a name, so a caller could not otherwise tell one resource from another; and the index is one path with one rung, so a host that must keep the names of its resources from a caller grants that caller no `read` there.

## Cost

Let `S` be the servers connected and `L` the leaves of one server.

- **A point read of a manual, the index or a row** is per verb call: one `rungs_at` of one path, and no request to a server. At 150,000 verb calls a day, if every call read one manual, the day adds 150,000 posture reads and no request.
- **`ls /.vfs/mcp`** is per verb call: one `rungs_at` of `4 × S` paths, and a second of the leaves of the servers still undecided, at most `S × L`. Each is one resolution of the caller and one posture read a budget slice, by part 3. With 20 servers of 50 leaves it is at most 80 paths and then 1,000, each one posture read.
- **A listing of one server's directory** is one `rungs_at` of the slice of part 4's decision 13, and at most one more.
- **A read of a resource's body** is per verb call: one `rungs_at` and one request to the server, under the call's deadline, among at most 16 in flight a server.
- **A walk** is per server per floor at most, and only while the server is read: one request a page of each declared list. At the default floor a server read all day is walked at most 2,880 times.
- **Memory** is per server: one snapshot of at most 16 MiB of descriptors and the manuals built from them, and for a moment during a walk two. A read holds a reference to the snapshot it began with.
- **A read waits on nothing but its own rights question.** No lock is taken by a read. The mount table's lock is held by `add_mcp` and `remove_mcp` for two assignments each and across no request. No statement is added to a write, an index pass or a rebuild.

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
- `tests/lint/test_code_shape.py`: the ladder gains `vfs.mcp_servers` below `vfs.base`.

The Postgres leg runs `test_directory.py`, since its rights are read from the root storage.

## Scope

In: a new package `src/vfs/mcp_servers/`, below `vfs.base` on the ladder, with `directory.py` (the rows, the rights questions and the refusal of `exec`), `snapshot.py` (the snapshot, the manuals, the index and the cleaning, with no import of the SDK) and `owner.py` (the SDK's client, the owner, the walk and the body request, loading the SDK by `load_library`); `src/vfs/base.py` (the two coroutines, `mcp_servers()`, the selection for the head in each read route and in `exec`, and `close`); `src/vfs/sync.py`; `src/vfs/ops.py` (`MANAGEMENT_METHODS` and its docstring); `tests/lint/test_code_shape.py`; the documentation named below; and the tests named. `scripts/docs.sh check` is run beside `scripts/ci.sh`.

Out:

- A call of a tool, the claim written before it, the reply, and `executable` at `contribute`: part 12.
- Credentials of any kind, an environment for a child, and the rule for an HTTP endpoint that is not encrypted: part 13.
- A server's tools at `/.vfs/bin` or on the default `PATH`.
- A resource read through a template, and `prompts/get`.
- A reply of several items to one resource read: part 12's rule for blocks.
- A subscription to a resource, and any use of a notice from a server.
- A ranked search over manuals.

## What the docs must say

- A how-to page, "Connect an MCP server", under `documentation/how-to/`: the two shapes of `server`; what is listed where; one posture that closes `/.vfs/mcp` and one grant that opens a server; that a manual's first two lines are the host's and the rest is the server's own text; that a list may be up to the floor old and how a warning marks a server that is down; and that nothing can be called yet.
- The Python reference gains `add_mcp`, `remove_mcp` and `mcp_servers`, from their docstrings, which name each exception.
- `documentation/reference/access-levels.md`: a grant at a resource's path is a grant on its URI; a grant at a tool's path is a grant on its name, whatever the server later lists under that name.
- `documentation/how-to/take-vfs-to-production.md`: a connected server is the server's operator's text in an agent's context; what is cleaned and capped, and what is not: the words themselves.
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

## Not checked

- Nothing of the design was built. The probe ran the SDK's client against servers it built, on Python 3.13.18, and the three studies of decision 1 were not run.
- Streamable HTTP was not run at all. What the SDK's HTTP transport does with a redirect, a session id that expired and a server of an older protocol was not read.
- What the SDK holds in memory of a reply larger than a bound was not read; decision 28's bound is applied to the reply the SDK hands on, and the first study measures what is held before that.
- That the SDK's client refuses a server's request for a capability it did not declare was not run.
- That `cache_mode="bypass"` is taken by each of the four list calls was run for `list_tools` alone.
- Where a child's standard error goes was not decided; the SDK's default is the process's own.
- The list of characters in decision 33 was written from the Unicode categories of control and format characters and was not checked against a list of characters used to hide text.
- The statements of the rights questions were not counted, since part 3 is not built.
- The Postgres leg was not run.
- No spec review was run on this part.

## Choices to confirm

1. **The shape of `server` for a child process.** The side taken: a list of words, vfs's own shape, with no SDK type in the signature and no environment (decisions 3 and 6). The other side takes the SDK's `StdioServerParameters`, which a host that knows the SDK already has, and which carries an environment and a working directory this part would then have to refuse.
2. **Whether the number of servers is capped.** The side taken: it is not (decision 9). The other side is the source's 64 a file system, which bounds the tasks, the children and the memory a host can start by mistake.
3. **What one bad entry does to a list.** The side taken: the entry is left out and counted in a warning (decision 19). The other side is the source's: the walk is rejected whole, so a server is all there or not there, and one bad name takes every tool of that server away.
4. **Whether a read waits for a list that is due.** The side taken: it does not; it starts a walk and answers from the snapshot it holds, so a list may be one walk behind (decision 21). The other side is the source's: the first read past the floor walks and then answers, which is fresher by one read and makes that read wait on the server.
5. **A resource read that answers several items.** The side taken: `vfs.unsupported`, until part 12's rule for blocks (decision 28). The other side answers the first item and warns of the rest.
6. **How a resource is named.** The side taken: sixteen hexadecimal characters made from its URI, so a grant follows the document (decision 29). The other side is the source's ordinal, which is short and readable and moves a grant to another document when a server reorders its list.
7. **The bounds on what a server may send.** The side taken: 64 pages a list, 262,144 bytes a descriptor, 16 MiB a snapshot, 16 MiB a resource's body, 2,000 characters a description shown, a floor of 30 seconds and 30 seconds to connect. Each is a module constant; none is a keyword but the floor.

## One line

A host connects an MCP server by name, and its tools, resources and prompts become files under `/.vfs/mcp/<server>` that are listed and read by the caller's rung from a snapshot no read waits on, with every word a server sent cleaned and marked as the server's, and nothing called.
