# Spec review: part 5, a connected server's tools are entries beneath `/mcp`, one set for every caller, and no tool is ranked or anchored apart

A review of [part 5](../part-5-a-connected-servers-tools-are-entries-beneath-mcp-one-set-for-every-caller-and-no-tool-is-ranked-or-anchored-apart.md) as committed at `6489dad2` and amended at `b2e7b77c`, by a fresh reviewer that did not write it, given the part, [the spec](../spec.md) and its fourteen rulings, [the plan](../plan.md), [part 4](../part-4-bin-is-a-directory-of-the-root-storage-and-exec-runs-an-entry-by-its-mark.md) in this lane and part 3 as amended in its build lane (`wt/R3`, uncommitted, which names `stored_tools`, `write_tools`, `keep_tools`, the column `tool` and the cap at `read` beneath `/bin` and `/mcp`). No author's summary, transcript or expected verdict was offered. Probes: `grep -rln NO_TOOLS tests` lists nine test files and the double, as the part says (EXECUTED); `seam_address`, `face_address`, `resolve_seam_address`, `is_seam_view_path` and `_SEAM_VIEW_NAMES` stand at `src/vfs/paths.py:75`, `:765-874` and `answer_mcp_search` at `src/vfs/mcp_servers/fanout.py:167` (EXECUTED); `add_mcp` takes `embed=` and no tool filter (`src/vfs/base.py:1692-1701`, EXECUTED); a server's tool name is refused unless it is one safe segment, at `_valid_leaf_path` (`src/vfs/mcp_servers/snapshot.py:430`, `:653-662`, READ). The box was 25 minutes and every step was reached. Labels: EXECUTED marks a command run for this review; READ marks a file read at the place cited; INFERRED marks reasoning.

## Decisions, one line each

1. One shared set of entries beneath `/mcp/<server>/tools`, written by the system: holds against the spec's decision 13 and part 3's decision 12 (READ).
2. Written at `add_mcp` and on a changed list, deleting stored entries the list lacks: breaks the spec's decision 10 at a start; see H1 (READ, INFERRED).
3. A per-caller server's fresh connection writes only absent entries, no walk deletes: holds the ruling's "every tool any caller's list has held"; its unstated consequence is M1 (INFERRED).
4. `remove_mcp` deletes `/mcp/<server>` to the trash: holds the spec's decision 13 and choice 9; the multi-process consequence is L3 (READ).
5. One writer a server, holding the latest list alone: wrong for a per-caller server, where lists of different callers do not replace one another; see H2 (INFERRED).
6. Many processes neither flap nor conflict: holds for the race probe's same-text writers; the balancer case rests on decision 2 and inherits H1 (READ, INFERRED).
7. Reads open no connection: holds the ruling (READ).
8. `ls /mcp/<server>` before a caller: holds; the one-credential server with no tool is L1 (INFERRED).
9. A part-rows part-view listing pages as one: sound, and pinned by a test (READ).
10. Resources and prompts as built at face paths: sound; their rights now meet part 3's cap at `read`, which is what a read needs (INFERRED).
11. `exec` by part 4's selection then the call path: holds part 4's decisions 10 and 11 (READ).
12. Refusal before sending where the caller's snapshot lacks the tool: holds the ruling, since the server's own list for that credential is the server deciding; the one-credential wording is L2 (INFERRED).
13. Part 13's machinery leaves every read of a tool: sound; removing `ToolEntry.face` drops the one validated path, see M2 (READ).
14. The in-process ranker removed: holds the spec's decisions 7 and 12 (READ).
15. Seam addresses removed: holds; nothing is left at a seam once part 4 and this part land (READ).
16. `tool_edges.py` removed, edges between stored rows: holds the spec's decision 2 and part 3's cap (READ).
17. `NO_TOOLS` removed: the nine files match the tree (EXECUTED).
18. `add_mcp` raises on a root that keeps no tools: consistent with part 4's decision 18; a read-only root is not answered, see M3 (READ).

## Acceptance criteria, countable as written

Every listed test counts requests on the stub and statements on the engine, never time (READ). `test_the_first_callers_connection_writes_its_list` and `test_a_per_caller_servers_entries_hold_every_list_and_are_never_deleted` assert on rows the writer of decision 5 writes in a background task after the call returns, and the part names no way for a test to wait for that task; see L4. `test_one_writer_a_server_keeps_the_latest_list` pins the coalescing that H2 finds wrong for a per-caller server and needs a per-caller counterpart. No test pins H1's rollout case, M1's stale manual, M2's path or M3's read-only root.

## The diagram and the scope

The diagram: none, as for every part of this plan; the part names the pages it changes under "What the docs must say", and the plan's table is its map (READ). The scope: one landing, green on its own after part 4, since it removes the ranker, anchors and seams in the same pull request that writes `/mcp`'s rows, so no manual is ranked twice and no reader is left without a module (INFERRED). Dependencies: part 4 (specified, not built), part 3 (being built in its lane; decisions 4 to 9 built, `stored_tools` and `write_tools` not yet), parts 11 to 13 of the tool plan (built).

