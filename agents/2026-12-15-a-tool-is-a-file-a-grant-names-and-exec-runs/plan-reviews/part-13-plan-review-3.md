# Spec review, the third: a connected server is called with the credential the host's store returns for the caller

Reviewed: [part 13](../part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md), at commit `018683f8` of the lane `build/P13`, on 2026-12-17. This is the third review, the first of the build phase, and the first to read the text as changed by the ruling of 2026-12-15 on the host's store. It was made by a reader that wrote neither the part nor [the first review](part-13-plan-review.md) nor [the second](part-13-plan-review-2.md). The part was read whole, once, before any finding was written. Read with it: the two earlier reviews at their findings and Dispositions, whose claims were not taken as evidence; [the plan](../plan.md) at its lines for part 13; [part 15](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md) and [part 16](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md) where each cites this part; and the tree of the lane, where parts 2 to 12 and 17 are built: `src/vfs/mcp_servers/` (`owner.py`, `transport.py`, `registry.py`, `directory.py`, `call.py`, `fanout.py`, `batch.py`, `__init__.py`), `src/vfs/base.py` at `add_mcp`, `_callable_tools` and `exec_takes_input`, `src/vfs/catalogue.py` at `callable_by`, `src/vfs/mcp/serve.py` at the bearer edge, `src/vfs/authority.py`, `src/vfs/result_errors.py` and `tests/lint/test_code_shape.py`. The procedure is [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md) in the shape of the second review; its step 7, a diagram, is not applied, as in both earlier reviews. The time box was 45 minutes, and it was reached at the verdict. Not reached: the source spec; the part's own probe, which was not run again; the SDK's transport and loggers, which the second review ran; parts 11 and 12 as documents, read here only through the code built from them.

Probes run for this review, by `vx python` from the lane with a timeout, the scratch file `reports/P13/probe_spec_r1.py` under the build directory. Probe 1: `vfs` imports from the lane's `src/`; a `ServerOwner` that has not walked raises `AssertionError` when its `snapshot` is read; `vfs` holds no `Credential`; the blocking `add_mcp` takes `name`, `server` and the four bounds and nothing else. Every other fact below is READ at the line cited. Not run: any test, `scripts/ci.sh`, `scripts/docs.sh`, any engine leg.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The earlier reviews and the ruling, as they now stand

1. The first review's two Highs and fourteen Mediums and the second review's two Highs and five Mediums are each answered in the part's text by a decision this review found where the answers say; READ. None is reopened here.
2. The ruling's six changes (decisions 2, 3 to 5, 12, 13, 34 and 43) are each written into a decision, and the reversals list names them; READ.
3. The part's text is of `c279eb26` and `29591618`; the tree it builds on has moved by parts 10 to 12, and the findings below are where that move matters.

## Decisions, one line each

1. Decision 1: holds.
2. Decision 2: holds; READ, `vfs.models` sits above `vfs.authority` and below `vfs.base` on `LAYERS` (`tests/lint/test_code_shape.py:64-104`).
3. Decision 3: holds; the private slot was not run, as the part says.
4. Decision 4: holds; READ, `MAX_TOKEN_BYTES` is `16 * 1024` (`src/vfs/authority.py:98`, not `:92`).
5. Decision 5: holds; the refused names rest on one SDK version, as choice 2 says.
6. Decision 6: holds; READ, the built signature has the four keywords the decision keeps (`src/vfs/base.py:1621-1630`); EXECUTED, probe 1, for the blocking twin.
7. Decisions 7 and 8: hold.
8. Decision 9: holds; READ, part 11's five phrases are built (`src/vfs/mcp_servers/transport.py:663-678`).
9. Decision 10: holds as a rule; its consequence for every built reader of a server's one snapshot is H2.
10. Decision 11: holds.
11. Decisions 12 and 13: hold; READ, `owner_key` leaves out kinds and the folder (`src/vfs/authority.py:640-652`), and the part's key adds kinds, as it says.
12. Decisions 14 to 16: hold; READ, each kind named exists (`src/vfs/result_errors.py:131-161`).
13. Decision 17: holds; READ, the bearer edge is now `src/vfs/mcp/serve.py:656-679`, not `:636-640`.
14. Decisions 18 to 21: hold as a pool; the owner task of the tree is started in the caller's context (`src/vfs/mcp_servers/owner.py:233`), which decision 18 changes for a per-caller owner, as it says.
15. Decision 22: the length of a caller's own instant after a 401 is not given; H3.
16. Decisions 23 and 24: hold.
17. Decision 25: holds for `ls`, `tree`, `glob` and `grep`; `search` beneath `/mcp` is built and not named; H2.
18. Decision 26: holds for the six reads it names; a batched read is not named; H2.
19. Decision 27: holds.
20. Decision 28: a walk that an operation joins after it started is neither "a walk nobody waits on" nor one an operation awaits; H1.
21. Decision 29: holds; READ, `callable_by` takes one snapshot per server (`src/vfs/catalogue.py:928-955`), fed from `owner.snapshot` of every server (`src/vfs/base.py:1697`), which decision 29 changes.
22. Decision 30: a second per-request record beside the built one; M2. Its awaited walk is H1.
23. Decision 31: holds; it changes the built answer to a 3xx of a call, `vfs.in_doubt`, unsettled (`src/vfs/mcp_servers/transport.py:720-727`), on a credentialed connection; M2.
24. Decisions 32 and 33: hold.
25. Decision 34: holds but for the shared walk; H1.
26. Decisions 35 to 39: hold; READ, `MCP_SNAPSHOT_OFFLOAD_BYTES` is built (`src/vfs/mcp_servers/__init__.py:51`).
27. Decision 40: holds; READ, the built call awaits a due walk at `ensure_fresh_snapshot` (`src/vfs/mcp_servers/call.py:293`), which joins a walk already running; H1.
28. Decisions 41 and 42: hold.
29. Decision 43: holds but for the shared walk, where how many times `rejected` is called is not decided; H1.

