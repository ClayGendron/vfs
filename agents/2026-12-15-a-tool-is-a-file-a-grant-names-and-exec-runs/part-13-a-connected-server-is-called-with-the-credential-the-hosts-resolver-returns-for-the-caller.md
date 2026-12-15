# A connected server is called with the credential the host's resolver returns for the caller

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 13 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from the sixteen decisions of [the per-caller credential spec](../2026-11-25-a-mounted-server-is-called-with-the-credential-the-host-resolves-for-the-caller/spec.md), carried onto [part 11](part-11-a-connected-mcp-server-is-a-directory-listed-and-read-by-the-callers-rung-and-nothing-is-called.md) and [part 12](part-12-exec-of-a-connected-servers-tool-sends-one-call-behind-a-claim-committed-first-and-the-reply-is-a-run.md), which changed what that spec was written on. [A probe](probes/part_13_a_credential_that_shows_nothing_and_a_header_sent_to_one_origin.py) was run for the facts below, and [its output](probes/part_13_output.md) is beside it.

## The outcome wanted

A host connects a server that needs a secret, and no agent, row or log ever holds that secret.

- A host connects a server with one credential of its own, `add_mcp("maps", url, credentials=Credential.bearer(token))`, and every call carries it.
- A host connects a server that acts as its caller, `add_mcp("mail", url, credentials=resolver)`, and each call carries the credential the host's resolver returns for that call's caller.
- Ann and Ben each list and call `/.vfs/mcp/mail` and each is shown the lists the server gave that caller, over a connection of that caller's own.
- A caller the host holds no credential for is told so, with one answer and one status, and nothing is sent for that caller.
- The credential is written in one header of a request to the one origin the host registered. It is in no path, argument, variable, reply, error, row or log record.

## Builds on

- **[Part 11](part-11-a-connected-mcp-server-is-a-directory-listed-and-read-by-the-callers-rung-and-nothing-is-called.md)**, drafted and not built: `add_mcp`, the owner, the snapshot and the rows. Relied on by number: decision 5, the shape of a URL; 7, the connection at registration; 8, the reservation; 12, "one task owns one connection for its whole life"; 13, the `MCP_IN_FLIGHT` places; 14, the backoff; 17, a walk thrown away whole; 18, the immutable snapshot; 21, "a read never waits on a walk"; 22, the warning for a list that is stale; 25 to 27, the rows and the rights questions; 31, which listings reach the head.
- **[Part 12](part-12-exec-of-a-connected-servers-tool-sends-one-call-behind-a-claim-committed-first-and-the-reply-is-a-run.md)**, drafted and not built: the call. Relied on: decision 2, the rung; 7, the tool the caller was shown; 8, the deadline; 9 and 10, the place and the connection; 11 to 15, the claim; 18, sent once; 20, the table of ends; 27, `callable_by`; 29, "a server's tool is handed no context and no credential".
- **[Part 10](part-10-a-served-vfs-lists-exec-and-serve-names-the-tools-a-nameless-caller-could-call.md)**, drafted and not built: decision 8, `callable_by`.
- **The authority**, built on `dev`: an `Authority` holds a set of subjects and one actor and no token (`src/vfs/authority.py:245-266`), and `MAX_TOKEN_BYTES` is 16,384 (`src/vfs/authority.py:92`).
- **The serving edge**, built on `dev`: the bearer token of a request is a local name of one function and is handed to the verifier and to nothing else (`src/vfs/mcp/serve.py:636-640`, `:657-659`).
- This part is built after part 12.

## Terms

- **A credential**: the secret a server asks of whoever calls it. Here it is a bearer token.
- **A resolver**: an object of the host's with one coroutine, `resolve`, that answers the credential for one caller on one server.
- **A static server**: a server connected with no credential, or with one credential for every caller. It has one connection, as part 11 has it.
- **A per-caller server**: a server connected with a resolver. It has one connection for each caller.
- **A caller key**: the four strings that say whose connection a connection is: the actor's name and kind and the one subject's name and kind.
- **An open**: the making of one caller's connection: the negotiation and the first walk of the lists.
- **A carrier**: the object on a connection's HTTP client that writes the header.
- **The origin**: the scheme, the host and the port of the URL the host registered.

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe on Python 3.13.18 with `mcp` 2.3.0 and `httpx2` 2.18.1.