## Scale and the production posture

The rows are 150 beside 10,000,000 at the reference deployment, and the index visits them about once in 67,000 (READ). A start reads one statement for each `membership_budget` slice through part 3's `stored_tools`, so a server with many tools stays bounded (READ). A per-caller connection's open costs one read statement, at most about 5,000 a window across 1,000 callers of 5 servers, and writes nothing on a stable server (INFERRED). No lock is held across a read and a write or across processes (READ). The listing of `/mcp/<server>/tools` that decision 2 adds to find entries the list lacks is paged; with H1's fix it is not needed at all. Both engines: the writes are part 3's builder, measured on Postgres and a SQLite file by the race probe (READ).

## Constitution and CLAUDE.md checks

The part composes Entry and Namespace and adds no first-class thing; a tool's entry is an Entry with part 3's mark (INFERRED). No numpy, no scale cap, no clock in a test, no comment naming a document is proposed (READ). Security: the shared set shows every caller the names and manuals of tools another caller's credential reaches, which the spec's decision 13 rules and states as a cost; the new write path is M2 (READ, INFERRED).

## Premortem

The build lands and a rolling restart of the application, with an old process connected to an older server release, deletes the tools the new release added, and they stay deleted until some process's list changes: H1.

The build lands and under load, with many callers opening at once, a caller's tools are never written because its list was replaced in the writer's queue by another caller's: H2.

The build lands and a per-caller server is upgraded; every connection reconnects fresh, no write overwrites, and agents read a manual whose flags the server now refuses, with no remedy short of `remove_mcp`: M1.

## Findings, most severe first

