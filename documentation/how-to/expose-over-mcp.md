# Expose VFS Over MCP

This guide shows how to serve an `AsyncVirtualFileSystem` over the Model Context Protocol (MCP) using `vfs.mcp.serve`. It covers both transports (`stdio` and Streamable HTTP), authentication and actor derivation, the open-mount startup guard, the two tool surfaces (`/mcp` and `/mcp/verbs`), and the `cli` tool.

## Before You Begin

Install the `mcp` extra alongside `vfs-py`:

```bash
pip install "vfs-py[mcp]"
```

The core `vfs` package never imports `mcp`, Starlette, Uvicorn, or PyJWT until you import `vfs.mcp`.

## Step 1: Close Open Write Postures Before Serving

By default, an `InMemoryStorage` or a newly created database may allow anonymous writes (`read_write`, `contribute`, or `add`). Before accepting any connection on either transport, `serve()` checks every mounted storage for anonymous write postures anywhere in its tree — including nested subdirectories — and refuses to start if any are open.

```python
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    SQLiteStorage,
)

store = SQLiteStorage(path="vfs.db", posture="none")
fs = AsyncVirtualFileSystem(storage=store)
system = Authority.system()

# Grant named callers rather than leaving anonymous writes open.
await fs.grant(
    "/docs", "alice", "read_write", authority=system
)

# Give back the shell's words, which are files of /bin.
await fs.set_posture("/bin", "read", authority=system)
```

A closed root closes the shell too: without the posture at `/bin`, `ls` and `cat` answer `command not found` even to Alice, who may read `/docs`. The posture is stored in the database, so the later steps keep it.

Even when `/` is set to `"read"`, a nested anonymous write posture still blocks startup:

```python
# Root is read-only, but /inbox allows anonymous writes —
# serve() refuses to start.
demo = AsyncVirtualFileSystem()
await demo.set_posture("/", "read", authority=system)
await demo.set_posture("/inbox", "add", authority=system)
```

To expose an intentionally open mount (for a local demo or a public dropbox), pass `allow_open=True`. VFS logs one warning per open binding under `vfs.mcp` and still refuses to start if the router's default authority is `Authority.system()`.

A posture of `read` or above also opens every tool it covers — both registered tools under `/bin` and connected servers' tools under `/mcp/<server>/tools`: running either requires `read`, so any posture of `read` or above covering a tool lets a caller with no name call it. Where `serve()` finds a tool a caller with no name can read, it refuses to start even where no mount is open to writes, and names up to the first 20 tool paths (and the count of the rest); where it also finds an open or unverified mount, the refusal names both. Under `allow_open=True` every callable tool path is logged after the mount warnings in records of 20 names. To publish a tree to read without its tools, set the posture of each registered tool's own path, `/bin/<tool>`, and of `/mcp` to `"list"` with `set_posture(..., "list", authority=Authority.system())`. Leave `/bin` itself open: the shell's words are files there, and `"list"` at `/bin` closes `ls` and `cat` too. The check is made once, at the start. A posture opened, a tool registered, or a tool added by a connected server afterwards takes effect at the next call and is not reported; restart the server to have it checked.

## Step 2: Serve Over Streamable HTTP

On HTTP, `serve()` binds to `127.0.0.1:8000` by default, with DNS-rebinding protection enabled on loopback hosts. The protection is on when `host` is `localhost` or a loopback address written as a literal, in any of its forms (`127.0.0.1`, `127.1`, `::1`). It is not on for any other name that resolves to a loopback address, such as a machine's own host name: the name is not resolved to decide it, so bind such a server by the literal. HTTP serving requires a `token_verifier`:

```python
from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.mcp import PyJWTVerifier, serve

verifier = PyJWTVerifier(
    issuer="https://issuer.example",
    audience="https://files.example/mcp",
    public_key=public_key_pem,
)

store = SQLiteStorage(path="vfs.db", posture="none")
fs = AsyncVirtualFileSystem(storage=store)
try:
    await serve(
        fs, transport="http", token_verifier=verifier
    )
finally:
    await fs.close()
```

