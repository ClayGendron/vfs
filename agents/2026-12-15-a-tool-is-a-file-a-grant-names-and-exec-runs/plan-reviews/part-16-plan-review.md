# Spec review: an edge may name a tool, and a walk reaches it

Reviewed: [part 16](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md), at commit `54fdaa13`, SHA-256 beginning `ccb24063a59f`, on 2026-12-17. The review was made by a reader that did not write the part, and it is the first review of the part. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at its sixth ruling of 2026-12-15, its row of part 16 and its cost rule; [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md); the part's probe and its output; [part 19](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md) at decisions 6 to 9 and 22; the built tree in this lane at `src/vfs/base.py:2678-2770`, `:3252-3320`, `:4557-4620`, `:5369-5455` and `:6084-6125`, `src/vfs/catalogue.py:176-270` and `:1075-1130`, `src/vfs/views.py:114-157`, `src/vfs/paths.py:60-82` and `:770-800`, `src/vfs/call_ids.py:116-190`, `src/vfs/models/edge.py:60`, `src/vfs/storage/backends/database/traverse.py:170-184` and `:308`, `src/vfs/storage/backends/database/edges.py:1-30` and `:150-175`, `src/vfs/storage/backends/database/membership.py:67-78`. Not read: any summary of the part, any account of how it was written, any expected verdict; none was offered. The procedure is the skill with the changes the brief of this phase gives: this file is written here and not under `context/reviews/`, its shape is that of [the review of part 19](part-19-plan-review.md), and the skill's step 7 (a Mermaid diagram) is not applied, since the part template under `agents/` has no diagram. The time box was 45 minutes; it was reached with every section written. Not reached: the Postgres leg (the part's one new SQL term, the hop's predicate, is not written yet); a prototype of decision 9's second walk; part 13, which is not in this tree.

Probes, run through the lane's `vx` on Python 3.13 and SQLite in memory, from `reports/P16/probe_review.py`. Probe A, through a face as the system, with a host tool `publish` added: `mkedge` from `/docs/a.md` to `/bin/publish` and to `/bin/grep` each answered `vfs.invalid` at the path, "Cannot write beneath '/bin': vfs serves what is there"; to `/.vfs/bin/grep`, `vfs.invalid`, "the meta root '/.vfs' is internal to each storage and is not addressed at a face"; `traverse` outbound from `/bin/publish` answered success with no node. Probe B, posture `none` at `/`, Ann granted `contribute` at `/docs`: `grant("/bin/grep", "ann", "contribute")` answered `vfs.invalid`, "a program vfs ships is held by every named caller"; the kernel's `_ask_rungs` for Ann answered `contribute` at `/.vfs/bin/grep` and `none` at `/.vfs/bin/publish`; the root storage's own `rungs_at` for Ann at `/.vfs/bin/grep` answered `none`; with an anchor written there as the system, the storage's `mkedge` from `/docs/a.md` to it as Ann answered `vfs.not_found` at `/.vfs`; after `grant("/bin", "ann", "contribute")` the storage answered `contribute` there and the same `mkedge` succeeded. Probe C, a root with `homes=True` and posture `none` at `/`: Ann's `mkedge` from her own `/home/ann/x.md` to the anchor at `/.vfs/bin/grep`, at the storage, answered `vfs.not_found` at `/.vfs`; the storage's `traverse` from the anchor answered `vfs.invalid`, "traverse seeds must be live paths outside /.vfs", as the part says.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: ruled 2026-12-15 and holds; READ, a tool's seam address is in the root storage (`src/vfs/paths.py:776-787`), so both ends of an edge at a tool and a root file are the root mount's.
2. Decision 2: holds on its reason; EXECUTED, probe A, the refusal a face gives today is the kernel's grammar and not the model's, so "the `Edge` model refuses it first" is stale (M2); a short spelling such as `/bin/trav` is not named (L1).
3. Decision 3: holds for a host's tool, whose rung the kernel and the storage both read from the grants at the seam address; it does not hold for a word vfs ships, where the kernel's rung and the storage's differ by construction (H1).
4. Decision 4: rests on part 13's decisions 25 and 26, which are not built in this lane (M1).
5. Decision 5: holds; READ, `_CURRENT_SESSION` and `session_scope` are where the text says (`src/vfs/call_ids.py:116`, `:168-174`), and the filing is attached where a label is bound (`src/vfs/base.py:6097-6103`); what a storage refusal after the anchor's commit leaves is not said (L3).
6. Decision 6: holds on its reason for a host's tool; for a shipped word a named caller on a closed root is refused by the storage (H1).
7. Decision 7: holds; READ, the seed check and the hop's liveness term are where the text says (`traverse.py:178-184`, `:308`); errors the storage gives at a seam address are not said to be mapped (L2).
8. Decision 8: holds for a host's tool; READ, today a seed at a tool path is answered by `_answer_traverse` with an empty graph (`src/vfs/catalogue.py:1108-1128`), which the part does not name as what it replaces (M2).
9. Decision 9: holds for a host's tool; its rule "the lower one is shown: a node the storage withheld is never added" hides every shipped word from a named caller on a closed root, against part 19's ruled decision 8 (H1); the dressed row's `columns` is not said (L4).
10. Decision 10: holds; `limit` counted before the prune is stated with its warning.
11. Decision 11: holds; READ, part 2's grammar refuses every face path beneath `/.vfs` (probe A).
12. Decision 12: holds on the ruling on the root's layout.
13. Decision 13: holds for a host's tool and a server's tool; a shipped word is never removed, so it is moot there.
14. Decision 14: holds; no signal is changed.

