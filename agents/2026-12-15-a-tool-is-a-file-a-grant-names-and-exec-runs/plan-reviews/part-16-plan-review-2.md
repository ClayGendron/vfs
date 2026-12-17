# Spec review: an edge may name a tool, and a walk reaches it (second round)

Reviewed: [part 16](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md), at commit `183f2e38`, SHA-256 beginning `3f4e2dfd3bce`, on 2026-12-17. The review was made by a reader that did not write the part or the first review. It is the second review of the part: [the first](part-16-plan-review.md) was answered in the part's section "Answers to the review of 2026-12-17", and each answer was checked here against the part and the tree of this lane, not taken as evidence. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at its lines that name part 16; [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md); [part 19](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md) at decisions 8 and 22 and its cost; the built tree in this lane at `src/vfs/ops.py:345-380`, `src/vfs/catalogue.py:170-270` and `:1080-1130`, `src/vfs/views.py:114-157`, `src/vfs/storage/protocol.py:418-440`, `:563` and `:722-734`, `src/vfs/storage/backends/database/judgements.py:240-285`, `src/vfs/storage/backends/database/traverse.py:170-350`, `src/vfs/storage/backends/database/rights.py:668-800`, `src/vfs/models/rows.py:670-692`, `src/vfs/paths.py:55-80`, `src/vfs/call_ids.py:116-174`, and the lines of `src/vfs/base.py` the part cites. Not read: any summary of the part, any account of how it was written, any expected verdict; none was offered. The procedure is the skill with the changes the brief of this phase gives: this file is written here and not under `context/reviews/`, its shape is that of the reviews beside it, and the skill's step 7 (a Mermaid diagram) is not applied, since the part template under `agents/` has no diagram. The time box was 45 minutes; it was reached with every section written. Not reached: the Postgres leg; a prototype of decision 3a or of decision 9's second walk; part 13, which is not in this tree.

Probes, run through the lane's `vx` on Python 3.13 and SQLite in memory, from scratch files under the build's `reports/P16/` (not in this tree). Probe D (`probe_review_2b.py`), posture `none` at `/`, Ann granted `contribute` at `/docs`, `read` at `/pub` and `list` at `/lst`, through a face: `mkedge` from `/docs/a.md` to `/pub/x.md` succeeded, and to `/lst/y.md` succeeded; `mkedge` from `/pub/x.md` to `/docs/a.md` answered `vfs.permission_denied` at `/pub/x.md`; `rmedge` from `/docs/a.md` to `/pub/x.md` succeeded. Probe E (`probe_review_2.py`), a named caller's storage walk of depth 2 from `/docs/a.md` over two authored edges, statements counted by an engine listener: 13 statements of the same text lengths under posture `read` with no grant, under posture `none` with one grant, with two, and with fifty-one grants (fifty at exact paths elsewhere). Probe F: `shipped_seams()` holds 50 seam addresses, every one beneath `/.vfs/bin`, `trav` among them.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The answers to the first review, checked

1. H1, a word vfs ships: answered in the text by decision 3a and choice 7, the side the first review recommended. `shipped_seams()` is a cached constant of the shell's words, 50 today (EXECUTED, probe F; READ `catalogue.py:265-268`), and `_ask_rungs` answers a named caller there with no question (READ `catalogue.py:1084-1102`), so "50 today, a constant of the shell's word list" holds. Two parts of the answer are not settled: where `held` enters the storage's walk, whose rights are pushed into SQL and not asked per row (L1), and which root storages are handed it, since every walk of a named caller carries it (M1).
2. M1, part 13: answered; decision 4 and its test wait for part 13, and the Scope says what a per-caller server's tool path answers until then.
3. M2, the stale tree: answered for `base.py`, `catalogue.py`, `call_ids.py` and `traverse.py` (READ the cited lines). Two citations remain of `c279eb26` (L2), and "What the code does today" still says "`mkedge` needs `contribute` at each end", which probe D contradicts (H1).
4. L1 to L5: answered as the Disposition of the first review says (READ decisions 2, 5, 7 and 9 and the Cost).

