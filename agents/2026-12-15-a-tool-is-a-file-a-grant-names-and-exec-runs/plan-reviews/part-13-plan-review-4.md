# Spec review, the fourth: a connected server is called with the credential the host's store returns for the caller

Reviewed: [part 13](../part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md), at commit `7b404760` of the lane `build/P13`, on 2026-12-17. This is the fourth review, the second of the build phase, and the first to read the answers to [the third review](part-13-plan-review-3.md), which the part records as not reviewed again. It was made by a reader that wrote neither the part nor any earlier review. The part was read whole, once, before any finding was written. Read with it: the third review at its findings and Disposition, whose claims were not taken as evidence; [part 15](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md) at its decision 21 and [part 16](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md) at its decision 4, where each cites this part; [the plan](../plan.md) at its lines for part 13; and the tree of the lane, where parts 2 to 12 and 17 are built: `src/vfs/mcp_servers/owner.py` (the walk, its waiters, the negotiation, the backoff), `transport.py` (`HttpObservation`, the observed transport, `open_mcp_client`, `classify_call_error`), `registry.py`, `call.py`, `fanout.py`, `batch.py`, `directory.py` at `effective_mcp_deadline`, `src/vfs/base.py` at `add_mcp`, `_callable_tools`, `exec_takes_input` and every use of `self._mcp.servers`, `src/vfs/shell/host_components.py` at `execute`, `src/vfs/binding.py` at its refusal of unread input, and the installed SDK's `mcp/client/streamable_http.py` at `handle_get_stream` and `terminate_session`. The procedure is [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md) in the shape of the third review; its step 7, a diagram, is not applied, as in every earlier review. The time box was 45 minutes, and it was reached at the verdict. Not reached: the source spec; the part's own probe, which was not run again; the SDK's loggers; parts 11 and 12 as documents, read here only through the code built from them.

Probes run for this review, by `vx python` from the lane with a timeout, the scratch file `reports/P13/probe_spec_r2.py` under the build directory. Probe 1: `vfs` imports from the lane's `src/`; `httpx2.AsyncClient.__init__` holds `allow_env_proxies = trust_env and transport is None`; with `HTTPS_PROXY` set, a client built with no transport mounts the environment's proxies and a client built with a transport of its own mounts none. Every other fact below is READ at the line cited. Not run: any test, `scripts/ci.sh`, `scripts/docs.sh`, any engine leg.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The third review's findings, as the answers left them

1. H1, a shared walk: decision 28a is written and decisions 15, 28, 30, 34 and 43 cite it; READ. It decides a walk or an open whose starter still waits; a starter that has left before the 401 arrives is not decided; H1 below.
2. H2, four readers: decisions 10a, 25a, 26a and 26b are written, and the Scope names the modules; READ. A `search` root at or beneath a per-caller server with no live connection is not decided; M1 below.
3. H3, a caller's instant: decision 22 gives the figures and the reset, and they match the built `_BACKOFF_INITIAL_MS` and `_BACKOFF_MAX_MS` (`src/vfs/mcp_servers/owner.py:73-74`); READ, confirmed.
4. M1, the tree before parts 10 to 12: "Builds on" and "What the code does today" are restated, and every citation checked here holds (`base.py:1621-1630`, `:1697`, `:3599-3625`, `:3618`, `:3802`, `:5707`, `:5761`, `:5856`; `owner.py:194-197`, `:282-316`, `:487-501`, `:694-721`; `transport.py:427-452`, `:720-727`; `call.py:141`, `:179`, `:215-217`, `:293`; `batch.py:73-110`; `fanout.py:131-133`, `:489-502`; `binding.py:276-280`, `:353-354`; `serve.py:656-679`); READ. One restated fact is false, the first line of H2 below, and decision 32's premise is false, H3 below.
5. M2, two records of status: decision 30 keeps `HttpObservation` as the one record and decision 31's reversal is listed; READ. The one record does not see every request decision 34 reads a status of; H2 below.
6. L1, walks in progress: the Cost's memory line multiplies them; READ, confirmed.

## Decisions, one line each

