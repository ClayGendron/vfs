# Expose VFS Over MCP

This guide shows how to serve an `AsyncVirtualFileSystem` over the Model Context Protocol (MCP) using `vfs.mcp.serve`. It covers both transports (`stdio` and Streamable HTTP), authentication and actor derivation, the open-mount startup guard, the two tool surfaces (`/mcp` and `/mcp/verbs`), the `cli` tool, and bounded resource reads.

## Before You Begin

Install the `mcp` extra alongside `vfs-py`:

```bash
pip install "vfs-py[mcp]"
```

The core `vfs` package never imports `mcp`, Starlette, Uvicorn, or PyJWT until you import `vfs.mcp`.

## Step 1: Close Open Write Postures Before Serving

By default, an `InMemoryStorage` or a newly created database may allow anonymous writes (`read_write`, `contribute`, or `add`). Before accepting any connection on either transport, `serve()` checks every mounted storage for anonymous write postures anywhere in its tree — including nested subdirectories — and refuses to start if any are open.

```python
from vfs import AsyncVirtualFileSystem, Authority, SQLiteStorage

fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path="vfs.db", posture="none"))
system = Authority.system()

# Grant named callers explicitly rather than leaving anonymous writes open.
await fs.grant("/docs", "alice", "read_write", authority=system)
```

Even when `/` is set to `"read"`, a nested anonymous write posture still blocks startup:

```python
# Root is read-only, but /inbox allows anonymous writes — serve() refuses to start.
await fs.set_posture("/", "read", authority=system)
await fs.set_posture("/inbox", "add", authority=system)
```

To expose an intentionally open mount (for a local demo or a public dropbox), pass `allow_open=True`. VFS logs one warning per open binding under `vfs.mcp` and still refuses to start if the router's default authority is `Authority.system()`.

## Step 2: Serve Over Streamable HTTP

On HTTP, `serve()` binds to `127.0.0.1:8000` by default (with DNS-rebinding protection enabled on loopback hosts) and requires a `token_verifier`:

```python
from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.mcp import PyJWTVerifier, serve

verifier = PyJWTVerifier(
    issuer="https://issuer.example",
    audience="https://files.example/mcp",
    public_key=public_key_pem,
)

async with AsyncVirtualFileSystem(storage=SQLiteStorage(path="vfs.db", posture="none")) as fs:
    await serve(fs, transport="http", token_verifier=verifier)
```

**Your application owns `fs`.** `serve()` never closes the router when the server stops or is cancelled; manage its lifetime with `async with fs:` or an explicit `await fs.close()`.

### Two HTTP Endpoints

Streamable HTTP always mounts two exact paths (with no trailing-slash redirects):

- **`/mcp`** exposes the single `cli` tool, which runs one virtual shell line per call.
- **`/mcp/verbs`** exposes the structured verb tools supported by the router's current capabilities (`read`, `ls`, `stat`, `glob`, `grep`, `search`, `write`, `edit`, `mkdir`, `delete`, `copy`, `move`, `restore`, `tree`, `mkedge`, `edges`, `rmedge`, `traverse`, `info`, `mount`, `grants`, and `exec` when a mounted storage declares it). Developer operations such as `destroy`, `grant`, `revoke`, `set_posture`, and `rebuild` are never exposed over MCP.

Both endpoints serve MCP resources (`resources/templates/list` and `resources/read`) under the same per-request rights, and mark discovery responses with private zero-TTL cache hints (`ttlMs=0`, `cacheScope="private"`) so proxies and clients never reuse one caller's tool or resource view for another.

You can narrow which tools are exposed with `tools=`:

- `tools=None` (default): `/mcp` exposes `cli` and `/mcp/verbs` exposes all admitted verbs.
- `tools="cli"`: `/mcp` exposes `cli`; `/mcp/verbs` answers `tools/list` with `[]` while keeping resources available.
- `tools="verbs"`: `/mcp/verbs` exposes all admitted verbs; `/mcp` answers `tools/list` with `[]` while keeping resources available.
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

## Step 3: Serve Over stdio

For a local desktop client or single-user agent subprocess, pass `transport="stdio"` and a fixed `authority`:

```python
from vfs import AsyncVirtualFileSystem, Authority, Principal, SQLiteStorage
from vfs.mcp import serve

alice = Authority.of(Principal("alice"))

async with AsyncVirtualFileSystem(storage=SQLiteStorage(path="vfs.db", posture="none")) as fs:
    await serve(fs, transport="stdio", authority=alice, tools="cli")
```

When `authority` names a person directly (`Authority.of(Principal("alice"))`), `serve()` wraps it with the `service:mcp` actor automatically. To name a custom service actor on stdio, pass `Authority.on_behalf_of({Principal("alice")}, actor=Principal("my-client", kind="service"))`.

## Step 4: Use the `cli` Tool

The `cli` tool at `/mcp` accepts a closed JSON object with three properties (unknown keys and type coercions are rejected as `vfs.invalid`):

- `line` (`string`, required): one shell line to run in VFS's virtual shell. See the [Shell Reference](../reference/shell.md) for supported programs, syntax, and budgets.
- `cwd` (`string`, optional, default `"/"`): starting working directory for this call.
- `timeout_ms` (`integer`, optional, minimum `1`): wall-clock deadline in milliseconds for this call. The wire ceiling is `10_000` ms (10 seconds); a larger value is clipped to `min(timeout_ms, 10_000, host_deadline_ms)`, and omitting it uses `min(10_000, host_deadline_ms)`.

Every `cli` call starts with a fresh shell state (`cwd` defaults to `"/"`, no shell variables or functions persist between calls) and creates no server-side session.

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
| `{"line": "cat pixel.png", "cwd": "/notes"}` | `[binary /notes/pixel.png image/png 68B v1]\n` | Attached inline (`ImageContent`), or a `ResourceLink` when over the media byte budget. |
| `{"line": "cat pixel.png \| wc -c", "cwd": "/notes"}` | `68\n` | None (`cat` feeds a pipeline stage, not terminal stdout). |

## Step 5: Paging, Optimistic Concurrency, Resources, and Disconnects

- **Zero server sessions and client-carried `vid`:** `serve()` keeps no per-client session state across calls. Optimistic concurrency uses client-carried version identifiers (`if_vid`, `if_vids`, or `"absent"`) on mutating verbs such as `write` and `edit`, so requests can land on any worker process.
- **Listing page cap (`WIRE_LIST_ROWS`):** single-path `ls`, `tree`, and `glob` calls are capped at `WIRE_LIST_ROWS` (`32_768`) rows per page and advertise `limit.maximum` in their tool schema, returning a `next_after` cursor to resume.
- **Bounded resources (`RESOURCE_READ_BYTE_BUDGET`):** `resources/templates/list` advertises `vfs:///{+path}` and `resources/list` returns `[]`. `resources/read` enforces `RESOURCE_READ_BYTE_BUDGET` (`4_194_304` raw bytes) inside the storage query itself — never pulling oversized bodies into Python memory — and does not serve ranged or partial resource responses. Missing, hidden, and unauthorized paths all return the same `-32602` `"resource not found"` error so unauthorized callers cannot probe the tree.
- **Disconnect shielding:** if a client disconnects mid-request, read-only verbs are cancelled promptly, while admitted mutating verbs and `cli` calls are shielded to finish and drain cleanly on server shutdown without corrupting partial writes.