## Acceptance criteria, countable as written

1. `test_a_walk_reaches_a_stored_meta_row_by_an_authored_edge`: countable.
2. `test_an_fs_edge_reaches_nothing_beneath_the_meta_root`: countable.
3. `test_a_seed_in_the_trash_view_is_still_refused`: countable.
4. `test_the_hop_statement_counts_are_unchanged`: countable as a pinned count read before the change.
5. `tests/models/test_edge.py::test_an_end_beneath_the_meta_root_is_admitted_outside_the_trash`: countable.
6. `test_an_edge_links_a_file_and_a_tool_and_a_walk_finds_each`: countable for a host's tool; no criterion names a word vfs ships (H1).
7. `test_the_table_of_a_tool_end`: countable; "no anchor written" holds for the kernel's refusals and is silent for a storage refusal after the anchor (L3).
8. `test_a_tool_and_a_file_of_another_mount_are_cross_mount`, `test_two_tools_are_linked`: countable.
9. `test_only_a_tool_is_an_end_beneath_the_meta_root`: countable.
10. `test_an_anchor_is_made_once_and_owned_by_nobody`: countable; "two calls at once" needs two tasks gathered, which the test can do on both legs.
11. `test_an_anchor_made_through_a_session_is_no_change_of_the_session`: countable.
12. `test_a_hidden_tool_leaves_no_trace_in_a_walk`: countable, statements counted.
13. `test_a_node_reached_only_through_a_removed_tool_is_removed`: countable.
14. `test_a_tools_node_is_its_row_by_rung`: countable.
15. `test_a_seed_at_a_tool`: countable.
16. `test_a_walk_with_no_tool_asks_no_rights_question`: countable by a spy.
17. `test_an_edge_outlives_its_tool_and_returns_with_the_name`: countable.
18. `test_an_anchor_is_shown_by_no_verb`: countable.
19. `test_a_moved_file_keeps_its_edge_to_a_tool`, `test_a_deleted_file_hides_its_edge_and_a_restore_returns_it`: countable.
20. `test_a_batch_of_ten_thousand_edges_to_tools_asks_one_rights_question`: countable.
21. `test_a_policy_is_shown_the_tools_path_as_an_end`, `test_a_root_that_masks_mkedge_makes_no_edge_at_a_tool`: countable.
22. `tests/mcp_servers/test_edges.py::test_a_servers_tool_is_an_end`: countable on part 11, which is built.
23. `tests/mcp_servers/test_edges.py::test_a_per_caller_servers_tool_is_proven_against_the_callers_own_snapshot`: cannot be written in this lane, since part 13 is not built (M1).