- **Nothing in `src/` holds a credential for a server.** There is no `src/vfs/credentials.py`. Part 11's `add_mcp` sends nothing with a request but what the SDK sends, and refuses a URL with a user or a password.
- **An authority cannot hold a token.** Its fields are the subjects, the actor, the provenance, the narrowing and the source identity (`src/vfs/authority.py:261-265`). Run: an authority of one principal has that principal as actor and as its one subject; the system has no subject; a caller with no name has the one subject `anon`.
- **A principal has a name and a kind.** The kinds are `user`, `service`, `system` and `anonymous` (`src/vfs/authority.py:182-193`).
- **The SDK's HTTP transport takes a client the host builds.** Run: `streamable_http_client(url, *, http_client=None, ...)`, where `http_client` is an `httpx2.AsyncClient`.
- **The SDK follows a redirect itself, and only within the endpoint's origin or to its `https` form.** It sends every request with the client's own redirect following off and then follows a redirect that keeps the method and stays on the origin, or goes from `http` to `https` on the same host at the default ports (`mcp/shared/_httpx_utils.py:67-110`, `:112-146`). Any other redirect is handed back as the answer.
- **A carrier on the client sees every request the SDK sends, a followed redirect included.** Run, with a sketch of a carrier on the client and the SDK's own helper sending: a 307 to the same path with a trailing slash was followed and carried the header; a 307 to another host was not followed and the other host received nothing; a 307 from `http://127.0.0.1` to `https://127.0.0.1` was followed by the SDK and stopped by the carrier before a byte; a 307 from `127.0.0.1:8000` to `localhost:8000` was not followed.
- **An origin compared as three values tells every near spelling apart.** Run: for `https://maps.example/mcp`, the spellings `https://MAPS.example/mcp` and `https://maps.example:443/mcp` were sent with the header; port 8443, a trailing dot on the host, the `http` scheme, a URL with a user and another host were each stopped with no request reaching the transport. For `http://127.0.0.1:8000/mcp`, the `https` scheme, `localhost` and `[::1]` were each stopped.
- **A type can show nothing of a secret it holds.** Run, on a sketch: `repr`, `str` and three formats gave `Credential(bearer=<hidden>)`; `pickle` and `json` raised errors that held no secret; `copy` and `deepcopy` returned the same object; an error that held one in its `data` could not be written as JSON and the failure named the type alone; a traceback printed with its locals showed the hidden form.
- **The SDK's client logs what it sends and reads.** At `DEBUG` it logs each message it sends and each message of a stream, and it logs a redirect it did not follow with its location (`mcp/client/streamable_http.py:191`, `:391`, `:635`). No record holds a header.

## The problem

Part 11 connects a server with nothing but a URL, and part 12 says a server's tool is "handed no context and no credential". A server worth connecting usually asks who is calling.

- A server that takes one secret for every caller cannot be connected at all: the only place for a secret would be the URL, and part 11 refuses that.
- A server that keeps each person's own mail or calendar must be called as that person. One connection for every caller would show Ann what the server shows Ben.
- A secret that reaches a model is spent. It must not be in a path, a manual, an error, a reply, the call log or a log record, and a server that echoes it must not get it past vfs.
- A header follows a redirect unless something stops it, and the SDK follows one to another port of the same host.

## Decisions

### Two public names

1. **The credential comes from the host, and vfs keeps none.** vfs has no store of credentials, runs no OAuth flow, exchanges no token and never forwards a token it was sent. A static server takes one credential when it is connected. A per-caller server takes each from a resolver the host supplies. Reason: the source's decision 1; an authority cannot hold a token, so who a caller is and what proves it to another service stay apart, and the host already holds the second. It is choice 1.
2. **`Credential` and `CredentialResolver` are in `src/vfs/credentials.py` and are exported from `vfs`.** The module imports `vfs.authority` and no other module of vfs. It joins `LAYERS` on the rung of `vfs.models`, below `vfs.base`. It needs no extra. The resolver is a structural protocol with one coroutine:

    ```python
    class CredentialResolver(Protocol):
        async def resolve(self, server: str, authority: Authority) -> Credential | None: ...
    ```

    Reason: the source's decision 2; `add_mcp` is a method of the file system class, and a type its signature names is public.
3. **A `Credential` shows nothing of itself.** It is made only by `Credential.bearer(token)`, and the bare constructor raises `TypeError`. `repr`, `str` and every format give `Credential(bearer=<hidden>)`. It has slots and no `__dict__`, and it cannot be changed. It refuses `pickle`. `copy` and `deepcopy` return the same object. Equality is identity. It has three readers and no other: `write_header(headers)` sets `Authorization` on a mapping it is handed; `found_in(data)` says whether a `str` or `bytes` value holds the secret; `same_as(other)` says, in constant time, whether two credentials hold one secret. None returns the secret. The secret is in one private slot, so code of the host's own process that reads that slot reads it: the type guards against a mistake and not against the host. Reason: the source's decision 3; run, each rendering above behaved as written on a sketch.
4. **A token is a nonempty ASCII string with no blank and no control character, of at most `MAX_TOKEN_BYTES` characters.** Any other value raises `ValueError`, whose words never repeat the value. There is no least length. Reason: the rule keeps a line break out of a header; run, an empty string, two words, a line break, a letter outside ASCII, a string past the bound and a number were each refused with words that held none of them.
5. **A credential is a bearer token and nothing else.** `bearer` is the one maker. A server that reads its key from another header, or takes a name and a password, is not served by this part. Reason: a second maker is added without changing the first; the source's choice 6. It is choice 2.

### What a host passes

6. **`add_mcp(name, server, *, list_floor_ms=None, credentials=None, caller_connections=None)`.**

    | `credentials` is | The server is |
    |---|---|
    | `None` | static, with no header, as part 11 has it |
    | a `Credential` | static, with that credential on every request |
    | an object with a coroutine method `resolve` | per-caller |
    | a `str`, or anything else | `TypeError`, "wrap a token with Credential.bearer" |

    The check is `isinstance` for a `Credential` and `inspect.iscoroutinefunction` of the attribute `resolve` for a resolver. Reason: the source's decision 4 also took a bare `str` and wrapped it; one way to say a secret keeps a plain string out of a signature, and a `str` can be accepted later without changing a caller. It is choice 3.
