# `serve` is buildable as ruled on the SDK's low-level server, and the evidence changes fifteen points of the draft

Asked on 2026-12-08, before the spec for serving vfs over MCP is written: what the protocol, the Python SDK, other servers and the clients require of `serve`, whether the rulings on record hold against that evidence, and whether the ruled shape can be built. Seven studies ran from one [brief](studies/00-brief.md), five over prior art in shallow clones, one over 12 shell and file tools, and one as a spike in the vfs tree; each is a file under [studies](studies/), with its scripts under `studies/experiments/` and [the spike folder](../spike/). The clones, their commits and their licences are in `studies/refresh.log` and `studies/licenses.log`; nothing was copied from any of them. The tree was `dev` at `c6a16bb4` (vfs 0.0.22), with `mcp` 2.3.0 installed into the environment for the spike alone.

Labels are the studies' own: EXECUTED means a command ran and the claim reports its output, READ means read at a cited place, INFERRED means reasoning from the evidence. This memo cites each claim by study and section and repeats no citation the study already carries. Sections 1 and 2 are evidence; section 3 is the synthesis.

## The answer

The ruled shape works. One process served two fixed tool lists at `/mcp` and `/mcp/verbs`, with no session and complete JSON replies, over stdio and HTTP, and four concurrent callers were each judged under their own rights (EXECUTED, [07](studies/07-what-the-tree-already-does.md) section 3, [02](studies/02-the-python-sdk.md) section 3). The kernel already does the hard part: an anonymous caller, a named caller and an agent for a person are judged by the same rows, and no other data server read judges rights of its own per caller ([03](studies/03-servers-that-act-for-many-callers.md), the answer). The SDK supplies the protocol and none of the policy, so vfs writes its own gate, challenge, argument checks, error wrapping, host checks and shutdown ([02](studies/02-the-python-sdk.md), the answer). Fifteen points of the rulings and the 2026-11-25 drafts are changed or added by the evidence; they are listed in section 3.

## 1. What the evidence confirms

| Ruled or drafted | Evidence |
|---|---|
| No session; each request judged alone | The 2026-07-28 revision has no session by construction, and no client needs one. READ, [01](studies/01-the-protocol-as-it-stands.md) section 4, [05](studies/05-how-clients-treat-a-server.md) section 3. Per-request identity is what the multi-caller servers do. READ, [03](studies/03-servers-that-act-for-many-callers.md) section 1. |
| Two fixed lists at two addresses, never scoped per caller | GitHub's server uses the same URL-path pattern; per-caller hiding costs a build per request and is not a control. READ, [03](studies/03-servers-that-act-for-many-callers.md) section 2. |
| 401 with no credentials unless the host allows anonymous callers | Guards that work key on missing credentials, not on the data's permissions. READ, [06](studies/06-what-a-server-refuses-at-start.md). A rejected token stayed a 401 with anonymous callers allowed. EXECUTED, [07](studies/07-what-the-tree-already-does.md) section 3. |
| Every call is made on behalf of its subjects | An agent for a person read exactly what the person was granted. EXECUTED, [07](studies/07-what-the-tree-already-does.md) section 1. |
| `cli` answers one text block; a non-zero exit is not `isError` | Every client delivers text; six of nine shell tools keep `isError` for the call's own failure. READ, [05](studies/05-how-clients-treat-a-server.md) section 5, [04](studies/04-the-shell-tool-and-the-file-tools.md) section 4. |
| The 32,768-character reply budget | It sits under every client's default cut for Latin text. READ, [05](studies/05-how-clients-treat-a-server.md) section 4. |
| `cwd` and `timeout_ms` | The names models write unprompted, and the commonest. READ, [04](studies/04-the-shell-tool-and-the-file-tools.md) sections 1 and 3. |
| The 30-second line deadline | Under every default tool timeout read but one of 5 seconds. READ, [05](studies/05-how-clients-treat-a-server.md) section 4; `src/vfs/shell/host.py:102`. |

## 2. What the SDK leaves to vfs

Each row was run on the 2.3.0 wheel. EXECUTED, [02](studies/02-the-python-sdk.md) sections 3 to 9 and [07](studies/07-what-the-tree-already-does.md) section 4.