**Your application owns `fs`.** `serve()` never closes the router when the server stops or is cancelled; close it yourself with `await fs.close()`.

### Two HTTP Endpoints

Streamable HTTP always mounts two exact paths (with no trailing-slash redirects):

- **`/mcp`** exposes the single `cli` tool, which runs one virtual shell line per call.
- **`/mcp/verbs`** exposes the structured verb tools supported by the router's current capabilities (`read`, `ls`, `stat`, `glob`, `grep`, `search`, `versions`, `write`, `edit`, `mkdir`, `delete`, `copy`, `move`, `restore`, `chmod`, `tree`, `mkedge`, `rmedge`, `traverse`, `grants`, `grant`, `revoke`, and `exec`). `exec` runs a registered tool under `/bin`, a connected server's tool under `/mcp/<server>/tools`, or a stored file that carries the executable bit, as its caller; the verbs endpoint can therefore run a stored script in the shell as its caller, and while a script runs it holds one turn of `lines` for up to its deadline, whoever started it. `exec` is listed at `/mcp/verbs` under `tools=None` and `tools="verbs"`, and over stdio only under `tools="verbs"` or a collection that names it. A collection that leaves `exec` out keeps it off the verbs; a line at `/mcp` still runs a tool or a script, so a host that wants nothing run over the wire leaves out `cli` as well, or masks `exec` on every mount. There is no spelling for every verb but `exec`; the mask is the short way. A mount that masks `exec` runs nothing beneath it, a root that masks it runs no tool, and a file system lists no `exec` only when every mount that serves `read` masks it and either the root masks `exec` or no registered tool or connected MCP server is present. `grant` and `revoke` change who may reach a path, where their caller holds `read_write`. A collection that leaves them out keeps them off the verbs; a line at `/mcp` still runs both. Developer operations such as `destroy`, `set_posture`, and `rebuild` are never exposed over MCP.

Both endpoints serve tools only (never MCP resources) and mark discovery responses with private zero-TTL cache hints (`ttlMs=0`, `cacheScope="private"`) so proxies and clients never reuse one caller's tool view for another.

You can narrow which tools are exposed with `tools=`:

- `tools=None` (default): `/mcp` exposes `cli` and `/mcp/verbs` exposes all admitted verbs.
- `tools="cli"`: `/mcp` exposes `cli`; `/mcp/verbs` answers `tools/list` with `[]`.
- `tools="verbs"`: `/mcp/verbs` exposes all admitted verbs; `/mcp` answers `tools/list` with `[]`.
- `tools={"read", "ls", "stat"}`: exposes only the named tools (every name must be `"cli"` or an agent verb).

### Per-Request Authentication and Actor Derivation

Every HTTP request is authenticated independently before it reaches the MCP server:

- **Default (`allow_anonymous=False`):** a missing, malformed, duplicate, or rejected `Authorization: Bearer <token>` header returns HTTP `401` with `WWW-Authenticate: Bearer` and never reaches VFS.
- **Anonymous access (`allow_anonymous=True`):** requests with no `Authorization` header run as `Authority.anonymous()`. A malformed, duplicate, or invalid `Authorization` header still returns HTTP `401`.
- **Service actor on every person's call:** when a verified token names a user subject (`kind` omitted or `"user"`), VFS derives a `service` actor in order:
  1. The outer `act` claim when present.
  2. Otherwise `client_id`, optionally translated by `actor_for_client(client_id)`.
  3. Otherwise the built-in fallback `Principal("mcp", kind="service")` (`service:mcp`).

A direct service token (`"kind": "service"`) acts as itself with `subjects == {actor}`.

### Host the App in Your Own ASGI Server

`HttpTransport` holds the HTTP settings as one validated value: `token_verifier`, `host`, `port`, `tools`, `allow_open`, `allow_anonymous`, `actor_for_client`, and `budgets`. A setting of the wrong type raises `TypeError`, and a setting of the right type that is refused raises `ValueError`, when the value is built and before any storage is touched. `StdioTransport` is its `stdio` counterpart, holding `authority`, `tools`, `allow_open`, and `budgets`. Either value can be passed to `serve()` as `transport=`.