7. **An endpoint that is sent a credential is `https`, or `http` on loopback.** Loopback is the host `localhost`, an address in `127.0.0.0/8`, or `::1`. Any other URL with `credentials=` raises `ValueError` before the name is reserved. Reason: the source's decision 4; a bearer token on plain `http` is read by whoever carries the packets.
8. **A command takes no credential, and this part adds no keyword for a child's environment.** `credentials=` with a command raises `ValueError` before any process is started. A child that needs a secret is started through a program of the host's own that sets it, since the child's environment is the SDK's default set. This replaces the last clause of part 11's decision 6, "a host that needs a variable in the child names it in part 13". Reason: a child reads a secret from its environment or a file, and each child names its own variable; an `env=` keyword whose values may be `Credential`s is the other side and can be added without changing this one. It is choice 4.
9. **A static server with a credential is part 11's one connection, with one header more.** `add_mcp` connects and walks before it returns, by part 11's decision 7. A server that refuses the credential there raises `ConnectionError` with the words "the server refused the credential it was connected with". Any authority may call it, a set of subjects included, and every caller is shown one snapshot.
10. **A per-caller server is registered without connecting.** `add_mcp` validates, reserves the name by part 11's decision 8, publishes the server with no snapshot and returns. It opens no connection, sends nothing and raises no `ConnectionError`, since no caller exists yet to ask the resolver for. `mcp_servers()` names it. Reason: the source's decision 4. The cost is that a wrong URL is found by the first caller and not by the host. It is choice 5.
11. **`caller_connections` is the most connections one per-caller server holds.** `None` takes `MCP_CALLER_CONNECTIONS`, 1,024, declared in `src/vfs/mcp_servers/pool.py`. A value that is not a positive `int`, a `bool` included, raises `ValueError`, and so does any value given without a resolver. Reason: decision 19.

### Who the caller is

12. **The caller of a per-caller server is one actor and one subject.** The caller key is the actor's name and kind and the one subject's name and kind, read from the authority `caller_for` returns. Scopes, provenance, narrowing and the source identity are not in it. Nothing is keyed by a credential: two callers whose credentials are the same bytes have two connections. An authority that is no such pair is refused before the resolver is asked and before a byte is sent:

    | The authority | The answer | The status |
    |---|---|---|
    | more than one subject | `vfs.invalid`, "a server that acts as its caller takes one subject, and this call has several" | 2 |
    | the system | `vfs.invalid`, "a server that acts as its caller takes a named caller, and the system is none" | 2 |
    | a caller with no name | `vfs.unauthenticated` | 126 |

    Reason: the source's decision 5; an agent acting for Ann never shares a connection with Ann acting for herself, and a token renewed with other scopes keeps its connection. The source's key held the two names alone; the kinds are added so a user and a service of one name never share. It is choice 6.
13. **These refusals come after the rung.** A caller who is shown no row at the path is answered as part 11 and part 12 answer one, whatever the shape of its authority. So a refusal of decision 12 tells a caller nothing it could not list.

### When the resolver is asked

14. **The resolver is handed the server's name and the authority, and nothing else.** No request, no header, no token, no path and no argument. It is awaited on the caller's own task, under the call's deadline and outside every lock.
15. **It is asked once for each thing sent for a caller, when that thing is about to be sent.** That is once by each `exec` that reaches its send, once by each read of a resource's body, and once by each open. One call that opens and then sends asks once, and the one answer serves both. A walk of the lists on a live connection asks nothing and carries the credential last resolved for that caller. A listing from above (decision 25) and a close ask nothing. Reason: the source's decision 7; a host that withdrew a caller is obeyed at that caller's next call, and a refresh nobody waits on has no caller's task to ask on.
16. **An answer is a credential, or the call ends with a fixed fact.**

    | The resolver | The answer | The status | What else |
    |---|---|---|---|
    | returns a `Credential` | the call goes on | | |
    | returns `None` | `vfs.unauthenticated`, "the host holds no credential for this caller on this server" | 126 | that caller's connection, if any, is closed and its snapshot dropped |
    | raises, or returns anything else, a `str` included | `vfs.unavailable`, "the host's credential resolver failed" | 1 | one `WARNING` on `vfs.mcp_servers` names the server and the exception's type, and no word of the exception |
    | returns the token the caller sent to vfs (decision 17) | the row above | 1 | the same |
    | has not answered at the call's deadline | `vfs.timeout` | 124 | the resolver's task is cancelled |

    Nothing is sent in any row but the first, and no claim is written. `CancelledError` passes through. The source let a resolver answer a `ResultError` as well; that shape is not carried, since its words could not be shown. Reason: the source's decision 8; a resolver that fails is the host's fault and must not read as the caller's.
17. **The token a caller sent to vfs is never an answer.** The serving edge wraps a request's verified bearer token as a `Credential` and sets it on a context variable of `src/vfs/credentials.py` for the length of that request. Before a call or a read of a body is handed to an owner, on the caller's task, the credential about to be carried is compared with it by `same_as`. On a match nothing is sent. For a per-caller server the answer is the fourth row of decision 16. For a static server it is `vfs.unavailable`, status 1, "this server's credential is the token the caller sent, and it is not forwarded", with one `WARNING` that names the server. The wrapped value enters no authority, cache, row or result. Reason: the source's decision 16; a token minted for vfs names vfs as its audience, and a host that passed it on by its own hand would hand a server the means to call vfs as the caller. It is choice 7.

### One connection a caller