| The SDK | So vfs |
|---|---|
| Answers one 401 for a missing token and a rejected one, and with its middleware removed runs a rejected token as unauthenticated | Writes its own ASGI gate and does not use the SDK's authentication middleware or `AccessToken` |
| Checks `Host` and `Origin` only inside `streamable_http_app` on a loopback host | Passes `TransportSecuritySettings` itself, for every bind |
| Holds a GET stream open on a stateless handshake-era server | Limits both routes to POST and answers 405 otherwise |
| Validates no argument and puts a raised exception's text on the wire for handshake-era clients | Validates arguments and catches everything inside the handler |
| Strips nothing per revision | Keeps `to_call_tool_result(revision=...)`; a request with no version header is served as 2025-03-26 |
| Cancels nothing over HTTP with no session and JSON replies; cancels mid-call over stdio | Relies on the line's deadline over HTTP, and shields an admitted write over stdio |
| Does not drain on shutdown, and cannot be stopped by a signal over stdio while stdin is open | Starts uvicorn with a stated graceful timeout and handles the stdio stop itself |
| Has no stdio-only subset | Takes 18 more distributions and 6.2 MiB in the `mcp` extra, with `mcp>=2.3,<2.4` in place of `mcp-types` |

`streamable_http_app()` under mounts gives the wrong paths and a metadata URL that answers 404; two `Server` objects, two session managers and two POST routes in one Starlette app give the ruled addresses. EXECUTED, [02](studies/02-the-python-sdk.md) section 3.

## 3. What the evidence changes

Each point names what is on record, the evidence, and the side the documentation written from this memo takes. Ruled on 2026-12-08, each for the side taken: points 1 and 2 (`allow_open` and the start-up inspection are dropped, and one rule holds on both transports), point 3 (`command`), points 4 and 5 (the four changes to a reply), and points 6 and 7 (`azp`, a key set fetched from `jwks_url`, and a leeway of 60 seconds, all in this spec). Points 8 to 15 are not ruled. Two points were overtaken by later rulings of the same day, which [the plan](../plan.md) holds: under point 2, a stdio server with no caller named runs as `local_mcp` and is not refused; and the command of point 15 serves the folder it is run in when nothing else is given.

