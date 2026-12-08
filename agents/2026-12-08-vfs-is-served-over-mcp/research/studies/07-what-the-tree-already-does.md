# 07: What the tree already does, and a spike of `serve`

Asked: what the vfs kernel already gives a server, and whether `serve` as ruled can be built on the Python SDK 2.3.0. Done: four probes of the kernel and a throwaway server on the SDK's low-level `Server`, with both transports, two addresses and a caller named per request, driven by raw HTTP requests and by the SDK's own client. Run on 2026-12-08 on `dev` at `c6a16bb4` (vfs 0.0.22), Python 3.13, `mcp` 2.3.0 and `mcp-types` 2.3.0, on in-memory SQLite. Every script and its output is in [the spike folder](../../spike/). Each claim carries its label: EXECUTED here, READ at the cited place, or INFERRED.

## The answer

`serve` as ruled can be built on the SDK in a few hundred lines. One process answered two tool lists at two addresses, with no session, in plain JSON, and four callers at once were each judged under their own rights. The kernel already does the hard part: an anonymous caller, a named caller and an agent acting for a person are judged by the same rows, and the reply projection that is on `dev` turns a line into one text block with its exit status. Six things did not come for free, and each is work for the spec: the SDK's own authorization path cannot tell a missing credential from a rejected one, its check against a hostile web page is off when the app is assembled by hand, a GET holds a stream open, a handler that raises becomes a protocol error, a stated posture cannot be told from the default one, and a line stopped by its budget prints a hint about the wrong budget.

## 1. What the kernel gives each kind of caller

EXECUTED, `probe_kernel.py`, output in `probe_kernel.out`.

| State of the tree | Anonymous caller | Named caller, no grant | Agent for a person (`on_behalf_of`) |
|---|---|---|---|
| Fresh file system, no posture set | reads, writes, deletes | reads, writes | reads, writes |
| Posture `read` at `/` | reads and lists; a write is `vfs.unauthenticated` | reads and lists; a write is `vfs.permission_denied` | the same as the named caller |
| Posture `none` at `/` | every call is `vfs.unauthenticated` | a read is `vfs.not_found`; `ls` succeeds and shows nothing | the same as the named caller |
| Posture `none`, the person granted `contribute` | `vfs.unauthenticated` | `vfs.not_found` | reads |

Three facts follow.

- **The anonymous caller is an ordinary caller.** It holds exactly what the posture gives everyone, and the kernel needs no rule of its own for a server. A fresh file system holds one row, everyone at `/` at `read_write` (EXECUTED), so on a fresh file system the anonymous caller can delete.
- **A refusal already says which caller it met.** The anonymous caller is told `vfs.unauthenticated` where a named caller is told `vfs.permission_denied` or `vfs.not_found`. A server needs no mapping of its own to tell a model "sign in" from "not yours".
- **An agent acting for a person holds the person's rights.** `Authority.on_behalf_of({bob}, actor=service:mcp)` read exactly what `bob` was granted. The actor adds nothing and removes nothing.

A line run as a caller who cannot see a file ends as bash would: `cat /pub/a.md | wc -c` printed `0`, exited 0 and the call succeeded, with the refusal kept as a warning (EXECUTED).

## 2. A stated posture cannot be told from the default

EXECUTED, `probe_posture.py`, output in `probe_posture.out`. A fresh file system and one whose host called `set_posture("/", "read_write")` hold the same row: everyone, `/`, `read_write`, granted by `system`. A mount added with no posture beneath a root at `none` starts at `read_write`, and the anonymous caller wrote into it.

So a rule of the form "refuse to admit anonymous callers until the host has stated a posture" (study 06, recommendation 4) cannot be built on what is stored today. It needs either a mark on the row that says who chose it, or an argument of `serve` in which the host states the choice, or a different default for a fresh mount.

## 3. The spike: what worked

EXECUTED, `serve_spike.py` driven by `probe_http.py` and `probe_stdio.py`.

