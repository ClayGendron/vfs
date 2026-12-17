# A connected server's tools are entries beneath `/mcp`, one set for every caller, and no tool is ranked or anchored apart

A part written on 2026-12-17 against the work branch at `215e30a0`, part 5 of [the plan](plan.md). It carries the spec's decision 13, and decisions 2, 7 and 12 for `/mcp`, on part 4's start, selection and edges, and removes what parts 4 and 5 leave without a user: the in-process ranker, the anchor rows and the seam addresses. Nothing is built and nothing here is reviewed. Every claim about the tree is read at `215e30a0`, where `src/` is the tree of `be4169d3`, or printed by [the race probe](probes/what_many_processes_writing_the_same_manuals_at_once_answer.py) ([its output](probes/what_many_processes_writing_the_same_manuals_at_once_answer_output.md)) and [the start probe](probes/what_a_start_would_cost_by_writing_every_shipped_manual.py) ([its output](probes/what_a_start_would_cost_by_writing_every_shipped_manual_output.md)). No probe was run against a connected server for this part. Part 3's names are its own: `stored_tools`, `write_tools`, `keep_tools` and the column `tool`.

## The outcome wanted

A server `gh` connected with a credential store, so each caller's own credential is sent, with no caller connected yet:

```
$ ls /mcp/gh                     # nothing is opened
prompts/  resources/  tools/
$ ls /mcp/gh/tools               # empty until a first caller's connection opens
$ exec /mcp/gh/tools/issues --repo x      # ann: her connection opens, her list is written
...
$ ls /mcp/gh/tools               # ben: read from the database, nothing opened
issues  pulls
$ search "open an issue"         # one index: the manual ranks as a file does
/mcp/gh/tools/issues
$ exec /mcp/gh/tools/issues --repo x      # ben: his connection opens, his credential is sent
```

A second process of the same application connected to the same `gh` writes nothing its own list does not change. `remove_mcp("gh")` moves `/mcp/gh` to the trash.

## Builds on

- **Part 4 of this plan**, to be built first: the start that writes the entries that differ and a read verb that never writes; `exec`'s selection on the mark and the 126 of a function the process does not hold; an edge at a tool as an edge at a file; and a root that is no `SupportsToolEntries`, which keeps no tool.
- **Part 3 of this plan**: the read of what is stored at many paths, the write of tool entries, `keep_tools` and the cap at `read` beneath `/mcp`.
- **A connected server's directory**, built by parts 11 and 12 of [the tool plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md): `ServerOwner` walks the server's lists into an immutable `ServerSnapshot`, again past `list_floor_ms` or on a change the server announces (`src/vfs/mcp_servers/owner.py:579-605`, `:1267-1284`), and the router answers `/mcp/<server>/{prompts,resources,tools}` from it (`src/vfs/mcp_servers/directory.py`, `fanout.py`, `batch.py`). `exec` checks the words against the snapshot's binding and sends one call behind a claim (`src/vfs/mcp_servers/call.py:164-411`).
- **A caller's own connection**, built by part 13 of the tool plan: a server connected with a `CredentialStore` holds one connection for each caller in a `CallerPool`, opened on demand by the caller's first read or call, bounded by `MCP_CALLER_CONNECTIONS`, closed when idle, its snapshots shared on a `SnapshotShelf` (`src/vfs/mcp_servers/pool.py`), and `CallerServers` hands each verb the caller's own view (`src/vfs/mcp_servers/registry.py:393-463`).
- **Ranked search over manuals, and edges at a tool**, built by parts 15 and 16 of the tool plan: the `/mcp` head of `src/vfs/manual_search.py` and the anchor rows of `src/vfs/tool_edges.py`, left by part 4 for `/mcp` alone.

## Terms

- **A server called with one credential**: one connected with `credentials=None` or one `Credential`; the application's own connection is the one every caller's call is sent on.
- **A server called with each caller's own**: one connected with a `CredentialStore`; it has no connection of the application's.
- **A server's tool entry**: a tool entry, in part 4's sense, at `/mcp/<server>/tools/<name>`, whose text is the manual `render_tool_manual` builds.
- **The server's view**: what the router still answers from a snapshot beneath `/mcp/<server>/prompts` and `/mcp/<server>/resources`.
- **The process's list of a server**: the tool list of the last walk the process wrote from, for that server or that caller's connection, kept by its digest.

## What the code does today

Read at `215e30a0`.

