# `serve` answers MCP over stdio and over HTTP, and every call runs as its own caller

A draft, written on 2026-12-08. It is not reviewed, and nothing is built. It was checked against `dev` at `c6a16bb4`. It is spec 1 of [the plan](plan.md), which splits spec 1 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md): `vfs.mcp.serve(fs, transport=...)` answers the Model Context Protocol (MCP) over stdio and over HTTP, offers the `cli` tool at `/mcp`, and runs every call as a named caller or, with `allow_anonymous=True`, as the anonymous caller. It is converted from two earlier drafts, [serve answers each request under its own authority](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md) and [the `cli` tool runs one shell line per call at the wire](../2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/spec.md), and it rests on [the research memo](research/2026-12-08-serve-is-buildable-as-ruled-on-the-sdks-low-level-server-and-the-evidence-changes-fifteen-points-of-the-draft.md), on the probes of [experiment 07](research/studies/experiments/07-serve-front/), and on the wire adapter built on `dev` (`src/vfs/mcp/adapter.py:69`). Specs 2 and 3 of the plan were read after they were written and again after each was brought to this one. The seam spec 2 builds to is decision 16, where spec 2 stands is recorded after decision 20, and where spec 3 stands on the audience is recorded after decision 14. It was amended on 2026-12-08 to answer [its spec review](reviews/2026-12-08-spec-1-spec-review.md), whose Disposition names each change.

## The outcome wanted

A host writes `await serve(fs, transport="stdio")` or `await serve(fs, transport="http", token_verifier=verifier)` and a client that speaks MCP reaches the file system. What is seen:

- Over stdio the SDK's own client lists one tool, `cli`, calls it with `{"command": "ls /"}`, and reads the listing. The call ran as `local_mcp`, or as the authority the host passed.
- Over HTTP the same client, sending `Authorization: Bearer <token>`, gets the same reply at `/mcp`. The call ran as the subject the token proves. Two clients with two tokens on one server each see their own files and never the other's.
- A request with no token is answered 401 before a byte of its body is read. A request with a token that fails its proof is answered 401, with or without `allow_anonymous`, and so is a request whose token was made for the other address.
- A setting that cannot work raises `ValueError` naming the argument, before a socket is opened or a byte of input is read.
- Each tool call leaves one log record that names the subjects, the actor, the client, the tool and the outcome, and holds no argument. A call that a cancel ends leaves one too.
- A signal, the end of input, or a cancel of the awaiting task stops the server, and the host's `finally: await fs.close()` runs.

The target behaviour is [The MCP Server](../../documentation/reference/mcp-server.md) from the heading "`serve`" to the end, [Serve Many People over HTTP](../../documentation/how-to/serve-many-people-over-http.md), and [How VFS Is Served over MCP](../../documentation/explanation/how-vfs-is-served-over-mcp.md). Each sentence there is a decision with a test below, or is named under "What the docs must say".

## Builds on

- **The wire adapter, built on `dev`.** `to_call_tool_result(answer, *, revision, projection=None, budget=RENDER_CHARACTER_BUDGET)` (`src/vfs/mcp/adapter.py:69-75`). Decisions 30 to 32 change it, and spec 2 changes it after them. The next entry says which lines are whose.
- **Two specs change `src/vfs/mcp/adapter.py`, and this one lands first.** The line numbers are today's. This spec makes four changes. The import guard becomes `import mcp_types` (`:34-38`, decision 2). `_STATUS_LINE` takes its new words and `_NO_OUTPUT` is declared under it (`:59-60`, decisions 30 and 31). The signature gains `structured: bool = True` (`:69-75`), and the local name that holds the revision's answer (`:89`) becomes `carries`, so that the keyword can be named `structured` (decision 32). The `Run` branch (`:94-99`) builds its payload when `structured and carries`, and writes `(no output)` for an empty text. This spec leaves three parts as built: the branch for an answer that is not a `Run` (`:91-93`), `_shown_payload` (`:137-145`) and `_reply` (`:148-151`). Spec 2 then makes four changes, by its decisions 16 and 22. It declares `PAYLOAD_BYTE_BUDGET` and `REPLY_ROWS` beside `PAYLOAD_ERROR_BUDGET` (`:49-50`). It adds one keyword to the signature, `pageable: bool = False`, after this spec's `structured`. It rewrites the branch at `:91-93` so that it builds a page and a structure. It adds the helper `_page` under `_shown_payload`. One rule joins the two sets of changes: spec 2's branch builds a structure under the same test, `structured and carries`, so `structured=False` gives text alone for every answer. In `tests/mcp/test_adapter.py` this spec lands first. It gives the five nodes that hold `[exit status: N]` the new words, changes the node at `:151`, renames the node at `:253`, deletes the node at `:416`, and adds three nodes (Tests). Spec 2 then adds its nine nodes, edits none of this spec's, and edits one node built on `dev`, `test_an_answer_of_rows_is_its_budgeted_text_and_its_verdict` (`:302-310`), which this spec leaves as it is (spec 2's Tests).
- **The shell host, built on `dev`.** `fs.cli(line, *, cwd="/", stdin=b"", limits=None, authority=None)` (`src/vfs/base.py:1913-1931`) and `run_cli` (`src/vfs/shell/host.py:292-319`). Decision 27 adds one budget to it.
- **The kernel's doors, built on `dev`.** `Authority.of`, `Authority.on_behalf_of`, `Authority.anonymous` (`src/vfs/authority.py:212-248`) and `authority_from_token` (`src/vfs/authority.py:286`).
- **The storage cancellation contract, built on `dev`.** "A cancelled write has changed nothing or has landed whole" ([Cancellation](../../documentation/maintainers/cancellation.md)). Decision 36 rests on it.
- **Spec 3, [the token verifier](spec-3-the-token-verifier-takes-a-key-set-by-url-and-a-leeway.md), a unit of this plan, written as a draft.** This spec calls two things spec 3 owns, `await verifier.verify_token(token)` and `authority_from_token(claims, default_actor=MCP_ACTOR)`, and decides nothing inside either. What is relied on, by spec 3's decision numbers:
  - **24, the protocol.** A verifier is any object with `async verify_token(self, token: str) -> Mapping[str, object] | ResultError` (`src/vfs/mcp/auth.py:80-83`, unchanged). It has no method to warm, refresh or close it, so `serve` calls nothing else on it.
  - **2 to 8, the shipped verifier's arguments.** `PyJWTVerifier(*, issuer, audience, jwks_url=None, jwks=None, public_key=None, leeway=DEFAULT_LEEWAY_SECONDS)` (2), with exactly one of the three key sources (3), an `audience` that is one string or a collection (4), a leeway of 60 seconds (5), and a `jwks_url` that is `https`, or `http` on a loopback host alone (8). The constructor reaches no network (2). `serve` builds no verifier and reads no argument of one: the host builds it and passes it as `token_verifier`.
  - **4, the audience.** A token is admitted when its `aud` holds any one configured audience, and the claims returned carry `aud` as the token had it. The verifier holds no token to an address. Decision 14 says what this spec does with that.
  - **9 and 18, the proof.** A proof returns the proven claims, or one `classified(ErrorKind.unauthenticated)` that is the same for every way a token fails, with no detail. `verify_token` raises nothing but the cancellation of its own caller. The reason word goes to the `vfs.mcp.auth` logger at DEBUG and to no client.
  - **12 to 16, the wait.** With `jwks_url` a proof may wait on a fetch of the key set. The fetch runs in a worker thread (12). A token whose key is in the kept set never waits, and the tokens that need a fetch share one (15). A wait ends within `KEY_SET_FETCH_DEADLINE_SECONDS`, 10 seconds (1, 13 and 18), and a fetch starts no sooner than 30 seconds after the last one started (14). A fetched set is kept for `KEY_SET_LIFETIME_SECONDS`, 300, and is due for a refresh from `KEY_SET_REFRESH_SECONDS`, 240, both counted from the start of the fetch that brought it; nothing fetches on a timer, so a server that receives no token for five minutes keeps no set, and its next token waits for a fetch (14). Decision 12 costs that wait.
  - **19 to 23, the caller.** `authority_from_token(claims, *, default_actor=None) -> Authority | ResultError` (19). The subject is read as signed, and a `sub`, `kind` or `scope` that cannot be read is `vfs.invalid` with the detail `invalid token identity` (20). With `default_actor` given, the actor is the first usable of `act`, `client_id` and `azp`, else `default_actor`, and no actor claim refuses a token (21). `MCP_ACTOR: Final = Principal("service:mcp", kind="service")` is declared in `src/vfs/mcp/auth.py` and exported from `vfs.mcp` (22). No other claim is read (23).
- **Spec 2, [the verb tools](spec-2-the-verbs-are-served-as-tools-at-a-second-address.md), a unit of this plan, written as a draft.** It builds to the seam, which decision 16 states whole, as signatures. Its decision 20 says the seam is this spec's decision 16, and that spec 2 supplies one builder to it and decides nothing of its shape. The paragraph "Where spec 2 stands", after decision 20, names each point by spec 2's decision numbers.
- **Build order.** Spec 3, then this spec, then spec 2, as spec 3's "Builds on" also states. This spec lands with the `verbs` list empty (decision 18), so `/mcp/verbs` is not routed until spec 2 lands. Spec 3 rewrites `src/vfs/mcp/auth.py` and leaves its import guard as built (its "Left as it is"); this spec then removes the guard and changes nothing else in that file.
- **[Shell runtime termination](../2026-11-22-shell-runtime-termination/spec.md), specified and built in part.** Its rule that a verb's wait is bounded by the line's deadline is not built. Decision 35 says what holds without it.

## Terms

- **Gate.** The code of vfs that stands in front of the SDK on an HTTP route. It answers a request it refuses and hands on a request it admits, with the caller attached.
- **Era.** One of the two shapes the protocol has had. The handshake era is revisions 2024-11-05, 2025-03-26, 2025-06-18 and 2025-11-25, where a client first sends `initialize`. The modern era is 2026-07-28, where each request carries its revision and stands alone (`.venv/lib/python3.13/site-packages/mcp_types/version.py:24-44`, read in the project environment at mcp-types 2.3.0).
- **Tool list.** A fixed set of tools served at one address. There are two, `cli` and `verbs`.
- **Proof.** One call of the verifier's `verify_token`.
- **The SDK.** The `mcp` distribution, version 2.3.0 in the project environment, and its low-level `Server` class.

## What the code does today

- `vfs.mcp` holds a verifier and an adapter and nothing that serves. It exports `PyJWTVerifier` and `TokenVerifier` alone (`src/vfs/mcp/__init__.py:20-22`), and its docstring says the package needs the `vfs-py[mcp]` extra (`src/vfs/mcp/__init__.py:3`).
- Both modules guard their import and name the extra when the library is missing (`src/vfs/mcp/adapter.py:34-38`, `src/vfs/mcp/auth.py:34-41`).
- The extra holds `pyjwt[crypto]` and `mcp-types` (`pyproject.toml:66`), and `all` names it (`pyproject.toml:67`). The core install holds seven distributions (`pyproject.toml:34-42`). `mcp`, `starlette` and `uvicorn` are installed in the project environment, and no line of `pyproject.toml` names any of them.
- A `Run` that did not exit 0 ends its text `[exit status: N]` (`src/vfs/mcp/adapter.py:59`). A silent success replies the empty string. Run: [i_cwd_and_reply.out](research/studies/experiments/07-serve-front/kernel/i_cwd_and_reply.out), the lines for `true` and `false`.
- A `Run`'s reply carries a structured answer on three revisions (`src/vfs/mcp/adapter.py:98`).
- A cut keeps a head of `stdout + stderr` joined (`src/vfs/results/execution.py:162`), so standard error is the first thing to go.
- A line runs under `DEADLINE_SECONDS`, 30.0 (`src/vfs/shell/host.py:102`). `run_cli` passes no deadline (`src/vfs/shell/host.py:318-319`), so `run_line` takes the default (`src/vfs/shell/host.py:203`). Neither a host nor a call can set it. `BUDGETS` is the machine's limits and `fuel` (`src/vfs/shell/host.py:87`).
- The file system keeps its shell budgets and its default authority in private attributes (`src/vfs/base.py:320`, `src/vfs/base.py:334`). No public name reads either.
- `fs.cli` hands `cwd` to the machine as given. It is not made canonical. Run: the same file, where `pwd` prints `notes` under `cwd="notes"` and prints `/notes/../notes` under `cwd="/notes/../notes"`.
- A line as the system actor is refused inside `run_line` with `vfs.invalid` (`src/vfs/shell/host.py:208-210`).
- A line that prints a file of bytes replies with a replacement character for each byte that is no text, and `isError` false. Run: [j_bytes.out](research/studies/experiments/07-serve-front/kernel/j_bytes.out).
- With no `act` claim, `authority_from_token` makes the subject its own actor (`src/vfs/authority.py:297-298`). Spec 3's decision 19 adds the reading that does not.
- A cancelled line cancels its machine and raises the cancel again (`src/vfs/shell/host.py:254-256`).
- The SDK cancels a handler over stdio on a cancel notice and at the end of input, and over HTTP in the stateless JSON shape it cancels nothing. Run: [c_stdio_stop.out](research/studies/experiments/07-serve-front/stop/c_stdio_stop.out), lines "end of input mid-call" and "cancel notice mid-call"; and [f_cancel_disconnect_shutdown.out](research/studies/experiments/02-python-sdk/f_cancel_disconnect_shutdown.out).
- With the SDK's own reader of standard input, a signal leaves the process running while input stays open. Run: [c_stdio_stop.out](research/studies/experiments/07-serve-front/stop/c_stdio_stop.out), "reader=sdk, SIGTERM with input open: still running 8 s after the stop". The reader is a worker thread that is not a daemon (`.venv/lib/python3.13/site-packages/anyio/_backends/_asyncio.py:934-943`).
- uvicorn, left with its own signal handlers, raises the signal again after it has shut down, and the process dies before the code after `serve` runs. Run: [f_http_stop.out](research/studies/experiments/07-serve-front/stop/f_http_stop.out), "uvicorn's handlers alone, SIGTERM: exit code -15" with no `released` line.
- h11 refuses a request whose headers pass 16 KiB (`.venv/lib/python3.13/site-packages/h11/_connection.py:69`), which is the size of the largest token alone (`src/vfs/authority.py:83`).

## The problem

1. **Nothing serves.** The pages describe a server, and the tree has two of its parts. A client cannot reach a file system at all.
2. **A shared server is 150,000 calls a day from 1,000 people, about 20 a second at peak.** Every one must run as the right caller. One caller's authority reaching another caller's call is the fault that leaks files, so the caller cannot live in a global, a context variable set once, or anything kept between requests.
3. **The SDK's ready-made front does not fit the rulings.** Its authentication middleware has its own token type and no anonymous rule. Its Host check compares case-sensitively, and it runs after the whole body is read (`.venv/lib/python3.13/site-packages/mcp/server/transport_security.py:126-183`). A request with no token would cost the server 4 MiB of memory before it is refused.
4. **The adapter's reply is not the ruled reply.** The rulings want `[exit code: N]`, `(no output)`, a cut that spares standard error, and text alone for `cli`. The adapter does none of the four.
5. **The deadline cannot be set.** The page gives `timeout_ms` a largest value, "the file system's own deadline for a line, 30,000 unless its host set another". A host cannot set another today.
6. **A stop loses the host's cleanup or hangs.** Over HTTP a signal kills the process before `fs.close()`. Over stdio a signal does not end the process while the client holds the pipe open.
7. **The dependencies are an extra.** The ruling is that `pip install vfs-py` brings everything serving needs.

## Decisions

### The package and its dependencies

1. **Decided 2026-12-08: vfs is built on the SDK's low-level `Server`, and `mcp>=2.3,<2.4` joins the core dependencies.** The other course was to depend on `mcp-types` alone and write the protocol by hand. The SDK carries two eras of protocol, five revisions, the JSON-RPC framing, version negotiation, the stateless HTTP transport and the stdio transport. Writing those is thousands of lines that every new revision would change. The saving would be 6,194 KiB of 22,728 KiB (decision 3), since the verifier needs `cryptography` either way. The bound admits one minor, as the adapter's bound on `mcp-types` already does, because the revisions the adapter places are tied to it (`src/vfs/mcp/adapter.py:52-57`). A later minor is admitted by the commit that moves both bounds and the lock, where the end-to-end tests of this spec run on it.

2. **Decided 2026-12-08: the `mcp` extra is removed, and six lines join `dependencies` in `pyproject.toml`.** They are `mcp>=2.3,<2.4`, `mcp-types>=2.3,<2.4`, `pyjwt[crypto]>=2.10.1,<3`, `starlette>=0.48,<2`, `uvicorn>=0.31.1,<1` and `anyio>=4.10,<5`. The extra's line (`pyproject.toml:66`) is deleted and `mcp` leaves the `all` line (`pyproject.toml:67`). `anyio` leaves the dev group (`pyproject.toml:89`). vfs imports `starlette`, `uvicorn` and `anyio` by name, so each is declared and not left to arrive through `mcp`. The three floors are the ones `mcp` 2.3.0 declares for Python 3.14, read from its metadata in the project environment, and they are taken on every version so that one line serves all four. On Python 3.11 to 3.13 they are above `mcp`'s own floors, `starlette>=0.27` and `anyio>=4.9` ([h_weight.out](research/studies/experiments/02-python-sdk/h_weight.out), the line of direct requirements), and the three upper bounds narrow what a host could install on every version. The comment that describes the extra (`pyproject.toml:64-65`) moves to the dependency lines. The import guards go: `src/vfs/mcp/adapter.py:34-38` becomes `import mcp_types`, and `src/vfs/mcp/auth.py:34-41` becomes a plain import. `jsonschema` is a direct requirement of `mcp` 2.3.0 ([h_weight.out](research/studies/experiments/02-python-sdk/h_weight.out), the line of direct requirements), so it stays installed after the move. No module under `src/` imports it, so it is not declared here, and a test that imports it by name declares it in the dev group. Reason: the ruling "There is no `mcp` extra" in [the plan](plan.md).

