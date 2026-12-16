# An edge may name a tool, and a walk reaches it

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed, and nothing is built. It is part 16 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it has no source among the earlier directories. A ruling of 2026-12-15 made it: an edge is allowed at a tool's path, and the one rule between its two ends is the one every edge has, that both lie in one mount. Every claim about the tree below is read on `dev` at `c279eb26`, and every result quoted from a run is from [the probe](probes/part_16_what_the_edge_verbs_answer_at_a_path_beneath_the_meta_root.py), whose [output](probes/part_16_output.md) is beside it. `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: decision 5 now writes the anchor outside a session's scope and says what a session records of an edge at a tool, and choice 6 is new. The probe was run again on the merged tree and printed what it printed before, the 18 statements of an edge included. The restated decision and the new choice have not been reviewed. The text was written when a tool's address was `/.vfs/bin/<name>`. A ruling later the same day laid the root out with Unix names, by [part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md): a caller names a tool at `/bin/<name>` or `/mcp/<server>/tools/<name>`, and the address beneath `/.vfs` is the seam address, where the root storage keeps an anchor and where no face reaches. The text below was changed to that the same day; what the probe ran, it ran at the seam address, and those lines keep it.

## The outcome wanted

A skill, a runbook or a note is linked to the tool it uses, and a walk from either finds the other.

```python
await fs.mkedge(source="/skills/deploy/SKILL.md", target="/bin/publish", edge_type="uses", authority=ann)
graph = await fs.traverse("outbound", "/skills/deploy/SKILL.md", authority=ann)
[str(node.path) for node in graph.nodes]      # ["/skills/deploy/SKILL.md", "/bin/publish"]
await fs.traverse("inbound", "/bin/publish", authority=ann)      # every file that links to the tool
```

- `mkedge` and `rmedge` take a tool's path as either end: a registered tool's, or a connected server's tool's.
- An edge between a tool and a file of the root mount, or between two tools, is made. An edge between a tool and a file of another mount is `vfs.cross_mount`, as between any two mounts.
- `traverse` starts at a tool and passes through one, in all four methods.
- A tool's node is the tool's own row, by the caller's rung: the manual's row at `read`, a bare row at `list`, and nothing below that.
- A tool the caller may not list is in no walk, and neither is anything reached only through it.

## Builds on