- **Two addresses in one process.** Two low-level `Server` objects, each with a `StreamableHTTPSessionManager(stateless=True, json_response=True)`, mounted as two routes of one Starlette app, with both managers entered in one lifespan. `/mcp` listed `cli`; `/mcp/verbs` listed `read` and `ls`.
- **No session.** No `Mcp-Session-Id` header was sent on any reply. A `tools/list` and a `tools/call` each succeeded as a single POST with no `initialize` before it, with and without an `MCP-Protocol-Version` header.
- **A caller per request.** One ASGI wrapper in front of each route read the `Authorization` header, called vfs's own `PyJWTVerifier`, built the authority and put it on the request's ASGI scope. The handler read it back from `ctx.request.scope`. No context variable and no global was used. Four calls run at once, for three people on two addresses, each ran as its own caller: `alice` read two files, `bob` read the one file granted to him and was told the other does not exist, `carol` was told the directory does not exist.
- **The actor, as ruled.** A token with an `act` claim ran with that actor; a token with a `client_id` and no `act` ran with the client id as actor; a token with neither ran with `service:mcp`. In every case the subject was the token's `sub`. This took a dozen lines over `authority_from_token`, which today makes the subject its own actor when there is no `act` claim (READ `src/vfs/authority.py:324`).
- **The refusals.** No header, a malformed header, a token signed by another key and an expired token each got 401 with a `WWW-Authenticate: Bearer resource_metadata="..."` challenge and no call to a handler. A verified token whose subject is the reserved name `system` got 400. With `allow_anonymous=True`, a request with no header ran as the anonymous caller, and a request with a rejected token still got 401.
- **The reply.** `to_call_tool_result` on `dev` needed nothing added. A `grep -c` with no match replied `0` and `[exit status: 1]` with `isError` false; a syntax error replied with `isError` true and `[exit status: 2]`; 20,000 lines replied with 32,765 characters ending in one marker that counts what was cut.
- **stdio.** `stdio_server()` and `server.run(...)` served the `cli` list to the SDK's own client started as a child process. The SDK points the process's standard output at standard error while it serves, so a stray `print` in vfs or in a host's code cannot corrupt the stream (READ `mcp/server/stdio.py:162-169`).

The SDK's client negotiated revision `2025-11-25` on both transports (EXECUTED). The first line of a process took 1.2 seconds and each later line under 0.05 seconds on this machine; the first pays for starting the shell's WebAssembly runtime (EXECUTED, a clock reading on a 4-core container, reported as a fact and not as a budget).

## 4. The spike: what did not come for free

| # | Found | Evidence | What the spec owes |
|---|---|---|---|
| 1 | The SDK's own bearer path returns "not authenticated" for a missing header and for a rejected token alike, and its `RequireAuthMiddleware` then refuses both. With that middleware left off, to admit anonymous callers, a rejected token would run as anonymous. | READ `mcp/server/auth/middleware/bearer_auth.py`: `authenticate` returns `None` in both cases. EXECUTED: the spike's own wrapper kept "bad token + anonymous allowed" at 401. | vfs writes its own small ASGI wrapper and does not use the SDK's authentication middleware. The SDK's `AccessToken` type is then not needed either. |
| 2 | The check on `Host` and `Origin` is off when a session manager is built by hand. | EXECUTED, `probe_origin.py`: with no settings, `Origin: http://evil.example` and `Host: evil.example` both got 200. With `TransportSecuritySettings` for loopback they got 403 and 421. READ: the SDK turns the settings on only inside `Server.streamable_http_app` and only for a loopback host. | `serve` passes the settings itself, for every host, and needs an argument for the hosts and origins a deployment behind a proxy is reached by. |
| 3 | A GET to the endpoint returns 200 and holds an event stream open with nothing on it. | EXECUTED: no body within 2 seconds. | `serve` answers GET and DELETE with 405, as the newest revision says it should (study 01, section 4). |
| 4 | A handler that raises becomes a JSON-RPC error. A call with `command` in place of `line` reached the client as a protocol error with the text `'line'`, and a traceback in the server's log. | EXECUTED, `probe_stdio.out`, last line. | `serve` validates a tool's arguments itself and answers a bad argument with `isError` true and words a model can act on, as the specification asks from 2025-11-25 (study 01, section 5). Nothing a handler raises may reach the wire as its exception text. |
| 5 | Nothing a client says about itself reached the handler in stateless HTTP. | EXECUTED: the record of each call shows no client information and no request metadata. | The action log's column for a client's reported name (ruling 72) has no source on the older revisions over stateless HTTP. Study 02 says where the newest revision carries it. |
| 6 | The protected resource metadata document is the host's to describe. The spike served a hand-written one at `/.well-known/oauth-protected-resource/mcp`. | EXECUTED. | `serve` needs the public URL of the server and the issuer's URL as arguments, or it cannot write the document or the challenge (study 01, section 7). |