1. Decisions 1 to 9: hold.
2. Decision 10: holds.
3. Decision 10a: holds as a rule; READ, the built readers take a `ServerSource` and call its `maybe_refresh`, `is_stale`, `ensure_fresh_snapshot` and `read_resource` as well as its `snapshot` (`batch.py:92-95`, `call.py:293`), so what a reader is handed for a per-caller server is the caller's owner or the means to open one, not a snapshot alone; L1.
4. Decisions 11 to 21: hold.
5. Decision 22: holds; the figures match the built owner.
6. Decisions 23 to 25: hold.
7. Decision 25a: holds at `/mcp`; a root at or beneath a per-caller server with no live connection is M1.
8. Decision 26: holds; READ, `effective_mcp_deadline` takes the sooner of the default and the line's budget (`src/vfs/mcp_servers/directory.py:507-513`), so the bound has a place to be read from.
9. Decision 26a: holds; its reason names a pool's places, and each server has a pool of its own; L2.
10. Decision 26b: holds; READ, `execute` awaits `exec_takes_input` before a piped line's stage starts (`src/vfs/shell/host_components.py:448-455`), so an awaited open has a place, and the built call passes `shell_deadline_ms` to `effective_mcp_deadline`, which takes the line's budget where sooner.
11. Decisions 27 and 28: hold.
12. Decision 28a: holds while the starter waits; READ, a starter whose deadline passes is answered `timeout` and the walk runs on (`owner.py:495-501`), and decision 21 keeps an open running past its starter; what a 401 then answers is H1.
13. Decision 29: holds.
14. Decision 30: the status of the standing stream and of the closing request is not in `HttpObservation`; H2.
15. Decision 31: holds; its 3xx of a POST is recorded (`transport.py:588-592`).
16. Decision 32: its premise, that the client follows the environment's proxy today, is false; H3.
17. Decision 33: holds.
18. Decision 34: its rows for a 401 on the standing stream cannot be read from the one record decision 30 names; H2.
19. Decisions 35 to 42: hold.
20. Decision 43: holds while the starter waits; H1.

## Acceptance criteria, countable as written

1. Each test under "Tests" names a file and a node id and counts requests, asks of the store, opens, records or calls of `rejected`; none names a clock. READ.
2. `tests/mcp_servers/test_carrier.py::test_an_https_client_keeps_the_environments_proxy` asserts what the built client does not do and decision 32 adds no code to make it do; H3.
3. No test names a walk or an open whose starter was answered before the 401 arrived; H1 adds one.
4. No test names a 401 on the standing stream as the record sees it; `test_a_token_that_expired_refuses_no_caller` and `test_each_request_carries_its_own_operations_credential` touch the stream and not its status; H2 adds one.

## The tests and the scope

1. The Scope names every module a per-caller server changes, file by file; READ against every use of `self._mcp.servers` in `src/vfs/base.py`. The seventh use, `:1562`, reads whether any server is registered and no snapshot, and needs no change.
2. One pull request after parts 11 and 12, both built in the lane, so the order holds.
3. Part 16's decision 4 adds one more reader, a walk's end at a tool; it is part 16's and is not this part's to name.

## Scale and the production posture

1. **Per verb call**, about 150,000 a day: one awaited call of the host's store a call and a body, under the operation's deadline, and no statement. Holds.
2. **Per batch**: one open a distinct per-caller server, one at a time under one deadline (decision 26a), and one ask of the store a body read (decision 15); 10,000 bodies beneath one server are 10,000 awaits of the host's store in a row under that deadline, bounded by it and by the read budget, and the Cost says so. Holds.
3. **Per lock**: none added; the store, the open and `rejected` are awaited outside the mount lock. Holds.
4. **A read never waits on a writer**: no statement is involved; a read waits on its own caller's open in decisions 26, 26a and 26b alone. Holds.
5. **Memory**: snapshots bounded at sixteen times `catalogue_bytes` a server, walks in progress multiplied out, carriers at 64 credentials each. Holds.
6. **Per file write, per index visit, per corpus**: nothing. Holds.
7. Both engines: no SQL is added; nothing differs between SQLite and Postgres.

## Constitution and AGENTS.md checks

1. Primitives: a connected server is a Mount of part 11 and its rows Entries; the pool, the store and the credential are host-facing types, not a sixth primitive. Holds.
2. No numpy, no designed scale cap: the four constants are stated defaults a host may raise or that bound memory. Holds.
3. `assert` narrows and never validates: decision 10a keeps every reader off `owner.snapshot` for a per-caller server. Holds.
4. Count never clock: holds; decision 22's test hands the clock in.

## Premortem

1. A call's deadline passes during the walk it started, the walk is answered 401, and the build either calls `rejected` on no task, keeps an entry and an instant for a credential nobody was told was refused, or drops both, each by the builder's choice. H1.
2. A host's token expires, the server answers the standing stream's reconnection 401, the SDK swallows it and retries with the old token, and decision 34's row for the stream is never reached because the one record holds no status for a GET. H2.
3. The builder writes `test_an_https_client_keeps_the_environments_proxy`, it fails, and to pass it `open_mcp_client` is changed to mount the environment's proxies on every HTTP connection, credentialed or not, a change to part 11 that no decision names. H3.