## The tests and the scope

The scope is three pull requests, each green on its own: the storage's walk, the registered tools, and a connected server's tools. Parts 3, 4 and 11 are built in this lane, though "Builds on" calls them "drafted and not built" (M2). Part 13 is not built here, and the third pull request's half for a per-caller server cannot land with this lane (M1). Parts 18 and 19 are merged into this lane and are not named; part 19's decision 22 says "an edge may name a shipped entry by part 16, whose question of the rung decision 8 answers", and the part says nothing of a shipped entry (H1). Homes, by part 18, are ordinary rows of the root storage; an edge at a file in a home is an ordinary edge and needs nothing of this part (EXECUTED, probe C, the storage judged Ann's own home file as hers).

## Scale and the production posture

Per verb call: a walk with no tool node adds one predicate to the hop and no question; a walk with a tool node adds one `rungs_at` of at most the answer's tool nodes and an in-memory walk of an answer the storage already bounded by `limit` (READ, decision 9). Per file write: nothing; `mkedge` with a tool end adds one `rungs_at`, one point read and, once per tool path, one `write`. Per index visit: one empty row for each linked tool path, a rounding error beside 10,000,000 files; the plan's cost rule names the exception. Per batch: a batch of 10,000 edges asks one `rungs_at` of its distinct tool ends, reads anchors through the chunked point read and writes absent ones in one chunked write, so no statement grows without a budget. Per lock: the storage's `mkedge` locks both ends' rows to its transaction's end (READ `edges.py:20-22`, `:171`; `membership.py:67-78`), so an anchor of a popular tool is locked for the whole transaction of a 10,000-edge batch and every other `mkedge` or `rmedge` at that tool waits behind it; reads do not, and the part's sentence says "each edge's commit" (L5). A read never waits on a writer: the anchor's write is its own short transaction and walks take no lock. Both engines: the hop's predicate is the one new SQL term and its plan is not read on either, which "Not checked" states.

## Constitution and AGENTS.md checks

Primitives: the part composes Entry (the anchor is an entry row) and the edge row the storage already has; it adds no sixth thing. No numpy, no designed scale cap, no pure-Python fallback. `assert` is not proposed as a check. Counting, never timing: every named test counts statements, calls or rows. Comments and docstrings name no part number in "What the docs must say".

## Premortem

1. Built, and on a root closed by a posture of `none`, which a host with homes is likely to set, no named caller can link a skill to `/bin/grep` and no walk shows `/bin/grep`, though part 19's ruled decision 8 says every named caller holds `contribute` there and a grant there is refused: H1.
2. Built, and the half for a per-caller server's tool is written against an interface part 13 has not built, or left out silently: M1.
3. Built, and a refusal the storage gives at an anchor reaches the caller as `vfs.not_found` at `/.vfs`, naming the meta root to a face: L2.

## Findings, most severe first

**H1. A word vfs ships is an end the part never names, and the kernel's rung and the storage's rung disagree there for every named caller on a closed root.** ([Decision 3](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#making-and-removing-an-edge), [decision 9](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#the-walk)) Part 19's decision 8, ruled 2026-12-17, gives every named caller `contribute` at a shipped entry "under any posture and any grant", answered by the catalogue with no row; its decision 9 refuses a grant at a shipped path (EXECUTED, probe B); and the built `_ask_rungs` answers a named caller `contribute` at `/.vfs/bin/grep` while the root storage's own `rungs_at` answers `none` there under a posture of `none` (EXECUTED, probe B). Decision 3 hands the storage the edge as the caller after the kernel's proof, and the storage's `mkedge` judges the anchor by its own grants: it refused Ann with `vfs.not_found` at `/.vfs`, from her own home file too (EXECUTED, probes B and C), and admitted her only once a grant at `/bin` gave her `contribute` at every host tool as well. Decision 9's walk then keeps "the lower one", and the storage withholds the anchor from a caller below `list` there, so a named caller is never shown a shipped word in a walk on such a root. Consequence if built: the edge part 19's decision 22 promises is refused for every named caller of a closed root, the only fix a host has (a grant at `/bin`) also opens every host tool, and the builder chooses silently between overruling the storage and overruling part 19's ruling. What closes it: the part names a shipped entry as an end in decisions 1, 3, 8 and 9 and in the tests, and decides how the storage is made to agree with the catalogue there. The sides: (a) the storage's `mkedge`, `rmedge` and walk are handed the anchors of shipped entries as ends the kernel has proven, and judge the caller at the other ends alone, with the kernel the one judge of every node beneath the meta root (a change of the seam's contract, held by conformance rows); (b) the kernel hands the storage a batch with a shipped end under an authority that holds the anchor, after proving the file ends by `rungs_at`, and says what the edge row and a session's note then record as its maker; (c) an edge at a shipped entry is held to the storage's grants, which reverses part 19's decision 22 for a named caller on a closed root and needs that part changed. Recommended: (a), since it keeps the edge the caller's change and the storage the judge of every row it can judge. This needs a ruling, since each side departs from a built seam contract or from a ruled decision.

**M1. Decision 4 and its test rest on part 13, which is not built in this lane.** ([Decision 4](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#making-and-removing-an-edge), [Scope](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#scope)) Part 13's per-caller snapshot and its bound (decisions 25 and 26) are being built elsewhere; `src/vfs/mcp_servers/` here has no per-caller snapshot (READ the directory listing). The Scope's third pull request is "after part 11, and after part 13 for a server that acts as its caller", but the part does not say what this lane builds of decision 4 and what it leaves. What closes it: a sentence in the Scope that this landing builds decisions 1 to 3 and 5 to 14 for a host's tool, a shipped entry and a static server's tool, and that decision 4 and `test_a_per_caller_servers_tool_is_proven_against_the_callers_own_snapshot` land with or after part 13, with what a per-caller server's tool path answers as an end until then (for instance `vfs.not_found`, as a name the caller's catalogue does not hold). The text can answer this.

**M2. The part's account of the tree is that of `c279eb26`, and the built tree contradicts it.** ([Builds on](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#builds-on), [What the code does today](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#what-the-code-does-today), [Earlier decisions this reverses](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#earlier-decisions-this-reverses)) Parts 3, 4 and 11 are called "drafted and not built" and are built here; parts 2, 17, 18 and 19 are built and unnamed. A face's `mkedge` at `/bin/publish` is refused by the kernel's grammar, "Cannot write beneath '/bin': vfs serves what is there", and at `/.vfs/...` by part 2's "the meta root '/.vfs' is internal to each storage", both before the `Edge` model is built (EXECUTED, probe A; READ `src/vfs/base.py:5409-5415`), so "the `Edge` model refuses it first" no longer holds. `traverse` from `/bin/publish` answers success with no node (EXECUTED, probe A), by `_answer_traverse` (READ `src/vfs/catalogue.py:1108-1128`), not a refusal; decision 8 replaces that answer and the section on reversals does not name it, nor the grammar's refusal of an edge at `/bin` that decisions 2 and 3 lift. The cited lines of `base.py` (`:1793`, `:2338`, `:3621-3698`, `:4695-4703`) are now `:2678`, `:3252`, `:5369-5455` and `:6084-6103`. What closes it: each sentence restated as this lane has it, and the two built answers named under "Earlier decisions this reverses". The text can answer this.

**L1. A short spelling is not named.** ([Decision 2](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#the-rule)) `/bin/trav` reads as `/bin/traverse` by part 19's decision 7 and holds its own posture. Fix text: "A short spelling is an end at its own path: an edge at `/bin/trav` has its own anchor, and a walk from `/bin/traverse` does not reach it."

**L2. A storage's refusal at a seam address reaches the caller unmapped.** ([Decision 7](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#the-walk)) The storage answered `vfs.not_found` at `/.vfs` for an anchor the caller could not hold (EXECUTED, probes B and C). Fix text: "A refusal or warning the storage gives at or beneath `/.vfs` for an edge or a walk is reported at the tool end's face address, as the caller sent it, and never names `/.vfs`."

**L3. An anchor written before a storage refusal is not said to stay.** ([Decision 5](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#making-and-removing-an-edge)) The anchor's write commits before the storage's `mkedge`, which can still refuse (a file end not there, a posture changed in flight). Fix text: "An anchor written for a batch the storage then refuses stays; it is one empty row, as every anchor is, and the next edge at the tool finds it." And in `test_the_table_of_a_tool_end`: "no anchor written for a refusal of the kernel's table".

**L4. The dressed row and `columns`.** ([Decision 9](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#the-walk)) `traverse` takes `columns` (READ `src/vfs/base.py:3252-3264`). Fix text: "A dressed node carries the columns the call named, as a `stat` of the tool's path with those columns answers them."

**L5. The lock on an anchor is held for the batch's transaction.** ([Cost](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#cost)) Fix text: "An anchor is a row many edges name: the storage's `mkedge` locks it to the end of the call's transaction, so a batch of 10,000 edges at one tool holds it for that batch, and every other `mkedge` or `rmedge` at that tool waits behind it; no read waits. This is the profile of any file many edges name, made more likely at a tool, and is the storage's to change."

## Checked and found clean

- The seam mapping the part relies on is built as `seam_address` and `face_address` (READ `src/vfs/paths.py:776-800`).
- The context variable decision 5 unsets is the one the filing reads (READ `src/vfs/call_ids.py:168-185`, `src/vfs/base.py:6097-6103`).
- The storage still refuses a seed beneath `/.vfs` and still drops meta rows from a hop (READ `traverse.py:178-184`, `:308`; EXECUTED, probe C).
- A host's tool's rung is read from the same grants by the kernel and the storage, so decision 9's "the lower one" differs only while a posture change is in flight (EXECUTED, probe B, `none` from both at `/.vfs/bin/publish`).
- Homes add nothing to this part: a home is ordinary rows of the root storage, and `/home` is not a view (READ `src/vfs/paths.py:66-80`).
- No statement grows without a budget with a 10,000-edge batch; the catalogue is never scanned whole.
- No read waits on a writer; the anchor's write is its own transaction.
- The choices each carry a side taken; no open question is left in the text.

## Disposition

Answered in the part on 2026-12-17, in its section "Answers to the review of 2026-12-17"; the answers are not reviewed again.

- H1: answered by side (a), the recommendation, as the part's new decision 3a (the seam keyword `held`, the seam addresses of shipped entries for a named caller, judged by the storage as `contribute`) and its choice 7, with the other two sides; named in the Terms, the outcome, decisions 1, 3, 6, 9 and 13, the Cost, the Scope and two new tests. It needs a ruling and has none.
- M1: decision 4 and its test wait for part 13; the Scope says what this landing builds and what a per-caller server's tool path answers until then.
- M2: "Builds on", "What the code does today", decision 5's citation, decision 8 and "Earlier decisions this reverses" restated as the tree at `54fdaa13` has them.
- L1: decision 2 names a short spelling as an end at its own path; one test.
- L2: decision 7 reports a storage refusal at a seam address at the tool end's face address; one test.
- L3: decision 5 says an anchor written before a storage refusal stays; the table's test narrowed and one test added.
- L4: decision 9 says a dressed node carries the columns named; one test.
- L5: the Cost states the lock for the call's transaction, with the review's text.

## Verdict

Not yet: H1, then M1 and M2. On `54fdaa13`, SHA-256 beginning `ccb24063a59f`.