## Acceptance criteria, countable as written

1. Each test under "Tests" names a file and a node id, and counts requests, asks of the store, opens or records; none names a clock. READ.
2. No test names `exec_takes_input`, a scoped `search` or a batched read of a per-caller server; H2 adds them.
3. No test names an operation that joins a walk it did not start; H1 adds one.

## The tests and the scope

1. The Scope names `owner.py` as the builder of the HTTP client; the tree builds it in `open_mcp_client` (`src/vfs/mcp_servers/transport.py:427-452`). M1.
2. The Scope does not name `transport.py`, `registry.py`, `call.py`, `fanout.py` or `batch.py`, each of which a per-caller server changes: the registry maps a name to one owner (`src/vfs/mcp_servers/registry.py:31-46`), and six dispatchers are handed that map (`src/vfs/base.py:1697`, `:3617`, `:3801`, `:5706`, `:5760`, `:5855`). M1.
3. One pull request after parts 11 and 12; both are built in the lane, so the order holds.

## Scale and the production posture

1. **Per verb call**, about 150,000 a day: one awaited call of the host's store for each call and each body, under the operation's deadline, and no statement. Holds.
2. **Per batch**: a batched read of many bodies of one per-caller server asks the store once per body, one after another under one deadline (`src/vfs/mcp_servers/batch.py:73-110`, `:279`), by decision 15; bounded by the deadline and the read budget, not by a declared count. Where a batch spans several per-caller servers with no live connection, how many opens it waits on is not decided; H2.
3. **Per lock**: none added; the store and the open are awaited outside the mount lock. Holds.
4. **A read never waits on a writer**: no statement is involved; a read waits on its own caller's open in decision 26 alone. Holds.
5. **Memory**: snapshots are bounded at sixteen times `catalogue_bytes` a server, but walks in progress are outside the bound at `catalogue_bytes` each, and up to `caller_connections` opens may walk at once, so the product, 1,024 times 16 MiB at the defaults, is not stated. L1.
6. **Per file write, per index visit, per corpus**: nothing. Holds.
7. Both engines: no SQL is added; nothing differs between SQLite and Postgres.

## Constitution and AGENTS.md checks

1. Primitives: a connected server is a Mount of part 11 and its rows Entries; the pool, the store and the credential are host-facing types, not a sixth primitive. Holds.
2. No numpy, no designed scale cap: `caller_connections`, `MCP_POOL_SNAPSHOTS`, `MCP_LIVE_CREDENTIALS` and `MCP_CALLER_IDLE_MS` are stated defaults a host may raise or that bound memory, each named as resting on no measurement. Holds.
3. `assert` narrows and never validates: decision 10 publishes a server with no snapshot, and every built reader reads `owner.snapshot`, whose `assert` would then be what refuses (EXECUTED, probe 1); H2.
4. Count never clock: holds.

## Premortem

1. The build reuses the owner's shared walk as it stands, and a caller whose operation joined a walk started by a listing is refused `vfs.permission_denied` and its store told `rejected` for a credential the walk never carried. H1.
2. The first `ls /mcp` after a per-caller server is registered raises `AssertionError` out of `_ls_head`, or under `python -O` an `AttributeError` on `None`, because the build changed the reads decision 25 names and not the readers the part does not name. H2.
3. A line `cat body | /mcp/mail/tools/send` by a caller with no connection answers "takes no input" from `exec_takes_input`, and the tool is sent with no standard input. H2.

## Findings, most severe first

