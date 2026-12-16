# Connect an MCP Server

This guide shows how to connect an external Model Context Protocol (MCP) server as a [connected server](../reference/glossary.md#connected-server) under `/mcp/<server>`, control who can see and read it, read its generated manuals and resources, and understand how snapshots age and fail.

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

`add_mcp` connects and completes the first snapshot walk before it returns. A connection or initial walk that fails raises `ConnectionError` with one of five fixed phrases (`could not be started`, `could not be reached`, `did not answer in time`, `sent a list that was rejected`, or `speaks no protocol this client does`) and no underlying cause attached. Disconnect with `await fs.remove_mcp(name)`, and inspect connected names in sorted order with `fs.mcp_servers()`.

### Optional Bounds on `add_mcp`

Four keyword arguments let you adjust per-server bounds (each defaults to `None`, using the module constant):

| Keyword | Default | Meaning |
|---|---|---|
| `list_floor_ms` | `30_000` | Minimum milliseconds before a snapshot is walked again |
| `catalogue_bytes` | `16 MiB` | Maximum total compact-JSON descriptor bytes per walk |
| `resource_bytes` | `16 MiB` | Maximum bytes returned by one `resources/read` call |
| `in_flight` | `16` | Maximum concurrent resource body reads per server |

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

Close `/mcp` with one posture so connected servers are hidden by default, then grant access to a whole server, a subdirectory, or an individual tool, prompt, or resource:

```python
from vfs import Authority, Principal

system = Authority.system()
ada = Authority.of(Principal("ada"))

await fs.set_posture("/mcp", "none", authority=system)
await fs.grant("/mcp/maps", "ada", "read", authority=system)

# Ada lists and reads maps; ungranted callers see nothing.
listed = await fs.ls("/mcp", authority=ada)
assert listed.paths == ("/mcp/maps",)
```

A named caller granted `list` or above on a leaf sees the directories leading to it; a caller with no name is shown no road and gets `vfs.unauthenticated` on closed directories.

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

Reading `/mcp/<server>/resources/<id>` at `read` rung or above sends one live `resources/read` request for that resource's URI. Nothing of the body is cached, so a second read sends a second request.

### How Lists Age

A list is read again only when the server is read. A read that finds the list due is answered from the list held and starts a new one, so the first read after an idle period shows the list of the last walk, however old, and a read after the walk ends shows the new one.

### When a Server Is Down

When a connected server loses its connection or its latest background walk fails, VFS keeps serving the last valid snapshot. Every answer that shows a caller at least one row of that server carries a warning (`severity="warning"`, `kind="vfs.unavailable.backend"`, `path="/mcp/<server>"`) stating that the list shown is the last one read and the server could not be reached. Callers who are shown no row of that server receive neither the warning nor any signal that the server exists.

## Step 5: Nothing Can Be Called Yet

In this release, connected MCP servers are read-only for discovery and resource reads. Calling `exec` on any path at or beneath `/mcp` is refused with `vfs.unsupported` and exit status `126` (`"a connected server's tool cannot be run yet"`), and `executable` is `False` on every entry under `/mcp`.