18. **A per-caller server holds one connection for each caller key, and each is an owner of part 11.** Each has its own client, its own carrier, its own floor, its own backoff and its own `MCP_IN_FLIGHT` places. An owner's task is started in an empty context, so it inherits no call id, no deadline and no variable of decision 17 from the call that caused the open.
19. **A server holds at most `caller_connections` of them, and a caller over that closes the one idle longest.** An open that finds the server full closes that server's idle connection used least recently, where idle means no request of a caller is pending or running. The place is free when the close has ended, so a server never holds more than its size, closing ones counted. Room is made only after the resolver answered a credential, so a caller the host holds nothing for closes no one. With every connection busy, the open waits for one to be idle under its deadline and answers `vfs.timeout`, 124, when that passes. Reason: the source's decision 9 and its model of opens, under Cost. Reaching the size refuses no caller; it costs the returning caller an open. The source refused with `vfs.busy` where this waits, as part 11's decision 13 waits for a place. It is choice 8.
20. **Concurrent first operations of one caller share one open.** The first to arrive asks the resolver and starts the open. The others wait for the same open under their own deadlines, and each call among them asks the resolver for itself before its own send.
21. **An open runs in the owner's task and outlives the call that caused it.** It is bounded by `MCP_CONNECT_MS`, as part 11's decision 7 bounds a connection. A caller whose deadline passes first is answered `vfs.timeout`, and the open goes on, so that caller's next operation finds it done. A cancelled caller leaves the same way.
22. **A caller whose open failed is not tried again before its eligible instant.** The entry is kept with no connection and the instant, by part 11's backoff of 250 ms doubling to 30 s. Before that instant the caller's operations answer `vfs.unavailable.backend`, status 1, with no call of the resolver and no byte. The entry counts toward the size and is closed as an idle one is.
23. **Equal snapshots are one object, and a server's snapshots are bounded together.** A snapshot is immutable (part 11's decision 18), so a walk that read the same lists as a snapshot the server already holds publishes that snapshot; equality is of the SHA-256 of the lists as compact JSON with sorted keys. The distinct snapshots of one server together hold at most `MCP_POOL_CATALOGUE_BYTES`, 268,435,456. A walk whose snapshot does not fit closes that server's idle connections, least recently used first, until it does; with none left to close the walk is thrown away and its caller answered `vfs.unavailable.backend`, "this server's lists are too large to hold for another caller". Reason: at the default size, a server whose lists are part 11's 16 MiB bound for each of 1,024 callers would hold 16 GiB; most servers list the same tools for every caller, and one object then serves them all. The figure is sixteen snapshots of the largest size and rests on no measurement.
24. **`remove_mcp` and `close` end every connection of the server.** Each is ended as part 11's decision 11 ends one, and each carrier is dropped with it.

### What a caller is shown

25. **Each caller reads the lists the server gave that caller, and a listing from above opens nothing.** Every row beneath a per-caller server comes from the calling caller's own snapshot, decided by the caller's rung as part 11's decisions 25 to 27 decide it. A read whose path is above the server's directory opens no connection and asks the resolver nothing: `ls /.vfs/mcp`, and a `tree`, a `glob` or a `grep` scoped to `/.vfs/mcp`. For a caller with a live connection it shows that caller's snapshot. For a caller with none it shows the rows the rungs at the server's four directories alone decide, and where it would have gone beneath them, one record at the server's path: severity `warning`, kind `vfs.budget_exhausted.truncated`, "a listing from above does not open a server that acts as its caller; list the server's own directory". The record is written only for a caller shown the server's row. Reason: the source's decision 12; one broad read must not call the host and open a connection for every server connected.
26. **A caller's first read at or beneath a per-caller server waits for that caller's open.** The read is a `stat`, an `ls`, a `tree`, a `read`, or a `glob` or `grep` scoped at or beneath the server's directory, by a caller with no live connection there. The order is: the caller's rung at the path read is asked and must be `list` or above; the caller's shape is checked (decision 12); the resolver is asked; the open is awaited under the read's deadline; the read is answered from the new snapshot. A rung below `list` at the path read answers as an unconnected name does, with no call of the resolver. Reason: with no snapshot there is nothing to show, and three empty directories would tell an agent the server has no tools. This is the one case in which a read waits on a walk, and it waits only on its own caller's. Afterwards part 11's decision 21 holds for that connection. It is choice 9.
27. **Before a caller's snapshot exists, a directory is opened by a rung at the directory itself.** Part 11's decision 26 also shows a directory to a caller who holds a rung at a leaf beneath it. That road needs the leaves, and they are in the snapshot. So a caller granted one tool and nothing above it reaches the tool by its own path, by `stat`, `read` or `exec`, which opens; and from then on the directories above it are shown as roads. Reason: the rights question is asked of paths that are known, and an open for every caller who names a directory would call the host for a caller with no right there.
28. **A snapshot that is due is walked as part 11's decision 21 has it.** The walk carries the credential the carrier holds. A walk the server answers 401 ends that caller's connection and drops its snapshot, and the caller's next read opens again by decision 26. A connection that broke keeps its snapshot and the warning of part 11's decision 22.
29. **`callable_by` names no tool of a per-caller server for a caller with no name, and opens nothing for any caller.** For a named caller it answers the tools of that caller's live snapshot at `contribute` or above, and none where there is no live connection. So `serve` names no tool of a per-caller server in its refusal or its warning. This amends part 12's decision 27. Reason: a caller with no name is refused by decision 12 whatever the posture.

### The header