To run the endpoints under an ASGI server you already operate, build the application with `http_app()` instead of calling `serve()`:

```python
from vfs.mcp import HttpTransport, http_app

store = SQLiteStorage(path="vfs.db", posture="none")
fs = AsyncVirtualFileSystem(storage=store)
app = await http_app(fs, HttpTransport(token_verifier=verifier))
async with app.lifespan():
    ...  # hand `app` to your ASGI server here
```

`http_app()` runs the same open-mount check as `serve()`, so hosting the application yourself cannot skip it. Run the application's lifespan, as above or through your server's lifespan support: it starts both MCP session managers and lets in-flight writes finish on shutdown. `host` and `port` are ignored here; your server binds the socket.

## Step 3: Serve Over stdio

For a local desktop client or single-user agent subprocess, pass `transport="stdio"` and a fixed `authority`:

```python
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Principal,
    SQLiteStorage,
)
from vfs.mcp import serve

alice = Authority.of(Principal("alice"))
store = SQLiteStorage(path="vfs.db", posture="none")

fs = AsyncVirtualFileSystem(storage=store)
try:
    await serve(
        fs,
        transport="stdio",
        authority=alice,
        tools="cli",
    )
finally:
    await fs.close()
```

When `authority` names a person directly (`Authority.of(Principal("alice"))`), `serve()` wraps it with the `service:mcp` actor automatically. To name a custom service actor on stdio, pass `Authority.on_behalf_of({Principal("alice")}, actor=Principal("my-client", kind="service"))`.

## Step 4: Use the `cli` Tool

The `cli` tool at `/mcp` accepts a closed JSON object with three properties (unknown keys and type coercions are rejected as `vfs.invalid`):

- `line` (`string`, required): one shell line to run in VFS's virtual shell. See the [Shell Reference](../reference/shell.md) for supported programs, syntax, and budgets.
- `cwd` (`string`, optional, default `"/"`): starting working directory for this call.
- `timeout_ms` (`integer`, optional, minimum `1`): wall-clock deadline in milliseconds for this call. The wire ceiling is `10_000` ms (10 seconds); a larger value is clipped to `min(timeout_ms, 10_000, host_deadline_ms)`, and omitting it uses `min(10_000, host_deadline_ms)`.

Every `cli` call starts with a fresh shell state (`cwd` defaults to `"/"`, no shell variables or functions persist between calls) and creates no server-side session. Because calls over MCP run with no session, an image, audio, or binary resource block returned by a connected MCP server's tool is named by one line (`[<media_type>, <N> bytes, not kept: this call has no session folder]`) and its bytes are not kept.

### Non-Zero Exit vs Timeout

A command that completes with a non-zero exit code — such as `grep` finding no matches — is returned with `isError: false` and `exit_code: 1`. A command that hits its deadline stops cleanly and is returned with `isError: true`, `exit_code: 124`, and a `vfs.timeout` error:

| Call | `isError` | `exit_code` | Meaning |
| --- | --- | --- | --- |
| `{"line": "grep missing /notes.txt"}` | `false` | `1` | Command ran to completion; pattern did not match. |
| `{"line": "sleep 30", "timeout_ms": 500}` | `true` | `124` | Execution reached the call's deadline (`vfs.timeout`). |

### Inline Images from a Terminal `cat`

When a line finishes with a plain single-file `cat` of a supported image (`image/png`, `image/jpeg`, `image/gif`, `image/webp`) within the wire media budget, `cli` returns the authorized image inline as an MCP `ImageContent` block beside a `[binary ...]` placeholder in stdout, without performing a second read:

| Call | Output | Image block |
| --- | --- | --- |
| `{"line": "cat pixel.png", "cwd": "/notes"}` | `[binary /notes/pixel.png image/png 68B v1]\n` | Attached inline (`ImageContent`) when within the media byte budget, or placeholder only when over budget. |
| `{"line": "cat pixel.png \| wc -c", "cwd": "/notes"}` | `68\n` | None (`cat` feeds a pipeline stage, not terminal stdout). |

## Step 5: Paging, Optimistic Concurrency, and Disconnects