## Decisions, one line each

1. Decision 1: ruled 2026-12-15; holds.
2. Decision 2: holds; the views it names are the tree's five (READ `paths.py:66-70`); `/home` and `/tmp` are rows of the root storage and need nothing.
3. Decision 3: its table asks `contribute` at a tool end in either position, and its reason says that is a file's rule; the built row of `VERB_RUNGS` for `mkedge` is `contribute` at the source and `list` at the target (READ `ops.py:346-352`, `:379`; EXECUTED, probe D) (H1).
4. Decision 3a: holds on its reason; where `held` enters the walk is not said (L1); which storages are handed it is not said, and "a call with no shipped end reaches a storage as today" is false for every walk of a named caller (M1).
5. Decision 4: waits for part 13, as the Scope says.
6. Decision 5: holds; READ `call_ids.py:116-118`, `:168-174`, `base.py:6095-6103`.
7. Decision 6: says `rmedge` needs `contribute` "at both ends"; the built `judge_rmedge` judges the source alone and folds a target the caller cannot name into an absent edge (READ `judgements.py:270-283`; EXECUTED, probe D) (H1).
8. Decision 7: holds; READ `traverse.py:178-184`, `:308`.
9. Decision 8: holds.
10. Decision 9: holds; for a named caller and a shipped entry the storage and the kernel agree by 3a.
11. Decision 10: holds.
12. Decisions 11 to 14: hold.

## Acceptance criteria, countable as written

1. The five storage conformance rows: countable; `test_the_hop_statement_counts_are_unchanged` is not said to run with a `held` set, which every named walk now carries (L1).
2. `tests/models/test_edge.py::test_an_end_beneath_the_meta_root_is_admitted_outside_the_trash`: countable.
3. `test_the_table_of_a_tool_end`: countable; its cells follow decision 3's table, which H1 changes.
4. `test_a_named_caller_links_a_shipped_word_on_a_closed_root`, `test_a_short_spelling_is_its_own_end`, `test_a_refusal_at_an_anchor_names_the_tool_and_not_the_meta_root`, `test_a_dressed_node_carries_the_columns_named`, `test_an_anchor_written_before_a_storage_refusal_stays`: countable.
5. Every other test of `tests/base/test_tool_edges.py`: countable as the first review found.
6. `tests/mcp_servers/test_edges.py::test_a_servers_tool_is_an_end`: countable; the per-caller test waits for part 13, as the Scope says.
7. No test names a root storage that keeps no grants (M1).

## The tests and the scope

The scope is three pull requests, each green on its own; the third leaves decision 4 to part 13, which is not in this tree. Dependencies: parts 2, 3, 4, 11, 17, 18 and 19 built in this lane; part 13 specified and not built, named as such. Homes (part 18) are ordinary rows of the root storage, and an edge at a file in a home is an ordinary edge (READ `paths.py:77-80`).

## Scale and the production posture

Per verb call: a walk of a named caller now carries 50 held seam addresses on every call, not only on one that reaches a tool; probe E shows fifty more exact-path rights pieces change neither the count nor the text of a named walk's 13 statements on SQLite, since the ranges are bound as one parameter (EXECUTED; READ `rights.py:746-770`), so the per-call cost is a constant, if `held` is built as pieces of the call's rights (L1). Per file write: one `rungs_at` and one point read with a tool end. Per index visit: one empty row per linked tool path. Per batch: 10,000 edges ask one `rungs_at` of their distinct tool ends, chunked; the `held` set of an edge batch is at most the 50 shipped seams, whatever the batch's size. Per lock: an anchor is locked for the length of the storage's `mkedge` transaction, which the Cost now states; no read waits on it. Both engines: the hop's new predicate is unplanned on either; Postgres binds ranges by `unnest` (READ `dialects.py:567`), the same one-parameter shape probe E saw on SQLite, not run.

