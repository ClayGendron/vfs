# Connect an MCP Server

This guide shows how to connect an external Model Context Protocol (MCP) server as a [connected server](../reference/glossary.md#connected-server) under `/mcp`, control who can see, read, and run its tools, read its generated manuals and resources, run its tools through `exec` and the shell, and understand how claims, binary blocks, and snapshots work.

## Before You Begin

Install the `mcp` extra alongside `vfs-py`:

```bash
pip install "vfs-py[mcp]"
```

The core `vfs` package never imports the MCP SDK until you call `add_mcp`. Without the extra installed, `add_mcp` raises `ImportError` before anything is started, naming `pip install 'vfs-py[mcp]'`.

## Step 1: Close `/mcp`, Then Connect a Server with `add_mcp`

On a new file system everyone holds `read_write` at `/`, and so at `/mcp`. Anyone may then run a server's tools as soon as `add_mcp` returns. So close `/mcp` first. The posture is taken before any server is connected:

```python
from vfs import AsyncVirtualFileSystem, Authority

fs = AsyncVirtualFileSystem()
system = Authority.system()

await fs.set_posture("/mcp", "none", authority=system)
```

**Close `/mcp` before any other caller uses the file system.** On an open root, any named caller may grant itself `read_write` at `/` or at `/mcp`. A grant only adds, so closing `/mcp` later does not take that grant away. The caller who holds it keeps running the tools of every connected server, with any credential the host connected that server with. It may also set the posture at `/mcp` back to `read`, and then a caller with no name can run the tools too. `serve()` looks for such open tools only when it starts, so it does not report that change.

**A caller may also set a posture beneath `/mcp`.** On an open root it may set `read` at `/mcp/maps`, before that server is connected. That opens the server to everyone, callers with no name included. The deepest posture decides, so closing `/mcp` does not close `/mcp/maps`.

If the root or `/mcp` was ever open to other callers, look for what they left before you connect a server. **On a database, run the query [Who granted a grant that stands today](../reference/rights-history.md#who-granted-a-grant-that-stands-today).** It lists every grant and every posture of a storage at once, at any path, and who made each. A row of `*`, everyone, is a posture. A row made by `system` is the host's, made with `Authority.system()`, or VFS's own: no caller can take that name. The query shows the paths beneath `/mcp` as `/.vfs/mcp`, so the row `/.vfs/mcp/maps` is `/mcp/maps` in every call. Then clear what the host did not make, in this order:

1. Set each such posture to `none`, with `set_posture`. `revoke` does not take a posture. Do this first, since a posture of `read_write` lets any caller grant again. The posture stays there at `none`, so set it again if you open that path later.
2. Revoke each such grant.
3. Run the query again, and repeat until it lists only what the host made. While a mount stands, no call reaches a row of the root's storage at or beneath the mount's path. [Take VFS to Production](take-vfs-to-production.md#step-7-close-the-root-and-close-a-tool-before-giving-it-to-some-agents-alone) shows how to clear one.

A root in memory has no such query. Make a new file system, and close it before anyone calls.

`grants` shows the grants and postures at one path and at the paths above it, and none beneath it. So this cell clears `/mcp` and `/`, and is no check of what lies deeper. This host has granted nothing yet, and set its postures as the system, so it revokes every grant and resets every posture another caller set:

```python
held = await fs.grants("/mcp", authority=system)
for row in held.grants:
    if row.principal_id == "*" and row.granted_by != "system":
        await fs.set_posture(
            row.path_prefix, "none", authority=system
        )
for row in held.grants:
    if row.principal_id != "*":
        await fs.revoke(
            row.path_prefix, row.principal_id, authority=system
        )

left = await fs.grants("/mcp", authority=system)
assert all(row.granted_by == "system" for row in left.grants)
```

Where a caller had set the posture at `/`, this closes the whole root, the shell's words in `/bin` included. Open again what should be open, such as `read` at `/bin`.

`add_mcp(name, server, ...)` takes a server name (one path word matching `[A-Za-z0-9_][A-Za-z0-9._-]{0,63}`) and either of two shapes for `server`:

- **Streamable HTTP (`str`):** an `http` or `https` URL with a host and no userinfo, password, fragment, or control characters.
- **Child process (`list[str]` or `tuple[str, ...]`):** a non-empty command and its arguments, started directly with no shell.

```python
# Connect over Streamable HTTP:
await fs.add_mcp("maps", "https://maps.example/mcp")

# Or start a child process with no shell:
await fs.add_mcp("local", ["python", "-m", "my_mcp_server"])

assert fs.mcp_servers() == ("local", "maps")
```

For a child process, the first word is resolved once when registered via `shutil.which` and made absolute via `os.path.abspath`, so later reconnects start the exact same executable. A command that is not found raises `ValueError`, and nothing is started. The child receives only the host's `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM`, and `USER` environment variables, runs in the host's working directory, and writes its standard error straight to the host's own terminal (not into any VFS log).

**The child is not sandboxed.** It runs as the same operating-system user as the host process. The short list of variables keeps the host's other variables out of its environment, and it limits nothing else. The child can read and change every file that user can, a SQLite database of VFS included, and no grant or posture applies to it. Connect only a program you would run yourself on that machine, or start one through a sandbox of your own.

`add_mcp` connects and completes the first snapshot walk before it returns. A connection or initial walk that fails raises `ConnectionError` with one of six fixed phrases (`could not be started`, `could not be reached`, `did not answer in time`, `sent a list that was rejected`, `speaks no protocol this client does`, or `refused the credential it was connected with`) and no underlying cause attached. The wait is bounded by `MCP_CONNECT_MS` (30 seconds), leaving the client of a failed attempt included. Disconnect with `await fs.remove_mcp(name)`; leaving a server's client takes at most five seconds, and a session `DELETE` the server holds open past that is abandoned. Inspect connected names in sorted order with `fs.mcp_servers()`.

A connection to an `https` URL goes through the proxy the environment names, as `curl` and most HTTP clients do: `HTTPS_PROXY` (or `ALL_PROXY`) names the proxy, and a host listed in `NO_PROXY` is reached directly. The proxy is asked for a tunnel and relays it without reading it, so a credential's header crosses inside the tunnel and is never shown to the proxy. A connection to an `http` URL is always direct, since a proxy would read its headers. A proxy that refuses the tunnel is answered as a server that `could not be reached`, and a user and password in the proxy's address are sent to the proxy alone and appear in no error or log record.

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

No mount is created and `mounts()` stays unchanged; `/mcp` is a router view beside `/dev`, `/proc`, and `/trash`.

A resource's `<id>` is the first 16 hexadecimal characters of the SHA-256 digest of its URI's UTF-8 bytes, so grants follow the document across reordered listings. Those 64 bits hold against accidental collision and not against a deliberate collision search, which matters on a server where untrusted users may choose document URIs.

## Step 3: Grant Access

The posture of Step 1 hides every connected server by default. Grant access to a whole server, a subdirectory, or an individual tool, prompt, or resource. Reading a manual or resource, and calling a tool, each need `read`:

```python
from vfs import Principal

ada = Authority.of(Principal("ada"))

await fs.grant(
    "/mcp/maps/tools/geocode", "ada", "read",
    authority=system,
)

# Ada sees, reads, and may run geocode; others see nothing.
listed = await fs.ls("/mcp/maps/tools", authority=ada)
assert listed.paths == ("/mcp/maps/tools/geocode",)
```

A named caller granted `list` or above on a leaf sees the directories leading to it; a caller with no name is shown no road and gets `vfs.unauthenticated` on closed directories.

`read` at `/mcp/<server>/resources/index` shows the id, URI, name and description of every resource the server lists, also of a resource the caller may not list. Where a resource must stay unknown to a caller, give that caller `read` at the paths of the other resources, and not at the index, at `resources` or at the server.

If an open posture (`read` or above) covers `/mcp/<server>/tools`, any tool the server adds after `serve()` started is immediately open under that posture and is reported by nothing until the server is restarted.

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

### Find a Tool with `search`

`search` ranks a server's tool manuals beside the files, by their words and by their vectors, and a tool's row carries one region, its manual. A search with no path, rooted at `/`, at `/mcp`, at `/mcp/<server>`, at its `tools` directory or at one tool reaches them; a caller who may not `read` a tool is never shown it, and `globs_not=("/bin/**", "/mcp/**")` searches the files alone. A search reads only the snapshot already held: it sends nothing to any server and opens no connection to a server that acts as its caller, so such a server's tools are found only through the caller's own connection, once a read or a call has opened it. A search that finds a server's list due starts its walk and does not wait for it.

Each tool's region text, its first 4,096 bytes, is sent to the file system's tool embedder (`tool_embedder=`, by default the root storage's own) to make its vector, unless the server was connected with `add_mcp(..., embed=False)`, which leaves its tools ranked by their words alone. Two bounds hold what one server can cost: at most 4,096 of its distinct texts hold a vector and at most as many are embedded within an hour, whatever names its tools are given (`MCP_EMBED_MANUALS`), and a tool whose text changed is embedded again no sooner than an hour after its name was last embedded (`MCP_EMBED_FLOOR_MS`). A text held back by either bound is ranked by its words, and one `WARNING` names the server and how many texts were held back. A text the embedder refuses is ranked by its words too, and is tried again no sooner than an hour later; the server's other texts are embedded without it.

## Step 5: Run a Tool

A caller holding `read` at `/mcp/<server>/tools/<name>` can run the tool through `exec` or inside a shell line (by full path or by adding `/mcp/<server>/tools` to `PATH`). Passing `--help` as the first word prints the tool's manual at `read` rung without calling the server.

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

## A Server That Needs a Credential

A server that asks who is calling takes a [credential](../reference/glossary.md#credential): one secret, sent in one header. There are two shapes, chosen by what you pass as `credentials=`.

- **One credential for every caller.** Pass a `Credential`. The server is connected once, as in Step 1, and every request carries the header.
- **The caller's own credential.** Pass a [credential store](../reference/glossary.md#credential-store), an object with a coroutine `get`. The server is a [per-caller server](../reference/glossary.md#per-caller-server): each caller gets a connection of its own, and each call carries the credential your store returns for that caller.

```python
from vfs import Credential, CredentialRequest

# One secret for every caller: a bearer token, or a header
# the server names.
await fs.add_mcp(
    "traffic",
    "https://traffic.example/mcp",
    credentials=Credential.bearer(traffic_token),
)
await fs.add_mcp(
    "weather",
    "https://weather.example/mcp",
    credentials=Credential.header("X-Api-Key", key),
)


class MailTokens:
    """One token per person, kept by the host."""

    def __init__(self, tokens: dict[str, str]) -> None:
        self._tokens = tokens

    async def get(
        self, request: CredentialRequest
    ) -> Credential | None:
        if request.resource != "https://mail.example/mcp":
            return None
        who = request.authority.actor.sub
        token = self._tokens.get(who)
        if token is None:
            return None
        return Credential.bearer(token)

    async def rejected(
        self, request: CredentialRequest, credential: Credential
    ) -> None:
        self._tokens.pop(request.authority.actor.sub, None)


await fs.add_mcp(
    "mail",
    "https://mail.example/mcp",
    credentials=MailTokens(tokens),
)
```

`Credential.bearer(token)` is sent as `Authorization: Bearer <token>`. `Credential.header(name, value)` is sent as that header, for a server that reads its key from a header of its own. A name is letters, digits and hyphens, and `Credential.header` refuses a name the transport or the protocol writes: `Authorization`, `Proxy-Authorization`, `Host`, `Cookie`, `Accept`, `Content-Type`, `Content-Length`, `Transfer-Encoding`, `Connection`, `Last-Event-ID`, and any name that begins `Mcp-`. A credential shows nothing of itself: its `repr` and every format hide the secret.

A server that is sent a credential must be `https`, or `http` on loopback. If your resolver could answer `localhost` with another address, register `127.0.0.1`. A command takes no credential; start a child that needs a secret through a program of your own that sets it.

### Who the Store Is Asked For

The store is handed one `CredentialRequest`: the server's name, its resource (the URL you registered, with its scheme and host in lower case and no fragment) and the caller's authority. Its answer may depend on the server's name, the resource, the actor and the subjects, and on nothing else of the authority, since those are what tell one caller's connection from another's. It may be asked by many calls at once, and it is the place to cache: vfs keeps no credential of its own.

A caller with no name is refused before the store is asked, `vfs.unauthenticated`, because it is nobody in particular. Every other caller is put to the store, the system and an agent acting for a set of people among them, and the store answers `None` for a caller it holds nothing for. That caller is answered `vfs.permission_denied`, "the host holds no credential for this caller on this server", and nothing is sent. A store that raises, or answers anything that is no `Credential`, answers `vfs.unavailable` and logs the exception's type and none of its words.

The store is asked once for each thing sent for a caller: each call, each read of a resource's body, and each open of the caller's connection. A walk of the lists on a live connection asks nothing. `rejected`, where your store has it, is told when the server answers 401 to a request that carried a credential `get` returned for the operation that sent it, while that operation waits: a call, a read of a body, a walk of the lists the operation started, or the open of the caller's connection. It is told of no other refusal, and nothing is sent again after it. The caller is answered `vfs.permission_denied`, its connection is ended with no closing request, and its operations are refused with nothing asked or sent until an instant of its own, 250 ms after the first such refusal and doubling to 30 s. An operation that joined a walk or an open another started is answered as a lost connection. A walk nobody waits on that the server answers 401, as when a token has expired, ends that caller's connection and refuses no one: the caller's next operation asks `get` again and opens. So does a 401 to the standing stream of a live or reconnecting connection, the request on which the server sends what no call asked for; the refused credential reaches that stream once, and nothing of the connection is sent after it. A 401 to the standing stream while the caller's connection first opens is that open's own refusal, since the stream then carries the credential of the open whose operation waits: the caller is answered `vfs.permission_denied`, its instant is set, and `rejected` is told once. On a static server the same 401 breaks the connection, answers no caller, and the next operation connects again.

Never register a static server with a token your own callers present to vfs. A token minted for vfs names vfs as its audience, and vfs refuses to send a server the token a served request's caller presented. A host that verifies tokens in a front of its own gets no such comparison, so its store must not answer the token it was sent.

### What Each Caller Is Shown

Each caller is shown the lists the server gave that caller, over that caller's own connection. The first read of a server by a caller waits for that caller's connection to open, under the read's deadline; later reads wait for no walk. A per-caller server shows no last list while its connection is broken.

A listing from above opens nothing. `ls /mcp`, and a `tree`, `glob` or `grep` of `/mcp`, show a caller with no connection only the server's directories its grants name, and where the listing would have gone beneath them it carries one warning, `vfs.budget_exhausted.truncated`, at the server's path. In a line, that warning makes `find` of `/mcp` exit 1 and `glob` and `grep` exit 2, as for any cut answer, so list the server's own directory instead: that read opens the connection.

A `search` opens no connection either. It ranks a per-caller server's tools only for a caller holding a connection, and a `search` rooted at or beneath the server by a caller with none carries the same warning, so read the server's own directory first. A batched read opens each per-caller server it names once, one at a time, under the batch's one deadline. A piped line at a per-caller server's tool, by a caller with no connection, opens it before the line runs, and gathers its input where the open does not end.

A caller granted one tool and nothing above it is shown nothing of the server until it has named the tool's path, by `stat`, `read` or `exec`; from then on the directories above it are shown, and again not once its connection is closed.

An edge at a per-caller server's tool is proven against the calling caller's own list. Naming the tool as an end of `mkedge`, or as the start of a `traverse`, is a read of its path: it opens the caller's connection where there is none, as `stat` does, and a name that caller's list does not hold is `vfs.not_found`, whoever else's list holds it. A node a walk reaches opens nothing: it is shown only from a connection the caller already holds, so a caller with none, and a caller with no name, are shown no tool of the server and nothing reached only through one. `rmedge` opens nothing.

A reply that holds a credential its connection carried is withheld, `vfs.unavailable.backend`. For a call the words say the tool ran, so a retry runs the tool again.