1. **H1. An awaited walk is shared in the built owner, and the part decides the credential and the 401 of a walk as if one operation stood behind it** (decisions 15, 28, 30, 34, 40 step 8, 43). READ: `ensure_fresh_snapshot` joins a walk already running, whoever started it, through `_walk_waiters` (`src/vfs/mcp_servers/owner.py:295-316`, `:487-501`); `maybe_refresh` starts a walk nobody waits on (`:265-280`); `walk_now` is joined the same way (`:282-293`); one `_run_walk_cmd` runs it in an owner subtask (`:694-721`). READ: decision 30, "an awaited walk ... is sent with the variable set to the operation that awaits it"; decisions 34 and 43 answer the first row and call `rejected` for "an awaited walk". Undecided: which credential a walk carries that two operations of one caller await, each with its own answer of the store; what an operation answers that joined a walk nobody waited on, which carried the connection's last credential; and how many times `rejected` is called. Consequence if built: the builder invents it, and either a caller is refused, and its store told, for a credential its own operation never sent, or a 401 on an operation's own credential is answered as one nobody waited on. Fix text, for decision 30 and decision 34: "A walk carries the credential of the operation that started it, or, where no operation started it, the credential an operation last handed the connection. An operation that joins a walk it did not start adds no credential to it. A 401 on a walk is decision 34's first row, and `rejected` is called once, only for the operation that started the walk; every operation that joined it is answered as part 12's decision 20 answers a lost connection, unsent, and a walk nobody started is answered as a walk nobody waits on." The text alone answers it; no ruling is needed.
2. **H2. Four built readers of a server's one snapshot are not decided for a per-caller server** (decisions 10, 25, 26, 29, 40; Scope; Tests). EXECUTED, probe 1: an owner with no snapshot raises `AssertionError` on `snapshot`. READ: every reader takes `owner.snapshot` of every server unconditionally: `_callable_tools` (`src/vfs/base.py:1697`), the head listing (`src/vfs/mcp_servers/directory.py:556`, `:656`), the fanout (`src/vfs/mcp_servers/fanout.py:263`, `:396`, `:495`), the batch (`src/vfs/mcp_servers/batch.py:81`) and `exec` (`src/vfs/mcp_servers/call.py:179`). Decisions 25 and 29 decide what the head and `callable_by` show; three paths have no decision. (a) `exec_takes_input` asks the snapshot whether a tool reads standard input before a line runs it (`src/vfs/base.py:3599-3625`, `src/vfs/mcp_servers/call.py:118-153`); for a caller with no live connection the part says neither "opens" nor "answers no". (b) `search` scoped at or beneath a per-caller server is served by the fanout today and is in neither decision 25's list nor decision 26's; part 15's decision 21 assumes it opens nothing. (c) A batched read (`answer_mcp_batch`, one snapshot capture for all paths) that names paths beneath one or several per-caller servers with no live connection: whether it opens each, under one deadline, before the first path, is not decided. Consequence if built: an `assert` becomes the refusal, a piped call silently drops its input, and a batch opens an unbounded or an undecided set of servers. Fix text: "A per-caller server is published with no snapshot, and the registry answers a caller's snapshot, or none, by the caller key; no reader reads a snapshot of a server it was not handed for the caller. `exec_takes_input` by a caller with no live connection runs decision 26's order at the tool's path and opens, under the bound of decision 26. A `search` opens nothing at any root and ranks a per-caller server from the caller's live snapshot alone, with decision 25's record where a root is `/mcp`. A batched read opens, in the order of decision 26 and under the batch's one deadline, each per-caller server one of its paths lies at or beneath, at most once a server, before the first of that server's paths is answered; a server whose open fails answers each of its paths with that open's refusal." Add `exec_takes_input`, `search` and batch tests, and name `registry.py`, `call.py`, `fanout.py` and `batch.py` in the Scope. The text alone answers it; no ruling is needed.
3. **H3. The instant a caller waits after the server answered its open 401 has no length** (decision 22; decision 34's table, first row; `test_a_server_that_refuses_connections_is_tried_once_for_ten_callers`). READ: the server's instant is "part 11's backoff of 250 ms doubling to 30 s"; a 401 keeps "an instant of that caller's own" with no figure, no doubling and no reset. Consequence if built: the builder chooses how long a refused caller is answered without the store being asked, which is how long a host's fixed credential waits to be tried. Fix text: "The caller's own instant follows part 11's backoff for that caller alone, 250 ms doubling to 30 s at each 401 of an open, and is reset when that caller's open succeeds or its entry is removed." The text alone answers it; no ruling is needed.
4. **M1. "Builds on", "What the code does today" and the Scope describe the tree before parts 10 to 12 were built** ("Builds on", "What the code does today", Scope; decisions 17, 30). READ: parts 10, 11 and 12 are listed "drafted and not built"; they are built in `src/vfs/mcp_servers/`. The HTTP client is built by `open_mcp_client` in `transport.py` (`:427-452`) with `Timeout(30.0, read=300.0)`, which decision 30 asks for and which already stands; the Scope gives it to `owner.py`. The registry, `call.py`, `fanout.py` and `batch.py` are each changed and not named (see H2). Citations moved: `serve.py:636-640` is `:656-679`; `MAX_TOKEN_BYTES` is `authority.py:98`. Closed by: the three sections restated against the lane's tree, file by file, with the modules a per-caller server changes named in the Scope.
5. **M2. Decision 30 adds a per-request record of status beside the one the tree already has, and does not say how the two meet** (decisions 30, 31, 34, 37). READ: `ACTIVE_HTTP_OBS` and `HttpObservation` (`src/vfs/mcp_servers/transport.py:79`, `:157-280`) record each JSON-RPC POST's status, content type and session per command, set in the owner subtask of each walk, read and call (`src/vfs/mcp_servers/owner.py:694-823`), and are set during the negotiation as well (`:581-621`), so the standing stream already inherits the negotiation's record. Decision 30 makes "one context variable" that holds "its credential and a place for its status", unset at the negotiation. If it is the built variable, `owner.py:582` contradicts it; if it is a second, the part should say that the status is read from `HttpObservation` and the new variable carries the credential alone, so that classification keeps one record. Decision 31 also changes the built answer to a 3xx of a call from `vfs.in_doubt`, unsettled (`transport.py:720-727`), to `vfs.unavailable.backend`, settled, on a credentialed connection; the reversals name part 12's table only as gaining rows. Closed by: decision 30 naming `HttpObservation` as the place of the status and the new variable as the credential's alone, and the reversal of decision 31 written as one.
6. **L1. The Cost's memory line leaves the walks in progress unmultiplied** (Cost, Memory; decision 23). Fix text, to add to the line: "Walks in progress are outside that bound, at most `catalogue_bytes` each, and up to `caller_connections` opens may walk at once, so a server's walks in progress hold at most 1,024 times 16 MiB, 16 GiB, at the defaults; a host that connects a server with long lists lowers `catalogue_bytes` or `caller_connections`."

## Checked and found clean

- `vfs.credentials` can sit on the `vfs.models` rung and import `vfs.authority` alone; `vfs.mcp_servers` and `vfs.mcp`, which use it, are above it.
- Every error kind the part names exists, with `vfs.unavailable` and `vfs.unavailable.backend` distinct (`src/vfs/result_errors.py:156-157`).
- `effective_mcp_deadline` and `shell_deadline_ms` are built (`src/vfs/mcp_servers/directory.py:507-513`, `src/vfs/base.py:3624`), so decision 26's bound has a place to be read from.
- `callable_by` answers every tool for the system and for a storage with no grants (`src/vfs/catalogue.py:954-955`); decision 29's rule for a caller with no name keeps `serve`'s check sound.
- The built client follows no redirect itself and has the SDK's timeouts, as decision 30 requires.
- No statement, table, lock or format number is added, and no read is made to wait on a writer.
- "Choices to confirm" holds fifteen entries, each with a side taken; the five ruled ones are marked "Ruled".

## Disposition

Answered on 2026-12-17 in the part's section "Answers to the third review of 2026-12-17". Each finding was checked against the lane's tree at `018683f8` and held; none needed a ruling. The answers have not been reviewed.

- H1: decision 28a, new, and decisions 15, 28, 30, 34 and 43 restated: a walk or an open carries the credential of the operation that started it, a 401 is the starter's alone with `rejected` called once, and a joiner is answered as a lost connection, unsent. One test; choice 17.
- H2: decisions 10a, 25a, 26a and 26b, new: a reader is handed the caller's snapshot or none; a `search` opens nothing; a batched read opens each per-caller server once, one at a time under its one deadline; `exec_takes_input` opens and gathers where it cannot learn. Four tests; the Scope names `registry.py`, `call.py`, `fanout.py` and `batch.py`; choices 16 and 18.
- H3: decision 22 gives the caller's instant the owner's built backoff, 250 ms doubling to 30 s, reset on a successful open or a removed entry. One test.
- M1: "Builds on", "What the code does today" and the Scope restated against `018683f8`, the client given to `open_mcp_client`, and the moved citations restated.
- M2: decision 30 keeps `HttpObservation` as the one record of status and the new variable as the credential's alone; decisions 31, 34 and 37 read that record; decision 31's reversal of the built `vfs.in_doubt` for a 3xx is written, and listed among the reversals.
- L1: the Cost's memory line multiplies the walks in progress, 16 GiB at the defaults, and the production page says it.

## Verdict

Not yet: H1, H2 and H3, then M1 and M2. On `018683f8`.