## Constitution and AGENTS.md checks

Primitives: Entry and the edge row; no sixth thing. No numpy, no designed scale cap. `assert` is not proposed as a check. Every test counts. No document name is proposed for a comment or docstring.

## Premortem

1. Built as decision 3 says, and a caller who reads a host's tool, and may link a skill to any file it reads, is refused a link from that skill to the tool; or the builder reads `VERB_RUNGS` and builds the file's rule against the text: H1.
2. Built, and every walk of a named caller on a root storage that keeps no grants, or on a third party's storage that serves `rungs_at` and not `held`, fails with a `TypeError` where it answered before: M1.
3. Built with `held` asked in Python after the hop, and an anchor of a shipped word never reaches Python on a closed root, because the hop's statement is joined to the caller's admitted entries in SQL and the anchor is not among them: L1.

## Findings, most severe first

**H1. Decision 3 holds a tool end to `contribute` in both positions, and calls that a file's rule; a file's target needs `list`.** ([Decision 3](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#making-and-removing-an-edge), [decision 6](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#making-and-removing-an-edge), [What the code does today](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#what-the-code-does-today)) The built row is `"mkedge": Needs("contribute", passing="list")`, and `passing` "judges a row the verb reads without changing — a copy's source, an edge's target, a walk's node" (READ `ops.py:346-352`, `:379`); `judge_mkedge` judges the source at `modify` and the target at `read` of the gate, and `judge_rmedge` the source alone (READ `judgements.py:250-283`). Run: Ann, holding `read` at `/pub` and `list` at `/lst`, linked `/docs/a.md` to a file of each, and was refused a link from `/pub/x.md` (EXECUTED, probe D). Decision 3 says "`mkedge` and `rmedge` need `contribute`, which is the row of `VERB_RUNGS` for both", and its reason "a caller below `contribute` at a file cannot link it, and a tool is held to the same rung"; decision 6 says `rmedge` needs `contribute` "at both ends"; "What the code does today" says "`mkedge` needs `contribute` at each end". Each is false of the tree, and the decision rests on it. Consequence if built: an edge at a tool behaves unlike one at a file, against the part's own problem statement ("an edge must behave at a tool as it does at a file"): a caller who may read `/bin/publish` cannot link a skill to it, while it may link the skill to any file it reads; the storage, judging the anchor as a target at `list`, would admit what the kernel refused, so the two judges differ by design; and a builder who reads `VERB_RUNGS` builds the other rule against the text. What closes it: decision 3's table split by the end's position, a tool end as a source at `contribute` and as a target at `passing` (`list`), as a file's, with decision 6 following `judge_rmedge` (the source at `contribute`, a target the caller cannot name answered as an absent edge), and the access-levels line of "What the docs must say" restated ("`contribute` at a tool's path lets a caller link from it; `list` lets it link to it"); or `contribute` at both positions kept, with the departure from a file's rule named under "Earlier decisions this reverses" and a reason that is not the file's rule. Recommended: the file's rule, since it is what the part's problem asks and what the storage already judges at the anchor. The text can answer it by taking the recommended side and listing the other under "Choices to confirm"; no ruling stands against either.

**M1. Which root storages are handed `held` is not decided, and every walk of a named caller carries it.** ([Decision 3a](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#making-and-removing-an-edge)) Decision 3a puts every shipped seam in `held` for a named caller's walk, so a named walk's `held` is never empty, yet the decision says "a call with no shipped end ... reaches a storage as today". The tree classifies a root storage three ways, `rungs_at`, `no_grants` and `unreadable_grants` (READ `views.py:114-122`), and the tests mount root storages that keep no grants (READ `tests/base/test_mount_authority.py`, `tests/mcp_servers/test_directory.py`); a root storage that does not take the keyword raises on it, and decision 7 already says such a storage "walks no tool", which a raise is not. Consequence if built: the builder chooses silently between passing `held` to every root storage (every named walk on a grantless or third-party root fails where it answered before) and some unnamed test. What closes it: decision 3a names the test, for instance "`held` is handed only to a root storage whose rights mode is `rungs_at`, and is part of that storage's seam contract; a root storage that keeps no grants admits every named caller and is handed nothing; one with unreadable grants refuses a tool end by decision 3's question before any edge reaches it", the "as today" sentence restated to "an edge call with no shipped end, and every call of a caller with no name, reaches a storage as today; every walk of a named caller carries the 50 shipped seams", and one test on a root storage that keeps no grants. The text can answer this.

**L1. Where `held` enters the storage's walk.** ([Decision 3a](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#making-and-removing-an-edge), [Not checked](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#not-checked)) The walk's rights are not asked per row: each hop is joined in SQL to the caller's admitted entries by `Visibility.narrow` and only then passed through `holds` (READ `traverse.py:327-346`, `rights.py:746-770`), so a held anchor that is not among the admitted entries never reaches Python. Fix text, in decision 3a: "The storage adds each held path to the call's rights as a piece at `contribute` at that exact path, so the write gate, the walk's pushdown and `holds` read it alike; fifty such pieces leave a named walk's statements unchanged in count (probe E of the second review)." And in `test_the_hop_statement_counts_are_unchanged`: "for a caller with no name, and for a named caller with the 50 shipped seams held."

**L2. Two citations remain of `c279eb26`.** ([Builds on](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#builds-on), [What the code does today](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md#what-the-code-does-today)) `vfs_edges` is at `rows.py:671-692` (READ), not `:650-665` or `:654-665`; `VERB_RUNGS` is at `ops.py:361` and its edge rows at `:379-380`, not `:360` and `:369-370`. Fix text: the four line numbers restated as these.

## Checked and found clean

- `shipped_seams()` is a cached constant of 50 seams beneath `/.vfs/bin`, `trav` among them (EXECUTED, probe F), so decision 3a's set is bounded by the shell's words and never by the catalogue or the batch.
- Fifty exact-path rights pieces leave a named walk's 13 statements unchanged in count and text on SQLite (EXECUTED, probe E).
- A grant at a host tool's seam address is read by the kernel and the storage alike, so decision 9's "the lower one" differs only while a posture change is in flight (the first review's probe B, not re-run).
- The session's label decision 5 unsets is the one the filing reads (READ `call_ids.py:116-118`, `base.py:6095-6103`).
- No statement grows without a budget with a 10,000-edge batch, and no read waits on a writer.
- Every choice carries a side taken; no open question is left in the text.

## Disposition

Answered by the author on 2026-12-17, in the part's section "Answers to the second review of 2026-12-17"; the answers are not reviewed again.

- H1: answered in the text by the recommended side. Decision 3's table is split by the end's position (a source at `contribute`, the target of `mkedge` at `list`), decision 6 follows `judge_rmedge`, choice 8 lists the other side, and the outcome, "What the code does today", "Builds on", the access-levels docs line, the plan's row for part 16 and two tests follow.
- M1: answered in the text. Decision 3a hands `held` only to a root storage whose rights mode is `rungs_at`; a root that keeps no grants is handed nothing, one with unreadable grants refuses a tool end by decision 3 and has every tool node of a walk removed; the "as today" sentence is restated; a test on a root that keeps no grants is added.
- L1: answered in the text. Decision 3a adds each held path to the call's rights as a piece at `contribute` at that exact path; the Cost cites probe E; the hop-count test runs with the 50 seams held.
- L2: answered in the text; the four line numbers are restated as of `54fdaa13`.

## Verdict

Not yet: H1, then M1. On `183f2e38`, SHA-256 beginning `3f4e2dfd3bce`.
