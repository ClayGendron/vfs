# Code review of part 16, round 3: an edge may name a tool, and a walk reaches it

The review was given the part and the commit range, and none of the change's own reports. It is the third round: the second ended "Lands" on the part without its per-caller piece, and this round reviews that piece alone. The contract is [part 16](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md) decision 4 (and decision 8's new sentence on a lone seed's place), against part 13's contract for when a per-caller connection opens (`CallerServers`, `pool.open`, `open_for_read`, `batch._open_named`). The range is `78f32a8e..98974ee0` on the part's build branch (HEAD resolved to `98974ee0cb989c7c8f5aa16a30251474207c2132`), two commits: `ba96d0f1` "Prove and show a per-caller server's tool against the calling caller's own list" (6 files, +273 -89) and `98974ee0` "Say how an edge at a per-caller server's tool is proven and what it opens" (the part and the how-to page). The worktree was clean. Re-run: `ruff check`, `ruff format --check`, `ty check` (all zero); `tests/lint` with `tests/mcp_servers/test_caller.py test_directory.py tests/base/test_tools.py` (154 passed); `tests/mcp_servers/test_edges.py tests/base/test_tool_edges.py` (37 passed, `vfs.tool_edges` 100% covered by them); `tests/mcp_servers/test_leaks.py test_pool.py test_walk.py` (53 passed); four mutants and two probes under `reports/P16/r3/`. Not run: the Postgres leg (no storage, SQL or schema changed; the storage orders a walk's nodes in Python, `traverse.py:568`, so both engines give one order), `scripts/ci.sh`, `scripts/docs.sh check`, the whole suite. EXECUTED means run; READ means read in the file; INFERRED means reasoning.

## Scope

- `src/vfs/base.py`: `_tools(who)` is now a context manager over `self._mcp.view(who)`; `_walk` and the `mkedge`/`rmedge` proof read tools through it.
- `src/vfs/tool_edges.py`: `Tools` carries `CallerServers` and `open_ms`; `_open_servers` opens the caller's connection for an `mkedge` end or a `traverse` seed at a per-caller server's tool; a lone seed is placed by `(depth, stored address)`; `_tool_node` builds the node once from a `stat` row.
- `src/vfs/catalogue.py`, `src/vfs/mcp_servers/directory.py`: `_ask_rungs` folded into `tool_rungs`; `tool_node`/`tool_leaf_node` became `tool_stat_row`/`tool_leaf_row`.
- Two new tests in `tests/mcp_servers/test_edges.py`, one in `tests/base/test_tool_edges.py`; the part's decisions 4 and 8, Scope, Tests and first paragraph; `documentation/how-to/connect-an-mcp-server.md`.

## Round 2's findings

Round 2 held no problem. Its nits: 1 (a `meet` with a lone seed adds no "no path joins every seed" info) is not fixed and was left by instruction; EXECUTED, still so (`r3/probe_order.py`, the three `meet` rows). 2 (lone-seed node order tells an anchor stands) is fixed: across `outbound`, `inbound`, `neighborhood` and `meet`, seeds in either order and beside a file with neighbours at depth 1, the node order is the same with an anchor and without (`r3/probe_order.py`, 12 cases, all SAME in order); pinned by `test_a_lone_seed_stands_where_an_anchored_one_would`, which a mutant removing the sort fails (EXECUTED, mut4). 3 (the test reaching `fs._tools()`) is unchanged in kind: the test now calls `fs._tools(BEN)`. 4: `tool_rungs` is now the catalogue's one function, not an alias, and the row-to-`Node` build is one helper, `tool_edges._tool_node` (READ; no reference to `_ask_rungs`, `tool_node` or `tool_leaf_node` remains in `src/`, `tests/` or `documentation/`, EXECUTED by grep); `held_seams` is unchanged.

## Acceptance criteria against evidence

Decision 4, clause by clause:

- Every tool is read through the calling caller's own view: built. `_tools(who)` yields `Tools(catalogue, self._mcp.view(who), shell_deadline_ms())`; `CallerServers.__getitem__` maps a per-caller server only to `pool.live_owner(who)` (READ `registry.py:421-430`). EXECUTED: Ann's walk shows her tool; Ben's, with no connection and with his own connection, shows nothing of it; Ann is answered `vfs.not_found` at Ben's tool as a seed, as an `mkedge` end and in a `meet` (`r3/probe_percaller.py`). The test spies `ServerOwner.snapshot` and asserts no answer to Ben read Ann's (READ, EXECUTED).
- An end of `mkedge` and a seed of `traverse` open the caller's connection, rung first, below `list` nothing opens: built (`_open_servers`, the rung from the one question already asked). Mutant "drop the rung check" fails the named test at `store.asked` (EXECUTED, mut2).
- Once per server, in order of name, under one bound, later servers not opened once it has passed: built, the same shape as part 13's `batch._open_named`. Mutant "a fresh deadline per server" fails `test_an_edge_batch_opens_each_per_caller_server_once_under_one_bound` (EXECUTED, mut3). Ordering by name is also pinned by that test (cal before mail).
- A refused, failed or timed-out open answers its refusal at each end or seed at that server: built and pinned (dave, `permission_denied`; the batch, `timeout`).
- `rmedge` opens nothing: built (`if op == "mkedge"`), EXECUTED by probe (Ben's `rmedge` with no connection: zero opens, zero store questions), but not pinned: nit 1.
- A node a walk reaches opens nothing and is shown only from a live connection: built and pinned (Ben's `outbound` and `neighborhood` walks ask no store and open nothing). EXECUTED for `inbound` and `meet` too.
- A caller with no name is shown no such tool and its open is refused before the store: built. EXECUTED with posture `list` at `/` so the rung would allow the open: the seed and the end answer `vfs.unauthenticated` ("this server acts as a named caller"), zero opens, zero store questions (`r3/probe_percaller.py`); the named test covers the posture-`none` case.
- The system actor: EXECUTED, it opens a connection of its own (one store question for a seed and an end together) and is answered `vfs.not_found` at Ann's tool, as its own list holds `t-system`; it is shown nothing of Ann's tool in a walk. INFERRED consistent with part 13, since the open is the pool's own.

Named tests: `test_a_per_caller_servers_tool_is_proven_against_the_callers_own_snapshot` and `test_an_edge_batch_opens_each_per_caller_server_once_under_one_bound` exist in `tests/mcp_servers/test_edges.py` and pass; the part's Tests section names both.

## Findings, most severe first

No problem holds the change.

## Lenses

### Contract

As above, every clause of decision 4 is built; decision 8's new sentence is met. The how-to paragraph states what the code does (EXECUTED for each sentence). The part's restated Scope ("decision 4 ... were built after part 13 was merged into the lane") matches the tree.

### Scale

`_open_servers` is one pass over the ends, grouping by server, then at most one open per per-caller server named, all under one deadline: bounded by the number of servers, not by batch size. No new rights question: the open's gate reads the rungs the proof already asked. The 10,000-edge test (`test_a_batch_of_ten_thousand_edges_to_tools_asks_one_rights_question`) still passes. The lone-seed sort runs only when a lone seed exists, over the walk's nodes, which the storage already sorted in Python; it adds an O(n log n) pass to such a walk only. The `with` block in `_walk` holds the caller's own connection in use across the storage walk; it holds no lock and blocks no other caller.

### Tests

Counts and outcomes only, no clocks (the batch test uses a 100 ms bound and a held server, and asserts which servers saw a request, not a time). Mutants: drop the rung gate (killed), a deadline per server (killed), drop the lone-seed sort (killed), open on `rmedge` too (survives, nit 1).

### Ownership

The open-before-proof logic in `tool_edges._open_servers` is a third copy of the shape in `batch._open_named` and `directory.open_for_read` (group by server, name order, one bound, expired check, rung gate, refusal at each path). It differs in taking rungs already asked. Not a problem at this size; listed as nit 2.

### Adversarial

`r3/probe_percaller.py`: two callers on one per-caller server, each listing only its own tool; Ann's edge to her tool; Ben, the system actor and a caller with no name walking from the file by four methods, seeding at Ann's tool, making an edge to it and removing Ann's edge. No caller other than Ann is shown, holds or proves Ann's tool; nobody opens a connection by a reached node; a caller with no name reaches neither the store nor the server. `r3/probe_order.py` as above.

## Security

Guidance mode. One caller cannot see, hold, prove or reach another caller's tool or snapshot through an edge or a walk: every lookup goes through `CallerServers` built for the calling `who`, whose mapping holds only that caller's live owner (READ, EXECUTED). No credential is asked for a reached node, below `list`, by `rmedge`, or for a caller with no name (EXECUTED by `store.asked` counts). An anchor is a shared seam address, so an edge Ann made to `t-ann` is a stored row any caller who may read its source sees; it is shown with a tool only to a caller whose own list holds that name, dressed from that caller's own snapshot. This is decision 4 as written. `held` is unchanged.

## Nits

1. Low (tests). `src/vfs/tool_edges.py:127` `if op == "mkedge" else {}`: decision 4 and the how-to page say `rmedge` opens nothing, but no test pins it; a mutant that opens on `rmedge` too passes all 37 tests of both edge files (EXECUTED, `r3/mut1`). The named test's last `rmedge` is by Ann, who already holds a connection. Fix text: in `test_a_per_caller_servers_tool_is_proven_against_the_callers_own_snapshot`, have a caller with no live connection and `contribute` at `/docs` (Ben, before his first open, or carol with a grant at the tool) run `rmedge` of the edge and assert `len(server.rpc_seen("initialize"))` and `len(store.asked)` unchanged.
2. Low (ownership). `tool_edges._open_servers` repeats the shape of `mcp_servers/batch._open_named` (group by server, name order, one bound, the expired check, the refusal at every path of the server). A shared helper in `mcp_servers` taking a rung map would leave one copy.
3. Carried, by instruction: round 2's nit 1 (`meet` with a lone seed adds no "no path joins every seed" info; EXECUTED still so), nit 3 (the kernel test reaches `fs._tools(BEN)` and `fs._mounts`), and `held_seams` filtering the shipped seams through the live catalogue.

## Standards checks

- Imports at the top: READ, clean (`contextlib`, `Generator` under `TYPE_CHECKING`, `pytest` under `TYPE_CHECKING` in the test).
- `assert deadline is not None` in `_open_servers` narrows after `if named`; it validates nothing: READ.
- Comments at most two lines, no part numbers in code or docstrings: READ; `tests/lint` passed.
- `ruff check`, `ruff format --check`, `ty check` at zero: EXECUTED.
- Commit subjects in words; bodies say what, why and how tested, with the attribution lines: READ.

## Disposition

Nit 1 is answered by `84135f43`: the named test now has a caller with no live connection remove an edge whose source is the per-caller server's tool, and asserts that the store was not asked and no connection opened; the mutant that opens on `rmedge` fails it. An `rmedge` proves only its source end, so the test names the tool as the source; a tool as the target of `rmedge` reaches no proof at all. Nit 2 and the carried nits stand.

## Verdict

Lands: decision 4 is built as written on part 13's view, every lookup of a tool is through the calling caller's own live connection, an end or a seed opens that connection exactly as a `stat` does (rung first, once a server, in name order, under one bound) and a reached node or `rmedge` opens nothing; the two named tests pass and kill their mutants, and probes across Ann, Ben, the system actor and a caller with no name found no cross-caller sight, proof or credential question. Round 2's order nit and the duplicated build are fixed; the one gap is that "`rmedge` opens nothing" is unpinned (nit 1).