30. **The credential travels in one header, to the exact origin that was registered.** Each credentialed connection's HTTP client is built by vfs with one carrier, an `httpx2.Auth`, and is handed to the SDK's transport. `add_mcp` computes the origin once: the scheme, the host as the HTTP library parses it, lower-cased and otherwise unchanged, and the port, with 80 or 443 filled in for a default. The carrier writes the header on a request whose own origin is that triple and whose URL holds no user, and stops any other request before a byte, with or without the header. No name is resolved, no trailing dot is removed, and no two spellings of loopback are one. Reason: the source's decision 10; run, the twelve spellings under "What the code does today".
31. **A redirect never carries the header elsewhere, and there is no upgrade.** A redirect that stays on the origin is followed by the SDK and carries the header, as a trailing slash does. The SDK's own upgrade from `http` to `https` is another origin here and is stopped in the carrier. A redirect to anywhere else is not followed by the SDK. In each case that is not followed, the operation answers `vfs.unavailable.backend`, status 1, "the server redirected the request off its registered origin", the connection is marked broken by part 11's decision 14, and nothing is sent again. A claim so ended is settled, since the server answered. Reason: the SDK's upgrade goes from port 80 to port 443, which is another listener; run, each of the four redirects.
32. **A client for a loopback `http` endpoint is built with `trust_env=False`.** A proxy named by the environment then never receives the header. An `https` endpoint keeps the environment's proxy, since the header travels inside the tunnel.
33. **The credential is nowhere else.** It is never in a URL, a JSON-RPC field, `_meta`, an argument, a word of a line, a variable, standard input or a process environment. Part 12's decision 29 stands with one amendment: nothing of the caller is sent with a call but the arguments and this one header.
34. **A request the server answers 401 ends with one stated answer, and nothing is sent twice.** The carrier sees each response's status in its own flow, so no error of the SDK is read for it.

    | The server | The answer | The status | What else |
    |---|---|---|---|
    | per-caller | `vfs.unauthenticated`, "the server refused this caller's credential" | 126 | that caller's connection is closed and its snapshot dropped |
    | static | `vfs.unavailable.backend`, "the server refused the credential it was connected with" | 1 | the connection is marked broken, by part 11's decision 14 |

    A claim so ended is settled, since the server answered. A 403 is the server's own refusal and stays in part 12's table. Reason: the source's decision 11; on a static server the caller holds no credential to mend, so the kind is the server's and not the caller's.

### What cannot leak

35. **A reply that holds a credential its connection carried is withheld.** Before a reply becomes a row or a `Run`, it is searched with `found_in` for every credential the carrier wrote on a request that was open at any moment between this request's handing over and the reading of its reply. The search covers every string of the reply after JSON decoding, keys and values; every decoded block of bytes; and the text blocks joined in order. It covers the reply of a call, the body of a resource, a page of a list and an error the server sent. On a hit the whole reply is dropped: the answer is `vfs.unavailable.backend`, status 1, "the server's reply held the caller's credential and was withheld", one `WARNING` names the server, and the claim is settled. A page with a hit is one more cause for part 11's decision 17 to throw the walk away. A static server is searched the same way. Reason: the source's decision 13; once vfs's own code is clean, an echo from the server is the one way left for a credential to reach a model. It is choice 10.
36. **The credentials one connection may be searched for are bounded by its places.** A carrier forgets a credential when no open request carried it. At most `MCP_IN_FLIGHT` requests are open on a connection, so a carrier holds at most that many and the one last resolved. The source's `MCP_LIVE_CREDENTIALS` is not carried. The search finds the exact text only: a server that returns the credential encoded is not caught, and a short credential that is also an ordinary word makes ordinary replies match, which fails closed and names its cause.
37. **No word of an error, a row or a log record is made from material that could hold a credential.** On a credentialed connection, and around the resolver, every error's words are one of the fixed phrases of decisions 12, 16, 17, 22, 23, 31, 34 and 35, beside part 12's table, whose row for "any other error the server sent" still shows the server's own cleaned words after the search of decision 35. No exception's text, header, URL or part of a request is copied into a `message`, a `data` key or a log record. An exception vfs raises here is raised with its cause and context suppressed. An error's `data` holds nothing about a credential: not its length, its expiry or a hash of it.
38. **The SDK's client loggers are silent inside a credentialed connection.** One filter on the loggers of the SDK's client package drops every record made while a context variable set in a credentialed owner's task is set; records of any other use of the SDK in the process pass. vfs writes its own fixed record for what happened. Reason: the SDK logs a reply's messages before vfs has searched them.
39. **Each place a credential could reach is closed by name, and each has a test.**

    | The place | What closes it |
    |---|---|
    | a path, a row, a manual | decision 33; a snapshot is made of the server's lists after the search of decision 35 |
    | a `Run`, a saved block, a session's folder | decision 35 |
    | an error's words and `data` | decision 37; a `Credential` in `data` cannot be written |
    | the call log and the claim | part 12's decision 11 writes no header, and the arguments hold none by decision 33 |
    | a log record of vfs or of the SDK | decisions 37 and 38 |
    | a traceback, `repr`, a debugger's locals | decision 3 |
    | another origin, a proxy | decisions 30 to 32 |
    | another caller | decisions 12 and 18 |
    | the tool's function, a policy, a script | none is handed the carrier or the resolver's answer |
    | a pickle, a copy in a cache | decision 3; no cache holds one |