3. **Decided 2026-12-08: 23 distributions join the core install, 22,728 KiB of source on disk, and none can be left out.** [h_weight.out](research/studies/experiments/02-python-sdk/h_weight.out) lists 28 distributions under `mcp`. Five are in the core already through pydantic: `pydantic`, `pydantic-core`, `annotated-types`, `typing-extensions` and `typing-inspection`. Five more are in today's extra: `cryptography` 15,093, `cffi` 718, `mcp-types` 348, `pycparser` 256 and `pyjwt` 119, which sum to 16,534 KiB. The other eighteen sum to 6,194 KiB, the figure the probe prints. 16,534 + 6,194 = 22,728 KiB, about 22.2 MiB. Each of the eighteen is required by `mcp` 2.3.0 or by something it requires, so the only way to leave one out is to leave `mcp` out, which decision 1 does not take. `cryptography` alone is two thirds of the weight and is what proves a token. The count and the weight are Linux's, measured in one resolve. On Windows `mcp` 2.3.0 also requires `pywin32>=311` (the same file, the line of direct requirements), and vfs publishes a Windows wheel (`.github/workflows/publish.yml:31`), so there 24 distributions join the core. The wheel of `pywin32` 312 for Python 3.13 on 64-bit Windows is 6,914,298 bytes as published, about 6,752 KiB, read from the package index on 2026-12-08; its size on disk was not measured.

4. **Decided 2026-12-08: the wheel budget is not touched.** `scripts/ci.sh` measures the vfs wheel alone against 50 MB (`scripts/ci.sh:25`, `scripts/ci.sh:55-56`). A dependency is a separate download and is not in it.

5. **Decided 2026-12-08: `import vfs` imports no serving module, and `import vfs.mcp` imports all of them.** `vfs/__init__.py` does not import `vfs.mcp`, as today. Nothing under `src/vfs/` outside `src/vfs/mcp/` imports `mcp`, `mcp_types`, `starlette`, `uvicorn`, `anyio`, `jwt` or `cryptography`. The layer lint already places `vfs.mcp` above every other package and below `vfs` (`tests/lint/test_code_shape.py:91`), so a lower module that imported it would fail there. Run: [a_import.out](research/studies/experiments/07-serve-front/a_import.out). `import vfs` loads 709 modules and none of the watched ones. The serving stack loads 1,079. The clock readings in that file, 0.8 s and 1.4 to 1.6 s, are facts about one machine and no budget. `from vfs.mcp import PyJWTVerifier` now loads the whole stack, where today it loads 782 modules. That is paid once by a process that serves, and all imports stay at the top of each file.

6. **Decided 2026-12-08: the package has eleven files, and `vfs.mcp` adds one name, `serve`, to its exports.** After spec 3 `__all__` is `["MCP_ACTOR", "PyJWTVerifier", "TokenVerifier", "serve"]`. The ASGI application is not exported (Choices to confirm, 2).

   | Module | Holds |
   |---|---|
   | `src/vfs/mcp/__init__.py` | the exports |
   | `src/vfs/mcp/auth.py` | the verifier and `MCP_ACTOR`, as spec 3 leaves them |
   | `src/vfs/mcp/adapter.py` | the reply projection, changed by decisions 30 to 32 |
   | `src/vfs/mcp/tools.py` | the seam: `ToolCall`, `ToolReply`, `ToolList`, `tool_reply`, `argument_error`, `CLI_PATH`, `VERBS_PATH` |
   | `src/vfs/mcp/cli_tool.py` | `cli_list`, the `cli` definition, its description and its handler |
   | `src/vfs/mcp/verbs.py` | `VERB_TOOLS` and `verbs_list`; empty in this landing, filled by spec 2 |
   | `src/vfs/mcp/callers.py` | `LOCAL_MCP`, `CALLER_KEY`, `stdio_caller`, `request_caller`, `Refusal` |
   | `src/vfs/mcp/protocol.py` | `build_server`: one SDK `Server` for one tool list, with the call record |
   | `src/vfs/mcp/http.py` | `served_address` (decision 14), `listen_family`, the gate, the routes, the metadata documents, the run under uvicorn |
   | `src/vfs/mcp/stdio.py` | `StdinLines` and `run_stdio` |
   | `src/vfs/mcp/server.py` | `serve`, the check of its arguments, and `stop_on_signals` |

   Spec 2 adds `schemas.py`, and the directory then holds twelve files.

### `serve` and what it refuses

7. **Decided 2026-12-08: the signature is the page's, unchanged.**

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

   `serve` returns when its transport closes or a stop is asked for (decisions 37 to 39). It never closes `fs`. It reads no folder and no config file. `allow_open` and `open_postures` of the earlier draft are gone, by the ruling that the server adds no rule of its own.

8. **Decided 2026-12-08: every argument is checked before a socket is opened, a thread is started or a byte of input is read, and each refusal is a `ValueError` whose message begins with the argument's name.** The checks run in the order of this table, and the first that fails raises.

   | Argument named | Refused when |
   |---|---|
   | `transport` | it is neither `"stdio"` nor `"http"` |
   | `token_verifier` | it is given over stdio, which carries no token |
   | `allow_anonymous` | it is true over stdio, where the caller always has a name |
   | `public_url`, `authorization_servers`, `allowed_hosts`, `allowed_origins` | one is given over stdio; the first given is named |
   | `authority` | it is given over HTTP; or it is the system actor; or it is the anonymous caller |
   | `fs` | its `default_authority` is the system actor |
   | `token_verifier` | over HTTP it is `None` and `allow_anonymous` is false; the message also names `allow_anonymous` |
   | `token_verifier` | it is given and has no method `verify_token` |
   | `authorization_servers` | one is given and `token_verifier` is left out: the challenge would send a client to sign in for a token that nothing here can prove |
   | `tools` | a string other than `"cli"` and `"verbs"`; an empty collection; a name that is neither `cli` nor in `VERB_TOOLS`; over stdio, `cli` named beside a verb; a list that was named and holds no tool this file system offers |
   | `port` | not an integer from 1 to 65,535 |
   | `host` | empty, `0.0.0.0` or `::`, with no `public_url`. `allowed_hosts` alone does not serve it: the public URL would be `http://0.0.0.0:8000`, which names no address a client or an issuer can use (decisions 14, 22 and 23). Or it is written in brackets, `[::1]`: an IPv6 host is written bare, and the brackets are added where a URL or a `Host` value needs them (decision 22). Or it holds `%`, a zone index such as `fe80::1%eth0`: the public URL and the `Host` value of such an address have no form this spec builds |
   | `public_url` | not `http://` or `https://` with a host; or it has a path other than `/`, a query or a fragment |
   | `authorization_servers`, `allowed_hosts`, `allowed_origins` | a bare string; an authorization server that is not an `http` or `https` URL; a host that is not `name` or `name:port`; an origin that is not `scheme://host` or `scheme://host:port`; any value holding `*` |

   Every other `host` is admitted: an IPv4 address, an IPv6 address written bare (`::1`, or `::` with a `public_url`), and a name such as `localhost`. Decision 21 says how each is bound. `host` and `port` are ignored over stdio, since their defaults cannot be told from a value given. A bare string is refused where a collection is wanted because a string is a collection of its characters, and `allowed_hosts="example.com"` would otherwise accept eleven one-letter hosts. The table has fourteen rows. The page lists three of these cases; the rest follow its sentences "It is refused over HTTP" and "It is refused over stdio" and its rule that a setting that cannot work is refused.

9. **Decided 2026-12-08: `serve` refuses the system actor in both places it could enter.** An `authority` that is the system actor is refused, and so is a file system whose `default_authority` is the system actor. `serve` passes an explicit authority on every call, so the default is never used. It is refused all the same, because a later code path that forgot the argument would then run a client's call with every right, and the refusal costs one comparison at start. This carries the "`serve()` refusing the system actor" item of [the work list](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). The kernel keeps its own refusal for a line (`src/vfs/shell/host.py:208-210`).

10. **Decided 2026-12-08: two read-only properties join `AsyncVirtualFileSystem`, mirrored on `VirtualFileSystem`: `default_authority -> Authority | None` and `shell_budgets -> Mapping[str, int]`.** The first returns `self._default_authority` (`src/vfs/base.py:334`). The second returns a `types.MappingProxyType` over `self._shell_budgets` (`src/vfs/base.py:320`), built once in the constructor. Decision 9 needs the first, and decision 25 needs the second for the largest `timeout_ms`. A serving module that read the private attributes would be a second owner of the kernel's fields.

### The caller of a call

11. **Decided 2026-12-08: over stdio there is one caller, fixed at start, and it is `local_mcp` unless an authority is given.** `callers.py` declares `LOCAL_MCP: Final = Principal("local_mcp", kind="service")` and `stdio_caller(authority: Authority | None) -> Authority`.
   - With no authority, the caller is `Authority.on_behalf_of({LOCAL_MCP}, actor=LOCAL_MCP)`: `local_mcp` is the one subject and the actor. It holds no grant unless the host grants to the name, so it holds what the posture gives everyone.
   - With an authority whose actor is one of its subjects, the shape `Authority.of` builds, the caller is `Authority.on_behalf_of(authority.subjects, actor=LOCAL_MCP, source_identity=authority.source_identity)`. A person does not type an MCP call, so the server never records one as its own actor.
   - With any other authority, the caller is the authority as given. It names an actor that is not a subject, which only `Authority.on_behalf_of` builds.

   `Authority.of(p)` and `Authority.on_behalf_of({p}, actor=p)` are equal values (`src/vfs/authority.py:212-237`), so the second case cannot tell them apart and rebuilds both. Reason for the name: the ruling of 2026-12-08 that the stdio caller defaults to `local_mcp`.