H1. [Decision 2](../part-5-a-connected-servers-tools-are-entries-beneath-mcp-one-set-for-every-caller-and-no-tool-is-ranked-or-anchored-apart.md#where-a-servers-tools-are-kept) deletes, at `add_mcp`'s first walk, every stored entry the list lacks, and so removes at a start entries the process did not write, which the spec's decision 10 rules out for exactly the rollout case ("an old process that removed what it does not register would remove the new version's tools"); the spec's choice 6 takes deletion only for a "refreshed list". Consequence: an old process that restarts during a rollout, or one behind a balancer that reaches an older server release, deletes the newer release's tools, and since every other process's list is unchanged nobody writes them back (decision 6's "the last write stands" then leaves them deleted). Fix text: "The first walk of a server writes the entries that differ and deletes none. A later walk deletes, to the trash, only the entries the process's previous list of that server held and its new list lacks; no stored entry the process never listed is read for deletion, and no listing of `/mcp/<server>/tools` is asked." with a test `test_a_first_walk_deletes_no_entry_another_process_wrote`.

H2. [Decision 5](../part-5-a-connected-servers-tools-are-entries-beneath-mcp-one-set-for-every-caller-and-no-tool-is-ranked-or-anchored-apart.md#where-a-servers-tools-are-kept) holds one waiting list a server and lets a later list replace it, which is right for a one-credential server, whose later list is its whole truth, and wrong for a per-caller server, where ann's list and carl's list are both true and decision 3 writes the union. Consequence: when three callers' connections open during one write, the second caller's absent tools are dropped from the queue and are written only if that connection's list later changes, so a tool its caller can run is listed to nobody and found by no search. Fix text: "For a server called with each caller's own credential, the writer holds one pending set of tool texts keyed by path, and a list that arrives while one is written adds to it the entries it holds that are absent from the set; a write takes the whole set. For a server called with one credential the latest list replaces any waiting one." with a test that three callers' lists arriving during a held write all end stored.

M1. [Decision 3](../part-5-a-connected-servers-tools-are-entries-beneath-mcp-one-set-for-every-caller-and-no-tool-is-ranked-or-anchored-apart.md#where-a-servers-tools-are-kept) and choice 1 state the flapping the side taken avoids, and not the cost of the side taken: a per-caller server whose release changes a tool's description or input schema is written again only when a live connection sees its own list change, and a restart, a deploy of the server or an idle close makes every connection fresh, and a fresh connection overwrites nothing. Consequence: the stored manual, the thing agents read to learn a tool's flags, can stay at its first text for the life of the database while `exec` checks the words against the new binding and refuses them. Evidence that closes it: the part states this cost in decision 3 and choice 1 with its remedy (a live connection's list change, or `remove_mcp` and `add_mcp`), and pins it with a test; or takes a side that converges, such as a fresh connection that overwrites a differing manual at most once a process for each tool. It is a trade-off between two costs the rulings do not settle.

M2. [Decision 13](../part-5-a-connected-servers-tools-are-entries-beneath-mcp-one-set-for-every-caller-and-no-tool-is-ranked-or-anchored-apart.md#what-is-removed) removes `ToolEntry.face`, the path that `_valid_leaf_path` made only for a name that is one safe, unaltered segment (`src/vfs/mcp_servers/snapshot.py:430`, `:653-662`), and decisions 2 and 3 do not say where the write's path comes from. Consequence: a writer that joins `/mcp/<server>/tools/` with the descriptor's raw name lets a server's name such as `../../../bin/ls` normalize to a path strictly beneath the head `/bin`, which part 3's `write_tools` accepts and marks, so a connected server could overwrite a shipped word's manual as the system. Evidence that closes it: the part says the write takes each path from the snapshot's validated leaf (keep `ToolEntry.face`, or a `path` field built by `_valid_leaf_path`), and a test writes nothing for a tool whose name is not one segment.

M3. The part does not say what `add_mcp` does on a root the host mounted read-only, where part 4's decision 5 has the start write nothing and warn once; decision 5 here withdraws the server and raises `ConnectionError` when the first write fails. Consequence: the same root that runs `/bin` with a warning refuses every connected server, a behaviour the build would invent. Evidence that closes it: one sentence that takes part 4's side (no write, one `WARNING`, the server served from its snapshot for `exec`, its tools listed only as far as already stored) or the other, and a test.

L1. Decision 8 makes `/mcp/<server>/tools` for a per-caller server only; a one-credential server with no tool writes no row, so `/mcp/<server>` is absent from `ls /mcp` and its prompts and resources are listed nowhere. Fix text: "`add_mcp` of every server makes the directory `/mcp/<server>/tools` as the system before its first write, so `ls /mcp` lists each connected server whatever its tools."

L2. Decision 12's words "the server does not offer this tool to this caller" are false for a one-credential server whose application snapshot lacks an entry another process wrote from a newer list. Fix text: "Where the server is called with one credential and its snapshot lacks the tool, `exec` answers decision 11's 126, 'the tool is not available in this process'; decision 12's words are for a server called with each caller's own."

L3. Decision 4 does not say that `remove_mcp` in one process leaves the server held by the others, which keep serving its prompts and resources and answer `exec` of its deleted tools `vfs.not_found`, and which write its entries back at their next list change. Fix text: "A server removed in one process is removed from the database's listing only; each process that still holds it serves its prompts and resources, answers 127 at its deleted tools, and writes them again at its next changed list, so an application removes a server by `remove_mcp` in every process."

L4. The tests of decisions 3 and 5 wait on a background write with no named hook. Fix text: "The per-server writer exposes `async def settled()` to the kernel, awaited by a test after a call to see the write it started; no test sleeps."

L5. Scope does not name the grammar's refusal of a write beneath the view `/mcp`, which `remove_mcp`'s delete as the system and the directory `add_mcp` makes both pass through. Fix text, under Scope: "`src/vfs/base.py`: the grammar's refusal of a write beneath `/mcp` is lifted at and beneath `/mcp/<server>/tools` on a root that keeps tool entries, judged there by part 3's cap, and kept beneath a server's `prompts` and `resources`."

## Checked and found clean

The claims about the tree hold at every probe: the nine `NO_TOOLS` files, the seam functions, the `/mcp` head, `add_mcp`'s keywords (EXECUTED). The cap at `read` beneath `/mcp` is part 3's and needs no rung of its own here (READ). Decision 9's merged listing pages across rows and view by name and is pinned (READ). The refusal of decision 12 sends nothing and commits no claim, consistent with the binding check as built (READ). Removing `manual_search.py` and `tool_edges.py` in this part leaves no user, since part 4 removed `/bin`'s (READ). Edges at a server's tool need `contribute` at the source, which the cap leaves to the system alone, so no caller links from a tool (READ). The cost table's figures follow from the reference deployment's 1,000 callers of 5 servers of 30 tools (INFERRED). Every decision carries a reason (READ).

## Disposition

Answered on 2026-12-17 in the part's section "Answers to the review of 2026-12-17"; the answers are not reviewed again.

- H1: decision 2 deletes nothing at a first walk and later only what the process's previous list held; decision 6 and the cost follow; a test added.
- H2: decision 5 keeps a pending set keyed by path for a per-caller server; a test added and the one-credential test scoped.
- M1: side taken in decision 3, a differing manual overwritten at most once a tool for each process start; choice 1 records the sides; a test added.
- M2: new decision 3b keeps `ToolEntry.face` as `path`, the writer's only source of a path; decision 13 and the scope changed; a test added.
- M3: new decision 5a takes part 4's decision 5's side; choice 6; a test added.
- L1: new decision 3a; decision 8 cites it; a test added.
- L2: decision 12 scoped to a per-caller server, new decision 12a; a test added.
- L3: decision 4 states the other processes' behaviour.
- L4: decision 5 names `settled(server)`; the tests' preamble uses it.
- L5: new decision 10a and the scope's `check_reserved_path`; a test added.

## Verdict

Not yet: H1, the first walk deletes entries another process wrote, against the spec's decision 10; H2, one waiting list drops per-caller lists; M1, a per-caller server's manual never converges after a release; M2, the write's path after `ToolEntry.face` is removed; M3, a read-only root.