## 5. Found in the kernel while spiking

Each is outside `serve` and is listed so that it gets a home.

- **A line stopped by its fuel budget prints a hint about a different budget.** `while true; do :; done` ended after 7.1 seconds with `Budget exhausted: Budget("fuel", 20000000000) — Raise the hop budget or shorten the mount chain; a retry will exhaust it again.` and `[exit status: 137]` (EXECUTED). The hint is the one for a chain of mounts. A model that reads it is told to do something that cannot help. The reply's text also begins with an empty line.
- **A refusal inside a line is printed twice.** `cat /nope` replied with the shell's own `cat: /nope: No such file or directory`, then `WARNING /nope: Not found — Check the path with ls or glob, or create the entry first. (retry: never)`, then `[exit status: 1]` (EXECUTED). Over MCP both reach the model, and the second repeats the first in more words.
- **A named caller with no rights lists an empty tree and is told nothing.** Under posture `none`, `ls /pub` as `alice` succeeded with no rows, where the anonymous caller was told `vfs.unauthenticated` (EXECUTED). That is the hidden-row rule working as designed; it is listed because a model on a token with no grants will see an empty file system and no reason.
- **`authority_from_token` builds `Authority.of` semantics.** With no `act` claim the subject is its own actor (READ `src/vfs/authority.py:324`), which ruling 35 says `serve` never does. The door stays as it is for a host's own code; `serve` needs a second door, or an argument on this one, that always names an actor.

## What this means for vfs

1. **Build on the low-level `Server` and write the HTTP front by hand.** Two `Server` objects, two stateless session managers, one Starlette app, one wrapper that names the caller. Do not use `Server.streamable_http_app`, the SDK's authentication middleware or its `AccessToken` (section 3, and rows 1 and 2 of section 4).
2. **Carry the caller on the ASGI scope.** It is the one place both the wrapper and the handler can reach with no global and no context variable, and it was correct under concurrency (section 3).
3. **Give `serve` four arguments the ruled signature lacks,** or decide against each: the server's public URL and the issuer's URL, for the metadata document and the challenge (row 6); the hosts and origins it may be reached by (row 2); and, if recommendation 4 of study 06 is taken, the host's stated choice about anonymous callers (section 2).
4. **Validate arguments before the kernel is called, and never let an exception's text reach the wire** (row 4).
5. **Answer 405 to GET and DELETE** (row 3).
6. **Add a door, beside `authority_from_token`, that names the actor as ruled** (section 5).
7. **Give the three kernel findings of section 5 a home before the shell is served to a model.** The fuel hint is wrong, and a model acts on hints.

## Not read or not checked

- Cancellation and disconnect: whether an admitted write finishes when the client goes away was not run. Study 02 reads the SDK's side.
- The newest revision, 2026-07-28: the SDK's client negotiated 2025-11-25, and no request in the newer shape was sent by hand.
- Postgres: every probe ran on in-memory SQLite. Nothing in `serve` touches the engine, and the verbs' behaviour on Postgres is held by the suite, which was not run here.
- A real MCP client: no client other than the SDK's own was pointed at the spike.
- The `timeout_ms` argument and the line's deadline: the spike passes no limit to `fs.cli`.
- The size of a reply in a client's own units. 32,765 characters is the text budget; study 05 says what each client accepts.

## One line

The kernel already judges an anonymous caller, a named caller and an agent for a person by the same rows, and a few hundred lines on the SDK's low-level server serve both transports and both addresses with no session; the spec owes its own HTTP front, four arguments, argument validation, and a decision on the open default that no stored row can settle.
