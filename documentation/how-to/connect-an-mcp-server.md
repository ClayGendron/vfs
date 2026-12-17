# Connect an MCP Server

This guide shows how to connect an external Model Context Protocol (MCP) server as a [connected server](../reference/glossary.md#connected-server) under `/mcp`, control who can see, read, and run its tools, read its generated manuals and resources, run its tools through `exec` and the shell, and understand how claims, binary blocks, and snapshots work.

## Before You Begin

Install the `mcp` extra alongside `vfs-py`:

```bash
pip install "vfs-py[mcp]"
```

The core `vfs` package never imports the MCP SDK until you call `add_mcp`. Without the extra installed, `add_mcp` raises `ImportError` before anything is started, naming `pip install 'vfs-py[mcp]'`.

## Step 1: Connect a Server with `add_mcp`

`add_mcp(name, server, ...)` takes a server name (one path word matching `[A-Za-z0-9_][A-Za-z0-9._-]{0,63}`) and either of two shapes for `server`:

- **Streamable HTTP (`str`):** an `http` or `https` URL with a host and no userinfo, password, fragment, or control characters.
- **Child process (`list[str]` or `tuple[str, ...]`):** a non-empty command and its arguments, started directly with no shell.

```python
from vfs import AsyncVirtualFileSystem

fs = AsyncVirtualFileSystem()

# Connect over Streamable HTTP:
await fs.add_mcp("maps", "https://maps.example/mcp")

# Or start a child process with no shell:
await fs.add_mcp("local", ["python", "-m", "my_mcp_server"])

assert fs.mcp_servers() == ("local", "maps")
```

For a child process, the first word is resolved once when registered via `shutil.which` and made absolute via `os.path.abspath`, so later reconnects start the exact same executable. The child receives only the host's `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM`, and `USER` environment variables, runs in the host's working directory, and writes its standard error straight to the host's own terminal (not into any VFS log).

`add_mcp` connects and completes the first snapshot walk before it returns. A connection or initial walk that fails raises `ConnectionError` with one of five fixed phrases (`could not be started`, `could not be reached`, `did not answer in time`, `sent a list that was rejected`, or `speaks no protocol this client does`) and no underlying cause attached. The wait is bounded by `MCP_CONNECT_MS` (30 seconds), leaving the client of a failed attempt included. Disconnect with `await fs.remove_mcp(name)`; leaving a server's client takes at most five seconds, and a session `DELETE` the server holds open past that is abandoned. Inspect connected names in sorted order with `fs.mcp_servers()`.

### Optional Bounds on `add_mcp`

Four keyword arguments let you adjust per-server bounds (each defaults to `None`, using the module constant):

| Keyword | Default | Meaning |
|---|---|---|
| `list_floor_ms` | `30_000` | Minimum milliseconds before a snapshot is walked again |
| `catalogue_bytes` | `16 MiB` | Maximum total compact-JSON descriptor bytes per walk |
| `resource_bytes` | `16 MiB` | Maximum bytes returned by one `resources/read` call |
| `in_flight` | `16` | Concurrent resource reads, and separately concurrent tool calls, per server |

Passing a `bool` or non-`int` for any of the four keywords raises `TypeError`. Passing a negative `list_floor_ms`, or a `catalogue_bytes`, `resource_bytes`, or `in_flight` below `1`, raises `ValueError`. Calling `add_mcp` or `remove_mcp` on a closed file system raises `ValueError`.

## Step 2: Know What Is Listed Where

Each connected server appears as a directory under `/mcp/<server>` with three subdirectories, always present regardless of which capabilities the server advertised:

```text
/mcp/<server>/prompts/<name>     one UTF-8 manual per prompt
/mcp/<server>/resources/index    UTF-8 index of resources
/mcp/<server>/resources/<id>     one file per resource
/mcp/<server>/tools/<name>       one UTF-8 manual per tool
```

No mount is created and `mounts()` stays unchanged; `/mcp` is a router view beside `/bin`, `/dev`, and `/trash`.

A resource's `<id>` is the first 16 hexadecimal characters of the SHA-256 digest of its URI's UTF-8 bytes, so grants follow the document across reordered listings. Those 64 bits hold against accidental collision and not against a deliberate collision search, which matters on a server where untrusted users may choose document URIs.

## Step 3: Close `/mcp` and Grant Access

Close `/mcp` with one posture so connected servers are hidden by default, then grant access to a whole server, a subdirectory, or an individual tool, prompt, or resource. Reading a manual or resource needs `read`; calling a tool needs `contribute`:

```python
from vfs import Authority, Principal

system = Authority.system()
ada = Authority.of(Principal("ada"))

await fs.set_posture("/mcp", "none", authority=system)
await fs.grant(
    "/mcp/maps/tools/geocode", "ada", "contribute",
    authority=system,
)

# Ada sees and may run geocode; ungranted callers see nothing.
listed = await fs.ls("/mcp/maps/tools", authority=ada)
assert listed.paths == ("/mcp/maps/tools/geocode",)
```

A named caller granted `list` or above on a leaf sees the directories leading to it; a caller with no name is shown no road and gets `vfs.unauthenticated` on closed directories.

If an open posture (`contribute` or `read_write`) covers `/mcp/<server>/tools`, any tool the server adds after `serve()` started is immediately open under that posture and is reported by nothing until the server is restarted.

## Step 4: Read Manuals and Resources

Reading a tool manual, a prompt manual, or `resources/index` answers directly from the immutable snapshot held in memory without waiting on the network.

In every manual, **the first two lines (`<name>` and `runs on <server>`) and every heading at column 0 are written by the host, and every indented line is the server's own text** (cleaned of control characters, lone surrogates, and Unicode default-ignorable code points, and bounded in length):

```text
geocode
runs on maps

Title:
  Find a place

Description:
  Find a place on the map.

Arguments:
  query  string  required  free text
  limit  integer  default 3

Input schema:
  {"properties":{"limit":{"default":3,"type":"integer"},...}}
```

Reading `/mcp/<server>/resources/<id>` at `read` rung or above sends one live `resources/read` request for that resource's URI. Nothing of the body is cached, so a second read sends a second request. A read runs under the enclosing shell line's deadline, or `shell_deadline_ms` (30 seconds by default) where there is none, counted from the call's entry; a batched `read(paths=[...])` is one call under one deadline, and a resource it has not reached when that deadline passes is answered `vfs.timeout` without being fetched.

### How Lists Age

A list is read again only when the server is read or one of its tools is called. A read that finds the list due is answered from the list held and starts a new one, so the first read after an idle period shows the list of the last walk, however old, and a read after the walk ends shows the new one. Calling a tool whose snapshot is due waits for the walk to finish first; if any list of a connected server fails, every tool call on that server is refused unsent (`vfs.unavailable.backend`, exit `126`) for as long as the failure persists, until a walk succeeds. A server that answers a resource read with an error marks its list due at once, since a resource it dropped is the likeliest cause; that early walk happens at most once a floor, so a server that keeps refusing a resource it still lists is walked once a floor, not once a read.

### When a Server Is Down

When a connected server loses its connection or its latest background walk fails, VFS keeps serving the last valid snapshot for discovery reads. Every answer that shows a caller at least one row of that server carries a warning (`severity="warning"`, `kind="vfs.unavailable.backend"`, `path="/mcp/<server>"`) stating that the list shown is the last one read and the server could not be reached. Callers who are shown no row of that server receive neither the warning nor any signal that the server exists.

## Step 5: Run a Tool

A caller holding `contribute` at `/mcp/<server>/tools/<name>` can run the tool through `exec` or inside a shell line (by full path or by adding `/mcp/<server>/tools` to `PATH`). Passing `--help` as the first word prints the tool's manual at `read` rung without calling the server.

Arguments can be supplied in any of the three spellings shared with registered tools:

```python
# 1. Option words bound to the tool's JSON Schema:
run = await fs.exec(
    "/mcp/maps/tools/geocode",
    ["--query", "paris", "--limit", "3"],
    authority=ada,
)

# 2. A JSON object directly via arguments=:
run = await fs.exec(
    "/mcp/maps/tools/geocode",
    arguments={"query": "paris", "limit": 3},
    authority=ada,
)

# 3. Raw JSON through --json (or --json - from stdin):
run = await fs.exec(
    "/mcp/maps/tools/geocode",
    ["--json", '{"query":"paris","limit":3}'],
    authority=ada,
)
```

### Exit Statuses and Single-Send Guarantee

Every tool call commits a claim row in `vfs_call_claims` **before** sending one `tools/call` request, and settles that row when a reply is read (and only then; pre-send refusals after commit leave `answered_at` null). **VFS never sends a tool call twice** — not on disconnect, not on HTTP 5xx, and not on timeout. Even with `log=False`, the first call to a connected server's tool initializes the kernel store tables and writes the claim row. On SQLite, a claim behind a long batch waits for the busy timeout (about 20 seconds across retries) and is then refused unsent (`vfs.unavailable`, exit `126`).

| Status | `success` | Meaning |
|---|---|---|
| `0` | `True` | Tool ran and answered without `isError`. |
| `1` | `True` or `False` | Tool reported its own error (`isError=True`, printed to `stderr`, `success=True`), or the call failed after sending (`vfs.unavailable.in_doubt`, unreadable reply, or a server JSON-RPC error other than `-32602`/`-32601`, `success=False`). |
| `2` | `False` | Bad arguments or options refused before sending (nothing sent), or server JSON-RPC `-32602` invalid params (settled). |
| `124` | `False` | Call deadline passed (`vfs.timeout`). Before sending (including waiting for a busy `in_flight` call place or snapshot walk) the detail says `"the call was not sent"`; after sending it says `"the tool may have run"`. |
| `126` | `False` | Refused before sending (permission, unauthenticated, masked `exec`, stale/failed list, unavailable claim store, disconnected server, or changed descriptor) or `vfs.unsupported` when a tool asks a question. |
| `127` | `False` | Tool not found or hidden below `list` (nothing sent), or server JSON-RPC `-32601` method/tool not found (settled). |
| `137` | `False` | Input or output byte budget or block count budget exceeded (`vfs.budget_exhausted`). |

Caller cancellation propagates `asyncio.CancelledError` out of `exec` (a shell line interrupted by cancel exits `130`).

Whenever an error detail says **`"the tool may have run"`** (for example `vfs.unavailable.in_doubt` on a lost connection, HTTP 5xx, truncated JSON, or `vfs.timeout` after send), the call left the host and no complete reply was read. Do not blindly retry: inspect the external system or query unsettled rows in `vfs_call_claims` (`WHERE answered_at IS NULL`) before deciding whether to run the tool again. See [Call Log](../reference/call-log.md#vfs-call-claims) for the claim table and query.

Note that if an OpenTelemetry span is active when the MCP SDK sends the request, the SDK attaches that span's trace context to the outgoing request metadata.

### Tool Output, Empty Replies, and Binary Blocks

Text blocks and embedded text resources are written to `stdout` (or `stderr` when `isError` is true). A tool that returns no content blocks with `structuredContent={"result": null}` prints `{"result":null}` followed by a newline on `stdout` (empty content with no `structuredContent` prints nothing).

Image, audio, and binary embedded resource blocks are handled according to whether the call runs through a [session](../reference/glossary.md#session) on a root that keeps session folders:

- **With a session folder:** each binary block is saved in one atomic write to `<folder>/output/<stem>.<index>.<ext>` (at any call depth, even when the reply was not truncated), recorded in `Run.saved` as a `SavedBlock`, and named on `stdout` by one line: `[image/png, 1234 bytes, saved in /tmp/.../output/<stem>.0.png]`.
- **With no session folder** (including calls made without a session or over MCP): nothing is written, and `stdout` carries one line instead: `[image/png, 1234 bytes, not kept: this call has no session folder]`.

## Step 6: Link a File to a Server's Tool

An edge may name a server's tool at `/mcp/<server>/tools/<name>` as either end, as it may name a tool at `/bin/<name>`: `fs.mkedge(source="/skills/route/SKILL.md", target="/mcp/maps/tools/geocode", edge_type="uses", authority=ada)` links a skill to the tool it uses, and `traverse` finds each from the other. A tool end needs what a file end needs in its place: `list` at the tool's path to link to it, and `contribute` to link from it. Every other path of `/mcp` (the head, a server's directory or one of its three, a prompt, a resource, the resources' index) is refused as an end with `vfs.invalid`.

The tool is found in the list the server last gave: a name the list does not hold is `vfs.not_found`, as a tool the caller may not list is. A walk shows a server's tool as `stat` of its path answers it, by the caller's level there, and a tool the caller may not list, or one the server no longer lists, is in no walk, nor is anything reached only through it. The edge itself is kept: it returns to a walk when the server lists the tool again, and `rmedge` removes it for a caller who holds `contribute` at the file it starts from. Linking and walking send nothing to the server and start no new walk of its lists.