- **A server's tools are a snapshot in memory, one for each caller where the caller's credential is sent.** `ToolEntry` holds the manual, the binding, the face and the seam of each tool (`src/vfs/mcp_servers/snapshot.py:129-144`); `ServerSnapshot` holds them with the prompts, resources and the resources' index (`:196-260`). A listing of `/mcp/<server>/tools` for a server called with each caller's own opens the caller's connection and answers its own snapshot; part 13's `open_for_read`, `unopened_servers`, `unopened_rows` (`directory.py:208-275`), `_open_named` (`batch.py:148`) and `_open_beneath` (`fanout.py:766`) do it, and a listing from above opens nothing and says so.
- **Rights beneath `/mcp` are asked at seam addresses.** `parse_mcp_path` answers each target with `seam_address(face)`, `/.vfs/mcp/...` (`directory.py:117-136`), and every answer asks `rungs_at` there, at most two questions a call.
- **A search ranks a server's tools in the process.** `answer_mcp_search` (`fanout.py:167`) is the `/mcp` head; `_SEARCH_HEADS` holds `MCP_HEAD` after part 4 (`src/vfs/base.py:378`); `ServerBudget` embeds each server's manuals under `MCP_EMBED_MANUALS` and `MCP_EMBED_FLOOR_MS` unless `add_mcp(embed=False)` (`src/vfs/base.py:1764-1765`, `:1786-1788`); `tool_embedder=` and `tool_vectors=` are keywords of both file system classes (`:637-650`, `_tool_vectors_of` at `:6617`).
- **An edge at a server's tool is an anchor.** `src/vfs/tool_edges.py` writes an empty file at `/.vfs/mcp/<server>/tools/<name>` and opens a per-caller server's connection to prove an end (`_open_servers`); `Edge` admits a path beneath `/.vfs` for it (`src/vfs/models/edge.py:9-16`).
- **The seam addresses.** `seam_address`, `face_address`, `resolve_seam_address`, `is_seam_view_path` and `_SEAM_VIEW_NAMES` (`src/vfs/paths.py:75`, `:765-878`) and the seam branches of `rebase_face_path` (`:881`); after part 4, `_SEAM_VIEW_NAMES` holds `mcp` alone.
- **The suite excludes manuals from a search by hand.** `NO_TOOLS = ("/bin/**", "/mcp/**")` (`tests/support/base_doubles.py:46`) is passed as `globs_not` by nine files.
- **What many writers of one list answer.** The race probe's 2, 4 and 8 file systems on one Postgres 16 schema, and 4 on one SQLite file, writing the same 112 texts at once, left 112 live rows and 112 versions with no conflict, deadlock or duplicate, fresh and present alike.

## The problem