### The order of one call

40. **An `exec` of a per-caller server's tool runs these gates in this order.** It amends the order of part 12 where the two differ, and a static server keeps part 12's.

    1. The caller's rung at the path, by part 12's decision 2.
    2. The caller's shape, by decision 12.
    3. Where the caller has no live connection: the call's deadline is made here and not at part 12's decision 8; the resolver is asked; the open is awaited.
    4. The tool in the caller's snapshot, `--help`, the object, the three checks and the policies, by part 12's decisions 2 to 6.
    5. The tool the caller was shown, by part 12's decision 7, against that caller's snapshot.
    6. The deadline where step 3 made none, and a place, by part 12's decisions 8 and 9.
    7. The resolver, where step 3 did not ask it.
    8. The comparison of decision 17.
    9. The claim, the send and the reply, by part 12's decisions 11 to 26, with the search of decision 35 before the reply is a `Run`.

    A read of a resource's body runs steps 1 to 3, part 11's decision 28, then steps 7 and 8 and the send. Reason: the source's decision 6, "every local refusal comes before the resolver", holds wherever a snapshot exists; where none exists the schema a local refusal needs is behind the open.
41. **The claim is as part 12 wrote it.** It holds the actor and no credential, and it is written after the resolver answered. A call refused by decision 16 or 17 wrote none.

## Cost

No statement is added on SQLite or on Postgres beyond parts 11 and 12. No table, column, index or lock is added, and no format number changes. Everything this part adds is in memory or on the network.

- **Per verb call**, about 150,000 a day. A call of a tool and a read of a body each add one awaited call of the host's resolver, under the call's own deadline, and no statement. A read of a row on a live connection adds nothing. The search of decision 35 is one pass over a reply already bounded by part 12's decision 26, for each credential the carrier holds: one in the ordinary case and at most 17.
- **In flight.** At the peak of about 20 calls a second, with a call bounded by the 30 seconds of part 12's decision 8, at most 600 calls are in flight even if every call were a call of one server's tools that ran to its deadline. A server's 1,024 connections hold them, so the wait of decision 19 is not reached at the reference deployment.
- **Opens.** An open is one negotiation and one walk: five requests for a server whose four lists are one page each. The least a pool can cost is one open a day for each pair of caller and server. The source ran a model, which was not run again here: 1,000 people, 3.5 sessions a day, 5 per-caller servers of which a session uses 3, and a quarter of actions on such a server, 35,700 a day. It gave 4,753 opens a day at 1,024 places a server, 0.13 an operation; 8,813 at 256 places; and 15,775 for one pool of 256 shared by every server. The assumptions behind it have no measurement.
- **A resolver that answers nothing.** A caller the host holds no credential for asks the resolver once for each operation at the server, since no entry is kept for it. What that costs is the host's function's to decide.
- **Sockets.** A server holds at most `caller_connections` connections, and a file system the sum of its servers' sizes beside its static ones. A host short of descriptors lowers the size and pays an open more often.
- **Memory.** A server's distinct snapshots hold at most `MCP_POOL_CATALOGUE_BYTES` together, and equal ones are held once. A carrier holds at most 17 credentials of at most 16,384 characters each.
- **Per lock.** None is added. The pool's bookkeeping is done between awaits. The resolver and an open are awaited outside the mount table's lock, as part 11's decision 8 requires. A caller's operation waits only on that caller's own open, or on a place.
- **A read never waits on a writer.** No statement is involved. A read waits on a walk in the one case of decision 26, once for each open.
- **Per file write, per index visit, per batch, per corpus.** Nothing.

## Left as it is

- A server connected with no credential, and every decision of part 11 for it.
- The rung a call needs, the claim, the one send and the table of ends of part 12.
- `Authority`: no field is added, and no token enters one.
- The verifier of the serving edge and the 401 of a request with no token.
- A child process's environment, which stays the SDK's default set.

## Tests

Each is written and seen failing before the code that passes it. The servers are built in the test's own process, over `httpx2.MockTransport` or the SDK's in-memory transport, and each leak test plants one secret that occurs nowhere else.