- **The edge verbs**, on `dev`: `mkedge`, `rmedge` and `traverse` (`src/vfs/base.py:1793`, `:2338`), the kernel's check of both ends (`base.py:3621-3698`), and the storage's walk (`src/vfs/storage/backends/database/traverse.py:1-36`).
- **The edge row**, on `dev`: `vfs_edges` holds `source_id` and `target_id`, the ids of two entry rows (`src/vfs/models/rows.py:650-665`).
- **The stored meta scope of the seam**, on `dev`: a storage called directly stores a row beneath `/.vfs`, which part 2's decision 4 keeps, and its decision 5 makes a path there the seam address of a tool.
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**, drafted and not built: `rungs_at`.
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: a tool's path and its row by rung (decision 10), no trace below `list` (decision 11), who is asked (decision 14), and "a row the root storage holds at or beneath `/bin` is not shown by any verb" (decision 9). Its decision 16 names this part for the edge verbs.
- **[Part 11](part-11-a-connected-mcp-server-is-a-directory-listed-and-read-by-the-callers-rung-and-nothing-is-called.md)** and **[part 13](part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md)**, drafted and not built: a server's tool as a leaf of a snapshot, and a per-caller server's own snapshot for each caller (part 13's decisions 25 and 26).
- This part is built after part 4. Its half for a connected server's tool is built after part 11.

## Terms

- **End.** One of the two paths of an edge: its source or its target.
- **Tool path.** The path of a registered tool, `/bin/<name>`, or of a connected server's tool, `/mcp/<server>/tools/<name>`. It is the address a caller names.
- **Seam address.** Where the root storage is asked about a tool path or holds a row for it: `/.vfs/bin/<name>` or `/.vfs/mcp/<server>/tools/<name>`, by part 2's decision 5. The kernel maps the two, and no face reaches the second.
- **Anchor.** The stored row that stands for a tool path as the end of an edge: an empty file at the tool's seam address in the root storage, written by the kernel.
- **Authored edge.** An edge of any type but `fs`. An `fs` edge is the storage's own record of a parent and its child.
- **Seam.** The methods a storage serves to the router. A caller of a face never holds it.

## What the code does today

Run on 2026-12-15 on the default file system with a second storage mounted at `/data`.

- **An edge is two row ids.** `vfs_edges` stores `source_id` and `target_id`, each the id of an entry row, with one index on each (`rows.py:654-665`). `mkedge` "resolves its endpoints among the live rows under row locks" (`src/vfs/storage/backends/database/edges.py:20-22`). A moved file keeps its edges, a deleted end hides them and a restore returns them, and a purge of an end removes them (`edges.py:3-22`).
- **A missing end is `vfs.not_found`, and two mounts are `vfs.cross_mount`.** Run: `mkedge` to a file that is not there answered `vfs.not_found` at that path, and `mkedge` from a file of the root to a file of `/data` answered `vfs.cross_mount`, "the edge's endpoints resolve to different mounts".
- **A face refuses an end beneath `/.vfs`, and the `Edge` model refuses it first.** Run: `mkedge` and `rmedge` with the target `/.vfs/bin/publish` answered `vfs.invalid`, "target must not be a reserved metadata path", with no path named. The words are the model's (`src/vfs/models/edge.py:60`), raised before the kernel's own gate, which also refuses a write beneath `/.vfs` (`base.py:3688`, `src/vfs/paths.py:909-935`).
- **`traverse` refuses a seed beneath `/.vfs`.** Run: `traverse` from `/.vfs/bin/publish` and from `/.vfs/bin` answered `vfs.invalid`, "traverse seeds must be live paths outside /.vfs", from the storage (`traverse.py:178-184`).
- **The storage holds a row and an edge there when it is called itself.** Run: a write of an empty file at `/.vfs/bin/publish` sent to the root storage succeeded. With the model's check passed by, `mkedge` from `/docs/a.md` to that row, sent to the storage, answered `created`.
- **The storage's walk never reaches that row.** Run: after that edge was made, `traverse` outbound from `/docs/a.md` answered `/docs/b.md` alone, through the storage and through a face. Each hop joins an edge to its far end under `liveness_filters(..., include_meta=False)` (`traverse.py:296-312`).
- **The storage judges an edge at that row by its own rights.** Run under a root posture of `none`: Ann, granted `contribute` at `/docs` and at `/.vfs/bin/publish`, made an edge to the row; Ben, granted it at `/docs` alone, was answered `vfs.not_found` at `/.vfs`. `mkedge` needs `contribute` at each end, and a walk needs `read`, and `list` to pass a node (`src/vfs/ops.py:360`, `:369-370`).
- **A row stored there is shown by a face today.** Run: `stat /.vfs/bin/publish` and `ls /.vfs/bin` answered the stored row, and `ls /.vfs` answered a stored `/.vfs/bin` beside the trash head. An unscoped `glob` of every name answered none of them. Part 4's decision 9 has the router serve the head ahead of such rows.
- **An `fs` edge is followed only when it is named.** Run: a walk from `/docs/a.md` with no type named followed the authored edge alone, and one inbound by `fs` alone reached `/docs` and `/`.
- **One edge cost the root storage 18 statements for a named caller, and one walk of the default depth 11**, transaction control counted. A walk reaches depth 1 and 128 nodes by default (`ops.py:420-421`).

## The problem

An edge says that one thing uses, cites or depends on another, and a walk follows it. Skills and runbooks are files, and what they use is very often a tool. Today the link cannot be made: an edge is two row ids, a tool is no row, and every door refuses an end that is no stored file before the question is reached. So an agent that reads a skill cannot ask which tools it needs, and one that is about to change a tool's grants cannot ask what depends on it.

Two things make the answer more than lifting a refusal. An edge must behave at a tool as it does at a file: it must follow a file that is moved, hide with a file that is deleted and be walked by all four methods, or a link to a tool is a second, weaker kind of edge. And a walk must not become a way to learn of a tool. A tool a caller may not list leaves no trace under part 4, and a node, an edge or a distance in a walk's answer is a trace.

## Decisions

### The rule

1. **An edge may have a tool path as either end, and the one rule between its ends is that both lie in one mount.** A tool is the root mount's: no mount is made for a head, and `locate` of a tool's path names the root mount (part 4's decisions 9 and 16). So an edge between a tool and a file of the root mount, and one between two tools, are lawful, and an edge between a tool and a file of another mount answers `vfs.cross_mount` in the words every such edge has. Ruled 2026-12-15. Reason: a link from a skill to the tool it uses is the edge a host most wants, and the rule that keeps an edge inside one storage is the one an edge already has.
2. **Only a tool path is an end inside a view.** A caller names a tool by its face address. The kernel refuses, with `vfs.invalid` at the path and the words "an edge inside /bin or /mcp names a tool", an end that is a head, a server's directory or one of its three, a prompt, a resource, the resources' index, or a path beneath a tool, and any end at or beneath `/trash`, `/dev` or `/proc`. For an end it admits, the kernel hands the storage the seam address, so the `Edge` model's check is narrowed: it refuses the meta root itself and the trash view, and admits any other path beneath `/.vfs`. A face never reaches the model with such a path, since part 2's decision 4 refuses it first. Reason: the model cannot know what is registered; the kernel can. It is choice 2.

### Making and removing an edge

3. **A tool end is proven by the caller's rung at the tool's path, before anything is stored.** The kernel asks the root storage one `rungs_at` of the tool ends of the whole batch, by part 4's decision 14; the system is asked nothing. `mkedge` and `rmedge` need `contribute`, which is the row of `VERB_RUNGS` for both.

    | The rung at the tool path | A tool the caller's catalogue holds | Any other name |
    |---|---|---|
    | `none` | `vfs.not_found` at the path | `vfs.not_found` at the path |
    | `list`, `read` or `add` | `vfs.permission_denied` at the path | `vfs.not_found` at the path |
    | `contribute` or `read_write` | the call goes on | `vfs.not_found` at the path, for `mkedge` |

    A caller with no name who holds less than `contribute` is answered `vfs.unauthenticated` in both columns, as part 4's decision 11 has it. The refusal is the batch's, as a missing file end's is on `dev`. The kernel's reserved-path check is passed by for an end this table admits, and every other gate of the root mount holds: its capabilities, its masks and its permission map at the tool's path. The policies are asked after the proof, with the step `dev` builds, whose ends are the paths the caller sent. Reason: a caller below `contribute` at a file cannot link it, and a tool is held to the same rung; a name the caller may not list answers as one no tool has.
4. **An end at a per-caller server's tool is a read of that path.** It opens the caller's connection as a `stat` of the path does, under the bound of part 13's decision 26, and the tool is one the caller's own snapshot holds. Reason: which tools exist is the caller's own list there, and with no snapshot there is no list to prove the end against.
5. **The kernel gives a tool path an anchor, once, and the edge is an ordinary row.** After the proof and the policies, the kernel reads the tool ends of the batch from the root storage by one point read through the seam, as the system, and writes those that hold no row in one `write` with `if_absent=True` and `parents=True`: an empty text file at the tool's seam address. The storage is then handed the batch as today, each tool end at its seam address, as the caller, and resolves both ends among its rows. An anchor is written as the system, which owns nothing, so no caller holds it by an owner's floor, and it is labelled by the postures and reached by the grants at its path as any row is. An anchor is made only by `mkedge`. It is never removed, and it is one row for each tool path an edge has ever named. Two calls that make the same anchor at once leave one. The anchor is written outside any session's scope. At `29591618` every changing call the kernel hands a storage while a session's label is bound carries that session's filing, and is recorded as the session's change (`src/vfs/base.py:4695-4703`); the label is the context variable `_CURRENT_SESSION` that `session_scope` binds (`src/vfs/call_ids.py:116-118`, `:168-174`). The anchor's `write` runs in a block that sets that variable to `None`, by a small context manager beside `session_scope`, so no filing is attached, the anchor is no session's change, and a rewind never tries to remove it. The edge itself is the caller's change: made through a session, it is noted in `vfs_session_changes` as any edge is (`src/vfs/storage/backends/database/edges.py`, `_edge_note`, at `29591618`), and a rewind leaves it, as a rewind leaves every edge (`src/vfs/rewind.py:10`). Reason: an edge is two row ids, and every behaviour of an edge follows from that: it follows a file that moves, hides with one that is deleted, returns with a restore and is removed with a purge. A second store of edges keyed by path would do none of these for its file end, and would need a second walker beside the storage's. Run: the storage already holds such a row and such an edge, and judges the edge by the grants at the row. It is choice 1. The anchor is kept out of a session's record because a rewind puts a change back as the handle's authority, all or nothing (`src/vfs/rewind.py:1-22`), and that authority can neither see nor delete a row the system owns at a seam address; an anchor filed under a session would block every rewind of that turn. It is choice 6.
6. **`rmedge` asks the rung and not the catalogue.** An edge at a tool path is removed by a caller who holds `contribute` at both ends, whether or not a tool has that name now. Where the tool path holds no anchor, the storage answers as it does for an end that is not there. Reason: an edge outlives a tool that is removed, as a grant at the tool's path does, and without this no face could remove it.

### The walk

7. **The storage's walk admits a stored row beneath the meta root, by two rules that name no tool.** A seed may be a live stored row beneath `/.vfs` and outside the trash view. A far end beneath `/.vfs` is reached by an authored edge and never by an `fs` edge. So a walk from `/` by `fs` lists nothing beneath `/.vfs`, as today, and an `fs` walk from a tool reaches nothing. The two rules are the seam's contract, held by storage conformance rows on the memory, SQLite and Postgres legs. A third party's root storage that does not serve them walks no tool. A caller's seed at a tool path is handed to the storage as its seam address, and a node the storage answers beneath `/.vfs/bin` or `/.vfs/mcp` is reported at its face address, by part 2's decision 5; an edge row's two ends are mapped the same way. Reason: run, the hop's liveness term drops the row and the seed check refuses it. The `fs` rule keeps a storage's meta root out of every walk that does not name it, as `liveness_filters` does for every scan today.
8. **A seed at a tool path is proven by the kernel first.** The caller's rung is read with the nodes of decision 9, in the same question where there is one. A seed that is no tool of the caller's catalogue, or one below `list`, is answered `vfs.not_found` at the seed. A seed the caller may list and that holds no anchor is answered as one node with no edge, since a tool no edge names has no neighbour. Any other seed is handed to the storage as today.
9. **The kernel dresses and prunes a walk's answer.** After the root storage answers, the kernel reads the nodes at tool paths, asks one `rungs_at` of them, and does three things.

    - **Dress.** A node whose name is a tool of the caller's catalogue is given the tool's row: the manual's row of part 4's decision 10 at `read` or above, and a bare row at `list`, each with the node's `depth`. An edge that touches a bare node carries its type and no measure, as on `dev`.
    - **Remove.** A node at a tool path that is no tool of the caller's catalogue, or is below `list`, is removed with every edge that touches it. So is a node at any other path beneath a head.
    - **Walk again.** Where a node was removed, the answer is walked once more in memory, from the seeds, over the edges left, in the direction of the method, and both ways for `neighborhood` and `meet`. A node that is no longer reached is removed with its edges, and each node's `depth` is its distance in what is left. For `meet`, a group of nodes that then holds one seed alone is removed, since a meeting through a removed node is no meeting.

    The storage's own judgement of an anchor and the kernel's rung read the same grants. Where they differ, which a posture change in flight allows, the lower one is shown: a node the storage withheld is never added. A walk's answer with no node at a tool path costs no rights question and is returned as the storage gave it. Reason: a tool's row is the catalogue's and not the anchor's, which is an empty file; and a name that is no tool for this caller must leave no trace, by part 4's decision 11 and, for a per-caller server, by part 13's rule that a caller reads its own lists. Removing the node alone would leave what was reached only through it, at a distance that says something stood between.
10. **A walk passes through a tool as through a file.** A walk of depth 2 from a skill reaches the tool it uses and every other file that uses the same tool. `limit` and `depth` are the storage's, counted before the prune, so an answer may hold fewer nodes than `limit` where a node was removed; it then carries the `truncated` warning the storage gave, or none where the storage gave none.

### What else is true

11. **An anchor is shown by no verb as itself.** It is stored at a seam address, beneath the root storage's `/.vfs`, where the storage keeps a row out of every live scan and where part 2's decision 4 lets no face read, write, move or delete. An anchor is in no listing, no `glob`, no `grep` and no `search`, and it is read by no `read`: a verb at the tool's own path is answered by the head, by part 4's decision 9 and part 11's decision 23. An anchor is a row an index pass and a rebuild visit; it holds no text, so nothing of it is posted or embedded.
12. **A root that holds an anchor holds stored directories above it, and no caller can tell.** `parents=True` makes `/.vfs`, `/.vfs/bin` and any directory between them and the anchor as stored rows of the root storage, written as the system. No face shows a path at or beneath a meta root, by part 2's decision 4, so no answer differs between a root on which some edge names some tool and one on which none does. Reason: this decision's earlier text had `stat /.vfs` differ for a caller shown the stored row, and offered as its choice 4 a rule in part 2 that the root's `/.vfs` is never shown; the ruling of 2026-12-15 on the root's layout is that rule, and wider.
13. **An edge outlives its tool, and returns with the name.** A tool that is removed, a server that no longer lists a tool and a process that did not register one leave the anchor and its edges stored. No walk shows them, by decision 9, and `mkedge` is refused there, by decision 3. A tool registered again under the name is linked as before. Reason: registration is a fact of a process and, for a server that acts as its caller, of a caller; a database many processes share cannot hold it. A grant at a tool's path behaves the same way, and part 11's docs say so of a grant.
14. **`search`'s signals count an edge at an anchor as they count any edge.** No signal is changed. A file linked to many tools has those edges in its measures.

## Cost

The multipliers are the verb call, about 150,000 a day, and the index visit, about 11,000,000 a day. No public figure gives the share of calls that are `mkedge` or `traverse`.

| What | Multiplier | Cost |
|---|---|---|
| `mkedge` with a tool end | per such call | one `rungs_at` of the batch's tool ends, and one point read through the seam for their anchors; beside the 18 statements one edge costs today through no session. Through a session, at `29591618`, the kernel store's reads of the session's life and one note in `vfs_session_changes` are added, as for any edge; not measured |
| The first edge at a tool path | once a tool path | one `write` of one empty file, and of at most three directories above it the first time on a root |
| `traverse` whose answer holds no tool | per call | nothing more; the hop's statement carries one more predicate |
| `traverse` whose answer holds a tool | per call | one `rungs_at` of at most `limit` paths, 128 by default, and one walk of the answer in memory where a node was removed |
| An anchor | per index visit | one row with no text, for each tool path an edge has named, beside 10,000,000 files |

No statement grows with the catalogue: a walk asks about the tools in its answer and never about every tool. A batch of 10,000 edges that each name a tool asks one `rungs_at` of at most 10,000 paths, one posture read at the engines' slice, reads its anchors in the chunks the point read already uses, and writes the absent ones in one batched write. No lock is held beyond the storage's own for an edge, which `mkedge` takes on its two rows as today. An anchor is a row many edges name, so a tool that 10,000 files link to is one row locked for the length of each edge's commit; that is the profile of any file many edges name.

## Left as it is

- **`vfs_edges`**, its columns and its indexes. No table and no format number changes.
- **The storage's `mkedge` and `rmedge`.** Run: they already resolve a stored row beneath `/.vfs` as an end. At `29591618` they also note each edge a session makes, changes or removes in `vfs_session_changes`, and that is left as it is for an edge at an anchor.
- **`vfs.cross_mount`** and the rule it names.
- **The refusal of every write at a tool's path and beneath a meta root**: part 2's decisions 8 and 4. A caller still writes, moves and deletes nothing at either.
- **The `fs` edges** and the rebuild that keeps them true. An anchor has one, as every row has.
- **The policies' steps.** A policy is shown the edge's two paths as the caller sent them.

## Tests

Each is written first and seen failing. Counts and states, never clocks.

The storage, in `tests/support/storage_contract.py`, on the memory and SQLite legs, and on Postgres where `VFS_TEST_POSTGRES_URL` is set:

- `test_a_walk_reaches_a_stored_meta_row_by_an_authored_edge`: a row stored through the seam at `/.vfs/bin/x` and an authored edge to it from a file; `traverse` outbound from the file answers the row at depth 1, and inbound from the row answers the file.
- `test_an_fs_edge_reaches_nothing_beneath_the_meta_root`: `traverse` from `/` by `fs`, at a depth that would reach it, answers no row at or beneath `/.vfs`, and an `fs` walk seeded at the stored row answers the seed alone. A pin of what holds today for the first half.
- `test_a_seed_in_the_trash_view_is_still_refused`.
- `test_the_hop_statement_counts_are_unchanged`: a walk of depth 2 issues the statements it issues on `dev`.

`tests/models/test_edge.py::test_an_end_beneath_the_meta_root_is_admitted_outside_the_trash`: `/.vfs` and `/.vfs/trash/x` are refused, and `/.vfs/bin/x` is admitted.

`tests/base/test_tool_edges.py`:

- `test_an_edge_links_a_file_and_a_tool_and_a_walk_finds_each`: the outcome, for a registered tool, in both directions and through `rmedge`.
- `test_the_table_of_a_tool_end`: decision 3, one case a cell, for `mkedge` and for `rmedge`, with zero calls of the storage's `mkedge` for every refusal and no anchor written.
- `test_a_tool_and_a_file_of_another_mount_are_cross_mount`, and `test_two_tools_are_linked`.
- `test_only_a_tool_is_an_end_beneath_the_meta_root`: a head, a path beneath a tool, a prompt, a resource and the index are each `vfs.invalid` at the path.
- `test_an_anchor_is_made_once_and_owned_by_nobody`: two edges at one tool write one row; two calls at once leave one; the row's owner is unset; and a caller who made the first edge holds nothing at the anchor by it.
- `test_an_anchor_made_through_a_session_is_no_change_of_the_session`: an edge from a file to a tool made through a session's handle in a turn; the root storage's `vfs_session_changes` holds one note, of the edge, and none of the anchor; a rewind of that turn succeeds with no block, leaves the anchor and the edge, and reports the edge among those left.
- `test_a_hidden_tool_leaves_no_trace_in_a_walk`: the leak test. Two file systems that differ by one tool the caller cannot list, with an edge from a shared file to it made by another caller, and a second file linked from that tool. For the four methods, at depths 1 and 2: equal nodes, depths, edges and records, and equal counts of statements on the root storage.
- `test_a_node_reached_only_through_a_removed_tool_is_removed`: file, tool, file, with the tool unregistered: the far file is in no answer; with a second route that passes no tool, it is, at that route's distance.
- `test_a_tools_node_is_its_row_by_rung`: the manual's row at `read`, a bare row at `list` whose edges carry no measure, and the node's `depth`.
- `test_a_seed_at_a_tool`: a tool with no edge answers one node; a name that is no tool and one below `list` answer `vfs.not_found` alike.
- `test_a_walk_with_no_tool_asks_no_rights_question`: a spy counts zero `rungs_at`, and with a tool in the answer, one.
- `test_an_edge_outlives_its_tool_and_returns_with_the_name`: after `remove_tool`, no walk shows the edge and `mkedge` is refused; `rmedge` removes it for a caller who holds `contribute`; after the name is registered again, a walk shows an edge that was left.
- `test_an_anchor_is_shown_by_no_verb`: `stat`, `ls`, `tree`, `read`, a scoped `glob` and `grep`, and `search` answer the tool's own row or nothing, and never a row with a version.
- `test_a_moved_file_keeps_its_edge_to_a_tool`, and `test_a_deleted_file_hides_its_edge_and_a_restore_returns_it`.
- `test_a_batch_of_ten_thousand_edges_to_tools_asks_one_rights_question`, marked `slow`, on SQLite and marked for Postgres.
- `test_a_policy_is_shown_the_tools_path_as_an_end`, and `test_a_root_that_masks_mkedge_makes_no_edge_at_a_tool`.

`tests/mcp_servers/test_edges.py`:

- `test_a_servers_tool_is_an_end`: for a static server; and a tool the snapshot no longer lists is in no walk.
- `test_a_per_caller_servers_tool_is_proven_against_the_callers_own_snapshot`: an edge Ann made to a tool the server lists for Ann alone is in no walk of Ben's, who holds `list` at the path by a grant; and Ben's `mkedge` there is `vfs.not_found`.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`, because the docstrings of `mkedge`, `rmedge` and `traverse` change; and the Postgres leg through the `db_test` skill for the first pull request.

## Scope

In: `src/vfs/call_ids.py` (the context manager that unsets a session's label for a block); `src/vfs/storage/backends/database/traverse.py` (the seed check and the hop's liveness term); `src/vfs/models/edge.py` (the model's check); `src/vfs/base.py` (the tool ends in `_route_edge_batch`, and the pass over a walk's answer); a new `src/vfs/tool_edges.py` (the proof of a tool end, the anchor, and the dress, the removal and the second walk); `src/vfs/catalogue.py` and `src/vfs/mcp_servers/directory.py` (whether a path is a tool for a caller, and its row); `tests/support/storage_contract.py`; the documentation named below; and the tests named.

The part lands as three pull requests. The first is decision 7 and its conformance rows: the storage's walk, which follows no other part and changes no answer a face gives today. The second is the registered tools, after part 4. The third is a connected server's tools, after part 11, and after part 13 for a server that acts as its caller.

Out, and where each goes:

- A sweep that removes the anchors and the edges of names no tool has: not built; `rmedge` removes one (decision 6).
- An edge whose end is a head, a server's directory, a prompt or a resource: choice 2.
- An edge between a tool and a file of another mount: ruled out with every cross-mount edge.
- A walk that crosses mounts.
- An edge a tool's registration declares, such as "this tool reads that directory": not built. An edge is made by `mkedge`.

## What the docs must say

- The docstrings of `mkedge`, `rmedge` and `traverse` on the four faces: an end, and a seed, may be a tool's path; what a tool end needs; and that a tool the caller may not list is in no walk.
- The docstring of `Edge`: which ends beneath `/.vfs` the model admits, and that only the kernel builds one, from a tool's face address.
- The how-to page "Give an agent a tool" gains a section on linking: an edge from a skill to the tool it uses, the walk each way, that an edge outlives a tool that is removed and how `rmedge` clears it.
- `documentation/reference/access-levels.md`: `contribute` at a tool's path lets a caller link the tool, as it lets it call it.
- The docstring of the storage protocol's `traverse`: the two rules of decision 7.
- `README.md`, the namespace block: "nothing is written beneath it" gains "by a caller".

## Earlier decisions this reverses

- **The landed check of `Edge`**, "must not be a reserved metadata path" (`src/vfs/models/edge.py:60`), for a path outside the trash view (decision 2).
- **The landed refusal of a seed beneath `/.vfs`** (`traverse.py:178-184`), for a stored row outside the trash view (decision 7).
- **Part 4's decision 16**, "a mutation is `vfs.invalid` by the grammar", for `mkedge` and `rmedge` at a tool's path (decisions 2 and 3).
- **The plan's one idea, in one clause**: "a path that no storage holds a row for". A tool that an edge names has an anchor, which holds nothing of the tool: no name beyond its path, no manual and no right (decision 5).
- **The plan's cost rule**, "nothing is added to an index pass, a rebuild or a write", for the anchor alone (Cost).
- **Part 2's "nothing is written beneath it"**, which stays true of every caller and is no longer true of the kernel.

## Not checked

- Nothing was built and no test was run. The probe wrote a row and an edge at the seam and walked from it on `dev`, where the walk does not reach the row; the two rules of decision 7 were not prototyped.
- The predicate decision 7 adds to a hop's statement was not written, and its plan was read on neither engine. That the statement count of a walk is unchanged is the decision's claim and the conformance row's to hold.
- The second walk of decision 9 was reasoned and not prototyped, and its rule for `meet` least of all: `meet` keeps bridge paths the storage traced, and what is left of them once a node is removed was not run.
- What `mkedge` on the storage answers for an end beneath `/.vfs` that holds no row was not run; decision 6 says "as it does for an end that is not there".
- That the point read of decision 5 can name a path beneath `/.vfs` through the seam and be answered the stored row for the system was run for `stat` through a face on `dev`, and not through the seam.
- What `rebuild` does with an anchor and with the stored directories above it was not run. They are ordinary rows with `fs` edges.
- Whether an anchor's label and the rung `rungs_at` answers can differ for longer than a posture change takes was read from part 3's decision 5 and not run.
- The step a policy is shown for `mkedge` was not read; decision 3 relies on its holding the two paths.
- The Postgres leg was not run.
- The share of calls that are `mkedge` or `traverse` is not known, and neither is how many tool paths a host links.
- What an edge at a tool costs through a session was not counted: the reads of the session's life in the kernel store and the one note in `vfs_session_changes` that `29591618` adds to any edge made through a session.
- That a rewind plans no step for an edge was read from `src/vfs/rewind.py` at `29591618` and not run with an edge at an anchor.

## Choices to confirm

1. **Where an edge at a tool is kept.** The side taken: in `vfs_edges`, between two rows, with an anchor row standing for the tool path (decision 5). An edge at a tool then behaves as every edge does, and the storage's own walk follows it. The cost is one stored row for each linked tool path, which the plan's "a tool is no row" did not have. The ruling on the root's layout made the anchor's address one that no face shows, which removes what a caller could have seen of it. The other side keeps such an edge in a table of the kernel store, keyed by the two paths. It stores no row beneath `/.vfs`; its file end does not follow a move or hide with a delete, and a walk must be stitched in the kernel from two sets of edges, the four methods among them.
2. **Which paths inside a view are ends.** The side taken: a tool's alone (decision 2). The other side admits a server's directory, a prompt and a resource, so a document links to a whole server or to a resource it cites.
3. **Whether `rmedge` needs the tool to be registered.** The side taken: it does not, so an edge at a name no tool has can be removed (decision 6). The other side answers `vfs.not_found`, as `mkedge` does, which tells a caller nothing of an edge at such a name and leaves it stored for good.
4. **Settled by the ruling of 2026-12-15 on the root's layout.** It asked what `stat /.vfs` shows on a root that holds an anchor. No face shows `/.vfs` now, by part 2's decision 4, so nothing is shown (decision 12).
5. **Whether an `fs` walk lists a head's tools.** The side taken: it does not; `ls` lists them, and an `fs` edge reaches nothing inside a view (decision 7). The other side has the kernel answer the `fs` type at a head from the catalogue, so `traverse` by `fs` from `/bin` lists the tools.
6. **Whether an anchor made through a session is the session's change.** The side taken: it is not; the kernel writes it with no session's label bound, so it is recorded nowhere and no rewind removes it (decision 5). The edge is still the session's change and is noted. The other side files the anchor under the session, so a rewind of that turn must be able to remove a row the system owns at a seam address, which the handle's authority cannot reach today.

## One line

`mkedge` takes a tool's path as an end once the caller's `contribute` there is proven, the kernel gives the path one empty anchor row so the edge is an ordinary row of the root storage, and the storage's walk reaches it by any authored edge; the kernel then shows each tool node by the caller's rung and removes, with everything reached only through it, a tool the caller may not list.