- **Zero server sessions and client-carried `vid`:** `serve()` keeps no per-client session state across calls. Optimistic concurrency uses client-carried version identifiers (`if_vid`, `if_vids`, or `"absent"`) on mutating verbs such as `write` and `edit`, so requests can land on any worker process.
- **Legacy sessions belong to their opener:** a client on an older protocol revision opens an HTTP session for revision negotiation only; it never vouches for authority, and each request is still judged under its own token. A session answers only requests whose token names the subjects and the actor of the request that opened it, so one person's two clients hold two sessions; any other caller, a caller with no token included, is told the session does not exist and cannot end it. Anonymous callers share one owner. Each subject identity (and the anonymous pool) is capped at `MAX_SESSIONS_PER_OWNER` (`64`) concurrent legacy sessions so one caller cannot exhaust the shared session pool for other tenants; stateless `2026-07-28` requests use no sessions.
- **Wire row, depth, batch, and payload caps:** single-path `ls`, `tree`, and `glob` pages default to and cap at `WIRE_LIST_ROWS` (`32_768`, matching the wire render budget) with a `next_after` cursor; batch `ls(paths=...)` and batch `versions(paths=...)` share the same `32_768`-row ceiling with a `truncated` warning when cut. Non-pageable wire maxima (`glob.max_count <= 32_768`, `traverse.depth <= 16`, `traverse.limit <= 1_000`, `versions.limit <= 1_000`, `search.limit <= 1_000`, and no `null` on `traverse.depth`/`limit`) are advertised in the tool schemas and enforced on both `/mcp/verbs` and `/mcp` `cli`, refusing exceeded values with `vfs.invalid` so callers never receive silently partial answers. Array and map parameters (`paths`, `entries`, `edges`, `edits`, `copies`, `moves`, `if_vids`, `env`, and `--files-from` lists) cap at `WIRE_MAX_BATCH_ITEMS` (`1_000`). Binary `data`, `write.entries` cumulative payloads, and `edit` output size cap at `4 MiB` (matching the `4 MiB` HTTP `413` request body limit), and batch `read(paths=...)` / `grep(..., columns=["content"])` cap cumulative loaded body bytes at `WIRE_READ_BYTES` (`4 MiB`) across mounts with a `truncated` warning.
- **Disconnect shielding:** if a client disconnects mid-request, read-only verbs are cancelled promptly, while admitted mutating verbs and `cli` calls are shielded to finish and drain cleanly on server shutdown without corrupting partial writes.

## Step 6: Start From One Command With `vfs serve` or `python -m vfs.mcp`

For local desktop hosts or container entry points, start the server directly with `vfs serve` or `python -m vfs.mcp` (both run the same CLI, flags, and exit codes):

```bash
# Stdio for a local read-only SQLite store
vfs serve \
  --url sqlite+aiosqlite:///workspace.db \
  --transport stdio \
  --as alice \
  --posture read \
  --embedder hash:64

# Identical invocation pinned to a virtualenv interpreter
python -m vfs.mcp \
  --url sqlite+aiosqlite:///workspace.db \
  --transport stdio \
  --as alice \
  --posture read
```

### Exit Codes and Password Hygiene

- Pass database URLs containing credentials through the `VFS_URL` environment variable rather than `--url` on the command line so passwords stay out of process listings; `kernel_from_url` and `vfs` never echo passwords in error text.
- Set `--embedder openai:text-embedding-3-small@1024` alongside `OPENAI_API_KEY` in the environment (never in the spec string).
- `--as system` exits `64` (`EX_USAGE`) on `stderr` before touching storage or any transport.
- `--python-image` names the file every run of Python starts from, and `VFS_PYTHON_IMAGE` stands in for it. [Take VFS to Production](take-vfs-to-production.md) says how to make the file.
- `vfs serve`, `vfs sh` and `vfs rebuild` open the database once as they start. A database that is down, or a URL whose options the driver refuses, exits `78` (`EX_CONFIG`) with one line on `stderr` naming the reason.
- Serving an anonymously writable mount without `--allow-open` exits `78` (`EX_CONFIG`) on `stderr`, listing every open mount and prefix (and any tools — registered or on a connected MCP server — a caller with no name could call, up to 20 names and the count of the rest) and writing zero bytes to `stdout`. Use `--posture read` for new databases, or `--posture none`, which leaves every caller without the shell's words until `/bin` is set to `"read"`. Pass `--allow-open` explicitly for a local demo. A posture of `"read"` at a tool's path lets a caller with no name run the tool; `"list"` shows its name and runs nothing.