1. **`allow_open` and the start-up inspection of postures.** On record: `serve` refuses a mount anyone can write unless `allow_open=True`, through an `open_postures()` storage seam. Evidence: no system read inspects data permissions at start, and where a default was permissive, warnings failed and the default was changed ([06](studies/06-what-a-server-refuses-at-start.md)); a stated posture and the default one are the same stored row, so "the host has stated a posture" cannot be read from storage (EXECUTED, [07](studies/07-what-the-tree-already-does.md) section 2). Side taken: drop `allow_open` and the seam; the anonymous caller holds what the posture gives, as every caller does; the server logs who it admits at each start. The default of a fresh mount, everyone at `read_write`, is the real hazard and is a decision of its own.
2. **One rule for a caller with no name, on both transports.** On record: stdio requires an authority; HTTP answers 401 unless `allow_anonymous=True`. Side taken: on either transport a caller is named, or the host passed `allow_anonymous=True`; stdio with neither is refused at start.
3. **`command`, not `line`.** On record: the wire argument is `line`. Evidence: 10 of 12 tools say `command` and none says `line`; a call with `command` reached the spike as a protocol error. READ, [04](studies/04-the-shell-tool-and-the-file-tools.md) section 1; EXECUTED, [07](studies/07-what-the-tree-already-does.md) section 4. No model was run, so the error rate of `line` is unmeasured. Side taken: `command` on the wire; `fs.cli(line)` unchanged.
4. **The words of a reply.** On record, in the adapter on `dev`: `[exit status: N]`, an empty text for a silent success, and a cut that keeps a head of stdout before stderr. Evidence: every surveyed tool says "exit code"; a failing line with long output loses its reason to the cut. READ, [04](studies/04-the-shell-tool-and-the-file-tools.md) sections 4 and 5. Side taken: `[exit code: N]`, `(no output)`, and a cut taken from stdout before stderr.
5. **No structured answer on `cli`.** On record, in the adapter on `dev`: a `Run` carries `structuredContent` on the three newer revisions. Evidence: Codex shows a model the structured answer in place of the text, and four clients do not show it at all. READ, [05](studies/05-how-clients-treat-a-server.md) section 5. Side taken: text alone at `/mcp`.
6. **The actor reads `azp`.** On record: `act`, else `client_id`, else `service:mcp`. Evidence: Entra, Okta, Auth0 by default and Keycloak for user tokens issue no `client_id`. SEARCH, [03](studies/03-servers-that-act-for-many-callers.md) section 5. Side taken: `act.sub`, `client_id`, `azp`, `service:mcp`; an id that cannot be a principal falls through and does not refuse the token; such an actor is of kind `service`.
7. **A key set and a leeway on the shipped verifier.** On record: one RSA key, no leeway. Evidence: every other verifier read takes several keys by `kid`, and two default to 60 seconds; a token signed by a second key, or issued two seconds ahead, is refused today. READ and EXECUTED, [03](studies/03-servers-that-act-for-many-callers.md) section 6. Side taken: `jwks_url=`, `jwks=` or `public_key=`, and `leeway=60`.
8. **Arguments the signature lacks.** Evidence: the metadata document and the challenge need the server's public URL and the authorization servers; the host check needs the hosts a proxy is reached by. READ, [01](studies/01-the-protocol-as-it-stands.md) section 7; EXECUTED, [07](studies/07-what-the-tree-already-does.md) section 4. Side taken: `public_url`, `authorization_servers`, `allowed_hosts`, `allowed_origins`; without an authorization server the 401 carries a bare challenge, which every client with a configured token accepts.
9. **Two addresses are two resources.** Evidence: a client checks that the metadata's `resource` is the URL it connected to, and asks for a token for that URL. READ, [01](studies/01-the-protocol-as-it-stands.md) section 7. Side taken: each address has its own metadata document, and the verifier's `audience` accepts a collection.
10. **Resources are left out.** On record: a `vfs:///{+path}` template, a 12 MiB read budget and a `read_bounded` storage method. Evidence: the hosted APIs do not read resources and the verbs read files under the same rights. READ, [05](studies/05-how-clients-treat-a-server.md) section 7. Side taken: tools alone in this spec.
11. **Cancellation.** On record: shield an admitted mutation from disconnect and propagate cancellation for reads. Evidence: over HTTP in the ruled shape neither a disconnect nor a cancel notice reaches a handler. EXECUTED, [02](studies/02-the-python-sdk.md) section 8. Side taken: the deadline is the stop over HTTP; the shield is needed over stdio alone.
12. **Server instructions and a load-at-start mark.** Evidence: Claude Code defers every MCP tool by default and first shows a model the server's instructions and the tool's name. READ, [05](studies/05-how-clients-treat-a-server.md) section 8. Side taken: server `instructions` under 4,096 characters and `anthropic/alwaysLoad` on `cli`.
13. **Annotations on `cli`.** Study 04 recommends four explicit hints and study 05 recommends none. The protocol's defaults for an unannotated tool are not read-only, destructive, not idempotent and open-world, so the two differ in one hint. Side taken: state all four, with `openWorldHint` false, since a line reaches nothing outside the namespace.
14. **A log record per call.** Evidence: version rows attribute writes, and reads, three calls in four, have no trail; one server read logs subject, client and self-reported client per call. READ, [03](studies/03-servers-that-act-for-many-callers.md) section 3. Side taken: one record per call on the `vfs.mcp` logger, with no argument and no path; no database row, which would turn every read into a write.
15. **The `vfs serve` command.** Nothing is on record beyond its name. Side taken: `--db` for a database the command opens, or `module:name` for a file system built in code; `--as` and `--anonymous`; the verifier's settings as options.

Two smaller points follow the tree's own rule and are not counted: a `timeout_ms` above the host's deadline is refused, as a `limits` value above the host's is, where study 04 would lower it; and the verifier and the body cap stay as they are (16 KiB and the SDK's 4 MiB).

## 4. Found in the kernel

EXECUTED, [07](studies/07-what-the-tree-already-does.md) section 5. A line stopped by its fuel budget prints the hint written for a chain of mounts; it has [a spec of its own](../../2026-12-08-a-budget-refusal-names-the-budget-that-was-spent/spec.md). A refusal inside a line is printed twice, once by the shell and once as a warning. A named caller with no grant lists an empty tree and is told nothing, which is the hidden-row rule working as designed and is answered in the documentation. `authority_from_token` makes the subject its own actor when the token has no `act` claim, so `serve` needs a door that always names an actor.

## What this memo does not settle

- Whether a fresh mount should go on giving everyone `read_write`.
- Whether `line` is in fact misnamed for a model: no model was run against either name.
- How a real client behaves: no client but the SDK's own was pointed at the spike. Study 05 names five to test.
- The 2026-07-28 request shape against vfs's own handlers: the spike's client negotiated 2025-11-25; study 02 ran the newer shape against a stub.
- Whether real providers issue the claims section 3 point 6 rests on: the claim tables are search summaries, and no live token was decoded.
- Anything on Postgres, Windows, an ASGI server other than uvicorn, or Python other than 3.13.

## One line

The ruled shape of `serve` is buildable in a few hundred lines on the SDK's low-level server; the evidence drops the open-mount inspection, renames the argument to `command`, changes the words of a reply, adds `azp`, a key set, a leeway and four arguments, and leaves resources and sessions out.