- `tests/test_credentials.py::test_a_credential_shows_nothing_of_itself`: `repr`, `str`, three formats, `pickle`, `json`, `copy`, `deepcopy`, equality, and a traceback printed with its locals.
- `tests/test_credentials.py::test_a_token_that_could_break_a_header_is_refused_without_being_repeated`: the six values of decision 4.
- `tests/test_credentials.py::test_a_credential_in_an_errors_data_stops_the_payload`: the failure names the type and holds no secret.
- `tests/mcp_servers/test_credentials.py::test_credentials_takes_three_shapes_and_refuses_a_string`: decision 6's table.
- `tests/mcp_servers/test_credentials.py::test_a_credential_needs_https_or_loopback_and_no_command`: decisions 7 and 8, each refused before the name is reserved and before a process is started.
- `tests/mcp_servers/test_credentials.py::test_a_static_credential_is_on_every_request`: the negotiation, each page of the walk, a call, a read of a body and the closing request each carry the header.
- `tests/mcp_servers/test_credentials.py::test_a_static_server_that_refuses_its_credential_raises_at_add`: decision 9.
- `tests/mcp_servers/test_credentials.py::test_a_per_caller_server_is_registered_with_no_request`: `add_mcp` returns with the transport having seen nothing and the resolver not asked.
- `tests/mcp_servers/test_caller.py::test_a_set_the_system_and_no_name_are_refused_before_the_resolver`: decision 12's table, with the resolver's count at zero.
- `tests/mcp_servers/test_caller.py::test_an_agent_for_ann_and_ann_have_two_connections`: and a user and a service of one name have two.
- `tests/mcp_servers/test_caller.py::test_a_caller_below_list_is_answered_as_an_unconnected_name`: for each shape of decision 12, with the resolver's count at zero.
- `tests/mcp_servers/test_resolver.py::test_the_resolver_is_asked_once_a_call_and_once_a_body`: and once for a call that opens.
- `tests/mcp_servers/test_resolver.py::test_a_walk_and_a_listing_from_above_ask_nothing`.
- `tests/mcp_servers/test_resolver.py::test_each_answer_has_one_end`: decision 16's table, with the transport's count and the claims' count beside each row.
- `tests/mcp_servers/test_resolver.py::test_a_resolver_that_raises_logs_the_type_and_no_word`: the exception's text holds a planted secret, and no record and no error holds it.
- `tests/mcp_servers/test_resolver.py::test_none_closes_that_callers_connection_and_no_others`.
- `tests/mcp_servers/test_pool.py::test_the_pool_is_bounded_and_a_closed_caller_opens_again`: two servers with `caller_connections=3`; a fourth caller on one closes exactly one idle connection of that server; live and closing ones never exceed 3; a caller the resolver answers `None` for closes none.
- `tests/mcp_servers/test_pool.py::test_with_every_connection_busy_an_open_waits_and_then_times_out`.
- `tests/mcp_servers/test_pool.py::test_two_first_operations_of_one_caller_share_one_open`: one negotiation is counted.
- `tests/mcp_servers/test_pool.py::test_an_open_outlives_the_call_whose_deadline_passed`: the next operation sends no negotiation.
- `tests/mcp_servers/test_pool.py::test_a_failed_open_is_not_tried_before_its_instant`: with the clock handed in.
- `tests/mcp_servers/test_pool.py::test_equal_snapshots_are_one_object_and_the_bytes_are_bounded`: a hundred callers with the same lists hold one snapshot; distinct ones past the bound close idle connections first.
- `tests/mcp_servers/test_pool.py::test_an_owner_starts_in_an_empty_context`.
- `tests/mcp_servers/test_views.py::test_each_caller_is_shown_its_own_lists`: a server that lists one tool for Ann and another for Ben.
- `tests/mcp_servers/test_views.py::test_a_first_read_waits_for_its_open_and_a_later_one_waits_for_no_walk`: the second half holds a walk open and counts the read answered.
- `tests/mcp_servers/test_views.py::test_a_listing_from_above_opens_nothing_and_says_so`: the record's kind, severity, path and words; and no record for a caller not shown the server.
- `tests/mcp_servers/test_views.py::test_a_caller_granted_one_tool_reaches_it_by_its_path_and_then_sees_the_road`: decision 27.
- `tests/mcp_servers/test_views.py::test_a_walk_answered_401_drops_that_callers_snapshot`.
- `tests/mcp_servers/test_carrier.py::test_the_header_goes_to_the_exact_origin`: the twelve spellings the probe ran.
- `tests/mcp_servers/test_carrier.py::test_no_redirect_carries_the_header_elsewhere`: the four redirects the probe ran, each with what the other target received: nothing.
- `tests/mcp_servers/test_carrier.py::test_a_loopback_client_ignores_the_environments_proxy`.
- `tests/mcp_servers/test_carrier.py::test_a_401_has_one_answer_for_each_kind_of_server_and_sends_nothing_again`: the transport's count is one, and the claim is settled.
- `tests/mcp_servers/test_leaks.py::test_a_reply_that_echoes_the_credential_is_withheld`: in a text block, across two blocks, in a key, in a block of bytes, in a resource's body, in a list page and in a server's error.
- `tests/mcp_servers/test_leaks.py::test_an_echo_of_an_earlier_credential_of_the_same_connection_is_withheld`: the resolver answers a second token while a call that carried the first is open.
- `tests/mcp_servers/test_leaks.py::test_no_record_row_or_result_holds_the_secret`: one caller lists, reads, calls, is refused, times out and is cancelled; then every log record of every logger at `DEBUG`, every row of the call log and the claims, every result and every file of the session's folder is searched.
- `tests/mcp_servers/test_leaks.py::test_the_sdks_loggers_pass_outside_a_credentialed_connection`.
- `tests/mcp/test_serve.py::test_the_token_a_caller_sent_is_not_forwarded`: a resolver that returns the inbound token, and a static server registered with it; nothing is sent in either.
- `tests/base/test_tools.py::test_callable_by_names_no_tool_of_a_per_caller_server_for_no_name`.
- `tests/lint/test_code_shape.py`: `vfs.credentials` is on its rung.

## Scope

In: `src/vfs/credentials.py`; `src/vfs/__init__.py` (the two names); `src/vfs/mcp_servers/pool.py` and `src/vfs/mcp_servers/carrier.py`, new; `src/vfs/mcp_servers/directory.py`, `owner.py` and `snapshot.py` (the per-caller rows, the owner's context, the shared snapshot); `src/vfs/base.py` (`add_mcp`'s two keywords); `src/vfs/catalogue.py` (`callable_by`); `src/vfs/mcp/serve.py` (the context variable of decision 17); `tests/lint/test_code_shape.py` (the rung); the docs named below; and the tests named.