### Claude Desktop Configuration

```json
{
  "mcpServers": {
    "vfs": {
      "command": "vfs",
      "args": [
        "serve",
        "--url",
        "sqlite+aiosqlite:////path/to/workspace.db",
        "--transport",
        "stdio",
        "--as",
        "alice",
        "--posture",
        "read"
      ]
    }
  }
}
```

### Streamable HTTP Key Rotation and Clock Skew

Pass `--issuer`, `--audience`, one or more `--public-key` files (`<path>` or `<kid>=<path>`), and optional `--leeway` (up to `300` seconds):

```bash
export VFS_URL="postgresql+asyncpg://vfs:pw@db:5432/vfs"
export VFS_JWT_ISSUER="https://issuer.example"
export VFS_JWT_AUDIENCE="https://files.example/mcp"

vfs serve \
  --transport http \
  --host 127.0.0.1 \
  --port 8000 \
  --public-key k2=/etc/vfs/keys/k2.pem \
  --public-key k1=/etc/vfs/keys/k1.pem \
  --leeway 30
```

### Shell and Index Maintenance (`vfs sh` and `vfs rebuild`)

Core commands run on a bare `vfs-py` install without loading the `mcp` extra:

```bash
# Run one virtual shell line or open an interactive REPL
vfs sh \
  --url sqlite+aiosqlite:///workspace.db \
  --as alice \
  --cwd /notes \
  -c "ls -l"

# Full index rebuild (nightly) or incremental refresh
vfs rebuild \
  --url sqlite+aiosqlite:///workspace.db \
  --embedder hash:64
vfs rebuild \
  --url sqlite+aiosqlite:///workspace.db \
  --embedder hash:64 \
  --refresh
```

## Step 7: Attest Shared Room Membership Over HTTP

A trusted room service holding a direct HTTP bearer token (`"kind": "service"`, no `act` claim) with the exact OAuth scope `vfs:attest-members` can vouch for the current members of a shared room on one request by attaching `params._meta["dev.vfs/members"]`:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "read",
    "arguments": { "path": "/shared/notes.md" },
    "_meta": {
      "dev.vfs/members": ["alice", "bob"]
    }
  }
}
```

- **Omitted vs explicit `null` or `[]`:** omitting `dev.vfs/members` runs the request under the service's own `edge` authority. Sending `dev.vfs/members: null` or `[]` enters attestation and is refused with JSON-RPC `-32602` (`data.kind = "vfs.invalid"`), never falling back to the service's own rights.
- **Layer 1 vs Layer 2 refusals:** missing, malformed, or rejected `Authorization` headers (when `allow_anonymous=False`) return HTTP `401`, and invalid token identities return HTTP `400` before JSON-RPC parsing. Once parsed, any `dev.vfs/members` refusal — including absent bearer under `allow_anonymous=True` (`vfs.unauthenticated`), ineligible caller (`vfs.permission_denied`), more than `64` raw entries (`vfs.budget_exhausted.authority`), invalid member identifiers (`vfs.invalid`), or stdio (`vfs.invalid`) — returns a JSON-RPC `-32602` error carrying `data.kind`, never a `CallToolResult(isError=true)`.
- **Intersection and audit sinks:** the call runs under the meet of every named member's rights plus mount-wide `everyone` postures (an unseen member hides private files immediately while keeping `everyone` read postures visible). Body-changing overwrites write `provenance="attested"`, `actor=service`, `source_identity=service`, and one `vfs_version_subjects` row per distinct member, and saved jobs retain the `attested` caller across resume.
- **Rollout rule:** upgrade all serving replicas and proof readers before issuing `vfs:attest-members` tokens at your identity provider, because older replicas ignore `params._meta["dev.vfs/members"]`.

