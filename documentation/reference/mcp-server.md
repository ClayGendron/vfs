# The MCP Server

VFS serves files to any client that speaks the Model Context Protocol. The `vfs serve` command serves the folder it is run in, and `vfs.mcp.serve` serves any file system from Python. Every call a client makes runs as a caller the server can name, and that caller's access decides what the call may see and change.

```bash
cd handbook
vfs serve
```

```python
from vfs.mcp import serve

await serve(fs, transport="stdio")
```

Both come with `pip install vfs-py`. There is no extra to install.

## The Two Transports

A transport is how a client reaches the server. VFS serves two.

| Transport | How a client reaches it | Who the caller is |
|---|---|---|
| `stdio` | The client starts the server as a program and speaks to it over its standard input and output. | One caller, `local_mcp` unless the server is started with another. |
| `http` | The client sends each request to a URL. | The caller the request's token names, decided again for every request. |

Use `stdio` for one person's agent on that person's machine. Use `http` for a server many people share. Nothing else differs: the tools, the replies and the access rules are the same on both.

## The `vfs serve` Command

```text
vfs serve [--dir FOLDER] [--read-only] [--tools cli|verbs] [--as NAME]

vfs serve (--db DATABASE | APP) [--transport stdio|http]
          [--as NAME] [--anonymous] [--tools cli|verbs]
          [--host HOST] [--port PORT] [--public-url URL]
          [--issuer URL] [--audience NAME] [--jwks-url URL] [--public-key FILE]
          [--authorization-server URL] [--allow-host HOST] [--allow-origin ORIGIN]
```

The command serves one of three things.