Out, each with where it goes:

- An OAuth flow run by vfs, and a token exchange: a later release; choice 1.
- A credential that is not a bearer token: a second maker, when a server needs one; choice 2.
- A keyword for a child's environment: choice 4.
- A way for a host to close one caller's connections at once, without waiting for that caller's next call: not specified here.
- The skills view: part 14.

## What the docs must say

- The how-to page "Connect an MCP server" gains "A server that needs a credential": the two shapes; a resolver of ten lines; who is refused and why; that a caller is shown its own lists; that a listing from above opens nothing; and that the first read of a server waits for a connection.
- The Python reference gains `Credential` and `CredentialResolver`, from their docstrings, and the two keywords of `add_mcp`.
- `documentation/how-to/take-vfs-to-production.md`: what the echo search finds and what it does not, an encoded credential; that Python cannot wipe a string, so a credential lives until its carrier is dropped; that a withdrawn caller keeps reading the lists it holds until its next call or the next refused walk; that `caller_connections` is a count of sockets.
- The glossary gains "credential", "resolver" and "per-caller server".

## Earlier decisions this reverses

- **Part 11, decision 6**: its last clause is replaced by decision 8 here.
- **Part 11, decision 7**: a per-caller server does not connect at registration (decision 10).
- **Part 11, decision 21**: a caller's first read of a per-caller server waits on that caller's open (decision 26).
- **Part 11, decision 26**: before a caller's snapshot exists, a directory is not shown as a road (decision 27).
- **Part 12, decisions 8 and 10**: on a per-caller server the deadline is made before the open, and the call awaits its own caller's open (decision 40).
- **Part 12, decision 20**: the table gains the rows of decisions 31, 34 and 35.
- **Part 12, decisions 27 and 29**: amended by decisions 29 and 33.
- **The source, decision 4**: a bare `str` is refused, not wrapped (decision 6).
- **The source, decision 5**: the caller key holds the two kinds as well (decision 12).
- **The source, decision 8**: a resolver does not answer a `ResultError` (decision 16).
- **The source, decision 9**: a full and busy server waits and does not refuse `vfs.busy`; snapshots are bounded for each server and equal ones shared, where the source charged one budget of the whole router (decisions 19 and 23).
- **The source, decision 11**: a list refused with 401 does not open the connection again within the same operation (decision 28).
- **The source, decision 13**: `MCP_LIVE_CREDENTIALS` is not declared (decision 36).

## Not checked

- The carrier was run against `httpx2.MockTransport` and the SDK's one helper, and never under the SDK's whole client against a server. That its flow sees the status of a standing stream, of a resumed stream and of the closing request was not run.
- That a record the SDK logs from a task it starts itself is made in the owner's context, so the filter of decision 38 sees the variable, was not run.
- Whether an exception of the SDK or of `httpx2` holds the request, and so the header, on an attribute was not read. Decision 37 has no such exception rendered, and the leak test of every record and result is what would show one.
- The sketch in the probe keeps its secret outside the instance, in a table of the module. The build keeps it in a private slot, and that shape was not run.
- The model of opens is the source's and was not run again; its assumptions have no measurement, and `MCP_CALLER_CONNECTIONS` and `MCP_POOL_CATALOGUE_BYTES` rest on it and on arithmetic.
- Whether an idle connection holds a socket depends on the HTTP library's keep-alive and on a standing stream, and was not read. A process's descriptor limit was not costed.
- The three studies of part 11's decision 1 were not run, so no real server that asks for a credential was called.
- That the context variable of decision 17 reaches the caller's task through the SDK's server and the kernel's own tasks was not run.
- Nothing here is built, and no suite was run for it.

## Choices to confirm

Each takes the side that is additive or the cheaper to reverse.

1. **Where a credential comes from.** Taken: the host, by a value or a resolver; vfs keeps none. The other side is a store and an OAuth flow inside vfs, which the roadmap has at a later release.
2. **Bearer only.** Taken: one maker. The other side is a maker for a named header or for a name and password now.
3. **A bare `str` for `credentials=`.** Taken: refused with words that say how to wrap it. The other side is the source's: wrapped as `add_mcp`'s first act.
4. **A secret for a child process.** Taken: none, and no `env=`; a child that needs one is started through the host's own program. The other side is `env=`, a mapping whose values are `str` or `Credential`, set on the child and shown nowhere.
5. **No connection when a per-caller server is registered.** Taken: none, so a wrong URL is found by the first caller. The other side is one request with no credential, to learn that something answers there.
6. **The caller key.** Taken: the actor's and the subject's name and kind. The other side is the two names alone, as a stored session's owner is keyed.
7. **The token a caller sent.** Taken: never forwarded, and a resolver that returns it is a fault. The other side trusts the host's resolver with that choice.
8. **A server whose every connection is busy.** Taken: an open waits under its deadline. The other side is the source's refusal, `vfs.busy`, at once.
9. **A caller's first read.** Taken: it waits for the open. The other side answers three empty directories and a warning at once and opens behind the read, which needs a task that asks the resolver under no call.
10. **A reply that echoes the credential.** Taken: withheld whole. The other side shows it, on the ground that the server already holds the secret; the caller's model does not.

## One line

A host hands `add_mcp` one credential or a resolver, each caller of a per-caller server gets a connection and lists of its own, and the secret is written in one header to one origin and is shown, stored and logged nowhere.
