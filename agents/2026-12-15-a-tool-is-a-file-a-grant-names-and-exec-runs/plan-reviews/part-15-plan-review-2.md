# Spec review: `search` ranks a tool's manual beside a file, by its words and by its vectors (second round)

Reviewed: [part 15](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md), at commit `bb800015`, SHA-256 beginning `e603264f1bb3`, on 2026-12-17. The review was made by a reader that did not write the part or the first review. It is the second review of the part: [the first](part-15-plan-review.md) was answered in the part's section "Answers to the review of 2026-12-17", and each answer was checked here against the part and the tree of this lane, not taken as evidence. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at its lines 84, 160, 179, 229 and 247; [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md); [part 19](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md) at its decisions 8 and 22 and its line 163; the built tree in this lane at `src/vfs/base.py:3195-3275`, `:4648-4800`, `:4970-5100`, `:5939-6010` and `:6185-6200`, `src/vfs/rerank.py:1-60` and `:73-240`, `src/vfs/storage/ranking.py:80-160`, `src/vfs/catalogue.py:247-270`, `:360-410` and `:1059-1102`, `src/vfs/mcp_servers/fanout.py:95-160`. Not read: any summary of the part, any account of how it was written or answered, any expected verdict; none was offered. The procedure is the skill with the changes the brief of this phase gives: this file is written here and not under `context/reviews/`, its shape is that of [the second review of part 19](part-19-plan-review-2.md), and the skill's step 7 (a Mermaid diagram) is not applied, since the part template under `agents/` has no diagram. The time box was 45 minutes; it was reached with every section written. Not reached: the Postgres leg (the part adds no statement beyond part 3's `rungs_at`); the part's own probe, which ran at the earlier addresses; the docs app; a census of which existing tests change under decision 19a, beyond a count of call sites.

Probes, run through the lane's `vx` on Python 3.13, from scratch files under the build's `reports/P15/` (not in this tree). Probe C handed `order_law` of `src/vfs/rerank.py` one file row of a storage at a merged score of 0.3 and a head's two rows in the head's own order, a manual that shares no word with the query at 0.0 and then one that does at 0.8: `isotonic_nonincreasing([0.0, 0.8])` answered `[0.4, 0.4]`, and the order was the two manuals at 0.4 and then the file at 0.3. A count by `grep` found 26 calls of a file system's `search` with no `paths=` on their line across 27 test files, and the README's lines 119 to 122 state the sole-mount answer.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The answers to the first review, checked

- M1: confirmed. Decision 1 now names the search branches of `answer_bin_fanout` and `answer_mcp_fanout`, the heads planned as view roots for a search with no path or rooted at `/`, the split of the view's answer by head into `_rank_fanout`, and a depth rule that counts every answerer; each named function exists and does today what "What the code does today" says (READ `base.py:4648-4721`, `:5016`, `:6190-6198`, `fanout.py:154-156`). Buildable: `_rank_fanout` takes `branch_results` alone and `_route_fanout` appends the view's answer to `named`, so the split is a change to those two and to `_grep_dispatches`, which Scope names.
- M2: confirmed as a decision (19a), a cost row, a docstring line, a test and choice 7. Two claims of 19a do not hold as written; see M1 and L1 below.
- M3: confirmed. Decision 7 builds the index once a snapshot at its first search, never in `with_added`, with a counting test. One consequence for a named test is L2 below.
- M4: confirmed. Decision 14 counts one server across every caller's snapshot, and the test names two callers.
- L1: confirmed. "Builds on" names the built parts; decision 3 says 50; part 19's case is `test_a_shipped_words_manual_is_ranked_by_the_posture`, which matches `_ask_rungs` (READ `catalogue.py:1084-1102`).
- L2: confirmed (READ the test line).
- L3: confirmed in decision 6.
- L4: confirmed in decisions 9 and 10.
- L5: confirmed in decision 5, with `test_a_failed_rights_question_is_the_heads_failure`.
- L6: confirmed in decision 18.

## Decisions, one line each

1. Decision 1: ruled; holds, and now buildable on the built dispatch (READ). It does not say how the search's own filters reach a head (H1).
2. Decision 2: holds; a view root passes `_gate_entry` and `_admit` runs before `build` (READ `base.py:4706-4710`, `:4758-4761`).
3. Decision 3: holds; 50 shipped words (READ `catalogue.py:247-256`).
4. Decision 4: ruled; holds.
5. Decision 5: holds; matches `_ask_rungs` and `words_held` (READ).
6. Decision 6: holds with its named exception.
7. Decision 7: holds.
8. Decision 8: holds.
9. Decision 9: holds.
10. Decision 10: holds.
11. Decision 11: ruled; holds.
12. Decision 12: holds; the first search on every default file system starts an embedding of the 50 shipped manuals with the storage's embedder, which the cost does not name (L1).
13. Decision 13: holds.
14. Decision 14: holds.
15. Decision 15: holds; with decision 12 the first unscoped search sends no `embed_query` for the heads, which the test of 19a does not allow for (L1).
16. Decision 16: holds.
17. Decision 17: holds; a manual absent from the words leg scores 0 there, since `Convex.fuse` sums over the legs an entry is in (READ `ranking.py:146-153`), so a manual that shares no word can stand above one that does in the head's own order (M1).
18. Decision 18: holds.
19. Decision 19: does not hold as stated; the merge's isotonic repair lifts a head's row that shares no word when the head placed it above one that does (EXECUTED, probe C) (M1).
19a. Decision 19a: the same claim, "ordered after those rows", does not hold (M1); the filters a caller would use to keep the heads out are undecided (H1).
20. Decision 20: holds.
21. Decision 21: holds; `answer_mcp_fanout` opens nothing for a `search` (READ `fanout.py:104-110`).

## Acceptance criteria, countable as written

1. `tests/test_manual_search.py`, six tests: countable.
2. `test_a_search_with_no_path_ranks_a_tool_beside_a_file`, `test_which_roots_reach_a_head`, `test_a_tool_the_caller_cannot_read_changes_nothing`, `test_the_files_keep_their_storages_order`, `test_a_sole_head_answers_its_own_order_and_scores`: countable.
3. `test_an_unscoped_search_beside_the_shipped_words_is_a_merge`: countable only once the manuals hold vectors; as written the first search sends `embed_query` once (L1).
4. `test_a_shipped_words_manual_is_ranked_by_the_posture`, `test_a_failed_rights_question_is_the_heads_failure`: countable.
5. `test_a_tool_that_matches_by_meaning_alone_follows_the_rows_that_share_a_word`: countable, and false for a head whose own order puts the meaning-only manual first (M1).
6. The embedding tests, the keyword tests, `test_a_head_answers_no_search_the_root_would_not_be_asked`, `test_grep_and_glob_with_no_path_read_no_manual`: countable.
7. `test_a_search_of_ten_thousand_tools_asks_one_rights_question`: "one hop to the pool" contradicts decision 7 on a first search (L2).
8. `tests/mcp_servers/test_search.py`, four tests, and the line's test: countable.
9. No test names the filters at a head (H1).

## The tests and the scope

The scope is two landings, built in the lane as two commits, the registered tools and the shipped words first; each is green on its own. Dependencies: parts 3, 4, 11, 13 and 19, built in this lane; part 16, building at the same time and touching `base.py` and `catalogue.py`, named in Scope. Decision 19a changes the answer of every unscoped search on the default file system, so existing tests and the README that state a sole storage's answer change with it, and the part names none of them (L3).

## Scale and the production posture

Per verb call, about 15,000 searches a day: one `rungs_at` of `T` seams where a caller is asked (none for a named caller with only shipped words), counts in memory, one `cosine_topk` over `T` vectors, one more `embed_query`, the merge of at most `depth` more rows (READ the cost table; INFERRED). Per tool registration: nothing, by decision 7. Per process: 50 shipped manuals sent once to the tool embedder (L1). Per peer: 4,096 texts an hour a server, across every caller's snapshot. Per file write, index visit, batch and corpus: nothing. Per lock: none; a search reads its snapshot, so a read never waits on a writer. Both engines: no SQL beyond `rungs_at`, chunked by the storage's budget. Memory: named honestly with no cap.

## Constitution and AGENTS.md checks

Primitives: Namespace and Entry; no sixth thing. No numpy; the vector leg is the Rust `cosine_topk`, with its departure from "no client-side vector floor" named. No designed scale cap. Counts, never clocks; the wall is tested by a held provider.

## Premortem

1. Built as written, and on the default file system, whose storage embeds with the hashing provider, a search such as "sort the report" answers `/bin/sort` or a manual with no word of the query above a stored file that holds the words, because the head's fused order put a meaning-only manual first and the merge's isotonic repair lifted it: M1.
2. Built as written, and the builder invents how `ext`, `globs`, `globs_not` and `columns` apply to a tool, so `search "x" ext=(".md",)` answers manuals on one build and none on another, and a caller has no stated way to search files alone: H1.
3. Built as written, and two dozen existing tests that search with no path on one storage go red, and the builder rewrites their expectations in a way a code review reads as weakening: L3.

## Findings, most severe first

**H1. How a search's filters and its `columns` apply to a head is undecided.** ([Decision 1](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#who-answers), [The answer](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#the-answer)) `search` takes `globs`, `globs_not`, `ext`, `ext_not` and `columns` (READ `base.py:3195-3207`), and `_grep_dispatches` hands the view dispatch `filters` and `columns` (READ `base.py:5017-5032`); no decision, test or docs line says what they do to a manual. Consequence if built: the builder chooses whether `ext=(".md",)` keeps a tool, whether `globs_not=("/bin/**",)` removes the shipped words, whether filtered-out manuals count in `n_docs` and `df`, and what `columns` projects of a hit; and since decision 19a merges every unscoped search, the filters are the one lever a caller has to search files alone. Fix text, a decision 1a: "A search's `globs`, `globs_not`, `ext` and `ext_not` are judged at a tool's path as `grep` judges them at the head (parts 4 and 11): a tool's path has no extension, so any `ext` leaves every tool out and `ext_not` none, and a glob matches a tool's whole path. A tool the filters leave out is no document of the ranking, as decision 6 has a tool below `read`. `columns` projects a hit as it projects a storage's. So `globs_not=("/bin/**", "/mcp/**")` searches the files alone." A test: `test_a_search_s_filters_judge_a_tool_by_its_path`, with `ext=(".md",)` answering no tool and `globs_not=("/bin/**",)` answering no shipped manual and the storage's own order and scores. Answered by the text alone.

**M1. A manual that shares no word with the query is not always placed after the rows that do.** ([Decisions 17, 19 and 19a](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#the-answer); [the plan](../plan.md) line 229) `Convex.fuse` gives a manual absent from the words leg its vector share alone, and `min_max` puts the lowest word-sharing manual at 0 in the words leg, so the head's own order can put a meaning-only manual above a manual that shares a word (READ `ranking.py:94-102`, `:146-153`). The merge then repairs each answerer's list to be non-increasing in its own order: the two are pooled to their mean and both stand above a file whose merged score lies between (EXECUTED, probe C: `[0.0, 0.8]` repaired to `[0.4, 0.4]`, ranked above a file at 0.3). Consequence if built: decision 19's "placed after every row that shares a word" and 19a's "ordered after those rows" are false; with 50 shipped manuals and the hashing embedder on every default file system, a shipped manual with no word of the query can outrank a stored file that holds them; and `test_a_tool_that_matches_by_meaning_alone_follows_the_rows_that_share_a_word` passes only for the order it happens to build. Fix text, recommended, for decision 17's end: "Where the head's answer goes to a merge, its rows are ordered in two groups: the manuals that hold a term of the query, by fused score, and then the rest, by fused score; a sole head answers its fused order as it stands." Decision 19 and 19a then hold as written, plan line 229 stands, and the test builds a head whose fused order puts the meaning-only manual first. The other side keeps the fused order and restates 19, 19a and plan line 229 to say that a meaning-only manual the head places above a word-sharing one is lifted with it and may stand above files. Needs a ruling between the two; the first changes no ruled decision.

**L1. The shipped manuals are embedded at the first search of every process, and the test of 19a does not wait for it.** ([Decisions 12, 15 and 19a](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#the-vector-leg), [Cost](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#cost)) By decision 11 the tool embedder is the storage's own, and by decision 12 the first search that reaches a head starts the embedding of every readable manual with no vector, which on every file system is the 50 shipped manuals; by decision 15 no `embed_query` is sent for the heads until one holds a vector. Fix text, a cost row: "The shipped manuals | per process, at its first search that reaches `/bin` | 50 texts of at most 2,569 bytes, in batches of the provider, off every call; to a hosted provider where the storage's embedder is one." And the test: "after the embedding task has embedded the shipped manuals, a search with no path ... `embed_query` is sent twice". Answered by the text alone.

**L2. The test of 10,000 tools counts one hop, and decision 7 adds a second on a first search.** ([Decision 7](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#the-words-leg), [Tests](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#tests)) At 10,000 manuals the first search builds the index in one hop and scores in another. Fix text: "`test_a_search_of_ten_thousand_tools_asks_one_rights_question` ... one `rungs_at` of 10,000 paths, one posture read, and one hop to the pool for the scoring, after a first search that built the index in a hop of its own." Answered by the text alone.

**L3. The existing tests and pages that state a sole storage's unscoped answer are not named.** ([Decision 19a](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#the-answer), [What the docs must say](../part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md#what-the-docs-must-say)) 26 calls of a file system's `search` with no `paths=` stand in the tests (EXECUTED, a count), and the README says a search with nothing "fans out to every mount" and that a mount's own order and scores are the answer where one mount answers (READ `README.md:119-122`). Fix text, in Scope: "An existing test that asserts the rows or the scores of a search with no path on one storage is scoped by `globs_not=("/bin/**", "/mcp/**")` where it pins the storage's own answer, which keeps what it asserts, and is otherwise restated to the merged answer; the README's lines on `search` say that a search with no path also ranks the tools the caller may read." Answered by the text alone, once H1 is answered.

## Checked and found clean

- Every answer to the first review against the tree (above).
- Decision 21: a search opens no connection at any root (READ `fanout.py:104-110`), and the per-caller view is taken under `self._mcp.view(who)` in the built dispatch.
- Decision 5's cost row, "none for a named caller where `/bin` holds only shipped words": `_ask_rungs` asks no question when every seam is shipped (READ `catalogue.py:1092-1102`).
- `fanout_depth` and `FANOUT_CAP` as decision 1 and 19a use them (READ `rerank.py:44-53`).
- No open question, no placeholder; seven choices, one withdrawn, each with a side taken.
- The reference deployment: no multiplier but the verb call, the process start and the peer's walk is touched; nothing on the write, index or rebuild path.

## Disposition

Answered in the part's section "Answers to the second review of 2026-12-17"; the answers are not reviewed again.

- H1: answered by the text. New decision 1a: the filters judge a tool by its whole path as `grep` at a head does, before the rights question; a tool left out is no document; `columns` projects a tool's hit as a storage's; `globs_not=("/bin/**", "/mcp/**")` searches the files alone. The fix text's "the storage's own order and scores" is narrowed to its own order, since the storage is asked `fanout_depth(limit)` rows. Test `test_a_searchs_filters_judge_a_tool_by_its_path`; the docstring line.
- M1: ruled on the side recommended. The end of decision 17 orders a head's rows for a merge in two groups by whether the region text holds a query term; decision 19 gives the argument; decisions 19 and 19a and the plan's line 229 stand. The test builds the failing fused order. The other side is choice 8.
- L1: answered by the text. A cost row for the shipped manuals' vectors; the test of 19a counts one `embed_query` on the first search and two after the manuals are embedded.
- L2: answered by the text. The 10,000-tool test counts two hops on the first search and one on the second.
- L3: answered by the text. A paragraph of Scope on the existing tests and the README, and a line in "What the docs must say".

## Verdict

Not yet: H1 and M1. On `bb800015`, SHA-256 beginning `e603264f1bb3`.