## Findings, most severe first

1. **H1. A walk or an open whose starter has already been answered when the 401 arrives has no decided answer** (decisions 21, 22, 28a, 34, 43). READ: a starter waits on its walk under its own deadline and is answered `timeout` while the walk runs on in the owner's subtask under `MCP_CONNECT_MS` (`src/vfs/mcp_servers/owner.py:495-501`, `:694-721`; `MCP_CONNECT_MS` is 30,000, `src/vfs/mcp_servers/snapshot.py:41`), and decision 21 keeps an open running after its starter's deadline passes or it is cancelled. Decision 28a makes a 401 on such a walk or open "decision 34's first row for that operation alone", `rejected` "called once, on that operation's task", and the caller's instant "set once"; decision 43 awaits `rejected` "under the operation's deadline"; decision 34's first row keeps the entry. When the starter has already been answered, there is no task, the deadline has passed, and no answer is given, so whether `rejected` is called, whether the entry is kept and whether the instant is set are each left to the build. Consequence if built: the build invents it, and either a host's store is told of a refusal from a task that is not the caller's, or a caller is held off for an instant on an answer it was never given. Fix text, to add to decision 28a: "Where the operation that started a walk or an open has been answered, by its deadline or by its cancellation, before the 401 arrives, the 401 is answered as one on a walk nobody waits on: the connection is ended with no closing request and its snapshot dropped, no entry is kept, no instant is set, `rejected` is not called, and every operation still joined is answered as a lost connection, unsent. The caller's next operation asks the store and opens." Add to `test_a_walk_joined_by_a_second_operation_carries_the_first_ones_credential` a starter whose handed-in deadline passes before the walk's 401, with `rejected` counted zero times, no instant set and the joiner answered as a lost connection. The text alone answers it; no ruling is needed.
2. **H2. The one record of status that decision 30 names does not record the standing stream or the closing request, and decision 34 reads a 401 on each from it** (decisions 30, 34; "What the code does today"). READ: the observed transport resets and fills `HttpObservation` only for a POST that is a JSON-RPC request (`src/vfs/mcp_servers/transport.py:573-592`); for a GET it records a resumption's failure and nothing else (`:614-628`), and a DELETE or a notification's POST records nothing. READ: the SDK's standing stream catches every exception of a GET, `raise_for_status` included, logs it at `DEBUG` and tries again (`mcp/client/streamable_http.py:224-271`), so a 401 there reaches no caller of the SDK. "What the code does today" says "Each request's status is recorded by `HttpObservation`", which is false for every request but a JSON-RPC request's POST. Decision 34 answers "a 401 on ... the standing stream" by ending the connection, and decision 30 says every classification reads that one record, so the build has nowhere to read that 401 from. Consequence if built: the build either keeps a second record in the carrier, which decision 30 refuses, or never sees the stream's 401, and a credential the server refused is sent again on each of the SDK's reconnections of the stream. Fix text, for "What the code does today": "`HttpObservation` records the status of a POST that carries a JSON-RPC request; for a GET it records only that a resumption failed, and a DELETE or a notification's POST records nothing (`transport.py:573-628`). The SDK catches a failed GET of the standing stream and tries again (`mcp/client/streamable_http.py:224-271`)." And for decision 30: "The observed transport also records, on the connection's owner, that a GET of the standing stream was answered 401; it is the one place that status is kept, and decision 34 reads it there. A 401 on the closing request is not recorded, since decision 34 answers it with nothing." Add to `test_a_token_that_expired_refuses_no_caller` a standing stream answered 401, with the connection ended, no entry kept and the stream's GET counted at most once with the refused credential. The text alone answers it; no ruling is needed.
3. **H3. Decision 32 rests on a client that follows the environment's proxy, and the built client follows none** (decision 32; "What the code does today"; `test_a_loopback_client_ignores_the_environments_proxy`, `test_an_https_client_keeps_the_environments_proxy`). READ: `open_mcp_client` hands the client a transport of its own, the observed transport over `httpx2.AsyncHTTPTransport()` (`src/vfs/mcp_servers/transport.py:421-437`). EXECUTED, probe 1: the HTTP library mounts the environment's proxies only where `trust_env` is set and no transport is given, so with `HTTPS_PROXY` set a client with a transport of its own mounts none. So `trust_env=False` for loopback `http` changes nothing, and "An `https` endpoint keeps the environment's proxy" is false today. Consequence if built: the https test fails, and the build either changes `open_mcp_client` to route every HTTP connection, credentialed or not, through a proxy the environment names, a change to part 11 that no decision names, or drops the test. Fix text, to replace decision 32: "**No client of a connection goes through a proxy the environment names.** The built client is given a transport of its own, and the HTTP library mounts the environment's proxies only on a client given none (run by the fourth review), so no request of any connection, loopback or not, reaches a proxy the environment names, and the header never does. This part keeps that and adds nothing; a host that needs a proxy for a server is not served by this part." In "What the code does today", replace "what this part adds is the carrier as the client's `auth` and `trust_env=False` for loopback `http`" with "what this part adds is the carrier as the client's `auth`; the client mounts no proxy of the environment, since it is given a transport of its own". Replace the two proxy tests with `tests/mcp_servers/test_carrier.py::test_no_client_reaches_the_environments_proxy`, for a loopback `http` and an `https` endpoint with `HTTPS_PROXY` and `HTTP_PROXY` set, the proxy's transport counting zero requests. Change the Scope's line for `transport.py` and the production page's line to match. The text alone answers it; no ruling is needed, since the side kept is the built behaviour.
4. **M1. A `search` rooted at or beneath a per-caller server, by a caller with no live connection, has no decided root check and no record** (decision 25a; part 15's decision 21). READ: the built root check classifies each root against the server's snapshot and answers an error for a root it does not find (`src/vfs/mcp_servers/fanout.py:489-502`). Decision 25a proves a root "against the calling caller's live snapshot alone" and writes the record of decision 25 only where a root is `/mcp`. For a caller with none, a root at `/mcp/mail/tools/send` is either refused as not found, which a `stat` of the same path, which opens, then contradicts, or answered with an empty ranking and no word, which is what decision 26's reason refuses for a listing: "three empty directories would tell an agent the server has no tools". Closed by: decision 25a saying what a root at or beneath a per-caller server answers for a caller with no live connection, for instance "such a root is proven by the rungs alone, as decision 25 proves the server's four directories, and the search carries one record at the server's path, the record of decision 25 with the words 'a search does not open a server that acts as its caller; read the server's own directory first'", with `test_a_search_opens_nothing_at_any_root` counting that record and no `vfs.not_found`. Part 15's decision 21, which writes the record "only where a root of the search is `/mcp` itself", is then restated to match. The text alone answers it; no ruling is needed.
5. **L1. Decision 10a hands a reader a snapshot or a mark, and the built readers need the owner as well** (decision 10a). READ: every reader takes a `ServerSource` and calls `maybe_refresh`, `is_stale`, `ensure_fresh_snapshot` or `read_resource` on it beside `snapshot` (`batch.py:92-95`, `fanout.py:366`, `call.py:293`), and decision 26's open is made inside the reader, after the rung. Fix text, for decision 10a: "Each reader is handed, for each per-caller server, the owner of the calling caller's live connection, or a mark that there is none which carries the server's pool, so that the reader opens by decision 26's order after it has proven the rung; no reader is handed another caller's owner."
6. **L2. Decision 26a's reason speaks of one pool, and each server has its own** (decision 26a). Fix text, to replace the reason's last clause: "opens one at a time keep a batch from asking the host's store and negotiating with several servers at once for one caller, and a server opened earlier in the batch stays in use, by decision 19, until the batch is answered."

## Checked and found clean

- `exec_takes_input` is awaited by the shell's host before a piped stage starts, so decision 26b's open has an awaited place, and its bound takes the line's budget through `effective_mcp_deadline`.
- The walk's waiters are told only whether a walk published (`owner.py:680-685`); decision 28a needs the starter told the 401 apart, which a richer waiter result gives without a new record; INFERRED, no finding.
- Decision 22's figures match the built backoff, and the caller's instant reads no timer.
- Decision 31's 3xx of a POST is recorded in `HttpObservation` (`transport.py:588-592`), so its reversal of the built `vfs.in_doubt` has its status.
- Decision 26a's opens are at most the number of distinct per-caller servers a batch names, so a 10,000-path batch beneath one server opens once.
- Part 15's decision 21 and decision 25a agree at `/mcp`; they differ only beneath a server, M1.
- No statement, table, lock or format number is added, and no read is made to wait on a writer.
- "Choices to confirm" holds eighteen entries, each with a side taken; the five ruled ones are marked "Ruled" and none is reopened here.

## Disposition

Awaits the part's author.

## Verdict

Not yet: H1, H2 and H3, then M1. On `7b404760`.