Ruled on 2026-12-17 (the spec's decision 13): a server has one set of entries whichever credential it is called with, and a read of them opens no connection. The tree answers `/mcp/<server>/tools` from memory, one answer for each caller of a per-caller server, ranks it by a second ranker, links it through anchors, and asks its rights at seam addresses. With `/bin` moved by part 4, `/mcp`'s tools are the last user of the ranker, the anchors and the seams, so moving them removes all three. Many processes of one application each hold their own connection to the same server and would each write its list.

## Decisions

### Where a server's tools are kept

1. **Ruled on 2026-12-17: a server's tools are one set of entries beneath `/mcp/<server>/tools`, written by the system and shared by every caller.** Each is a tool entry of part 4: a file of `text/plain`, executable and marked, whose text is `render_tool_manual(descriptor, server)` as the router answers it today. Nothing else of the tool is stored: the descriptor and the binding stay in the snapshot of the connection that walked it. `/mcp` and `/mcp/<server>` and `/mcp/<server>/tools` are directories the write makes. Who is shown an entry is decided by the posture and the grants at its path (part 2), and part 3's cap holds every caller at `read` there. Reason: the ruling's.
2. **A server called with one credential has its entries written when the application connects, and again when its list changes.** `add_mcp` returns after its first walk and after that list is written: the kernel reads what is stored at the list's paths in one statement a slice, and lists `/mcp/<server>/tools` as the system to find stored entries the list lacks; it hands the entries that differ, by part 4's decision 2, to part 3's write and deletes, to the trash, the entries the list lacks. A later walk whose tool list differs from the process's list of that server does the same; a walk whose list is the same writes nothing and reads nothing. Reason: the spec's choice 6, side taken: the server's list, read with the application's one credential, is the whole truth of what it offers.
3. **A server called with each caller's own has its entries first written when the first caller's connection opens, and holds every tool any caller's list has held.** A caller's connection that opens and walks reads what is stored at its list's paths in one statement and writes only the entries that are absent; it overwrites none. A later walk on the same connection whose list differs from that connection's previous list writes the entries that are absent and those whose descriptor changed in that list. No walk of such a server deletes an entry. `add_mcp` of such a server opens nothing, as built, and makes the directory `/mcp/<server>/tools`, so the server is listed before any caller connects. Reason: the ruling's; one caller's list cannot show that a tool is gone for all, and a connection that only adds on its first walk cannot undo what another caller's list wrote. The side not taken: a first walk that overwrites a differing manual, which, where a server describes a tool differently to two callers, would write it back and forth at each connection's open.
4. **`remove_mcp` deletes the server's entries.** After the server is withdrawn and its connections closed, as built, the kernel deletes `/mcp/<server>` as the system, to the trash by the spec's choice 9. A process that still holds the server writes its entries again only when its own list changes or it connects again. Reason: the spec's decision 13 names `remove_mcp` the one remover of a per-caller server's entries, and decision 10 holds for every tool.
5. **One writer for each server in a process, holding the latest list alone.** The writes of decisions 2 and 3 for one server run one at a time in a task of the kernel, shielded from the walk and from every caller; a list that arrives while one is written replaces any list waiting, so a server that changes ten times during one write is written twice. A failed write is logged once on the tools logger with the server's name and is tried again at the next list that differs; the walk, the snapshot and the call are not held by it. The one write `add_mcp` awaits is the first; a failure of it withdraws the server and raises `ConnectionError` with the storage's words. Reason: a list's write must never slow a call or a read of a resource, and only the last list is the server's truth.

### Many processes of one application

6. **Many processes' writes of the same list neither flap nor conflict.** Four rules hold it. A process writes only when its own list of a server changes (decision 2), or a caller's connection opens or its list changes (decision 3), never at a walk that finds its list unchanged, so a stable server is written once for each process start and never again. A write compares each entry's stored hash first and writes only what differs (part 4's decision 2), so a second process that walks the same list writes nothing. Two processes that write the same entry at the same moment are part 3's write of the same text at the same path, which the race probe showed lands as one live row and one version on Postgres and on a SQLite file. And no fresh connection of a per-caller server overwrites (decision 3). What remains is a server whose list differs between two processes at once, a server behind a balancer at two versions or an application rolled out with two addresses for one name: each process writes once at each change it sees and the last write stands, which is bounded by the number of changes and does not repeat. Reason: the race probe's result, and a write that answers only a change cannot loop. The side not taken: a lock of the database around each list's write, which would hold every process's walk for another's.

### What a caller is shown

7. **A listing, a read, a `glob`, a `grep` and a `search` of a server's tools read the database and open no connection.** They are the root storage's answers at those paths, as part 4 has them for `/bin`; no `CallerServers.open`, no snapshot and no `rungs_at` at a seam is asked. A walk, which the router started on a read of a stale snapshot, is not started by a read of a tool. Reason: the ruling's.
8. **`ls /mcp/<server>` before any caller has connected answers `prompts`, `resources` and `tools`, and `ls /mcp/<server>/tools` answers nothing.** The directory `tools` is stored by `add_mcp` (decision 3); `prompts` and `resources` are the server's view, answered by the router as bare directories as built, and listing them opens nothing. Reason: a caller reads that the server is there and that no tool of it is known yet; nothing is opened to learn more.
9. **A directory that is part rows and part view is listed as one listing in name order.** `ls /mcp/<server>` merges the storage's children of `/mcp/<server>` with the view's two bare directories, by name, each shown by the caller's rung at its own path; the view's rows ask one `rungs_at` of their two paths and the storage's ask what any listing asks. A page's `after` and `limit` hold across both, the view's names taking their place in the order. `ls /mcp` and `tree /mcp` are the storage's, since every server that was connected stores its directory; a server stored by another process and not held by this one is listed, its `prompts` and `resources` are not, and `exec` of its tools answers part 4's 126. `tree /mcp/<server>` walks the stored `tools` and lists `prompts` and `resources` from the view as built. Reason: a caller cannot tell rows from view, and a listing that came in two pieces would page wrong.
10. **Resources and prompts stay as built, at their face paths.** `/mcp/<server>/prompts/<name>` and `/mcp/<server>/resources/<id>`, with `resources/index`, are answered from the snapshot of the application's connection or of the caller's own, a read beneath them opens the caller's connection as part 13 built it, and a resource's body is read live. Their rights are asked at their face paths, since the seam addresses are gone (decision 15). A pattern verb with no path or at `/` does not reach them, as part 2's decision 11 of the tool plan has it for a view; one scoped at or beneath `/mcp/<server>` is the storage's answer merged with the view's, in path order. `search` ranks no prompt and no resource, as part 15's decision 3 of the tool plan has it. `mcp` leaves `VIEW_ROOT_NAMES` and `LISTED_VIEW_NAMES` and stays in `RESERVED_ROOT_NAMES`; the router serves the two subdirectories of a server it holds and nothing else beneath `/mcp`. Reason: no ruling names them, and a resource's body is the server's to answer live.