| What | Written | Meaning |
|---|---|---|
| A folder | nothing, or `--dir FOLDER` | The folder the command is run in, or the one named. [Serving a Folder](#serving-a-folder) describes it. This is what the command does when it is given nothing else. |
| A database | `--db DATABASE` | A database the command opens and serves as it is. A file path is a SQLite database, and a URL such as `postgresql+asyncpg://…` is passed to `DatabaseStorage`. |
| A file system your code builds | `APP` | Written `module:name`. The name is an `AsyncVirtualFileSystem`, or a function that takes no arguments and returns one. Use this for mounts, an embedder or any other setup. |

| Option | Default | Meaning |
|---|---|---|
| `--dir FOLDER` | the current folder | The folder to serve, for a client that does not start the server in it. |
| `--read-only` | off | Serve the folder with no writing at all, whatever its config file says. |
| `--tools` | `cli` | Over stdio, which tool list is served. Over HTTP both are served, each at its own address. |
| `--as NAME` | `local_mcp` | Over stdio, the caller every call is made for. |
| `--transport` | `stdio` | The transport. |
| `--anonymous` | off | Over HTTP, admit a request that carries no token. See [Callers with No Name](#callers-with-no-name). |
| `--host` | `127.0.0.1` | The network address the HTTP server listens on. |
| `--port` | `8000` | The port the HTTP server listens on. |
| `--public-url` | none | The URL clients reach the HTTP server by, when that differs from the host and port, as it does behind a proxy. |
| `--issuer`, `--audience` | none | The issuer and the audience a token must carry. |
| `--jwks-url` | none | Where the issuer publishes its signing keys. |
| `--public-key` | none | A file holding one signing key as PEM, for an issuer that publishes no key set. |
| `--authorization-server` | the issuer | The server a client signs in at, named in the document a client reads to find it. |
| `--allow-host`, `--allow-origin` | none | A further `Host` or `Origin` header value the HTTP server accepts. Each may be given more than once. |

The command writes to standard error when it starts, naming what it serves, the transport, the tools, the caller and what everyone holds, and it writes its log there too. Over stdio, standard output carries the protocol and nothing else.

```text
vfs: indexing /home/ada/handbook
  ████████████████████  2,032 of 2,032 files  100%
vfs: indexed 2,032 files into .vfs/storage.db in 6.4s
vfs: serving the cli tool over stdio, as local_mcp; everyone holds read_write
```

A setting that cannot work is refused before the server listens or reads its input, with a message that names the setting. The command exits with status 2.

## Serving a Folder

Run with no database and no `APP`, the command serves a folder on the disk. The folder is `/` to a client, and nothing above it can be reached. A symbolic link that points out of the folder is not followed.

**The folder is kept in a database beside it.** The command makes a folder named `.vfs` inside the served folder. It holds `storage.db`, a SQLite database with a row for each file, and a `.gitignore` that keeps the database out of version control. The database is what makes a search fast and what holds the access rules. The files on the disk stay where they are.

**The disk and the database are kept in step, in both directions.**

| When | What happens |
|---|---|
| The first start | Every file is read into the database. |
| A later start | The database is checked against the folder. Files that are new, changed or deleted on the disk are brought in, and nothing else is read again. |
| A file changes on the disk while the server runs | The server watches the folder and brings the change in within moments. |
| A client writes, moves or deletes a file | The change is made in the database and on the disk. |

### Indexing Progress

Reading a folder into the database is called indexing, and the command reports it as it goes. It counts the files first, so the report can say how many are left.

In a terminal, the report is one line that is redrawn in place: a bar, the files done out of the total, the share as a percentage, and the files read each second.

```text
vfs: indexing /home/ada/handbook
  ████████████░░░░░░░░  1,240 of 2,032 files  61%  318 files/s
```

When the command was started by a client, its output is a log and not a terminal, so nothing is redrawn. It writes a plain line every few seconds instead.

```text
vfs: indexing /home/ada/handbook
vfs: indexing 1,240 of 2,032 files (61%)
vfs: indexed 2,032 files into .vfs/storage.db in 6.4s
```

A later start reports what it found, on one line, and shows the bar only when there is enough to bring in that it takes time.

```text
vfs: checked 2,032 files against .vfs/storage.db: 3 changed, 1 new, 0 deleted
```

**The server answers its first request when indexing is done.** A client gives a server it starts a limited time to become ready, and the first indexing of a large folder can take longer than that. So for a large folder, run `vfs serve` once in a terminal, watch it finish, and stop it. The client's own start then finds the database in place and is ready at once.

### What Is Read

The command reads every file under the folder except three kinds: the `.vfs` folder itself, a `.git` folder, and whatever a `.gitignore` file in the folder leaves out. The config file can leave out more. A file that is text is kept as text, and any other file is kept as bytes.

### The Caller of a Served Folder

A folder is served to one caller, `local_mcp`, a principal of kind `service` that holds no grant. So it holds exactly what everyone holds, which is the [posture](access-levels.md#who-holds-a-level) at each path, and the posture is what the config file sets.

### The Config File

`.vfs/config.toml` says what a served folder allows. It is optional. With no config file, everyone holds `read_write` at `/`.

```toml
[posture]
"/" = "read"
"/runbooks" = "read_write"
"/policies/private" = "none"

[files]
exclude = ["*.log", "build/"]
```

| Key | Meaning |
|---|---|
| `[posture]` | The access everyone holds at each path. A key is a path in the served folder and a value is one of the six [access levels](access-levels.md). A path left out takes the level of the nearest folder above it that is named. With no entry for `/`, the root is `read_write`. |
| `[files] exclude` | Further files to leave out of the database, in the patterns a `.gitignore` file uses. |

**A change to the config file takes effect on a running server.** The server watches the file, and a saved change applies to the next call. A file that does not parse, or names a level that does not exist, changes nothing: the server keeps the settings it had and logs the error.

The posture in the config file is the whole posture of a served folder. Each time the file changes, the server sets the postures it lists and removes any it no longer lists.

`--read-only` is stronger than any posture. It serves the folder with every verb that changes something turned off, so no entry in the config file can open a path to writing.

## `serve`

```python
async def serve(
    fs: AsyncVirtualFileSystem,
    *,
    transport: Literal["stdio", "http"],
    authority: Authority | None = None,
    token_verifier: TokenVerifier | None = None,
    allow_anonymous: bool = False,
    tools: Literal["cli", "verbs"] | Collection[str] | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    public_url: str | None = None,
    authorization_servers: Collection[str] = (),
    allowed_hosts: Collection[str] = (),
    allowed_origins: Collection[str] = (),
) -> None
```

`serve` runs until its transport closes, then releases what it opened. It does not close `fs`, which stays with the code that made it. It serves the file system it is given and reads no folder: serving a folder from the disk, with its database and its config file, is what the command adds.

| Argument | Meaning |
|---|---|
| `fs` | The file system to serve. |
| `transport` | `"stdio"` or `"http"`. |
| `authority` | Over stdio, the caller. Left out, it is `local_mcp`. It is refused over HTTP, where each request names its own caller. |
| `token_verifier` | Over HTTP, what proves a request's token. It is refused over stdio, which carries no token. |
| `allow_anonymous` | Over HTTP, admit a request that carries no token. |
| `tools` | The tools served. `"cli"` is the `cli` tool alone, `"verbs"` is every verb the file system offers, and a collection names tools one by one. Left out, stdio serves `"cli"` and HTTP serves both lists at their two addresses. |
| `host`, `port` | Where the HTTP server listens. |
| `public_url` | The URL clients reach the HTTP server by. Left out, it is `http://` followed by the host and port. |
| `authorization_servers` | The servers a client signs in at. Each is a URL. |
| `allowed_hosts`, `allowed_origins` | Further `Host` and `Origin` header values the HTTP server accepts. |

`serve` raises `ValueError`, naming the argument, before it listens or reads its input when the arguments cannot work together. These are the cases.

- HTTP with neither `token_verifier` nor `allow_anonymous=True`.
- An `authority` that is the system actor, or a file system whose `default_authority` is the system actor.
- A `tools` string other than `"cli"` and `"verbs"`. One tool is written `{"read"}`.

## The Caller of a Request

Every call a client makes runs under an [authority](python-api/authority.md), and the server builds it before the call reaches the file system. The authority has subjects, the people the call is made for, and an actor, the program making it. The subjects' access decides what the call may do. The actor is recorded and holds no access of its own.

**A call over MCP is always made on behalf of its subjects.** A person does not type an MCP call. An agent or a client makes it for them, so the server never builds an authority that says the person acted alone.

Over stdio, the caller is `local_mcp` unless the server was started with another. `local_mcp` is a principal of kind `service` that stands for the server itself, working for whoever started it. With `--as ada`, or an `authority` argument, the subjects are the ones named and the actor is `local_mcp`. An authority built with `Authority.on_behalf_of` keeps the actor it names.

Over HTTP, the caller comes from the request's token. The verifier proves the token, and the server reads these claims from what it proved.

| Claim | Becomes |
|---|---|
| `sub` | The one subject, kept exactly as signed. It is the name a grant names. |
| `scope` | The subject's scopes. |
| `act`, `client_id`, `azp` | The actor. The first of these the token carries is used: the `sub` inside `act`, then `client_id`, then `azp`. With none of them the actor is `service:mcp`. |

Groups are never read from a token. A person's groups are the memberships the file system itself holds, set with `add_member`.

An actor named by `client_id` or `azp` is of kind `service`. A value that cannot be a principal's name, such as one longer than 255 characters, is passed over, and the actor is `service:mcp`. A client chooses its own id, so an actor is a label for the record and never a name a grant can give access to.

### The Token Verifier

A token verifier is any object with one method.

```python
async def verify_token(self, token: str) -> Mapping[str, object] | ResultError
```

It returns the claims the token proves, or one `vfs.unauthenticated` error for every kind of failed proof. `PyJWTVerifier` is the verifier VFS ships.

```python
from vfs.mcp import PyJWTVerifier

verifier = PyJWTVerifier(
    issuer="https://login.example.com/",
    audience="https://files.example.com/mcp",
    jwks_url="https://login.example.com/.well-known/jwks.json",
)
```

| Argument | Meaning |
|---|---|
| `issuer` | The one issuer whose tokens are accepted, compared as an exact string. |
| `audience` | The audience a token must carry. A collection accepts a token that carries any one of them. |
| `jwks_url` | Where the issuer publishes its key set. The keys are fetched off the event loop, kept for five minutes, and fetched again when a token names a key the verifier has not seen, at most once in 30 seconds. |
| `jwks` | The key set itself, as the issuer publishes it, for a host that fetches it another way. |
| `public_key` | One RSA public key as PEM. |
| `leeway` | The seconds of clock difference allowed when a token's times are checked. The default is 60. |

Exactly one of `jwks_url`, `jwks` and `public_key` is given. A token is signed with RS256 by a key of at least 2048 bits, and must carry `iss`, `exp` and `aud`. A token longer than 16 KiB is refused unread. No failure says which check failed, and no token is ever logged.

**The audience is the address the token is for.** A token for the `cli` tool carries the audience `<public URL>/mcp`, and a token for the verb tools carries `<public URL>/mcp/verbs`. A token your issuer made for another service is not accepted, and the server never passes a caller's token on to anything else.

### Callers with No Name

A caller with no name is the anonymous caller. It holds exactly what everyone holds, which is the [posture](access-levels.md#who-holds-a-level) at each path, and nothing a grant gives.

Over stdio there is no such caller, because a stdio server always has a name for its caller. Over HTTP, **the server admits the anonymous caller only when it is told to**, with `allow_anonymous=True` or `--anonymous`. A request that carries no `Authorization` header is then anonymous. A request that carries a token the verifier rejects is refused with or without it. A failed proof is never treated as no proof.

No other rule applies to an anonymous caller. The server does not inspect the file system before it starts, and it does not refuse to serve one that is open. What an anonymous caller may do is what the posture says, as it is for every caller. **A new file system gives everyone `read_write`**, so an anonymous caller of a new file system can change and delete every file. Set the posture before you admit callers with no name over a network.

```python
await fs.set_posture("/", "read", authority=Authority.system())
```

The server logs who it admits each time it starts, and it logs a warning when it admits anonymous callers on an address that is not the machine's own.

## The Two Tool Lists

A server has two lists of tools, each fixed.

| List | Tools | Over HTTP | For |
|---|---|---|---|
| `cli` | `cli` alone | `/mcp` | An agent. One tool runs every command the agent already knows. |
| `verbs` | One tool for each verb, and never `cli` | `/mcp/verbs` | A program that calls verbs directly and has no use for a shell. |

Over HTTP one server answers both addresses, under the same verifier and the same access rules. Over stdio a server answers one list, chosen by `tools`.

The server lists the same tools to every caller. It does not hide a tool from a caller who may not use it. Access is decided for each path when a call is made, and a call the caller may not make is refused then.

The server offers tools and nothing else. It lists no resources and no prompts, and it sends no notifications.

## The `cli` Tool

`cli` runs one line of bash inside the file system and replies with what the line printed. It is the call [The Shell](shell.md) describes, and that page lists the language, the commands and the budgets.

| Argument | Type | Meaning |
|---|---|---|
| `command` | string, required | The line to run. |
| `cwd` | string | The directory the line starts in. The default is `/`. |
| `timeout_ms` | integer | The line's deadline in milliseconds. The default and the largest value are the file system's own deadline for a line, 30,000 unless its host set another. A larger value is refused. |

Each call is a new shell. A variable, a function or a `cd` in one call is gone in the next, and only files last from call to call. An agent that wants to work in a directory passes `cwd` each time.

The tool's description tells a model the same things in under 2,048 characters: what the tool is, which commands exist, that there is no network and no interpreter of another language, that each call is a new shell, and how a reply ends.

The tool carries these hints for a client: it is not read-only, it may destroy, it is not idempotent, and it reaches nothing outside the file system.

### The Reply to a Line

The reply holds one block of text. It is the line's standard output, then its standard error, then anything VFS refused inside the line.

```text
$ grep -c Kerberos /policies/mfa.md
0
[exit code: 1]
```

| Part of the reply | Rule |
|---|---|
| The exit code | A line that did not exit 0 ends its text with `[exit code: N]` on a line of its own. [Exit Statuses](shell.md#exit-statuses) lists the codes. |
| No output | A line that exits 0 and prints nothing replies `(no output)`, so a reply is never empty. |
| `isError` | False when the line ran to its end as written, whatever its exit code. True when it did not parse, held a refused word, ran out of time or was ended by a budget. |
| Length | At most 32,768 characters. A longer output is cut, and one marker line says how many characters and rows were removed and tells the model to narrow the command or send its output to a file. |
| What the cut keeps | The cut is taken from standard output first, so what the line printed to standard error is the last thing to go. |

The reply carries text alone, with no structured copy of it beside the text, because some clients show a model the structured copy in place of the text.

A line's output that is not text, such as an image, is not sent. The reply names the path and the size, and the model reads the file another way.

## The Verb Tools

The `verbs` list holds one tool for each verb of the file system that an agent may call: `read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`, `write`, `edit`, `mkdir`, `move`, `copy`, `delete`, `restore`, `chmod`, `mkedge`, `rmedge` and `exec`. A verb the file system does not offer, such as `search` with no embedder, is not listed.

Each tool has its verb's name and takes its verb's arguments, as [Operations](python-api/operations.md) lists them, less the ones only a host may pass: `authority` is the request's caller and cannot be sent. The reply's text is the text the verb's answer prints, cut to the same 32,768 characters, and `isError` is true when the answer failed.

The read verbs are marked read-only, so a client may run them without asking and may run several at once.

No tool changes access or mounts. `grant`, `revoke`, `set_posture`, `add_member`, `add_mount` and `destroy` are a host's calls and are never served.

## Errors

A call can fail in three places, and a client sees each differently.

| What failed | What the client gets |
|---|---|
| The request never reached a tool: no credentials, a bad `Host`, a body too large | An HTTP status, listed in the next section. |
| The request named a tool the address does not list, or was not a valid MCP request | A protocol error. A model does not see it. |
| The tool was called with a wrong argument, or the file system refused the call | A normal reply with `isError` true and text a model can act on. |

A wrong argument is answered in words, such as `cli: unknown argument "line"; the arguments are command, cwd and timeout_ms`. Nothing the server raises inside reaches a client as its own text.

A refusal says which caller it met. An anonymous caller is told "Unauthenticated", where a named caller is told "Permission denied" or "Not found". A named caller who cannot see a file is told it does not exist, as [Access Levels](access-levels.md#errors) describes.

## What the HTTP Server Answers

| Status | When |
|---|---|
| 200 | The request was answered. A tool's own failure is a 200 whose reply has `isError` true. |
| 400 | The token was proved, and the identity it names cannot be a caller: its subject is a reserved name such as `system`, or is not a name at all. |
| 401 | The request carried no credentials and anonymous callers are not admitted, or it carried a token that was not proved. |
| 403 | The `Origin` header names a site the server does not accept. |
| 405 | The method was not POST. |
| 413 | The body was larger than 4 MiB. |
| 421 | The `Host` header names a host the server does not accept. |

A 401 carries a `WWW-Authenticate: Bearer` header. When the server knows where a client signs in, the header also names a document, served at `/.well-known/oauth-protected-resource/mcp`, that lists the authorization servers. A client that can sign in by itself follows it. A client set up with a fixed token does not need it.

The server accepts a `Host` or an `Origin` that is its own: the host and port it listens on when that is the machine's own address, the host of `public_url`, and each value in `allowed_hosts` and `allowed_origins`. A request with no `Origin` header, which is every request that does not come from a web page, is accepted. This check is what stops a web page in a person's browser from reaching a server on that person's machine.

## Protocol Revisions and Sessions

The server speaks five revisions of the protocol: `2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25` and `2026-07-28`. A client names the one it speaks, and the server answers in it.

**The server keeps no session.** It issues no session id, and no request depends on the one before it. Each request is judged alone, under the caller its own credentials name. So any number of server processes can stand behind one address, and a restart loses nothing.

Three things follow from having no session.

- **A reply is complete.** The server answers each request with one JSON body and holds no stream open.
- **A dropped connection does not stop a call over HTTP.** A line that has started runs to its end or to its deadline, and its writes are kept. The deadline is what stops a call. Over stdio, a client's cancel stops a line between its commands, and a write that has begun is finished first.
- **The server sends nothing a client did not ask for.** The list of tools does not change while a server runs.

## Limits

| Limit | Value |
|---|---|
| Text of one reply | 32,768 characters |
| A line's deadline | 30 seconds, or what the host set |
| A request's body | 4 MiB |
| A token | 16 KiB |
| A caller's name | 255 characters |

A client has limits of its own, and some are shorter than these. A client that waits less than 30 seconds for a tool gives up on a slow line before the server does, so raise that client's timeout or pass a smaller `timeout_ms`.

## The Log

The server logs to the `vfs.mcp` logger. It writes one record when it starts, naming the transport, the addresses, the tools and who is admitted, and one record for each tool call.

| Field | Meaning |
|---|---|
| `subjects` | The people the call was made for. |
| `actor` | The program that made it, as the server named it. |
| `client` | The name and version the client reports for itself, where its revision sends them. Nothing proves it. |
| `tool` | The tool called. |
| `outcome` | `ok`, or the kind of the error, such as `vfs.permission_denied`. |

A record holds no argument, no path, no file content and no token. A write is also recorded in the file system itself, on the version it made.

## What the Server Leaves to Others

The server proves a token and applies access. It is not an authorization server: it issues no token, registers no client and shows no sign-in page. It applies no rate limit and no quota. It serves plain HTTP, so the encryption a public address needs is the work of a proxy in front of it. Where a deployment needs these, a gateway or the identity provider supplies them, and hands the server a token to prove.