12. **Decided 2026-12-08: over HTTP the caller is built again for every request by `request_caller`, from that request's headers alone.** `async def request_caller(headers: Sequence[tuple[bytes, bytes]], *, verifier: TokenVerifier | None, allow_anonymous: bool, address: str) -> Authority | Refusal`. `address` is the string that names the address the request was sent to (decision 14). `Refusal` is a `NamedTuple` of `status: int`, `words: str` and `failed_proof: bool`; the gate builds the challenge header from it (decision 23). The rule, in order:
   - No `Authorization` header: `Authority.anonymous()` when `allow_anonymous` is true, else 401 with the challenge of decision 23.
   - More than one `Authorization` header, a scheme other than `Bearer` in any letter case, an empty token, a token longer than `MAX_TOKEN_BYTES` (`src/vfs/authority.py:83`), or no verifier: 401 `invalid_token`. The verifier is not called.
   - Otherwise one proof, `await verifier.verify_token(token)`. A `ResultError`, a return that is not a `Mapping`, or any exception the verifier raises, is 401 `invalid_token`. An exception is also logged at ERROR with its type name and nothing else, and so is a return that is not a `Mapping`, with the type name of what was returned. A host's verifier that answers `None` for a failed proof, as the SDK's own verifier protocol does, is then a failed proof and not a 400.
   - On proven claims, the check of decision 14: claims whose `aud` does not hold `address` are 401 `invalid_token`, in the words of a failed proof. The door is not called.
   - On claims that passed it, `authority_from_token(claims, default_actor=MCP_ACTOR)`, spec 3's decisions 19 to 22. A `ResultError` is 400. An `Authority` is the caller. Its actor is never read by the server but for the record.

   A failed proof is never treated as no proof: a request that carries a header is never anonymous. The function keeps nothing between calls. The token is passed to the verifier and to nothing else. Spec 3's decision 18 gives one answer for every way a token fails, so the gate has one refusal for a failed proof, and no reason word of that decision reaches a header or a body. The shipped verifier raises nothing (the same decision), so the catch of an exception serves a host's own verifier, which the protocol admits (its decision 24). Spec 3's decision 21 lets no actor claim refuse a token, so the 400 is the subject's alone: a `sub`, `kind` or `scope` that its decision 20 cannot read. `MCP_ACTOR` is a service principal, so the `ValueError` of its decision 19 is never raised here.

   **A proof that waits.** The gate puts no clock of its own around a proof and no bound on how many requests wait in one. With the shipped verifier a proof waits only on a fetch of the key set: at a cold start, at a rotation, for a `kid` the verifier has not seen (spec 3's decision 15), and after five minutes in which no token arrived. A kept set proves nothing 300 seconds after its fetch started, and it is refreshed behind a call only by a token that arrives from 240 seconds on (spec 3's decision 14). So on a server that went five minutes with no token the kept set has ended, and the first requests after the quiet wait for one fetch, as at a cold start.
   - **What a waiting request does.** It is suspended at the gate's one `await`, after its Host, its Origin and its method passed, and it has asked for no byte of its body.
   - **What it holds.** One connection; its headers, at most 32 KiB; and the part of its body that uvicorn read off the socket unasked, at most 64 KiB and one further read, after which uvicorn stops reading that connection (`.venv/lib/python3.13/site-packages/uvicorn/protocols/http/h11_impl.py:266-271`, `.venv/lib/python3.13/site-packages/uvicorn/protocols/http/flow_control.py:7`).
   - **What the other requests do.** The fetch runs in a worker thread (spec 3's decision 12), so the event loop is free. A request whose key is held is proved with no wait and answered meanwhile, and so is a request with no token.
   - **What bounds the wait.** Every waiter shares the one fetch and is released with it, within 10 seconds (spec 3's decisions 13, 15 and 18). While no fetch is in flight and none may start, which is the rest of the 30 seconds after one started, a token with no held key is refused at once (its decisions 14 to 16). So a request waits at most 10 seconds, and requests wait in at most 10 seconds of any 30.
   - **What is not bounded.** The number waiting is the number that arrive in those 10 seconds, and the server does not bound it; the arithmetic is under Cost. A host's own verifier may wait for any length, since the protocol states no deadline, and the server does not bound that either. A stop waits for a proof no longer than the grace of decision 38.

13. **Decided 2026-12-08: the caller rides on the request and nowhere else.** The gate writes it to the ASGI scope under `CALLER_KEY: Final = "vfs.mcp.caller"`. The tool handler reads it back through `ctx.request.scope[CALLER_KEY]`. Run: [b_front.out](research/studies/experiments/07-serve-front/b_front.out), "handler saw: caller: bob" in both eras. There is no module global, no context variable and no cache of callers, so there is nothing one request could leave for the next. Over stdio the one caller is a value closed over at start.

14. **Decided 2026-12-08: two addresses are two resources, and a proven token is good only at the address its audience names.** Each address has its own metadata document (decision 23), and a client asks its issuer for a token for the address it connects to (the memo's point 9). The page says the rule in bold: "The audience is the address the token is for" ([the reference](../../documentation/reference/mcp-server.md), line 244). What spec 3 returns decides how it is built. A verifier built with one audience or with several admits a token when its `aud` holds any one of them, is told no address, and returns the claims with `aud` as the token had it, a string or an array (its decision 4). So the verifier proves that a token was made for this server, and the server holds the token to the address:
   - **What is compared.** The `aud` of the returned claims, with the one string that names the address the request was sent to. A token passes when its `aud` is a string equal to that string, or an array that holds a string equal to it. Every other `aud` fails: one that is absent, a number, an object, or an array that holds no such string.
   - **The string.** It is `<public URL><path>`, the value `served_address(path, host=host, port=port, public_url=public_url)` returns (below). `<path>` is `/mcp` or `/mcp/verbs`, the route the request came to. `<public URL>` is `public_url` as the host wrote it, less one trailing `/`; left out, it is `http://` followed by `host` and `port`, with an IPv6 host in brackets. With `public_url="https://files.example.com"` the two strings are `https://files.example.com/mcp` and `https://files.example.com/mcp/verbs`. With no `public_url` and the defaults they are `http://127.0.0.1:8000/mcp` and `http://127.0.0.1:8000/mcp/verbs`. Decision 8 refuses a wildcard `host` with no `public_url`, so the string always names an address a client can use. Each string is the `resource` member of that address's metadata document (decision 23), character for character, so a client that asks its issuer for a token for the resource it was told of holds a token that passes.
   - **How.** The two strings are equal or they are not. Neither side is changed: no letter case is folded, no trailing `/` is added or removed, and no port is added or dropped. So `https://files.example.com/mcp/` and `https://Files.Example.com/mcp` both fail against `https://files.example.com/mcp`.
   - **Behind a proxy.** Nothing of the request is read to find the string: not `Host`, not a forwarded header, not the request's own URL. Each route's gate is built with its string once, at start. A proxy that rewrites `Host` changes what decision 22 accepts and changes nothing here, and `public_url` is the one setting that must be the address clients use.
   - **The refusal.** 401, with the challenge of a failed proof (decision 23) and the words `token not accepted`. It is the answer a token that fails its proof gets, so no answer says which check failed. The door is not called and no handler runs. One DEBUG record is written on `vfs.mcp`, `token refused: address`, which holds no claim and no token; it stands beside the one word spec 3's verifier writes for its own refusals.
   - **Where.** `request_caller` is given the string as `address` (decision 12) and makes the check after the proof and before the door. A request with no token carries nothing to check, and neither does stdio.

   **The function that writes the string.** `http.py` declares `served_address(path: str, *, host: str, port: int, public_url: str | None) -> str`. It is the one place the string is written. Each route's gate is built with its value (this decision). The `resource` of each metadata document is its value (decision 23). The accepted host of a public URL left out is read from it (decision 22). The start record names it (decision 34). It is public, and not exported from `vfs.mcp`, so that a caller that builds a verifier before `serve` runs, as the `vfs serve` command does, derives each audience by the same rule. `path` is `CLI_PATH` or `VERBS_PATH`. What it returns:
   - **A `public_url` given.** `public_url` less one trailing `/`, then `path`, with nothing else changed: no letter case folded and no port added or dropped. `host` and `port` are not read. `served_address("/mcp", host="0.0.0.0", port=8000, public_url="https://files.example.com/")` is `https://files.example.com/mcp`.
   - **None given.** `http://`, then `host`, then `:` and `port` in decimal, then `path`. The defaults give `http://127.0.0.1:8000/mcp`, and `host="localhost"` gives `http://localhost:8000/mcp/verbs`. A name is written as given and is not resolved.
   - **An IPv6 host.** A host that holds `:`, the rule of `listen_family` (decision 21), is written in brackets: `host="::1"` gives `http://[::1]:8000/mcp`.
   - **A host or a port that decision 8 refuses.** The function checks nothing and raises nothing. A wildcard or empty `host` with no `public_url` gives `http://0.0.0.0:8000/mcp`, `http://[::]:8000/mcp` or `http://:8000/mcp`, strings that name no address a client can use. Port 0 gives `http://127.0.0.1:0/mcp`. `serve` never holds such a string: decision 8 refuses each of those values before `serve` calls the function, and the string is built from the `port` given and never from the socket bound, so a port the system chooses never reaches it. A caller outside `serve` that passes one gets the string by the rules above, and `serve`, given the same values, refuses them with the `ValueError` of decision 8 that names `host` or `port`. Reason: decision 8 stays the one owner of what is refused, and a function of four values that cannot fail can be called before the checks have run.

   **What the server needs from whoever builds the verifier.** The verifier admits a token only on an audience it was given (spec 3's decision 4), and the server then holds it to one address. So for each address the server serves, the verifier must hold that address's string among its audiences: `<public URL>/mcp` when `cli` is served, and `<public URL>/mcp/verbs` when the verb tools are, with `<public URL>` built as above, from `public_url` less one trailing `/`, or from `http://`, `host` and `port`; each is `served_address` of that path. With `public_url="https://files.example.com"` and both lists that is `audience=("https://files.example.com/mcp", "https://files.example.com/mcp/verbs")`. A verifier that lacks one leaves that address with no token that passes. `serve` cannot see this at start, since the protocol of spec 3's decision 24 exposes no audience, so it is the builder's to meet. A host in Python meets it by hand. The `vfs serve` command builds the verifier from its options, and the reference gives it one `--audience NAME` (lines 37 and 60); which audiences it passes is spec 8's (Scope, and "What the docs must say", item 21).

   What follows for a host. A host that serves both lists gives the verifier both audiences (spec 3's decision 4), and a token is then good at the address it names and refused at the other. A verifier given the one audience `<public URL>/mcp` leaves `/mcp/verbs` with no token that passes, so a host that wants `cli` alone says `tools="cli"`. A token whose `aud` is an array that holds both strings is good at both, which is the issuer's to grant. A token made for another server is refused by the verifier, as before.

   Three reasons. The page's sentence is built as written. A `cli` line can change access where its caller may, and no verb tool can (decision 26), so a token issued for `/mcp/verbs` must not run `grant` at `/mcp`. And a strict check that is later loosened only admits more tokens, where a check added after a release would refuse tokens a running server accepted; the strict side is the one that is cheap to reverse. What it costs: an issuer whose audience is not the address, an identifier the issuer assigned, has every token refused. Such a host has two ways that need no new argument. It sets the issuer to write the address as the audience. Or it wraps the verifier, and the wrapper adds the address strings to `aud` in the mapping it returns once the issuer's own audience is proved, which gives up the hold to one address by the host's own act. A later spec may add an argument that maps an address to another audience, and that is additive (Choices to confirm, 4).

   **Where spec 3 stands.** Spec 3 agrees on every point this decision needs, by its own text. Its decision 4 keeps the any-one audience rule and returns `aud` as the token had it, a string or an array; it says the verifier is told no address, that the server compares the returned `aud` with `<public URL><path>` exactly by this decision, that a verifier given both audiences admits a token made for either while the server holds each token to its own address, and that no host needs two servers. Its Scope's "Out" list reads "not made by this spec; the server makes it, by spec 1's decision 14". Its test `test_a_lawful_token_yields_its_claims_alone` gains two rows that pin `aud` as signed, a string as a string and an array as the same array. Two more of its sentences are met and stand. Its decision 18 says a proof can take up to ten seconds on a fetch, which decision 12 allows for and costs. Its choice 8, no fetch at start, takes the side this spec takes: its decision 24 gives the protocol no method to call, and `serve` makes no fetch at start ("Left as it is").

15. **Decided 2026-12-08: the server passes a caller's token to nothing but its verifier, and logs none.** No handler, no tool and no record receives it.

### The seam for a tool list

16. **Decided 2026-12-08: a tool list reaches the server through one seam, and the signatures below are the whole of it.** The two paths, the three types and the two helpers are declared in `src/vfs/mcp/tools.py`.

   ```python
   CLI_PATH: Final = "/mcp"
   VERBS_PATH: Final = "/mcp/verbs"


   @dataclass(frozen=True, slots=True)
   class ToolCall:
       """One call of one listed tool, as its handler is told of it."""

       fs: AsyncVirtualFileSystem
       name: str
       arguments: Mapping[str, object]
       caller: Authority
       revision: str


   class ToolReply(NamedTuple):
       """What a handler answers: the reply to send, and the word the call's log record carries."""

       result: mcp_types.CallToolResult
       outcome: str


   @dataclass(frozen=True, slots=True)
   class ToolList:
       """The tools served at one address: their names, their definitions for a revision, and the one handler."""

       key: Literal["cli", "verbs"]
       path: str
       names: tuple[str, ...]
       definitions: Callable[[str], Sequence[mcp_types.Tool]]
       call: Callable[[ToolCall], Awaitable[ToolReply]]


   def tool_reply(answer: Outcome, result: mcp_types.CallToolResult) -> ToolReply: ...


   def argument_error(tool: str, detail: str) -> ToolReply: ...
   ```

   Each list has one builder: `cli_list` in `src/vfs/mcp/cli_tool.py`, and `verbs_list` in `src/vfs/mcp/verbs.py` beside the tuple of names that `serve` checks `tools` against.

   ```python
   def cli_list(fs: AsyncVirtualFileSystem) -> ToolList | None: ...


   VERB_TOOLS: Final[tuple[str, ...]]


   def verbs_list(fs: AsyncVirtualFileSystem, names: frozenset[str] | None = None) -> ToolList | None: ...
   ```

   What each part means:
   - `names` is every name the list holds, in the order served, and it is the same on every revision.
   - `definitions(revision)` returns one `mcp_types.Tool` for each name, in that order, shaped for that revision.
   - `call` is given only a `ToolCall` whose `name` is in `names`.
   - `arguments` is the request's `arguments` object, or an empty mapping when the request sent none or sent `null`. It is never anything but a mapping: the SDK answers a call whose `arguments` is a string or a list before a handler runs (decision 19).
   - `revision` is the revision the SDK negotiated for the request, and always one of the five of decision 24.
   - `verbs_list` takes the chosen names, or `None` for every verb tool the file system offers, and returns `None` when the file system declares none of them. `cli_list` has the same return type, and returns a list on every file system the tree builds today.
   - Decision 17 says what the two helpers return, and decision 18 what `serve` does with the two builders.

   A list is built once, when `serve` starts, and is never changed. `verbs_list` reads `fs.capabilities()` (`src/vfs/base.py:727-737`) in that one call and at no request. A mount added while the server runs is listed at the next start, and a verb whose mount was removed stays listed and answers the kernel's refusal. Reason: the server says `listChanged` is false and sends no notice (decision 19), so a list that changed would change under a client that was told nothing (Choices to confirm, 18).

   The seam was checked against what spec 2 needs, and it stands: no field and no function was added or removed.

   | What spec 2 needs | Where it rides |
   |---|---|
   | The capabilities decide which tools are listed | `verbs_list(fs, names)`, which hands `fs.capabilities()` to spec 2's `verb_tools` and fixes `ToolList.names` |
   | A chosen subset of the verbs | the `names` argument of `verbs_list` |
   | The revision decides the definitions | `ToolList.definitions(revision)` |
   | The revision decides the answer | `ToolCall.revision` |
   | The caller of the call | `ToolCall.caller` |
   | The outcome word of the log record | `ToolReply.outcome`, which the handler gives through `tool_reply(answer, result)`, since the server cannot read it back from a reply |
   | A refused argument | a reply like any other: `tool_reply(refused(op, error), result)` for a verb, whose outcome is then `vfs.invalid`; `argument_error` for `cli` |

   Three things changed in how the seam is stated, and nothing in its shape. The four function signatures stand in this decision, where decisions 17 and 18 held them. `ToolCall.arguments` and `ToolCall.revision` are each said to be what they always are. And the one reading of the capabilities, at start, is decided.

17. **Decided 2026-12-08: `tools.py` holds the two helpers every handler answers through.**
   - `tool_reply(answer: Outcome, result: mcp_types.CallToolResult) -> ToolReply`. The outcome is `ok` when `answer.errors` is empty. Otherwise it is the kind of the first error whose severity is not `warning` or `info`, and with none, the kind of the first warning, and with none, `ok`. Run: [d_outcome.out](research/studies/experiments/07-serve-front/kernel/d_outcome.out). A line that exits 1 on a refused read carries `vfs.not_found`, `vfs.unauthenticated` or `vfs.permission_denied` as a warning, so the record of that call names the refusal though the reply's `isError` is false.
   - `argument_error(tool: str, detail: str) -> ToolReply`. The reply is one text block, `f"{tool}: {detail}"`, with `isError` true and no structured answer. The outcome is `vfs.invalid`. It is `cli`'s helper. A verb's refused argument does not use it: spec 2's decision 15 refuses with the verb's own failed answer, which carries a structure, and that answer goes through `tool_reply`.

18. **Decided 2026-12-08: `serve` builds its lists from the two builders of decision 16, `cli_list(fs)` in `cli_tool.py` and `verbs_list(fs, names=None)` in `verbs.py`, and a list with no tool is refused when it was named and is not routed when it was not.** Both return `ToolList | None`. `verbs_list` takes the chosen names as a `frozenset[str]`, or `None` for every verb tool the file system offers. In this landing `verbs.py` holds `VERB_TOOLS: Final[tuple[str, ...]] = ()` and a `verbs_list` that returns `None`, and spec 2 replaces both. The rule for `tools`:

   | `tools` | stdio | HTTP |
   |---|---|---|
   | `None` | the `cli` list | each of the two lists that holds a tool, at its address |
   | `"cli"` | the `cli` list | `/mcp` alone |
   | `"verbs"` | the `verbs` list | `/mcp/verbs` alone |
   | a collection | the one list its names lie in | `cli`, if named, at `/mcp`; the verbs named at `/mcp/verbs` |

   A name the file system does not offer is left out without an error, which is spec 2's decision 3. What a file system offers is what `fs.capabilities()` declares, and nothing is worked out from how the file system was set up. A default file system declares `search` with no embedder, where it ranks by words alone, and does not declare `exec` (`src/vfs/storage/backends/database/backend.py:276-286`, `:294`; run: [k_access_and_search.out](research/studies/experiments/07-serve-front/kernel/k_access_and_search.out), the first line). So `search` is listed on a default file system and `exec` is not, which is spec 2's finding against the page. A list that was asked for by name and is left with no tool raises `ValueError` naming `tools`. So until spec 2 lands, `tools="verbs"` is refused, and `tools=None` over HTTP serves `/mcp` alone. An address with no list answers 404. Reason for a list-level structure over one record for each tool: spec 2 builds its definitions by revision and dispatches by name through one coroutine, and the server needs nothing finer than the list.

19. **Decided 2026-12-08: `build_server(tools: ToolList, fs, *, caller_of, instructions) -> Server` in `protocol.py` builds one SDK `Server` for one list, and writes four things around the handler.** `caller_of` is a function of the SDK's request context that returns the call's `Authority`.
   - **The list.** `on_list_tools` returns `tools.definitions(ctx.protocol_version)`. The server is built with `cache_hints={"tools/list": CacheHint(ttl_ms=0, scope="private")}`, so on 2026-07-28 the list says it is private and not to be kept. This carries decision 9 of the earlier draft. The list is behind the gate, so a shared cache must not hold it.
   - **The schema lookup.** `get_tool_input_schema` is a lookup in a dictionary built once from `tools.definitions("2026-07-28")`. Without it the SDK runs the list handler on every modern `tools/call` that has arguments (`.venv/lib/python3.13/site-packages/mcp/server/_streamable_http_modern.py:346-372`). Run: [b_front.out](research/studies/experiments/07-serve-front/b_front.out), "list handler calls caused by that one call: 0".
   - **The unknown tool.** A `tools/call` whose name is not in `tools.names` raises `MCPError(INVALID_PARAMS, "unknown tool")`. The message does not repeat the name. No handler runs and no call record is written. Over HTTP it is status 200 with error `-32602` in the handshake era and status 400 with the same error on 2026-07-28, as the SDK frames it. Run: the same file, the two "unknown tool" lines.
   - **The handler and its failure.** The server builds one `ToolCall` and awaits `tools.call`. Any `Exception` out of it is caught. The reply is one text block, `f"{name}: internal error; the call may or may not have run"`, with `isError` true. One ERROR record is written on `vfs.mcp` with the exception's type name and the last 20 frames of its traceback, formatted with `traceback.format_tb`, which prints file, line and function and never the exception's message. The call record's outcome is `vfs.internal`. `asyncio.CancelledError` is not an `Exception`: it is caught by itself, the call's record is written with the outcome `vfs.cancelled`, and the same exception is raised again. No reply is built, since the SDK sends none for a cancelled request. So every call that reached a handler leaves exactly one record, whether it replied, failed or was cancelled. Over stdio that is a call a cancel notice, the end of input or a stop ended (decision 36); over HTTP it is a call the end of the grace ended (decision 38). `vfs.cancelled` is the kernel's kind for work that was cancelled (`src/vfs/result_errors.py:133`).

   The SDK refuses a malformed call by itself, before any of this runs: `arguments` that is a string or a list, a missing name, and a name that is not a string are each error `-32602`. Run: [e_bad_requests.out](research/studies/experiments/07-serve-front/e_bad_requests.out). `resources/list` and `prompts/list` are `-32601`, method not found, in the same file, because no handler is registered for them. The server registers `on_list_tools` and `on_call_tool` and nothing else, so it offers tools alone, sends no notification, and its capabilities say `listChanged` is false.

20. **Decided 2026-12-08: the server names itself `vfs` with the package's version, and sends instructions of under 4,096 characters.** `Server("vfs", version=vfs.__version__, instructions=...)`. `protocol.py` declares two strings. `INSTRUCTIONS_CLI` is "This server serves one virtual file system through one tool, cli, which runs a line of bash inside it. Every call runs as the caller the server named for it, and that caller's access decides what the call may see and change. A path the caller may not see reads as not found." `INSTRUCTIONS_VERBS` is the same with its first sentence replaced by "This server serves one virtual file system, one tool for each verb." They are 274 and 239 characters. Run: [h_description.out](research/studies/experiments/07-serve-front/h_description.out). The SDK's OpenTelemetry middleware is left as shipped: it records the method, the request id, the tool name and an error type, and no argument.

    **Where spec 2 stands.** Spec 2 quotes the seam of decision 16 and builds to it, and the two specs agree on every point below, named by spec 2's decision numbers. (a) Decisions 3 and 22: `verbs.py` holds `verbs_list(fs, names=None) -> ToolList | None`, which reads `fs.capabilities()` once, at start, and builds the `ToolList` from `verb_tools` and `call_verb`; `verb_tools` keeps its signature. (b) Decision 14: the call is `async def call_verb(call: ToolCall) -> ToolReply`, which takes the `ToolCall` whole and ends with `tool_reply`, for a refused argument as for any answer. (c) Decision 20: the seam is decision 16 here; the outcome word is decision 17's rule, `ok`, else the kind of the first error that is not a warning, else the kind of the first warning; and a reply whose structure alone was cut is recorded `ok`, since that warning is added to the payload and not to the answer. (d) Decision 16: `to_call_tool_result` keeps the signature that decision 32 leaves, with `structured`, and gains one keyword after it, `pageable: bool = False`, which only spec 2's `call_verb` sets; the branch spec 2 rewrites builds a structure when `structured and carries`. (e) Decision 16 again: a `Run`, a reply of `exec` included, takes the projection that decisions 30 to 33 here leave: `[exit code: N]` as its last line, `(no output)` for a silent success, and standard output cut first. (f) Decision 15: `arguments` is always a mapping, and `call_args` has no refusal for a request whose `arguments` is a string or a list, which the SDK answers first (decision 19). (g) Its "Builds on" lists what it relies on by this spec's decision numbers, the order of the two specs' changes to `adapter.py` and to `tests/mcp/test_adapter.py` among them; and `jsonschema` joins the dev group by its Tests and Scope, as decision 2 asks. Two points are this spec's alone, and spec 2 cites them: which names `serve` accepts and that a list asked for by name with no tool is refused at start (decisions 8 and 18, cited by its decision 3), and what a `cli` line may change (decision 26, cited by its "What the docs must say", item 3).

### The HTTP front

21. **Decided 2026-12-08: the HTTP front is one Starlette application under one uvicorn server, with one SDK session manager for each list, both stateless and both answering in JSON.** `http.py` builds, for each `ToolList`, `StreamableHTTPSessionManager(app=server, json_response=True, stateless=True, security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False), max_request_body_size=REQUEST_BODY_BYTES)`, with `REQUEST_BODY_BYTES: Final = 4 * 1024 * 1024`. One lifespan enters both managers. The routes are `/mcp` and `/mcp/verbs`, each a `Gate` around its manager's ASGI application, and the two metadata paths of decision 23. Each address is a Starlette `Route` and never a `Mount`: a `Route` matches the `http` scope alone and its own path alone, where a `Mount` also matches `websocket` and every path beneath it. uvicorn is configured with `ws="none"`, so an upgrade request is read as plain HTTP and meets the gate's method check. The gate itself hands on no scope whose type is not `http`: it returns with no call of the application it wraps. The router's `redirect_slashes` is false, so `/mcp/` is 404 and not a redirect. The SDK's Host check is turned off because the gate's is the one check (decision 22). The SDK's authentication middleware, its `AccessToken` type and its `streamable_http_app()` helper are not used. `http.py` binds the listening socket itself and hands it to uvicorn as `server.serve(sockets=[sock])`, so a bind that fails raises `OSError` out of `serve` before anything else starts, and the start record of decision 34 follows the bind. Run: [n_bound_socket.out](research/studies/experiments/07-serve-front/stop/n_bound_socket.out), where a request sent with no wait for uvicorn's start is answered. uvicorn is configured with `http="h11"`, `ws="none"`, `log_config=None`, `access_log=False`, `proxy_headers=False`, `lifespan="on"`, `h11_max_incomplete_event_size=HEADER_BYTES` where `HEADER_BYTES: Final = 32 * 1024`, and the graceful timeout of decision 38. Reasons: `stateless=True` is the ruling that the server keeps no session, and the SDK then issues no session id; JSON replies are the page's "one JSON body"; `proxy_headers=False` keeps a forwarded header from changing what the gate reads; 32 KiB of headers lets a token of the largest size, 16 KiB, arrive beside the other headers; and `http="h11"` keeps that limit true where a host has `httptools` installed.

   **The bind.** `http.py` declares `listen_family(host: str) -> socket.AddressFamily`, which is `socket.AF_INET6` when `host` holds `:` and `socket.AF_INET` otherwise, and binds with `socket.create_server((host, port), family=listen_family(host))`, `dualstack_ipv6` left false. This is the rule uvicorn's own bind applies (`.venv/lib/python3.13/site-packages/uvicorn/config.py:594-599`). Each admitted form of decision 8 binds by it:
   - `127.0.0.1`, any other IPv4 address, `0.0.0.0` and the empty string bind an IPv4 socket; the last two listen on every IPv4 address.
   - `::1`, any other IPv6 address and `::` bind an IPv6 socket. `create_server` sets `IPV6_V6ONLY` to 1 when `dualstack_ipv6` is false (CPython 3.13, `/usr/local/lib/python3.13/socket.py:949`), so `::` listens on IPv6 alone, on every platform, and `0.0.0.0` on IPv4 alone (Choices to confirm, 22).
   - A name binds the IPv4 address it resolves to, `localhost` to `127.0.0.1`.

   Two binds fail on a machine and not by a setting, so decision 8 does not refuse them: a name that resolves to no IPv4 address, and an IPv6 host on a machine that cannot open an IPv6 socket. Each raises `OSError` from the bind, before anything starts, by the rule above; what a name resolves to and whether the machine has IPv6 are known only at the bind. Run: [o_bind_each_host.out](research/studies/experiments/07-serve-front/o_bind_each_host.out). The bind as first written, with the family left at `AF_INET`, binds the four IPv4 forms and raises `[Errno -9] Address family for hostname not supported` for `::1` and `::`. The decided bind binds the four IPv4 forms, and uvicorn answers `200` on each socket; `localhost` is bound at `127.0.0.1`. On that machine no IPv6 socket can be opened, `[Errno 97] Address family not supported by protocol`, so `::1` and `::` raise it there, and a name with no address raises `[Errno -2] Name or service not known`. The IPv6 binds were not run (Not checked); `tests/mcp/test_serve_http.py::test_an_ipv6_host_is_bound_as_ipv6_and_answers` runs them where IPv6 exists.

22. **Decided 2026-12-08: the gate checks Host, then Origin, then the method, then the credentials, and reads no byte of the body.** Each refusal is a JSON body `{"error": "<fixed words>"}` that repeats nothing from the request.

   | Order | Check | Refusal |
   |---|---|---|
   | 1 | Exactly one `Host` header, and its lower-cased value is an accepted host | 421, `host not accepted` |
   | 2 | No `Origin` header, or exactly one whose lower-cased value is an accepted origin | 403, `origin not accepted` |
   | 3 | The method is `POST` | 405 with `Allow: POST`, `method not allowed` |
   | 4 | `request_caller` returns an authority (decision 12) | 401 with `WWW-Authenticate`, `credentials required` or `token not accepted`; or 400, `invalid token identity` |

   The order puts the cheapest checks first and the proof last, so a request from a web page on another site costs no proof, and no check costs a read of the body. Run: [b_front.out](research/studies/experiments/07-serve-front/b_front.out). "bad Origin, no token" is 403, "OPTIONS, no token" is 405, and "body one byte over the cap, no token" is 401. A request the gate admits goes to the SDK, which answers 413 for a body over 4 MiB, 400 for a content type that is not JSON, 406 for an `Accept` that takes no JSON, 202 for a notification, and 200 otherwise. A cross-site preflight is an `OPTIONS` request and is answered 405: the server sends no CORS header (Scope).

   The accepted hosts and origins are two frozen sets of lower-cased strings, built once at start:
   - When `host` is a loopback address or `localhost`: `127.0.0.1`, `localhost` and `[::1]`, each with the port, and the three `http://` origins of the same.
   - The authority of `public_url` and its origin. Where the port is the scheme's own, 80 or 443, both the bare host and the host with the port are accepted.
   - Each value of `allowed_hosts` and of `allowed_origins`, as given.

   `public_url` left out is what `served_address` writes before the path (decision 14): `http://` followed by the host and port, with an IPv6 host in brackets. `host="::1"` gives `http://[::1]:8000`, whose authority `[::1]:8000` is the accepted host. `host` itself is never written in brackets and never holds a zone index (decision 8), so `served_address` is the one place brackets are added. `::1` is a loopback address, as `127.0.0.1` is. A match is exact. No pattern and no wildcard is read. The check is what stops a page in a browser from reaching a server on the same machine.

23. **Decided 2026-12-08: a 401 always carries `WWW-Authenticate: Bearer`, and names a metadata document only when the host named an authorization server.**

   | Case | Header |
   |---|---|
   | No credentials, no authorization server | `Bearer` |
   | No credentials, an authorization server | `Bearer resource_metadata="<public URL>/.well-known/oauth-protected-resource<path>"` |
   | A failed proof, or a token made for another address (decision 14) | the same, with `error="invalid_token"` placed first after `Bearer` |

   `<path>` is `/mcp` or `/mcp/verbs`, the address that was asked. The document is RFC 9728's protected-resource metadata: `{"resource": "<public URL><path>", "authorization_servers": [...], "bearer_methods_supported": ["header"]}`, with the servers in the order given. The `resource` is `served_address` of that path (decision 14), and `<public URL>` in the header is what it writes before the path. It is served at `/.well-known/oauth-protected-resource/mcp` and `/.well-known/oauth-protected-resource/mcp/verbs`, to `GET` alone (any other method is 405 with `Allow: GET`), under the same Host and Origin checks, with no token. With no authorization server, and for an address that has no list, the path is 404. Run: [b_front.out](research/studies/experiments/07-serve-front/b_front.out), the first three lines and the last two. No failure says which check of the proof failed.

24. **Decided 2026-12-08: the five revisions served are the five the SDK and the adapter both place, and a request that names none is answered in 2025-03-26.** They are 2024-11-05, 2025-03-26, 2025-06-18, 2025-11-25 and 2026-07-28 (`src/vfs/mcp/adapter.py:52-57`). The SDK negotiates the revision and routes the era by the request's headers (`.venv/lib/python3.13/site-packages/mcp/server/streamable_http_manager.py:183-204`). A request that names no revision is read as `DEFAULT_NEGOTIATED_VERSION`, 2025-03-26 (`.venv/lib/python3.13/site-packages/mcp_types/_types.py:26`, `.venv/lib/python3.13/site-packages/mcp/server/streamable_http_manager.py:240`). In the handshake era over stateless HTTP a client may send `tools/call` with no `initialize` first, as `curl` does. Run: [b_front.out](research/studies/experiments/07-serve-front/b_front.out), "a request as curl sends it". The reply to such a request is the text-only shape, since 2025-03-26 carries no structured answer.

### The `cli` tool

25. **Decided 2026-12-08: the `cli` tool is defined once at start by `cli_list(fs)`, with a closed input schema of three arguments.** The definition as sent, where `D` is the file system's `shell_budgets["deadline_ms"]`:

   ```json
   {
     "name": "cli",
     "description": "<decision 26>",
     "inputSchema": {
       "type": "object",
       "properties": {
         "command": {"type": "string", "description": "The line of bash to run."},
         "cwd": {"type": "string", "description": "The directory the line starts in. The default is /.", "default": "/"},
         "timeout_ms": {"type": "integer", "minimum": 1, "maximum": D, "description": "The line's deadline in milliseconds. The default and the largest value are D.", "default": D}
       },
       "required": ["command"],
       "additionalProperties": false
     },
     "annotations": {"readOnlyHint": false, "destructiveHint": true, "idempotentHint": false, "openWorldHint": false},
     "_meta": {"anthropic/alwaysLoad": true}
   }
   ```

   The list is shaped by revision, as spec 2's decision 13 shapes its own: on 2024-11-05 the tool is `name`, `description` and `inputSchema`; from 2025-03-26 it also carries `annotations`; from 2025-06-18 it also carries `_meta`. The tool has no output schema, since its reply carries no structure. All four hints are stated because the protocol's defaults for a tool that states none include open-world, and a line reaches nothing outside the file system. `anthropic/alwaysLoad` keeps a client that defers tools from hiding the only one (the memo's point 12). The wire name `command` is the ruling of 2026-12-08; the Python call `fs.cli(line)` is unchanged.

26. **Decided 2026-12-08: the description is `CLI_DESCRIPTION`, five paragraphs with the deadline filled in, at most 1,384 characters under a declared budget of 2,048.** `cli_tool.py` declares `CLI_DESCRIPTION_CHARACTERS: Final = 2_048` and the text below, where `{seconds}` is `f"{D / 1000:g}"`.

   ```text
   Run one line of bash inside a virtual file system and get back what it printed. The file system is all the line can reach: there is no network and no interpreter of another language, so curl, git, python and node do not exist.

   The shell is bash 5.3: pipes, redirections, loops, functions, arrays and command substitution. The commands are bash's builtins and basename, cat, chmod, cp, cut, dirname, env, find, grep, head, ls, mkdir, mv, nl, printenv, rm, sed, seq, sort, tail, tee, touch, tr, uniq, wc and which, and the file system's own glob, search, traverse, edit, grants, grant, revoke, mkedge and rmedge. Each prints its options with --help. eval, source, exec, trap, alias and job control are refused.

   Each call is a new shell. A variable, a function or a cd is gone in the next call, and only files last. Pass cwd to start in a directory other than /.

   One pipeline does the work of many calls: grep -rn TODO /src | head -20 is one call. Send a large output to a file and read the part that is needed.

   The reply is the line's standard output, then its standard error. A line that prints nothing replies (no output). A line that does not exit 0 ends its reply with [exit code: N]. A reply is at most 32,768 characters: a longer one is cut, and a marker line says how much was removed. The line is stopped at its deadline, {seconds} seconds unless timeout_ms asks for less.
   ```

   Run: [h_description.out](research/studies/experiments/07-serve-front/h_description.out): 1,375 characters at the default deadline and 1,384 at the largest value a budget can hold. The command names are the builtins [The Shell](../../documentation/reference/shell.md) lists. One text serves both a server with `cli` alone and one with a verbs address, as the earlier `cli` draft's decision 2 chose.

   **A line may change access.** `grant` and `revoke` are programs of the shell (`src/vfs/shell/programs.py:228`, `:241`), and each is one call of the verb as the call's caller. The kernel admits the call where that caller holds `read_write` at the path and everywhere beneath it, for every subject it acts for (`src/vfs/base.py:2010-2012`). Run: [k_access_and_search.out](research/studies/experiments/07-serve-front/kernel/k_access_and_search.out). A caller that holds `read_write` grants and revokes, exit 0, and a third caller reads the file after the grant and not after the revoke. A caller that holds `read` is refused both, with `vfs.permission_denied`. The anonymous caller is refused, with `vfs.unauthenticated`. On a default file system everyone holds `read_write` at `/` ([g_host_calls.out](research/studies/experiments/07-serve-front/kernel/g_host_calls.out), the line `/ * read_write`), so there every named caller of `cli` may grant. So `cli` is a tool that can change access, and no verb tool is (spec 2's decisions 1 and 2). The server adds no rule to the kernel's, by the ruling that it adds none of its own. A host that must serve no way to change access serves `tools="verbs"`, or sets a posture and grants under which its callers hold less than `read_write`. A host that serves both lists and issues a client a token for `/mcp/verbs` alone has kept `cli` from that client, since the token is refused at `/mcp` (decision 14). The calls no line can make are `destroy`, `set_posture`, `add_member` and `add_mount`: none is a command, and each ends 127 (the same file). The description names `grants`, `grant` and `revoke` among the commands, and the tool's `destructiveHint` is true.

   **`search` is named on every file system.** The shell has the program whatever the file system declares, and a default file system declares `search` with no embedder (decision 18). Run: the same file, where `search budget` prints the path of the one file that holds the word. The description does not vary with the capabilities: it is one text, built at start from the deadline alone.

27. **Decided 2026-12-08: the line's deadline becomes a budget named `deadline_ms`, an integer of milliseconds with the default 30,000, which a host sets and a call may lower.** In `src/vfs/shell/host.py`: `DEADLINE_MS: Final = 30_000` is declared, and `DEADLINE_SECONDS` becomes `DEADLINE_MS / 1000`; `BUDGETS` becomes `LIMITS | {"fuel", "deadline_ms"}` (`src/vfs/shell/host.py:87`), which puts the name in `LOWERABLE` too; `host_budgets` adds `"deadline_ms": DEADLINE_MS` to the extension's defaults before the host's values; and `run_cli` pops `deadline_ms` beside `fuel` (`src/vfs/shell/host.py:318`) and passes `deadline=Deadline.after(deadline_ms / 1000)` to `run_line`. No Rust changes: the name is handled in Python, as `fuel` is. So `AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 120_000})` is how "its host set another", and the kernel's existing rule refuses a call's value above the host's (`src/vfs/shell/host.py:313-316`). An integer of milliseconds answers the objection the verb-budget spec had to "a float among counts". This reverses a line of that spec (Earlier decisions this reverses).

28. **Decided 2026-12-08: the handler checks the three arguments itself, in a fixed order, and a wrong argument runs no line.** The SDK checks nothing here (decision 19). Each refusal is `argument_error("cli", detail)`: one sentence, `isError` true, no exit-code line since no line ran. `fs.cli` is called zero times.

   | Check, in order | `detail` |
   |---|---|
   | A key other than the three; the first in sorted order is named, JSON-quoted and cut to 64 characters | `unknown argument "line"; the arguments are command, cwd and timeout_ms` |
   | `command` is missing | `command is required; the arguments are command, cwd and timeout_ms` |
   | `command` is not a string | `command must be a string, not a number` |
   | `cwd` is given and is not a string | `cwd must be a string, not a number` |
   | `cwd` does not pass `resolve_path` | `cwd is not a path: ` and the reason `resolve_path` gives |
   | `timeout_ms` is given and is not an integer; a boolean is not one | `timeout_ms must be an integer from 1 to D, not a string` |
   | `timeout_ms` is below 1 or above `D` | `timeout_ms must be an integer from 1 to D, not 60000` |

   The type is named in JSON's words: `string`, `number`, `boolean`, `null`, `array` or `object`. No value is repeated but a key cut to 64 characters and an integer. `cwd` goes through `resolve_path` (`src/vfs/paths.py:400`), the one gate for a caller's path, which makes it canonical and probes no storage; a directory that does not exist is the shell's to report. A `timeout_ms` above the host's deadline is refused and not lowered, as a `limits` value above the host's is (the memo's last paragraph). An empty `command` is passed on, and the shell answers it.

29. **Decided 2026-12-08: an accepted call is one call of the kernel and one projection.** `run = await call.fs.cli(command, cwd=str(canonical), authority=call.caller, limits=limits)`, where `limits` is `{"deadline_ms": timeout_ms}` when the argument was given and `None` otherwise. Then `tool_reply(run, to_call_tool_result(run, revision=call.revision, structured=False))`. Standard input is empty. Each call is a new shell, so nothing lasts from call to call but files. The reply for each ending:

   | Ending | Text | `isError` |
   |---|---|---|
   | The line printed and exited 0 | standard output, then standard error | false |
   | The line printed nothing and exited 0 | `(no output)` | false |
   | The line exited N, not 0 | the output, then `[exit code: N]` on a line of its own | false |
   | The output passed 32,768 characters | a head of standard output, one marker line, standard error whole, then the facts and the exit-code line (decision 33) | as the line ended |
   | The deadline passed | the output so far, the fact `vfs.timeout`, `[exit code: 124]` | true |
   | A budget ended the line | the output so far, the fact `vfs.budget_exhausted`, `[exit code: 137]` | true |
   | The line did not parse or held a refused word | the shell's message, the fact `vfs.invalid`, `[exit code: 2]` | true |
   | The kernel refused the call before the line started | the fact, `[exit code: 2]` | true |
   | A wrong argument (decision 28) | `cli: ` and one sentence | true |

   `isError` is `not run.success`, as the adapter has it (`src/vfs/mcp/adapter.py:99`). No reply of `cli` carries `structuredContent`, on any revision. The image capture of the earlier `cli` draft's decisions 5 and 6 is not built (Scope).

### The adapter and the renderer

30. **Decided 2026-12-08: the last line of a `Run` that did not exit 0 is `[exit code: N]`.** `_STATUS_LINE` becomes `"[exit code: {}]"` (`src/vfs/mcp/adapter.py:59`). Reason: the ruling of 2026-12-08.

31. **Decided 2026-12-08: a `Run` whose text would be empty replies `(no output)`.** `adapter.py` declares `_NO_OUTPUT: Final = "(no output)"` and uses it when the fitted text with its status line is the empty string. That is a line that exited 0, printed nothing and carries no fact. A reply is then never empty. It holds for every `Run`, a reply of `exec` included.

32. **Decided 2026-12-08: `to_call_tool_result` gains one keyword, `structured: bool = True`, and with `False` no payload is built.** The line `payload = _shown_payload(answer, fitted) if structured else None` (`src/vfs/mcp/adapter.py:98`) reads `if structured and carries` where `carries` is the revision's answer today. The `cli` handler passes `False`, so `Run.to_payload` is called zero times for a `cli` reply. Reason: the ruling that a `cli` reply carries text alone, because some clients show the structured copy in place of the text. What `True` yields for an answer that is not a `Run` is spec 2's decision 16, which also adds the keyword `pageable` after `structured`. It is built after this spec, under the same test, so `False` yields no structure for any answer.

33. **Decided 2026-12-08: a cut `Run` loses standard output first.** `fit_run` (`src/vfs/results/execution.py:152-166`) stops joining the streams. `render.py` gains `fit_streams(first: str, second: str, errors, *, budget, hint) -> FittedStreams`, a `NamedTuple` of `text`, `first_shown`, `second_shown` and `rows_remaining`, and `fit_run` calls it once with standard output and standard error.
   - Nothing is cut when the two streams and the facts fit the budget. The text is as today.
   - When standard error fits whole beside the marker at its widest and the facts: a head of standard output is kept, whole printed lines, then the marker line, then standard error whole, then the facts. The marker stands where the cut is.
   - When standard error does not fit even alone: standard output is dropped whole, a head of standard error is kept, whole printed lines, then the marker, then the facts.

   There is one marker in each case, the renderer's own (`src/vfs/results/render.py:385-388`), and it counts every character and every printed line removed, of both streams. `FittedRun.stdout` and `FittedRun.stderr` are the parts shown, and the docstring of `stderr` (`src/vfs/results/execution.py:142-143`) changes to say it is whole unless standard output is shown not at all. The text is still never longer than the unbudgeted text, and at most the budget whenever the marker and the facts fit. `Run.to_str(budget=...)` changes with it for an in-process caller, since there is one renderer. Reason: the ruling of 2026-12-08, and that a line's error message is what a reader of a cut reply needs most.

   **The line count of `render.py`.** The module is over the lint's ceiling of 1,000 lines (`tests/lint/test_code_shape.py:99`) and is held at its exact count, 1,119, in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:36`), where "a module that grows fails" (`tests/lint/allowlist.py:10-11`). `fit_streams` must live there, since it uses the renderer's private `_printed_lines`, `_marker` and `_with_marker` (`src/vfs/results/render.py:376`, `:385`, `:391`), as `fit_output` does (`:256-279`). The growth is kept to what the second stream adds: `fit_output` keeps its signature and `FittedOutput`, and its body becomes one call of `fit_streams` with an empty second stream, so the cut is written once. `fit_output`'s one caller under `src/` is `fit_run` (`src/vfs/results/execution.py:163`), which moves to `fit_streams`; `render_output` and `tests/results/test_render.py:1337` keep calling `fit_output`. The commit that adds `fit_streams` sets the entry of `src/vfs/results/render.py` in `MODULE_LINE_BASELINE` to the module's new exact count, which is the one way the lint admits the growth (Choices to confirm, 21).

### The log

34. **Decided 2026-12-08: the server logs to the `vfs.mcp` logger: one record at start, one for each tool call, one warning for anonymous callers on a network, and one word at DEBUG for a token made for another address.**
   - **Start, INFO.** `serving transport=%s addresses=%s tools=%s admitted=%s`. Over HTTP it is written after the listening socket is bound (decision 21), so a reader of the log that sees it may connect. Over stdio it is written after the arguments are checked and the list is built, before the first line is read. `addresses` is `served_address` of each list served (decision 14), in the order served, joined by commas, or `-` over stdio. `tools` is the name of every tool of every list served, in the order served, joined by commas. `admitted` is `tokens`, `anonymous` or `tokens,anonymous` over HTTP, and the caller's subjects over stdio.
   - **The start record's attributes.** The four values are also attributes of the record, under the same four names, so that a caller can write its own line from them and parse no message. `transport` is the string `stdio` or `http`. `addresses` is a tuple of strings, one for each list served, `/mcp` before `/mcp/verbs`, and the empty tuple over stdio. `tools` is a tuple of the tool names. `admitted` is a tuple: over HTTP `("tokens",)`, `("anonymous",)` or `("tokens", "anonymous")`, and over stdio the caller's subject names in the order of `subject_names`. Each string in them is escaped as the message's values are (below), so a line built from them cannot be forged either. No other record of `vfs.mcp` carries an attribute named `admitted`, so a handler tells the start record by it. The record says nothing of whether changes are refused: `serve` inspects no posture and reads no permission of `fs` (decision 7), so that is known to whoever built the file system and not to `serve`.
   - **No stream.** `serve` writes nothing to standard output or standard error. Every word it gives is a record on `vfs.mcp`, and a host or a command that wants a printed line writes its own from the start record's attributes.
   - **Warning.** When `allow_anonymous` is true and `host` is neither a loopback address nor `localhost`: `anonymous callers are admitted on %s, which is not this machine's own address; they hold what the posture gives everyone`.
   - **Call, INFO.** `call subjects=%s actor=%s client=%s tool=%s outcome=%s`. The five values are also attributes of the record, under the same names, for a handler that formats its own. `subjects` is `authority.subject_names` joined by commas (`src/vfs/authority.py:259-261`). `actor` is `authority.actor.sub`. `client` is the name and version the client sent in `clientInfo`, joined by `/`, and `-` when the request carries none. `tool` is the listed name. `outcome` is the handler's (decision 17), or `vfs.internal` or `vfs.cancelled` where the handler gave none (decision 19).

   Each value is escaped before it is written: every character that is not printable, and the space, becomes its backslash escape, so a subject that holds a line break cannot forge a second record. `client` is then cut to `CLIENT_FIELD_CHARACTERS: Final = 128`, since a client chooses it and a request may be 4 MiB. A record holds no argument, no path, no file content and no token. A request refused by the gate, and a call of an unknown tool, write no call record: neither reached a tool. Over stateless HTTP in the handshake era a request carries no `clientInfo`, so `client` is `-` there. Run: [b_front.out](research/studies/experiments/07-serve-front/b_front.out), "handler saw: client: None" at 2025-11-25 and "client: mcp/0.1.0" at 2026-07-28. No database row is written for a call: a row for each read would turn three calls in four into writes. The shipped verifier writes its own records on `vfs.mcp.auth`, a child of this logger, by spec 3's decision 18: one word at DEBUG for a refused token; a WARNING for a failed fetch of the key set, and one for a fetch that lands a set with no usable key, each at most one in 30 seconds; and an INFO when a usable key set is loaded after none was. For a refused request the server writes one record alone, the DEBUG word of decision 14 for a token made for another address; every other refusal of a token is in the verifier's records.

### Cancellation and shutdown

35. **Decided 2026-12-08: over HTTP nothing cancels a call, and the call's deadline is the stop.** With no session and one JSON body for each request, neither a dropped connection nor a cancel notice reaches a handler (What the code does today). A call that has started runs to its end or to its deadline. The writes of a call that ran to its end are kept. A verb call cut at its deadline has written the whole of its change or none of it, and its caller is told the change is in doubt (spec 2's decision 25). The deadline is the kernel's, `deadline_ms`, one number for every tool call. A `cli` call may lower it with `timeout_ms`. A verb call runs under it whole, and is cancelled and answered `vfs.timeout` when it passes, by spec 2's decision 25. Until [shell runtime termination](../2026-11-22-shell-runtime-termination/spec.md) bounds a verb's wait by the deadline, a line whose verb is waiting on storage can run past it; this spec adds no second clock. This is the memo's point 11 (Choices to confirm, 6).

36. **Decided 2026-12-08: over stdio a cancel reaches the line, and the server shields nothing.** A cancel notice, the end of input, and a stop each cancel the handlers in flight, a verb call's among them (spec 2's decision 25). Run: [c_stdio_stop.out](research/studies/experiments/07-serve-front/stop/c_stdio_stop.out), "handler: ended by CancelledError" in every such case, and the next call is answered. `run_line` cancels its machine and raises the cancel again. A verb that is writing at that moment follows the storage contract: it has changed nothing, or it has landed whole. The two shields that were considered are not taken. A shield around the whole line would make a cancel do nothing for up to the deadline. A shield around each write inside the shell host would change what a cancel of `fs.cli` does for every in-process caller, and would undo the termination spec's rule that an in-flight write is cancelled under the storage contract. A handler that must not be cut may shield itself, and the server does not prevent it. The memo's point 11 took the other side, "the shield is needed over stdio alone" (Choices to confirm, 7).

37. **Decided 2026-12-08: over stdio vfs reads standard input itself, so that a signal can stop the server while input stays open, and the reader and the run are handed what they read, what they write and what stops them.** `stdio.py` declares two things.

   ```python
   class StdinLines:
       """The lines of one descriptor, read by a thread that a stop never waits for."""

       def __init__(self, descriptor: int = 0) -> None: ...
       def __aiter__(self) -> StdinLines: ...
       async def __anext__(self) -> str: ...


   async def run_stdio(
       server: Server, *, lines: AsyncIterator[str], output: anyio.AsyncFile[str] | None, stop: anyio.Event
   ) -> None: ...
   ```

   `StdinLines` starts nothing when it is built. At the first line asked for, a daemon thread named `vfs-mcp-stdin` starts to read `descriptor` with `os.read`, 64 KiB at a time. It splits on the line feed and hands each line to a queue of size 1 on the event loop, and the iteration ends at the end of input. `run_stdio` passes `lines` and `output` to the SDK as `stdio_server(stdin=lines, stdout=output)`, runs the server over the two streams inside one `anyio.CancelScope`, and cancels that scope when `stop` is set. With `output=None` the SDK owns standard output, as it does when it is given none (`.venv/lib/python3.13/site-packages/mcp/server/stdio.py:162-180`). `serve` calls `run_stdio(server, lines=StdinLines(), output=None, stop=stop)`, and that one line is all of `serve` that names a descriptor. `serve` returns at the end of input, and at a stop.

   **The type handed to the SDK.** The SDK declares `stdio_server(stdin: anyio.AsyncFile[str] | None = None, stdout: anyio.AsyncFile[str] | None = None)` (`.venv/lib/python3.13/site-packages/mcp/server/stdio.py:162`), and reads `stdin` in two ways alone: `if not stdin` (`:174`) and `async for line in stdin` (`:187`). `AsyncFile` is a concrete class built over a blocking file, `AsyncFile.__init__(self, fp: IO[AnyStr])` (`.venv/lib/python3.13/site-packages/anyio/_core/_fileio.py:38`, `:70`), whose iteration reads that file in a worker thread (`:81-99`); that thread is what keeps a stop waiting (What the code does today), so `StdinLines` cannot be one. `run_stdio` therefore passes `typing.cast("anyio.AsyncFile[str]", lines)`, one cast, and no ignore comment. The cast carries a comment of two lines: `# The SDK annotates a file but only iterates it and tests its truth;` and `# a real file is read by a thread that a stop would wait on.` `StdinLines` defines neither `__len__` nor `__bool__`, so it is always true and `if not stdin` never takes the SDK's own reader. Run: [p_stdio_type.out](research/studies/experiments/07-serve-front/p_stdio_type.out), from [p_stdio_type.py](research/studies/experiments/07-serve-front/p_stdio_type.py) under ty 0.0.60: the bare `AsyncIterator[str]` is `invalid-argument-type`, "Expected `AsyncFile[str] | None`, found `AsyncIterator[str]`", and the call through the cast has no diagnostic. A class that subclassed `AsyncFile` was not taken: it would inherit `read`, `readline` and the rest, each reading a file it does not hold.

   Run: [c_stdio_stop.out](research/studies/experiments/07-serve-front/stop/c_stdio_stop.out). With the SDK's reader a signal leaves the process running. With a reader over `sys.stdin.buffer` the interpreter dies at exit, code -6, on the buffer's lock. With `os.read` on the descriptor every case exits 0 and prints `released`.

   The reason for the three arguments is the gate. Coverage is held at 100% (`pyproject.toml:194`, `scripts/ci.sh:77-78`) and is configured with `concurrency = ["thread"]` and no setting that measures a child process (`pyproject.toml:183-191`), so a line of `src/vfs/mcp/` that runs only in a child is a line the gate counts as never run. Under the parallel suite a worker's descriptor 0 is the null device, so a reader that could read descriptor 0 alone could be handed no line in process. Run: [l_in_process.out](research/studies/experiments/07-serve-front/stop/l_in_process.out), from [test_l_in_process.py](research/studies/experiments/07-serve-front/stop/test_l_in_process.py) under two workers: a test runs on its worker's main thread, descriptor 0 reads as empty, a reader over `os.pipe()` hands on its lines and ends, and a handler installed in process sees a raised SIGTERM and SIGINT and is put back. So every line of `stdio.py` and of the signal handling is reached by a test in process, over a pipe, an in-memory output and an event, and the child-process tests stay as the end-to-end proof and are relied on for no coverage. The coverage settings are not changed, and no line is excused with a pragma.

38. **Decided 2026-12-08: over HTTP a stop lets a request in flight finish for the length of a call's deadline and five seconds, and then cancels it.** uvicorn's `timeout_graceful_shutdown` is `math.ceil(D / 1000) + SHUTDOWN_GRACE_SECONDS`, with `SHUTDOWN_GRACE_SECONDS: Final = 5` in `http.py` and `D` the file system's `deadline_ms`. That is 35 seconds by default. `D` bounds a verb call as it bounds a line (spec 2's decision 25), so the grace covers both lists with no change. A verb call that outlasts its deadline, by the statement in flight or while it waits for a connection (spec 2's decision 25), is cancelled when the grace ends; on SQLite that cancel lands when the statement in flight ends. So `serve` returns at the grace's end, and on SQLite after the statement in flight at that moment. Run: [f_http_stop.out](research/studies/experiments/07-serve-front/stop/f_http_stop.out). A request shorter than the grace is answered 200 after the signal, and one longer is cancelled when the grace ends. The listener is closed at once, so no new request is taken. The grace counts no proof's wait. A request that waited on a fetch of the key set, up to 10 seconds (decision 12), and then ran a call to its deadline is cancelled when the grace ends. That takes a stop in the same seconds as a key set that is cold or has ended and a call that runs to its deadline. The grace is not raised for it, since a host's own verifier states no bound to raise it by.

39. **Decided 2026-12-08: a stop is SIGINT, SIGTERM, or a cancel of the task that awaits `serve`, and after each the host's own cleanup runs.**
   - **Signals.** `server.py` declares `stop_on_signals(stop: Callable[[], None]) -> ContextManager[None]`. On the main thread it installs one handler for SIGINT and SIGTERM, which asks the running loop to call `stop` with `call_soon_threadsafe`, and at exit it puts the earlier handlers back. Off the main thread it installs nothing, since Python allows no handler there, and the cancel is the stop. `serve` makes one `anyio.Event`, enters `stop_on_signals(event.set)` before the transport starts, and hands the event to the run: `run_stdio` cancels its scope when it is set (decision 37), and the run over HTTP sets uvicorn's `should_exit`. `serve` then returns normally.
   - **uvicorn is given no handler of its own.** `http.py` runs a subclass of `uvicorn.Server` whose `capture_signals` installs nothing. Left as shipped, uvicorn's handler reads a second SIGINT as a forced exit (`.venv/lib/python3.13/site-packages/uvicorn/server.py:349-353`): it stops waiting for the requests in flight, cancels none of them, and skips the shutdown of the lifespan (`:307-308`, `:319-323`), so `serve` could return, and the host could close the file system, under lines still running. Run: [m_second_signal.out](research/studies/experiments/07-serve-front/stop/m_second_signal.out). With uvicorn's handlers installed, two SIGINTs leave `force_exit` true and a traceback at exit. With none of uvicorn's, the request in flight is answered 200, `force_exit` is false, and the exit is clean.
   - **A second signal.** It sets an event that is already set and changes nothing. The stop that the first signal began runs to its end, bounded over HTTP by the grace of decision 38 and, on SQLite, the statement in flight at the grace's end. A host that must stop sooner cancels the task that awaits `serve`, or kills the process.
   - **A cancel.** Over HTTP the server runs in a task of its own that `serve` awaits under a shield. A cancel of `serve` asks for the same graceful stop, waits for the server to finish, and raises the cancel again, the same exception. Over stdio the cancel ends the scope.
   - **What is released.** The listener, the two session managers and the signal handlers. `fs` is not closed.

   Run: [f_http_stop.out](research/studies/experiments/07-serve-front/stop/f_http_stop.out). With the vfs handlers every case exits 0, the port is closed afterwards, and `released` is printed by the code after `serve`. The cancel case prints "run raised CancelledError after its stop". That probe ran with uvicorn's handlers installed inside the vfs handlers; the shape decided here, with none of uvicorn's, is the second case of [m_second_signal.out](research/studies/experiments/07-serve-front/stop/m_second_signal.out).

40. **Decided 2026-12-08: the server sends no progress and, over HTTP, carries no cancellation, and this is a named departure from the constitution's Article 5.** The article says "Long-running ops expose progress and cancellation when the transport allows. MCP surfaces MUST carry them" (`context/standards/constitution.md:124`). Over stdio cancellation is carried (decision 36). Over HTTP the transport as ruled, no session and no stream, does not allow either. Progress is not sent on either transport: a notification needs a stream the HTTP shape does not hold, every tool call is bounded at its deadline, and one behaviour on both transports is the page's rule. The departure covers the `cli` tool and the verb tools alike: a line is bounded by `deadline_ms` (decision 27), and a verb call by the same number (spec 2's decision 25). A call can outlast the deadline by the statement in flight, or by the pool's timeout while it waits for a connection (spec 2's decision 25). The departure ends when a tool is served whose run is not bounded by the call's deadline and that wait, or when a streamed reply is ruled in.

### Limits

41. **Decided 2026-12-08: the limits are nine declared values, each owned in one place.** Six stand when this spec lands, and spec 2 adds the last three rows.

   | Limit | Value | Declared |
   |---|---|---|
   | Text of one reply | 32,768 characters | `RENDER_CHARACTER_BUDGET`, the renderer's |
   | A call's deadline, a line's and a verb call's | 30,000 ms, or the host's | `deadline_ms` (decision 27); a verb call runs under it by spec 2's decision 25, and a call cut there returns after the statement in flight, or after the pool's timeout while it waits for a connection |
   | A request's body over HTTP | 4 MiB | `REQUEST_BODY_BYTES` in `http.py` |
   | A request's headers over HTTP | 32 KiB | `HEADER_BYTES` in `http.py` |
   | A token | 16 KiB | `MAX_TOKEN_BYTES` (`src/vfs/authority.py:83`) |
   | A caller's name | 255 characters | `MAX_PRINCIPAL_ID_LENGTH` (`src/vfs/authority.py:79`) |
   | The structure of one reply of a verb tool | 4 MiB of compact JSON | `PAYLOAD_BYTE_BUDGET` in `adapter.py`, spec 2's decision 16 |
   | The rows of an answer one reply of a verb tool considers | 10,000 rows | `REPLY_ROWS` in `adapter.py`, spec 2's decision 16 |
   | The rows a verb call asks the kernel for, where the verb has an argument that bounds them | 1,000 rows | `WIRE_PAGE_ROWS` in `verbs.py`, spec 2's decision 18 |

   None bounds the corpus, the number of callers or the number of calls. The page of 1,000 rows is both the default and the largest page: a `limit` left out or above it is lowered to 1,000 for `ls`, `tree` and `glob`, a `limit` above it is refused for `search` and `traverse`, and so is a `max_count` above it for `glob`; the next page of a listing is asked for with `after` (spec 2's decision 18). A reply whose text or structure would pass its budget holds fewer whole rows, and gives the key of the next page or a warning that counts the rows it left out (spec 2's decision 16). The server sets no limit on connections, on calls at once, or on calls a second: the page leaves rate and quota to a gateway. Over stdio there is no body cap, since the client is the process that started the server.

## Cost

The multiplier is per verb call: 150,000 tool calls a day, about 5 a second and about 20 a second at peak. The server adds no statement, no lock, and no structure that grows with the corpus, the callers or the calls.

- **Statements.** Zero. The gate, the caller, the check of arguments, the reply and the record touch no storage. Everything a call costs in the database is the kernel's, under the call's own caller.
- **Locks.** None taken and none held. No state is shared between two requests but the tool lists and the two accepted sets, which are frozen at start. A read never waits on anything the server holds.
- **Proofs.** One for each HTTP request that carries a token. Run: [b_front.out](research/studies/experiments/07-serve-front/b_front.out). A handshake-era client cost 5 proofs for one list and two calls, which is one a call and three a connection (`initialize`, its notice, the list). A modern client cost 4. At 1,000 people and at most 5 sessions each a day, connections add 5,000 × 3 = 15,000 requests, so about 165,000 proofs a day, and about 22 a second at peak. What one proof costs is spec 3's. Its Cost table gives 102 µs for a proof whose key is held, measured on one four-core machine by its probe C, so 165,000 proofs are about 17 seconds of CPU a day, and such a proof has no `await`.
- **Requests waiting on a proof.** This is costed per lock: everyone who waits, times how long (decision 12). A token whose key is in the kept set never waits. While a token arrives in every minute, the refresh from 240 seconds runs behind the call that started it and lands before the set ends at 300 (spec 3's decision 14), so no request waits. After five minutes with no token the kept set has ended, and the requests that arrive during the next fetch wait for it, as at a cold start: with the endpoint answering, one fetch of about 0.1 second, which at the peak rate of 22 a second holds about 2 requests and on a server that was quiet for five minutes holds fewer; this recurs at most once in each quiet spell of five minutes or more. At a rotation one fetch of about 0.1 second holds about 2 requests at peak. The worst case is a key endpoint that hangs at a cold start, after five quiet minutes, or at a new `kid`: 22 requests a second for 10 seconds is 220 requests, each waiting at most 10 seconds, and then at least 20 seconds in which such a token is refused with no wait. Each waiting request holds its headers, at most 32 KiB, and unread body of at most 64 KiB and one further read, which is 256 KiB on asyncio's own loop (CPython 3.13, `asyncio/selector_events.py:768`). So the most held is 220 × 352 KiB = 77,440 KiB, about 76 MiB, and with requests of ordinary size it is about 220 KiB. No request whose key is held, and no request with no token, waits behind them. The arrival rate is a gateway's to bound and not the server's.
- **Per request, before the tool.** One pass over the headers, bounded at 32 KiB. Two set lookups. One comparison of the token's `aud` with one string, over at most the 16 KiB a token holds (decision 14). Two `Principal` objects and one `Authority`. One dictionary lookup for the tool. At most three argument checks and one `resolve_path` over a `cwd` of at most 1,024 bytes (`src/vfs/paths.py:41`).
- **Memory for each request.** The body, at most 4 MiB over HTTP, held by the SDK while it parses, and the parsed objects beside it. The reply, at most 32,768 characters, which is at most 131,072 bytes of UTF-8, and its JSON frame. A request refused by the gate asks for none of the body, zero `receive` calls, and holds only what uvicorn read unasked, at most 320 KiB (decision 12). At 20 calls a second and tens of milliseconds a call, one or two requests are in memory at once. The worst case for bodies is the number of open connections times 4 MiB, which the server does not bound and a gateway does. Over HTTP a call runs on after its connection is gone (decision 35), so the calls in flight are the arrival rate times the deadline and not the open connections: at the peak of 20 a second, 600 if every call ran to a 30-second deadline, a line holding at most its `output_bytes` and its machine's memory, and a verb call what its verb builds (spec 2's Cost). A cap on connections does not bound them, and a gateway's limit on rate does. With `allow_anonymous=True` that worst case is open to anyone who can reach the port, and the page's advice to put a proxy in front covers it.
- **The cut of a long reply.** `fit_streams` makes one pass over the stream it cuts and one count of line feeds over the stream it drops. Both are bounded by the line's `output_bytes` budget, 16 MiB, as today's single pass is. `fit_output` adds one call around it and no pass.
- **The record.** One for each call. Over HTTP it is at most 255 + 255 + 128 characters of values and under 100 of fixed text, so under 1 KiB, and about 100 bytes in the common case. 150,000 a day is 15 MB a day in the common case and at most 150 MB. Over stdio a caller may have 64 subjects (`src/vfs/authority.py:75`), so a record is at most 64 × 256 characters, about 16 KiB.
- **At start.** One definition and one schema dictionary for each tool, built once. One description of at most 1,384 characters. One `served_address` string for each list served, at most two, and one start record whose attributes hold them and the tool names.
- **The reader of standard input.** One thread and one queue of one line. A line has no cap over stdio, so the bytes held are the longest line the client sends.
- **Shutdown.** Bounded: the deadline and five seconds, 35 by default, and on SQLite the statement in flight at the grace's end.
- **Import.** `import vfs` is unchanged at 709 modules. A process that serves loads 1,079.
- **Install.** 22,728 KiB more on disk for every install (decision 3).

## Left as it is

- The Python call `fs.cli(line, *, cwd, stdin, limits, authority)` keeps its signature. Only `limits` gains a name it accepts.
- `authority_from_token` and the verifier, which are spec 3's. `serve` makes no proof and fetches no key set at start. Spec 3's choice 8 takes the same side, and its decision 24 gives the protocol no method to warm a verifier. So the first token after a start pays the first fetch, and so does the first after five minutes with no token (decision 12).
- The kernel's rules for who may do what. The server adds none, inspects no posture, and refuses no open file system.
- The SDK's negotiation, framing, body cap and OpenTelemetry middleware.
- The Rust engine. `SHELL_BUDGETS` in the extension does not gain `deadline_ms`.
- `PAYLOAD_ERROR_BUDGET`, the revision sets and the budget check of the adapter.

## Tests

Written before the code, each at the layer the behaviour lives. None asserts a clock. A test that waits on a child process carries a deadline of its own and kills the child when it passes. Every line under `src/vfs/mcp/` is reached by a test that runs in process: the gate measures no child (decision 37), so the tests that start one are the end-to-end tier and none of them is relied on for coverage. `tests/support/asgi.py`, beside the tree's other shared helpers, holds two: `call_asgi(app, method, path, headers, body)`, which drives an ASGI application in process and returns the status, the headers, the body and the number of `receive` calls; and `CountingVerifier`, which maps fixed token strings to claims and counts its calls.

`tests/mcp/test_serve_arguments.py`:

- `test_serve_refuses_each_setting_that_cannot_work`, one case for each condition of each row of decision 8's table, with the condition's words as the case's id; the `tools` row alone is five cases. Among them: a wildcard `host` with `allowed_hosts` and no `public_url`; `host="[::1]"`; `host="fe80::1%eth0"`; `authorization_servers` with no `token_verifier`; and a `token_verifier` that has no `verify_token`. Each asserts `ValueError`, that the message begins with the argument's name, zero sockets bound, zero uvicorn servers built and zero reader threads started.
- `test_serve_over_stdio_hands_the_run_a_reader_of_descriptor_0_and_no_output`. With `run_stdio` replaced in `vfs.mcp.server` by a recorder, `serve(fs, transport="stdio")` calls it once, with a `StdinLines` of descriptor 0, `output=None` and an event, and zero threads were started.
- `test_serve_refuses_a_system_authority_and_a_system_default`.
- `test_a_bare_string_is_refused_where_a_collection_is_wanted`.
- `test_tools_chooses_the_lists_on_each_transport`, the eight cells of decision 18's table, with a stand-in `verbs_list` that holds two tools.
- `test_a_named_list_with_no_tool_is_refused_and_an_unnamed_one_is_not_routed`.
- `test_each_list_is_built_once_at_start_and_never_for_a_request`. Two stand-in builders count their calls: one each when `serve` starts, and still one each after ten requests. A spy on `fs.capabilities` counts zero calls for the ten requests.

`tests/mcp/test_callers.py`:

- `test_the_stdio_caller_is_local_mcp_with_no_authority`.
- `test_an_authority_that_is_its_own_actor_acts_through_local_mcp`, and `test_an_authority_that_names_another_actor_is_kept`.
- `test_a_request_with_no_header_is_anonymous_only_when_admitted`.
- `test_a_request_with_a_header_is_never_anonymous`, over: a bad token, two headers, the `Basic` scheme, an empty token, a token one character over 16 KiB, and no verifier. Each is 401 `invalid_token` with `allow_anonymous` true and false. The verifier's count is 1 for the bad token and 0 for the rest.
- `test_a_verifier_that_raises_is_a_failed_proof_and_its_message_is_not_logged`. A second set of cases has the verifier return `None`, `5`, a string and a list: each is 401 `invalid_token` and not 400, the door is called zero times, and one ERROR record names the type and nothing else.
- `test_proven_claims_that_cannot_be_a_caller_are_a_400`, with the subjects `system`, `anon` and the empty string.
- `test_a_proven_token_is_held_to_the_address_it_was_sent_to`. With `address="https://files.example.com/mcp"`: claims whose `aud` is that string, and claims whose `aud` is an array that holds it, give an authority. Claims whose `aud` is the verbs address, the string with a trailing `/`, the string with another letter case in its host, the string with `:443` spelled out, absent, a number, an object, or an array of numbers are each 401 `invalid_token` in the words of a failed proof. The verifier's count is 1 for each, the door's is 0 for each refusal, and each refusal writes one DEBUG record with no claim in it.

`tests/mcp/test_gate.py`, through `call_asgi`:

- `test_the_gate_checks_host_then_origin_then_method_then_credentials`. A request wrong in all four ways is 421; with the host mended, 403; then 405 with `Allow: POST`; then 401. The verifier's count is 0 for the first three, and `receive` calls are 0 for all four.
- `test_a_refused_request_reads_no_body`, with a body one byte over the cap and no token: 401 and zero `receive` calls.
- `test_a_host_and_an_origin_match_exactly_in_any_letter_case`.
- `test_a_loopback_bind_accepts_its_three_names_and_a_public_url_adds_its_own`, including the bare host at the scheme's own port.
- `test_a_request_with_no_origin_is_accepted`.
- `test_the_challenge_names_the_document_only_when_a_server_is_named`, the three rows of decision 23's table.
- `test_the_metadata_document_names_its_own_address_and_needs_no_token`, at both paths, with 404 when no server is named and 405 for `POST`.
- `test_a_body_over_the_cap_is_a_413_and_reaches_no_handler`, with a good token, counting handler entries.
- `test_a_trailing_slash_is_a_404_and_not_a_redirect`.
- `test_no_response_carries_a_session_id`, over an `initialize`, a list and a call in each era.
- `test_no_refusal_repeats_anything_the_request_sent`, with a canary in the host, the origin, the token and the body.
- `test_a_request_waiting_on_its_proof_delays_no_other_and_has_asked_for_no_body`. A verifier holds the proof of one token on an event. While it is held, a request with a second token and a request with no token are each answered, the first request has made zero `receive` calls, and its handler has been entered zero times. Once the event is set, it is answered 200.
- `test_served_address_writes_each_case`. With no socket and no server: `public_url="https://files.example.com"` and `"https://files.example.com/"` each give `https://files.example.com/mcp` and `https://files.example.com/mcp/verbs`, whatever `host` and `port` are; a `public_url` with another letter case or an explicit `:443` is kept as written; no `public_url` gives `http://127.0.0.1:8000/mcp` at the defaults and `http://localhost:8000/mcp/verbs` for `localhost`; `::1` gives `http://[::1]:8000/mcp` and `2001:db8::1` gives `http://[2001:db8::1]:8000/mcp`; and `0.0.0.0`, `::`, the empty string and port 0 with no `public_url` each give the string of decision 14's last case and raise nothing.
- `test_the_address_a_token_is_held_to_is_the_resource_of_the_metadata_document`. For `public_url` given, given with a trailing `/`, and left out, at both paths: the string handed to `request_caller` equals the `resource` member that the metadata document at that path serves, and both equal `served_address` of that path. A request that carries `Host` of an `allowed_hosts` value, `X-Forwarded-Host`, `X-Forwarded-Proto` and `Forwarded` is held to the same string.
- `test_a_scope_that_is_not_http_reaches_no_handler`. A `websocket` scope at `/mcp`, driven through the application and through the gate alone, enters the handler zero times and calls the verifier zero times.

`tests/mcp/test_protocol.py`, through the SDK's `Server.run` over two in-memory streams:

- `test_an_unknown_tool_is_a_protocol_error_and_runs_no_handler`, with zero call records.
- `test_a_handler_that_raises_is_answered_in_fixed_words`, where the exception's message is a canary found in no reply and no record.
- `test_a_cancelled_call_leaves_one_record_with_the_outcome_cancelled`. A handler waits on an event, the call is cancelled, and the records of that call are counted: one, with `outcome` `vfs.cancelled`. The cancel that reaches the caller is the same exception object.
- `test_one_record_is_written_for_each_call_and_holds_no_argument`. A canary is placed in the command, the `cwd`, a file's content and the token, and is found in no record of any logger.
- `test_the_outcome_is_ok_or_the_first_fatal_kind_or_the_first_warning`, the three branches of decision 17.
- `test_a_value_with_a_line_break_cannot_forge_a_record`, and `test_the_client_field_is_cut_to_128_characters`.
- `test_the_list_is_private_and_not_kept_on_the_newest_revision`.
- `test_a_modern_call_runs_the_list_handler_zero_times`.
- `test_the_server_offers_tools_alone`: `resources/list` and `prompts/list` are method-not-found, and the capabilities hold `tools` alone.
- `test_the_instructions_fit_4096_characters`.

`tests/mcp/test_cli_tool.py`:

- `test_the_definition_is_closed_and_states_four_hints`, and `test_the_definition_is_shaped_by_revision`.
- `test_the_description_fits_its_budget_at_the_widest_deadline`.
- `test_each_wrong_argument_is_answered_in_words_and_runs_no_line`, the seven rows of decision 28, with `fs.cli` called zero times.
- `test_a_timeout_at_the_hosts_deadline_runs_and_one_above_is_refused`, on a file system built with `shell_budgets={"deadline_ms": 5_000}`.
- `test_cwd_is_canonical_before_the_line_starts`, where `cwd="notes/../notes/"` makes `pwd` print `/notes`.
- `test_each_ending_of_a_line_has_its_reply`, the nine rows of decision 29.
- `test_a_cli_reply_carries_no_structure_on_any_revision`, with `Run.to_payload` called zero times.
- `test_a_host_call_is_no_command_of_a_line`: `destroy`, `set_posture`, `add_member` and `add_mount` each end 127. Run today: [g_host_calls.out](research/studies/experiments/07-serve-front/kernel/g_host_calls.out). This carries decision 7 of the earlier `cli` draft.
- `test_a_line_grants_and_revokes_where_its_caller_may_and_nowhere_else`. The three callers of [k_access_and_search.out](research/studies/experiments/07-serve-front/kernel/k_access_and_search.out), through the handler: the caller with `read_write` grants and revokes, and the grant row is there and then gone; the caller with `read` and the anonymous caller are refused, the records' outcomes are `vfs.permission_denied` and `vfs.unauthenticated`, and the grant rows are as they were.
- `test_every_command_the_description_names_is_a_command_on_a_default_file_system`. Each name the description lists, `search` among them, is found by `which` or answers `--help`, and none ends 127.

`tests/mcp/test_adapter.py`, changed and added:

- The five nodes that hold `[exit status: N]` (`tests/mcp/test_adapter.py:133`, `:148`, `:171`, `:235`, `:343`) keep their bodies and take the new words, and `test_a_nonzero_exit_ends_the_text_with_the_exit_code_line` is added beside them.
- `test_a_line_that_exits_zero_has_no_status_line` (`:151`) and the nodes of `tests/results/test_execution.py` that pin a head of the joined streams (`:186-210`) are changed with decisions 31 and 33: a silent success is `(no output)`, and a cut keeps standard error.
- `test_the_adapter_names_its_extra_when_mcp_types_is_missing` (`:416`) is deleted with the guard it tested. `test_the_extra_admits_only_the_mcp_types_minor_whose_revisions_are_placed` (`:253`) reads the `mcp-types` line of `dependencies` in place of the extra, and is renamed `test_the_core_admits_only_the_mcp_types_minor_whose_revisions_are_placed`.
- `test_a_silent_success_replies_no_output`, for a `cli` line and an `exec` run.
- `test_structured_false_builds_no_payload`.

`tests/results/test_execution.py` and `tests/results/test_render.py`:

- `test_a_cut_run_keeps_standard_error_whole_and_cuts_standard_output`. The marker's counts equal the characters and lines removed.
- `test_a_run_whose_standard_error_alone_does_not_fit_drops_standard_output`.
- `test_a_fitted_run_is_never_longer_than_the_whole_and_fits_the_budget`, over every budget from 1 to the whole length.
- `test_fit_streams_counts_what_it_shows`.
- `test_fit_output_counts_what_it_shows` (`tests/results/test_render.py:1337`) stays unedited and green, since `fit_output` keeps its signature and its text with one stream (decision 33).

`tests/lint/allowlist.py`: the entry `"src/vfs/results/render.py"` of `MODULE_LINE_BASELINE` (`:36`) is set to the module's exact count after decision 33, and `tests/lint/test_code_shape.py` then holds it there unedited.

`tests/shell/test_budgets.py` and `tests/shell/test_host.py`:

- `test_deadline_ms_is_a_budget_a_host_sets_and_a_call_lowers`. A value above the host's is refused with the `RAISED` words and exit code 2, and the machine is never built.
- `test_the_extensions_budgets_are_the_hosts_less_the_deadline`, replacing the two equalities at `tests/shell/test_budgets.py:100-101`: the extension's names are the host's less `deadline_ms`, and `BUDGETS` is `LIMITS | {"fuel", "deadline_ms"}`.
- `test_a_lowered_deadline_ends_a_loop_with_timeout_and_124`.

`tests/base/test_authority.py`: `test_the_file_system_shows_its_default_authority`. `tests/shell/test_budgets.py`: `test_the_file_system_shows_its_shell_budgets_and_they_cannot_be_written`. `tests/test_sync.py`: `test_the_facade_shows_its_default_authority_and_its_shell_budgets`.

`tests/mcp/test_stdio.py`, each in process, over `os.pipe()`, an in-memory text stream wrapped with `anyio.wrap_file`, and an `anyio.Event`:

- `test_the_reader_starts_no_thread_until_a_line_is_asked_for`.
- `test_the_reader_hands_on_each_line_and_ends_at_end_of_input`. Three lines are written in two writes that split the third, and the write end is closed: three lines are handed on, in order, and the iteration ends.
- `test_the_reader_holds_one_line_until_it_is_taken`. With four lines written and none taken, the queue holds one.
- `test_the_run_answers_a_list_and_a_call_over_a_pipe`. An `initialize`, a `tools/list` and a `tools/call` are written to the pipe, and three replies are read from the in-memory output, each a line of JSON-RPC.
- `test_a_stop_ends_the_run_while_the_pipe_stays_open`. The event is set with the write end open: `run_stdio` returns, and a handler that was running ended by a cancel.
- `test_end_of_input_ends_the_run`.

`tests/mcp/test_stop.py`, each in process:

- `test_the_signal_handlers_are_installed_on_the_main_thread_and_put_back`. Inside `stop_on_signals`, `signal.raise_signal` of SIGTERM and of SIGINT calls `stop` once each; after it, `signal.getsignal` returns the earlier handler for both.
- `test_no_handler_is_installed_off_the_main_thread`. Entered in a second thread, it leaves `signal.getsignal` as it was.
- `test_a_second_signal_changes_nothing`. With `serve` running over HTTP in process and one request held on an event, SIGINT is raised twice: the listener is closed, the held request is answered 200 once its event is set, the handler was cancelled zero times, and `serve` returns after the reply.
- `test_uvicorn_is_given_no_signal_handler`. While `serve` runs over HTTP, `signal.getsignal` for both signals is the handler of `stop_on_signals`.

`tests/mcp/test_serve_stdio.py`, the end-to-end tier, each through the SDK's own client starting a child process, and none relied on for coverage:

- `test_the_sdk_client_lists_and_calls_cli_over_stdio`. The list holds `cli` alone. A call of `echo hi > /a.md && cat /a.md` replies `hi`. A second call does not see a variable the first set.
- `test_the_stdio_call_ran_as_local_mcp`, read from the version row the write made.
- `test_standard_output_carries_protocol_lines_alone`: every line the child wrote there parses as JSON-RPC.
- `test_a_cancel_notice_ends_a_running_line_and_the_next_call_is_answered`.
- `test_a_write_cut_by_a_cancel_changed_nothing_or_landed_whole`, with a barrier at the storage's commit seam and the cancel placed before it and after it. The file is absent in the first case and whole in the second.
- `test_end_of_input_returns_serve_and_leaves_the_file_system_open`.
- `test_a_signal_stops_the_stdio_server_while_its_input_stays_open`, SIGTERM and SIGINT: the child exits 0 and prints the marker its `finally` writes.

`tests/mcp/test_serve_http.py`, each against `serve` in process, but for the one test named as a child. Each takes its port from a socket bound to port 0 and closed, starts `serve`, and waits for the start record of decision 34 under a deadline of its own; a bind that fails because the port was taken in between is tried again on a new port.

- `test_the_sdk_client_lists_and_calls_cli_over_http_in_each_era`. The negotiated revisions are 2025-11-25 and 2026-07-28, the reply is the same text, and the verifier's count equals the number of requests.
- `test_interleaved_callers_each_see_their_own_files_and_never_anothers`, the leak test. Three callers share one server: two tokens and the anonymous caller. Each named caller owns one file the other may not read, and one further file is readable by everyone. Fifty calls for each are sent interleaved on concurrent connections. Every reply to a named caller holds its own file and never the other's, no reply to the anonymous caller holds either private file, and each call record names its own subject. It runs once with a verifier that yields to the event loop inside each proof, so a caller kept anywhere but on its own request would cross.
- `test_a_revoked_grant_is_refused_on_the_next_request`, on one open connection.
- `test_a_request_as_curl_sends_it_is_answered`, with no handshake and no revision header.
- `test_a_token_of_the_largest_size_reaches_the_verifier`, through uvicorn and its header limit.
- `test_a_token_for_one_address_is_refused_at_the_other`, the leak test of decision 14. One server serves both lists, with a stand-in `verbs_list`, and its verifier is a `PyJWTVerifier` given both audiences. A token signed for `/mcp/verbs` that sends `grant /a carol read` to `/mcp` is 401: the handler is entered zero times, `fs.cli` is called zero times, and the grant rows are as they were. A token signed for `/mcp` sent to `/mcp/verbs` is 401 with zero verb calls. Each token is answered 200 at its own address. A token whose `aud` array holds both addresses is answered 200 at both. The two 401s equal, header for header and byte for byte, the 401 of a token with a bad signature.
- `test_a_signal_stops_the_http_server_and_the_code_after_serve_runs`, in a child process, the end-to-end proof of what `tests/mcp/test_stop.py` holds in process: exit code 0, the marker printed, the port closed, for one SIGTERM and for two SIGINTs.
- `test_a_request_in_flight_is_answered_after_a_stop`, and `test_a_cancelled_serve_closes_its_listener_and_raises_the_same_cancel`.
- `test_a_dropped_connection_does_not_stop_a_line_and_its_write_is_kept`. A call whose line writes a file and then waits is sent, and the client closes its socket: the handler was cancelled zero times, the file is there when the line ends, and the call's record is written.
- `test_a_cancel_notice_over_http_ends_nothing`. A `notifications/cancelled` for a request in flight is answered 202, and the handler of that request runs to its end.
- `test_the_grace_is_the_deadline_and_five_seconds`. The `timeout_graceful_shutdown` handed to uvicorn is 35 on a default file system and 10 on one built with `shell_budgets={"deadline_ms": 5_000}`.
- `test_a_request_past_the_grace_is_cancelled_and_serve_returns`. With `SHUTDOWN_GRACE_SECONDS` replaced by 0 and a `deadline_ms` of 1, a request held on an event is cancelled once at the stop, its record says `vfs.cancelled`, and `serve` returns.
- `test_a_bind_that_fails_raises_before_anything_starts`. With the port held by another socket, `serve` raises `OSError`, zero records are written and zero threads started.
- `test_the_family_is_ipv6_for_a_host_that_holds_a_colon`. `listen_family` is `AF_INET` for `127.0.0.1`, `localhost`, `0.0.0.0` and the empty string, and `AF_INET6` for `::1`, `::` and `2001:db8::1`. It opens no socket, so it runs on every machine and reaches both arms of the rule.
- `test_each_ipv4_host_form_is_bound_and_answers`. `host` is `127.0.0.1`, `localhost`, and, each with `public_url=f"http://127.0.0.1:{port}"`, `0.0.0.0` and the empty string. The listening socket is `AF_INET`, and a `tools/list` sent to `127.0.0.1` is answered 200.
- `test_an_ipv6_host_is_bound_as_ipv6_and_answers`, marked `ipv6`. `host` is `::1`, and `::` with `public_url=f"http://[::1]:{port}"`. The listening socket is `AF_INET6` with `IPV6_V6ONLY` 1, and a `tools/list` sent to `::1` with `Host: [::1]:<port>` is answered 200. For `::` a connection to `127.0.0.1` at the same port is refused. The marker `ipv6` is registered in `pyproject.toml` beside the engine markers, and `pytest_collection_modifyitems` in `tests/conftest.py` deselects it, as it deselects an engine leg with no URL, where `socket.socket(socket.AF_INET6, socket.SOCK_STREAM)` raises `OSError`; that is tried once for each collection. No line of `src/` is reached by this test alone, so a machine with no IPv6 keeps coverage whole.
- `test_anonymous_callers_on_a_network_address_are_warned_of_once`.
- `test_the_start_record_names_transport_addresses_tools_and_who_is_admitted`. Over HTTP with both lists, a verifier and `allow_anonymous=True`, the one start record's message is decision 34's, and its attributes are `transport == "http"`, `addresses` the tuple of the two `served_address` strings, `tools` the tuple of the tool names in the order served, and `admitted == ("tokens", "anonymous")`; with no verifier `admitted` is `("anonymous",)`. Over stdio, with `run_stdio` replaced by a recorder, the record is written once before the recorder is called, with `transport == "stdio"`, `addresses == ()`, `tools == ("cli",)` and `admitted == ("local_mcp",)`. No other record of `vfs.mcp` in either run has an attribute `admitted`, and over HTTP `capfd` reads nothing from descriptor 1 or descriptor 2 while the records are kept by a handler of the test's own.

`tests/test_package.py`:

- `test_importing_vfs_loads_no_serving_module`: in a fresh interpreter, after `import vfs`, none of `vfs.mcp`, `mcp`, `mcp_types`, `starlette`, `uvicorn`, `anyio`, `jwt` and `cryptography` is in `sys.modules`. It replaces `test_importing_vfs_loads_no_mcp_types` (`tests/test_package.py:112`).
- `test_core_identity_imports_without_the_serving_extra` (`tests/test_package.py:82`) is renamed `test_core_identity_imports_with_every_serving_module_blocked`. It keeps its body as spec 3 extended it, and the names it blocks (`tests/test_package.py:86`) become the eight of decision 5 and `joserfc`.
- `test_the_serving_package_names_its_extra_when_the_library_is_missing` (`tests/test_package.py:97`) is deleted with the guard it tested.
- `test_vfs_mcp_exports_serve_beside_the_verifier`.

No storage changes, so there is no Postgres leg. The leak test runs on the default storage; the rights it exercises are the kernel's and are held on both engines by the kernel's own suite.

## Scope

In:

- `src/vfs/mcp/`: `__init__.py`, `adapter.py`, `tools.py`, `cli_tool.py`, `verbs.py` (the two empty names), `callers.py`, `protocol.py`, `http.py`, `stdio.py`, `server.py`. `auth.py` loses its import guard, after spec 3 has landed, and nothing else. `adapter.py` takes the four changes named under "Builds on", ahead of spec 2's four.
- `src/vfs/shell/host.py`: the `deadline_ms` budget.
- `src/vfs/base.py` and `src/vfs/sync.py`: the two read-only properties.
- `src/vfs/results/execution.py` and `src/vfs/results/render.py`: the cut that spares standard error. `tests/lint/allowlist.py`: the line count of `render.py` (decision 33).
- `pyproject.toml` and the lock: the six dependency lines, the extra removed, and the marker `ipv6` added to `markers` (`pyproject.toml:175-181`). The coverage settings (`pyproject.toml:183-195`) are not changed.
- `tests/conftest.py`: `pytest_collection_modifyitems` also deselects the `ipv6` marker where no IPv6 socket can be opened (decision 21, Tests).
- The tests named above.

Out, and where each stays:

- **The verb tools**, their schemas, hints, structured answers and their arguments' checks. [Spec 2](spec-2-the-verbs-are-served-as-tools-at-a-second-address.md).
- **The verifier's arguments, the key set, the leeway, and the rule from claims to an authority.** [Spec 3](spec-3-the-token-verifier-takes-a-key-set-by-url-and-a-leeway.md).
- **The `vfs serve` command**, what it prints, its options and its exit codes. [Spec 8](spec-8-vfs-serve-is-one-command.md). One thing is handed to it by decision 14: the verifier the command builds must hold, for each address it serves, that address's string, `<public URL>/mcp` for `cli` and `<public URL>/mcp/verbs` for the verb tools, built from `--public-url` less one trailing `/`, or from `http://`, `--host` and `--port`, which is `served_address` of each path (decision 14). Two more things are given to it: `served_address` itself, so that the command writes the string by the rule `serve` uses, and the start record's attributes (decision 34), from which it writes its own line. Spec 8 decides how: `--audience` given more than once, the audiences derived from the public URL and the lists served when `--audience` is left out, or one `--audience` with `cli` served alone. This spec decides none of them, and `serve` takes no audience argument.
- **The seven folded directories of [the folding list](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md), section 1.** (1) The earlier draft of serve: carried here, less `allow_open`, the posture inspection, resources and the listing page. (2) The earlier `cli` draft: carried here, less the image capture. (3) [The wire adapter's later landings](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md): spec 2 carries two of them and no more, landing 2, a verb's structured answer, and landing 4, the tool list and its schemas (its Scope). Landing 3, the media blocks, resource links and the `vfs://` codec, and landing 5, reading a reply back into an answer, are carried by no spec of this plan and stay with that source spec. (4) [The attested members of a room](../2026-11-25-a-trusted-subsystem-names-the-members-of-a-room-and-the-authority-says-attested/spec.md): out, and it stays in its directory; no door of this spec builds an attested authority. (5) [A payload never raises on bytes outside a row](../2026-12-04-a-payload-never-raises-on-bytes-outside-a-row/spec.md): out here, since a `cli` reply builds no payload; spec 2's decision 17 builds it. (6) [The verifier's key set and leeway](../2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/spec.md): spec 3. (7) [A run read from a payload with a bad field](../2026-12-07-a-run-read-from-a-payload-with-a-bad-field-does-not-read-as-success/spec.md): out, and it stays in its directory, with landing 5; the server writes replies and reads no payload back.
- **[A budget refusal names the budget that was spent](../2026-12-08-a-budget-refusal-names-the-budget-that-was-spent/spec.md).** Out. A line ended by a budget replies with the fact the kernel gives it today, and that spec changes the fact's words in the kernel.
- **Resources and prompts.** Not served. The earlier draft's decisions 10 to 12, the `vfs:///{+path}` template, the 12 MiB read budget and `read_bounded`, are dropped. The verbs read files under the same rights. A new spec would add them.
- **The image capture of a line's last read**, decisions 5 and 6 of the earlier `cli` draft. Not built. It needs a mark inside the shell machine that the tree does not have. Bytes a line prints reach the text as replacement characters, as today.
- **CORS.** No `Access-Control` header is sent and a preflight is 405. A client that runs in a browser page is not served. A new spec would add it.
- **Rate limits, quotas, a cap on connections, TLS, and sign-in.** A gateway's or the identity provider's, as the page says.
- **Exporting the ASGI application** for a host to mount in its own. Not taken here (Choices to confirm, 2).
- **A shield for a write over stdio**, and bounding a verb's wait by the deadline. The second is the termination spec's.

## What the docs must say

The pages are not edited here. Each entry names a sentence that cannot be built as written, or that the evidence is against, with wording that can be built.

1. **[The how-to](../../documentation/how-to/serve-many-people-over-http.md), lines 97 to 104 and 144 to 147.** The `serve` call of Step 4 passes no `authorization_servers`, and Step 6 shows a 401 that names a metadata document. With no authorization server the challenge is `WWW-Authenticate: Bearer` and nothing more (decision 23). Buildable: add `authorization_servers=["https://login.example.com/"]` to the call in Step 4 and in "Serving Callers with No Name".
2. **The how-to, lines 112 to 114.** The printed line `vfs: serving https://files.example.com/mcp (cli) and /mcp/verbs (verbs), callers named by tokens from https://login.example.com/` follows a Python program that calls `serve`. `serve` prints nothing. It writes an INFO record on `vfs.mcp`, which a program that has not set up logging does not show, and the record's words are decision 34's. The `vfs:` line is the command's, and spec 8 owns it. Buildable: show that line under the `vfs serve` command, and say of the Python program that it logs its start on the `vfs.mcp` logger.
3. **The how-to, line 130.** "The proxy must pass the `Authorization` header through unchanged." It must also pass `Host` through, or the host the proxy sends is named in `allowed_hosts`. A proxy that rewrites `Host` to its upstream address gets 421 for every request.
4. **The how-to, lines 62 and 93, and [the reference](../../documentation/reference/mcp-server.md), line 244.** "A token for the `cli` tool carries the audience `<public URL>/mcp`, and a token for the verb tools carries `<public URL>/mcp/verbs`." The server builds this as written (decision 14). Two things follow that the pages do not say. The how-to's verifier holds the one audience `https://files.example.com/mcp` while its server serves both lists, so no token is good at `/mcp/verbs` there. Buildable: `audience=["https://files.example.com/mcp", "https://files.example.com/mcp/verbs"]` in Steps 3 and 4, or `tools="cli"`. And the comparison is exact. Buildable, to add to the reference: "The audience must equal the address character for character, with no trailing slash. A host that serves both lists gives the verifier both audiences, and a token made for one address is refused at the other."
5. **The reference, lines 187 to 191.** "These are the cases" lists three refusals. Decision 8 has fourteen rows. Buildable: replace the list with decision 8's table, or say "among the cases".
6. **The reference, line 362.** "Over stdio, a client's cancel stops a line between its commands, and a write that has begun is finished first." A cancel stops the line where it is, and the write in flight follows the storage rule (decision 36). Buildable: "Over stdio, a client's cancel stops a line, and a write that was under way has changed nothing or has landed whole."
7. **The reference, line 362.** "A line that has started runs to its end or to its deadline." It holds once a verb's wait is bounded by the deadline, which is the termination spec's and is not built (decision 35). Buildable until then, to add: "A call that is waiting on the database when the deadline passes ends when that wait ends." This holds for a `cli` line alone: a verb call is cancelled at the deadline (spec 2's decision 25), and spec 2's "What the docs must say", item 8, words the page for it.
8. **The reference, line 311.** "A line's output that is not text, such as an image, is not sent. The reply names the path and the size." Nothing in the tree marks a line's output as bytes, and the capture that would is not built. Buildable: "A line's output that is not text is sent as text with a replacement character for each byte that is not one. Read such a file with a verb tool." Or the sentence is removed until the capture is specified.
9. **The reference, lines 339 to 347.** The table of statuses leaves out four answers the server gives: 202 for a notification, 404 for a path that is not served, 406 for an `Accept` header that takes no JSON, and 400 for a content type that is not JSON, for a 2026-07-28 request whose headers and body disagree, and for an unknown tool on 2026-07-28. Buildable: add the rows. The 400 row as written covers the token's identity alone.
10. **The reference, line 349.** "the header also names a document, served at `/.well-known/oauth-protected-resource/mcp`". There are two documents, one for each address. Buildable: add "and at `/.well-known/oauth-protected-resource/mcp/verbs` for the verbs address".
11. **The reference, lines 183 and 351.** A server that listens on `0.0.0.0` with no `public_url` is refused at start (decision 8), with or without `allowed_hosts`: its public URL would name no address a client can use, and the audience of a token and the `resource` of the metadata document are built from it. Buildable, to add to the `host` row: "A host of `0.0.0.0` or `::` needs `public_url`." And to the `authorization_servers` row: "It needs a `token_verifier`."
12. **The reference, line 283, and [The Shell](../../documentation/reference/shell.md), line 235.** "30,000 unless its host set another" needs a name. Buildable, in the shell page's budgets table: the row "Seconds from the line's start to its end" becomes "Milliseconds from the line's start to its end, its verbs included (`deadline_ms`) | 30,000".
13. **The reference, line 385.** "where its revision sends them" is true of the stdio transport and of 2026-07-28. Over HTTP in the four older revisions a request carries no client name, so the field is `-` there. Buildable: add that sentence.
14. **The reference, line 321.** "No tool changes access or mounts." A `cli` line runs `grant`, `revoke` and `grants` as its caller, and the kernel admits a change of access where that caller holds `read_write` (decision 26; [k_access_and_search.out](research/studies/experiments/07-serve-front/kernel/k_access_and_search.out)). Spec 2 words the sentence for the verb tools: "No verb tool changes access or mounts." Buildable, to add under "The `cli` Tool": "A line may run `grant` and `revoke`, and the file system admits each where the caller holds `read_write`. A host that must serve no tool that changes access serves the verb tools alone." The same page's example of a verb that is not offered, "`search` with no embedder", is false, and spec 2 gives its wording.
15. **The reference, line 393, to add.** "It sends no CORS header, so a client that runs inside a web page cannot call it."
16. **[The explanation](../../documentation/explanation/how-vfs-is-served-over-mcp.md), line 51.** "Over MCP the two are never the same". For the default stdio caller the one subject and the actor are both `local_mcp` (decision 11). Buildable: "Over MCP a person is never recorded as the actor."
17. **`documentation/reference/python-api/authority.md:31`.** "The verifier is optional. It needs the `vfs-py[mcp]` extra, which brings PyJWT, and it lives in `vfs.mcp`:" becomes "The verifier comes with `vfs-py` and lives in `vfs.mcp`:". `docs/reference/authority.md:122` loses "behind the `vfs-py[mcp]` extra".
18. **Docstrings.** `src/vfs/mcp/__init__.py` (the package no longer needs an extra, and exports `serve`), `src/vfs/mcp/adapter.py` (the exit-code line, `(no output)`, `structured`), `fit_run` and `FittedRun.stderr`, `BUDGETS` and `run_cli` in the shell host, and the `shell_budgets` paragraph of `AsyncVirtualFileSystem`. A docstring under `src/vfs/` is a page's content, so the build runs `scripts/docs.sh check`.
19. **The reference, line 199.** "An authority built with `Authority.on_behalf_of` keeps the actor it names." An authority whose actor is one of its own subjects is the value `Authority.of` builds, and the server records `local_mcp` as its actor (decision 11). Buildable: "An authority that names an actor who is not one of its subjects keeps that actor."
20. **The reference, "The Log", to add.** "A call that is cancelled leaves its record too, with the outcome `vfs.cancelled`." And under "Stopping": "A second signal changes nothing: the stop that the first one began runs to its end."
21. **The reference, lines 37 and 60, and the how-to, lines 121 to 125.** The command takes one `--audience NAME`, "The issuer and the audience a token must carry", and the how-to's command serves both lists with `--audience https://files.example.com/mcp` alone. Under decision 14 such a server has no token that passes at `/mcp/verbs`. The command is spec 8's, which decides the option; this spec names the wording each of its outcomes needs. Buildable, for the reference's row: "`--audience` | derived | The audience a token must carry. Given more than once, a token that carries any one of them is accepted. Left out, it is the public URL followed by `/mcp`, and by `/mcp/verbs` when the verb tools are served." And for the how-to: the command drops `--audience`, or gives it twice, `--audience https://files.example.com/mcp --audience https://files.example.com/mcp/verbs`. If spec 8 keeps one value instead, the row adds "Over HTTP the command serves the one list whose address the audience names", and the `--tools` row's "Over HTTP both are served" (line 53) changes with it.
22. **The reference, lines 57 and 182, to add to the `--host` row and to the `host` row of `serve`.** "An IPv6 address is written without brackets, as `::1`. `::` listens on IPv6 alone, and `0.0.0.0` on IPv4 alone." (decisions 8 and 21).

## Earlier decisions this reverses

- [The earlier draft of serve](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md): decision 1's `allow_open`; decision 2's "Stdio requires a host-supplied non-system authority" and "HTTP requires a verifier"; decisions 3 and 4, the inspection of postures and `open_postures`; decisions 10 to 12, resources. Each by a ruling of 2026-12-08 in [the plan](plan.md), or by the memo's point 10.
- [The earlier `cli` draft](../2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/spec.md): decision 1's argument name `line`, by the ruling that the wire argument is `command`; decision 3's "take the least of the requested and the host's", replaced by a refusal; decisions 5 and 6, the image capture, left out.
- [The wire adapter as landed](../2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/spec.md): decision 5's status line `[exit status: N]`; decision 6's head of the joined streams; decision 8 for a `cli` reply, which now carries no structure; decision 11, the extra.
- [A line has a verb budget](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md), line 44: "The deadline is not a budget a host or a `cli` call sets here". It becomes one, in milliseconds.

## Not checked

- Specs 2 and 3 were read whole as drafted on 2026-12-08, and the places where each cites this spec were read again after each was brought to it. Every number this spec quotes from either was checked against that text, and again after spec 2 ran every verb call under the deadline and spec 3 ended a kept key set at five minutes; either may have changed since. Spec 3's decision 4, its Scope and its test of a lawful token agree with decision 14. Spec 8 was read whole as drafted on 2026-12-08, and `served_address` and the start record's attributes were written to what its "Builds on" asks; it may have changed since.
- The line count `render.py` reaches with `fit_streams` was not measured; decision 33 sets the baseline to whatever it is.
- The cost of one proof was not measured here. The figure under Cost is spec 3's, from its probe C on one machine.
- A proof that waits was not run behind the front. That uvicorn stops reading a connection at 64 KiB of unread body was read in its source and not run, and the 256 KiB of one read was read in CPython's and holds for asyncio's own loop alone.
- A mount added or removed while a server runs was not run against a list.
- What a `search` line answers on a storage that withholds `search` was not run. No shipped engine withholds it.
- The front was run at `mcp` 2.3.0, `starlette` 1.10.0, `uvicorn` 0.56.0 and `anyio` 4.12.1 alone. The floors of decision 2 were not installed or run.
- Whether every distribution of decision 3 ships a wheel for each platform and Python version vfs ships was not read.
- The header limit of decision 21 was read in h11 and uvicorn and was not run: no 16 KiB token was sent through uvicorn.
- Signals, the reader over `os.read`, and the stop were run on Linux alone. Windows and macOS were not run. The count and the weight of decision 3 are Linux's; the size of `pywin32` on disk was not measured.
- The seam of decision 37 was probed in parts and not as the decided code: a reader over a pipe and a handler installed in process ran under two workers, and `run_stdio` with an in-memory output was not run. That `stdio_server` writes to a text stream wrapped with `anyio.wrap_file` was read in the SDK and not run.
- The subclass of `uvicorn.Server` that installs no handler was run at uvicorn 0.56.0 alone. That `capture_signals` is the method to override at the floor, 0.31.1, was not read.
- The comparison of decision 14 was not run. How RFC 7519 words the comparison of an audience was not read here: no copy of it is in reach of this checkout. Which identity providers can write a URL as the audience of an access token was not read.
- `ws="none"` was passed to uvicorn in one probe that sent no upgrade request.
- No IPv6 socket was bound. The machine of [o_bind_each_host.out](research/studies/experiments/07-serve-front/o_bind_each_host.out) cannot open one, errno 97, so the IPv6 rows of decision 21 rest on the source of `create_server` and of uvicorn's bind, not on a run. Whether CI's runners can open an IPv6 socket was not read; where they cannot, `test_an_ipv6_host_is_bound_as_ipv6_and_answers` is deselected there too. That `[::1]` and a zone index fail to bind on a machine with IPv6 was not run; decision 8 refuses both before a bind.
- The cast of decision 37 was checked by ty 0.0.60 alone, on a probe file and not on `stdio.py`.
- `ctx.protocol_version` and `ctx.request` were read through the probes over HTTP. That `ctx.request` is absent over stdio was not printed; the stdio path does not read it.
- No probe ran a real `fs.cli` behind the HTTP front. The front probes used stand-in handlers, and the kernel probes called `fs.cli` in process.
- The cut of decision 33 was not prototyped. Its bound, never longer than the whole and within the budget, is stated from the existing `fit_output` and is held by a test over every budget.
- The three client applications of the client guide were not run against anything here.
- The revision from which a tool may carry `_meta`, taken as 2025-06-18 in decision 25, was not read in the protocol's text. The probe sent `_meta` and annotations on every revision and the SDK's client accepted both.
- The earlier drafts' roadmap criteria were not traced one by one.

## Choices to confirm

1. **The four HTTP arguments** (the memo's point 8). Taken: `public_url`, `authorization_servers`, `allowed_hosts` and `allowed_origins`, as the page has them. The other: read the authorization server from the verifier's issuer, which would make the how-to's Step 4 true as written and would tie `serve` to an attribute no verifier protocol declares.
2. **The ASGI application is not exported.** Taken: `vfs.mcp` exports `serve` alone. The other: a function that returns the application for a host to mount in its own. Adding it later is additive; the lifespan, the signals and the accepted hosts would then be the host's to wire.
3. **23 distributions join the core** (decisions 1 to 3). Taken: depend on `mcp`. The other: `mcp-types` alone and a protocol written here, 6,194 KiB lighter.
4. **A token is held to the address its audience names** (the memo's point 9, decision 14). Taken: the server compares the `aud` that spec 3 returns with `<public URL><path>`, exactly, and refuses a token made for the other address with the 401 of a failed proof. The other: no check, so that a server whose verifier holds both audiences accepts at either address a token proved for either. That side serves an issuer whose audience is not a URL with no wrapper, and lets a token issued for `/mcp/verbs` run `grant` at `/mcp`. The taken side is the one that is cheap to reverse: dropping the check later admits more tokens and refuses none.
5. **Resources are left out** (the memo's point 10).
6. **Over HTTP the deadline is the only stop** (the memo's point 11, decision 35), for a line and, by spec 2's decision 25, for a verb call.
7. **No shield over stdio** (decision 36). Taken: a cancel reaches the line, and a write lands whole or not at all. The other, the memo's side: a write that has begun is finished first, by a shield in the shell host around each changing verb. Taking it later changes no reply and no signature.
8. **A `timeout_ms` above the host's deadline is refused**, not lowered (decision 28).
9. **One log record for each call, and none for a refused request or an unknown tool** (the memo's point 14, decision 34). The other: a record for each refused request, which an unauthenticated sender could then write at will.
10. **Server instructions and `anthropic/alwaysLoad` on `cli`** (the memo's point 12), and all four hints stated with `openWorldHint` false (its point 13).
11. **`local_mcp` as the name**, over `mcp`. Taken: the page's name.
12. **`deadline_ms` as a shell budget** (decision 27). The other: an argument of `serve`, which would leave `fs.cli` in process with no way to set it and give one fact two owners.
13. **A wildcard `host` with no `public_url` is refused at start**, with or without `allowed_hosts`. The other: start, serve the names in `allowed_hosts`, and publish `http://0.0.0.0:8000` as the public URL. Admitting it later is additive.
14. **A list asked for by name that holds no tool is refused, and an address with no list is 404.** The earlier draft's choice 6 took the other side: such an address answers and lists nothing.
15. **`(no output)` and `[exit code: N]` hold for every `Run`**, a reply of `exec` included. The other: for `cli` alone, with a second constant for `exec`.
16. **A cut that cannot keep standard error whole keeps its head and drops standard output.** The other: keep its tail, where a program's last message is.
17. **The tool list on 2026-07-28 is private with a lifetime of zero.** The other: a lifetime of minutes, since the list is the same for every caller while a server runs.
18. **The tool lists are fixed at start** (decision 16). Taken: the capabilities are read once. The other: read them for each list, so that a mount added while serving shows its verbs at once, to a client that was sent no notice of the change. Taking it later turns `ToolList.names` into a function and changes nothing a client was told.
19. **A second signal changes nothing** (decision 39). Taken: uvicorn is given no handler, and the stop that the first signal began runs to the end of its grace. The other: a second SIGINT ends the grace at once and cancels the requests in flight, which a person at a terminal may expect. Taking it later adds a behaviour and removes none.
20. **A call that a cancel ends leaves a record** (decision 19). Taken: one record, with the outcome `vfs.cancelled`. The other: no record, since no reply was sent.
21. **`render.py` grows past its held count by `fit_streams`, and its baseline entry is raised to match** (decision 33). Taken: `fit_streams` beside the private helpers it uses, `fit_output` reduced to one call of it, and the entry set to the new count. The other: move the stream cut, `fit_output`, `FittedOutput`, `render_output` and the helpers only they use, into a module of its own under the ceiling, which shrinks `render.py` and touches more lines. Taken because it is the smaller change and moving the code later changes no behaviour.
22. **`::` listens on IPv6 alone** (decision 21). Taken: `dualstack_ipv6` false, so `IPV6_V6ONLY` is 1 on every platform, and `::` and `0.0.0.0` each serve one family. The other: `dualstack_ipv6=socket.has_dualstack_ipv6()` for `::`, which serves both families where the platform can, much as uvicorn's own bind, which never sets the option and leaves it at the platform's default (`.venv/lib/python3.13/site-packages/uvicorn/config.py:601-603`), does where that default is dual stack. Taken because it is the same on every platform, and turning dual stack on later admits more connections and refuses none. A bracketed `host` and a zone index are refused (decision 8); admitting either later is additive.

## One line

`vfs.mcp.serve` is a gate and a tool list on the SDK's low-level server: it names the caller of every request from that request alone, runs `cli` as that caller, replies in text, logs who called and never what, and stops cleanly.