### What `exec` does

11. **`exec` of a server's tool is part 4's selection, then the call path as built.** The caller's `stat` of the entry and the system's read of its mark decide what runs. A marked entry of a server this process does not hold answers part 4's decision 11, 126, "the tool is not available in this process". Where the process holds the server, the call opens the caller's connection, for a server called with each caller's own, or uses the application's, and is sent with that connection's credential, as part 13 built it: the binding that checks the words is the one in that connection's own snapshot, and the claim, the policies, the reply and the saved blocks are as part 12 built them. Reason: the ruling's, the server decides what each caller may do.
12. **A tool its caller's own list does not hold is refused before anything is sent.** Where the caller's connection's snapshot holds no tool by the entry's name, `exec` answers `vfs.permission_denied` at the face path, status 126, "the server does not offer this tool to this caller", and sends nothing and commits no claim. Reason: the ruling's cost, a caller may be shown a tool its server offers only to others and cannot run it; the server's list already says so, and a call sent to learn it again would cost a claim and a request.

### What is removed

13. **Part 13's machinery stays for the call path and the view, and leaves every read of a tool.** Kept: `CallerPool` with its bounds, its idle closing, its store questions and its shared opens; `CallerOwner`; `CallerServers` with `open` and `acts_as_caller`; the carrier; `SnapshotShelf`, since each caller's connection keeps its snapshot for its binding and its view; `ServerOwner`'s walks; `open_for_read` for prompts and resources. Removed: the tools branches of `_answer_server_dir`, `_answer_subdir`, `_answer_leaf`, `_ls_head`, `_tree_head` and `answer_traverse` (`directory.py`); `server_tool`, `tool_leaf_row`, `is_executable_leaf` and the `tool` kind of `LeafRef`; the tools leaves of `subdir_leaves`, `find_leaf`, `_collect_batch_rungs` and `_materialize_batch_target` (`batch.py`); the tools of `_answer_glob`, `_answer_grep` and `_collect_grep_leaves`, and `answer_mcp_search`, `_search_candidates` and `_validate_search_roots` whole (`fanout.py`); `UnopenedServer`'s rows of `tools`; `ToolEntry.face`, `.seam`, `.facts` and `ServerSnapshot.tools_seam`, `.tools_leaf_seams`, `.search_index` and every other `*_seam` field (`snapshot.py`). Reason: decision 7.
14. **The in-process ranker is removed.** `src/vfs/manual_search.py` is removed whole: `HeadSearch`, `ManualVectors`, `ServerBudget`, `QueryVector`, `IndexCell`, `ManualFacts`, `manual_facts`, `rank_manuals`, `term_index`, `MCP_EMBED_MANUALS` and `MCP_EMBED_FLOOR_MS`. In `src/vfs/base.py`: `tool_embedder=` and `tool_vectors=` of the constructor, `_tool_vectors_of`, `_mcp_budgets`, `add_mcp(embed=)`, `_SEARCH_HEADS` and every head branch of `search`; the same keywords of `src/vfs/sync.py`'s class. A search asks the storages alone. A manual's vector is made by the index pass (the spec's decision 12). Reason: the ruling's decision 7; no head is left to rank.
15. **The seam addresses are removed.** `seam_address`, `face_address`, `resolve_seam_address`, `is_seam_view_path`, `_SEAM_VIEW_NAMES` and the seam branches of `rebase_face_path` leave `src/vfs/paths.py`; every rights question beneath `/mcp` is asked at the face path. `/.vfs` keeps every other use it has, the trash and the kernel's records, and is still refused at every face. Rows a storage holds beneath `/.vfs/bin` or `/.vfs/mcp` are left where no face reaches; the design is not released and nothing is migrated. Reason: nothing is kept at a seam once tools and their rights are stored at their paths.
16. **Edges: `src/vfs/tool_edges.py` is removed whole, and an edge at a tool is an edge between two stored rows.** An edge to `/mcp/<server>/tools/<name>` is stored and walked as one to a file, needs `list` at the target and `contribute` at the source, so no caller but the system has an edge from a tool (part 3's cap), and proving it opens no connection. An end at `/dev`, `/proc`, `/trash`, or beneath a server's `prompts` or `resources`, is refused by the kernel's edge routing with `vfs.invalid`, "an edge names a stored entry", which moves there from `_TOOLLESS_VIEWS`. `Edge` no longer admits a path beneath `/.vfs` (`src/vfs/models/edge.py`). Anchors written before are left where no face reaches. Reason: the ruling's decision 2; with no anchor, the only end that is no stored row is a view's.
17. **`NO_TOOLS` is removed from `tests/support/base_doubles.py`, and each test that passes it is restated without a switch.** A test over a double drops it, since a double keeps no tool (part 4's decision 18): `tests/base/test_trash_view.py`, `tests/base/test_homes.py`, `tests/base/test_search_merge.py`. A test over a real storage scopes its `search` with `paths=` to the directory it wrote, as any caller asks for its own files: `tests/ranking/merge.py`, `tests/results/test_rows.py`, `tests/base/test_dispatch.py`, `tests/base/test_session_folder_leak.py`, `tests/base/test_paths_in.py`, `tests/mcp/test_serve.py`. Reason: the manuals are files, and a test that searches files leaves them out as a caller does.

### A root that keeps no tool entries

18. **`add_mcp` on a root that is no `SupportsToolEntries` raises `ValueError`, as `add_tool` does.** Reason: part 4's decision 18; a server whose tools cannot be listed or run is a connection that lies, and its resources alone are not what `add_mcp` promises.

## Cost

Against [the reference deployment](../../AGENTS.md#the-reference-deployment-the-scale-every-idea-is-filtered-through), with 5 servers of 30 tools and 1,000 callers, the plan's figure.

| What | Rides on | Count |
|---|---|---|
| a server's entries | the corpus | 150 rows beside 10,000,000; with one set for every caller, not 150,000 |
| `add_mcp` of a server called with one credential | a process start | one read statement and one listing a page, and a write of 30 entries once a database's life; warm, the read and the listing and no write |
| a walk that changes the list | a list change, rare | one read statement, one listing a page, and a write of the entries that differ |
| a walk that does not change the list | a walk, each `list_floor_ms` at most | nothing: one digest compared in memory |
| a caller's connection that opens, per-caller server | a connection open, about one a caller and a server each idle window, at most 5,000 a window | one read statement; a write only of entries no earlier list held, 30 at the first caller's open and none after on a stable server |
| `ls`, `read`, `glob`, `grep`, `search` of a server's tools | a verb call | the storage's statements for the call, in place of a snapshot and one or two `rungs_at`; no connection opened, where a first read of a per-caller server opened one |
| `ls /mcp/<server>` | a verb call | the storage's listing and one `rungs_at` of the view's two names |
| `exec` of a server's tool | a verb call | part 4's two point reads, then the call as built; where the caller's list lacks the tool, nothing is sent |
| a search with no path | a verb call | the storages alone: the head's rights question, its in-memory pass, its query embedding and its merge are gone |
| the entries in the index | an index visit | 150 rows a rebuild, one visit in about 67,000 |
| a write of a list | a lock | the rows at its paths for its commit; no lock held across the read and the write, and none across processes |
| `remove_mcp` | a removal | one delete of one directory |

Nothing added grows with the corpus or with the number of callers. Removed: the vectors every process made of every manual, the head's pass over every readable manual on each search with no path, and one connection open for each caller's first read of a per-caller server's tools.

## Tests

Each is written and seen failing before the code. In `tests/mcp_servers/test_entries.py`, a new file, over a stub server, unless another file is named; requests are counted on the stub and statements on the root's engine, never time.

- `test_add_mcp_writes_one_entry_a_tool`: a server called with one credential with three tools; after `add_mcp`, `ls /mcp/s/tools` answers three stored rows with versions, and `read` of each equals `render_tool_manual`.
- `test_a_changed_list_writes_what_differs_and_deletes_what_is_gone`: the stub drops one tool and changes another's description and announces it; after the walk, one entry is in the trash, one has two versions, one has one.
- `test_an_unchanged_walk_writes_and_reads_nothing`: ten walks of the same list send no statement at a path beneath `/mcp`.
- `test_a_per_caller_server_lists_tools_and_opens_nothing_before_a_caller`: with a store, `ls /mcp/s` answers `prompts`, `resources`, `tools`; `ls /mcp/s/tools` answers nothing; the stub counts no connection and the store no question.
- `test_the_first_callers_connection_writes_its_list`: ann's `exec` opens her connection and writes her two tools; ben's `ls /mcp/s/tools` answers them with no connection opened.
- `test_a_per_caller_servers_entries_hold_every_list_and_are_never_deleted`: ann's list holds `a`, ben's `b`; after both open, both are stored; ann's list then drops `a` and no entry is deleted.
- `test_a_fresh_connection_overwrites_no_manual`: ann's list describes `a` one way and ben's another; after both open, `versions /mcp/s/tools/a` shows one version, ann's.
- `test_a_changed_list_on_a_live_connection_overwrites`: ann's connection's list changes `a`'s description; `a` gains a version.
- `test_a_caller_shown_a_tool_its_list_lacks_is_refused_and_nothing_is_sent`: ben, whose list lacks `a`, runs `exec /mcp/s/tools/a`: status 126, `vfs.permission_denied`, the stub counts no `tools/call` and no claim is committed.
- `test_exec_sends_the_callers_own_credential`: ben's call reaches the stub with ben's token.
- `test_a_server_this_process_does_not_hold_answers_126`: a second file system on the same database without `add_mcp` answers `exec /mcp/s/tools/a` with 126 and "the tool is not available in this process"; `ls /mcp` lists `s`.
- `test_remove_mcp_moves_the_servers_entries_to_the_trash`: after `remove_mcp("s")`, `/mcp/s` is under `/trash/mcp/s`.
- `test_one_writer_a_server_keeps_the_latest_list`: with the write held on a gate, three list changes arrive; two writes run, the second of the third list.
- `test_a_failed_list_write_holds_no_call`: a root whose write raises; a call of a tool on the same server is sent and answered; one `WARNING` names the server.
- `test_a_server_part_rows_and_part_view_pages_as_one`: `ls /mcp/s` with `limit=1` and `after` pages `prompts`, `resources`, `tools` in order.
- `test_a_search_with_no_path_ranks_a_servers_tool_by_the_index`, in `tests/base/test_search_merge.py`: `search "open an issue"` asks no head and answers `/mcp/s/tools/issues` from the root storage.
- `test_an_edge_to_a_servers_tool_opens_nothing`, in `tests/base/test_tool_edges.py` renamed `tests/base/test_edges_at_tools.py`: `mkedge /docs/a.md -> /mcp/s/tools/a` on a per-caller server stores the edge with no connection opened; an end at `/mcp/s/prompts/p` answers `vfs.invalid`, "an edge names a stored entry".
- `tests/storage/database/test_bin_entries_race.py::test_many_processes_write_one_servers_list_once`, on the SQLite file leg and the Postgres engine legs: four file systems on one database `add_mcp` the same stub at once; 30 live rows and 30 versions stand after, with no error.
- `test_add_mcp_on_a_root_that_keeps_no_tools_raises`, in `tests/mcp_servers/test_add_mcp.py`: over `RecorderStorage`, `ValueError`, and nothing is connected.

Removed or restated, by file:

- Removed whole: `tests/test_manual_search.py`; `tests/base/test_tool_search.py`, with the vector tests part 4 moved; `tests/mcp_servers/test_search.py`, whose ranking tests are restated as the one test above and whose vector and walk-on-search tests have no subject.
- `tests/base/test_tool_edges.py` and `tests/mcp_servers/test_edges.py`: every anchor test, every seam test and every per-caller open removed; the rest restated as edges between stored rows in `tests/base/test_edges_at_tools.py`.
- `tests/mcp_servers/test_directory.py`: the tools branches of `test_the_rows_at_each_rung`, `test_one_granted_tool_shows_its_road_and_nothing_beside_it`, `test_the_rights_questions_are_counted`, `test_grep_reads_manuals_and_never_a_body`, `test_glob_grep_and_search_at_and_above_the_head`, `test_tree_ls_pagination_depths_ceilings_and_anonymous_roads`, `test_glob_grep_and_search_roots_options_offload_and_wall_truncation`, `test_batch_reads_use_at_most_two_rungs_at_questions_and_one_snapshot`, `test_point_batched_and_fanout_routes_agree_on_what_each_caller_sees` and `test_mixed_mcp_and_bin_views_enforce_row_ceiling_and_sequential_read_budget` restated to stored rows; `test_tree_of_the_meta_root_stops_at_the_head` and `test_traverse_and_storage_rights_modes` restated to face paths; prompts and resources stand.
- `tests/mcp_servers/test_views.py`: `test_each_caller_is_shown_its_own_lists`, `test_a_listing_from_above_opens_nothing_and_says_so`, `test_a_search_opens_nothing_at_any_root`, `test_every_reader_is_handed_the_callers_snapshot_or_none` and `test_a_caller_granted_one_tool_reaches_it_by_its_path_and_then_sees_the_road` restated to one shared set read with no open; `test_a_first_read_waits_for_its_open_and_a_later_one_waits_for_no_walk`, `test_a_glob_or_grep_beneath_the_server_opens_as_a_first_read` and `test_a_batched_read_opens_each_per_caller_server_once` restated to reads of resources and prompts.
- `tests/mcp_servers/test_caller.py`: `test_a_caller_below_list_is_answered_as_an_unconnected_name` restated to a stored entry's answer.
- `tests/mcp_servers/test_store.py`: `test_a_walk_and_a_listing_from_above_ask_nothing` restated to a listing of tools asking nothing.
- `tests/mcp_servers/test_walk.py`: `test_a_caller_shown_nothing_starts_no_walk_and_no_connection` restated to resources; the rest stand.
- `tests/mcp_servers/test_add_mcp.py`: every use of `embed=` removed; `add_mcp` returns after its list is written.
- `tests/mcp_servers/test_pool.py`, `test_carrier.py`, `test_call.py`, `test_claim.py`, `test_credentials.py`, `test_owner.py`, `test_reply.py`, `test_resources.py`, `test_order.py`, `test_leaks.py`, `test_manual.py`: stand, with `seam` fields dropped from any snapshot they build and `test_call.py` gaining decision 12's refusal.
- `tests/test_paths.py`: the seam tests removed; `mcp` out of the view names.
- `tests/support/storage_contract.py`: the walk contract beneath `/.vfs` (`:305-307`, `:2969-2987`) removed, since no edge names a path there.
- `tests/models/test_models.py`: the `Edge` cases at `/.vfs/bin/x` and `/.vfs/mcp/...` restated to refuse every path beneath `/.vfs`.
- `tests/storage/database/test_rights.py`, `tests/storage/test_grants.py`, `tests/results/test_grants.py`, `tests/support/grants_contract.py`, `tests/base/test_grant_routing.py`: every row beneath `/.vfs/mcp` that stands for a server's rights restated at its face path.
- `tests/support/base_doubles.py`: `NO_TOOLS` removed, and the nine files of decision 17.
- `tests/shell/test_host.py`, `tests/shell/test_programs.py`, `tests/results/test_ranking.py`, `tests/base/test_search_merge.py`, `tests/base/test_tools.py`: every `tool_embedder=` or `tool_vectors=` removed.
- `tests/base/test_root_layout.py`: `ls /` lists `mcp` once a server's directory is stored; `test_shadowed_probe_seeks_five_keys_whatever_the_corpus`, four keys since part 4, restated to three.

## Scope

In:

- `src/vfs/manual_search.py` and `src/vfs/tool_edges.py`: removed.
- `src/vfs/mcp_servers/directory.py`, `fanout.py`, `batch.py`: decision 13's removals; the merge of decision 9; face paths for every rights question.
- `src/vfs/mcp_servers/snapshot.py`: the seam fields, `facts` and `search_index`.
- `src/vfs/mcp_servers/owner.py`: a walk's list handed to the kernel's writer, with its digest.
- `src/vfs/mcp_servers/registry.py`: `add` hands its first list and awaits its write; `remove` hands the delete; `CallerOwner`'s first walk handed with its connection's flag of first.
- `src/vfs/mcp_servers/pool.py`: nothing but the docstring's sentence on reads.
- `src/vfs/mcp_servers/call.py`: decision 12's refusal; the selection by the mark.
- `src/vfs/base.py`: the per-server writer (`_server_tools`), `add_mcp` and `remove_mcp`, the `/mcp` tool branches of routing, the edge routing's refusal of a view end, `tool_embedder=`, `tool_vectors=`, `embed=`, `_tool_vectors_of`, `_mcp_budgets`, `_SEARCH_HEADS`, and their docstrings.
- `src/vfs/sync.py`: the keywords removed.
- `src/vfs/paths.py`: decision 15; `mcp` out of `VIEW_ROOT_NAMES` and `LISTED_VIEW_NAMES`.
- `src/vfs/views.py`: the module docstring's account of views.
- `src/vfs/models/edge.py`: no path beneath `/.vfs`.
- `src/vfs/catalogue.py`: the imports of `vfs.manual_search` left by part 4.
- The test files named.

Out: resources and prompts beyond their face-path rights and their merge in a listing; part 13's pool, carrier and store, kept as built; part 3's storage and part 4's start and selection.

## What the docs must say

- `documentation/how-to/connect-an-mcp-server.md`: that a server's tool is a file at `/mcp/<server>/tools/<name>` whose text is its manual, stored in the root storage and listed, read, searched and linked as any file; that `read` runs it, so a tree published at `read` lets its readers run every tool of every server they can read, and a host closes a tool by a posture or a grant at its path; that only the system writes beneath `/mcp`; that a server called with one credential has its tools written when it connects and when its list changes, and a tool it stops listing is removed; that a server called with each caller's own has its tools written when a caller's connection first opens and keeps every tool any caller's list has held until `remove_mcp`; that listing, reading and searching them opens no connection, and `exec` opens the caller's and sends the caller's credential; that a caller may be shown a tool its server offers only to others, is refused it before anything is sent, and a host hides such a tool by a posture or a grant; that prompts and resources are read from the server as before; and that `embed=` is gone.
- `documentation/reference/python-api/async-virtual-file-system.md` and `virtual-file-system.md`: `tool_embedder=`, `tool_vectors=` and `add_mcp(embed=)` removed; `add_mcp` raises on a root that keeps no tools.
- `documentation/reference/python-api/embedding.md` and `ranking.md`: that a tool's manual is embedded by the index pass as a file is, and no provider is given for tools.
- `documentation/reference/access-levels.md`: that the cap at `read` holds beneath `/mcp` as beneath `/bin`, and the rights of a server's prompts and resources are kept at their paths.
- `documentation/explanation/the-root-of-a-file-system.md`: that `/mcp` holds stored tool entries, and that a server's `prompts` and `resources` are the one view left beneath it; that `/.vfs` holds no tool's rights or anchor.
- `documentation/how-to/expose-over-mcp.md`: that the check before `serve` reads stored entries.

## Earlier decisions this reverses

- Tool plan part 2: decision 5 (the seam addresses), and decisions 3, 10 and 11 for `/mcp`'s tools; choice 5.
- Tool plan part 11: every decision that answers `/mcp/<server>/tools` from the snapshot, and the rights asked at `/.vfs/mcp`.
- Tool plan part 13: the snapshot for each caller as what a caller is shown, and its choices 9, 12, 13, 16, 18 and 21, answered by the spec's decision 13: a read opens none.
- Tool plan part 15: the whole part, its decisions 1 to 21 and its choices 1, 2, 5, 7 and 8; the keywords `tool_embedder=`, `tool_vectors=` and `embed=`.
- Tool plan part 16: the whole part's anchor, decisions 4, 5, 7, 8, 9, 11, 12 and 13, and choices 1, 5, 6 and 7; decision 2 restated as the refusal of a view's end.
- Tool plan part 19: decision 22's head.

## Not checked

- No stub server was run for this part; every count is read from the tree and from part 4's start.
- Part 3 and part 4 are not built; the writer of decision 5 rests on part 3's write accepting a server's tools as it accepts `/bin`'s.
- What a server does that describes one tool differently to two callers was not observed; decision 3 is written for it without a server that does it.
- The trash after many list changes of one server, a tool dropped and listed again daily, was not counted.
- Whether every route of `CallerServers.open` that remains is reached only by `exec` and by reads of resources and prompts was read, not traced.

## Choices to confirm

1. **What a fresh connection of a per-caller server writes.** The side taken: only what is absent (decision 3). The other side writes every entry that differs, which keeps the latest manual but writes back and forth where a server describes one tool differently to two callers.
2. **What a caller whose own list lacks a tool is answered.** The side taken: 126, `vfs.permission_denied`, nothing sent (decision 12). The other side sends the call and lets the server refuse, which the ruling's words describe and which costs a claim and a request each time.
3. **Where `/mcp` stands before any server is connected.** The side taken: it is absent from `ls /` until a server's directory is stored. The other side has part 4's start make `/mcp` too, one more row a start, so `ls /` reads the same on every new tree.
4. **What `add_mcp` does on a root that keeps no tool entries.** The side taken: it raises (decision 18). The other side connects the server and serves its prompts and resources alone.
5. **Whether the first write of a server is awaited by `add_mcp`.** The side taken: it is, and its failure withdraws the server (decision 5). The other side returns after the walk and writes in the background, so `ls /mcp/<server>/tools` may be empty right after `add_mcp` returns.

## One line

A server's tools are one set of stored entries beneath `/mcp/<server>/tools`, written by one writer a server in each process on a change of its own list, removed by a refreshed list where one credential is sent and only by `remove_mcp` where each caller's is; reads open nothing and `exec` opens the caller's connection, and with them go the ranker, the vectors of each process, the anchors, the seam addresses and `NO_TOOLS`.
