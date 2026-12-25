# Spec review: The word ranking is exact and counts only what the caller can read now

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 4](../part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md) whole, as an uncommitted draft over `0b0dbfda`, SHA-256 beginning `8dcee4176461`, with [the plan](../plan.md) whole, story E5 of [the roadmap](../../../context/standards/roadmap.md), the cost of [the source on the second round](../../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md), the saved outputs under [probes/part-4](../probes/part-4/), and the tree. The other two sources were read at their headings only. Six questions came with it, and no answer, summary or expected verdict. Five throwaway probes were run, one at a time. A random walk of writes, reverts, deletes, restores, copies, moves and passes looked for a chunk in two live segments and found none. The two tie tests of the spec were computed under its own arithmetic, and one of them holds nothing (M3). The corpus aggregate was planned on Postgres 16 for a caller who reads half a store, at one chunk a file and at ten (M2). The rank-only fusion was scored under stored maxima that only hidden text would move (M4). A file beneath `/tmp` was edited and refreshed (L1). The box was 45 minutes and every step was reached inside it.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **One live segment for each chunk: yes, in every state found.** A re-split deletes the chunk rows, inserts rows with new ids and clears `indexed_epoch`, so the entry is posted again under ids no segment holds (READ, `indexing.py:475-486`). An entry whose text came back keeps its stamp and is flipped, not posted (READ, `_delta_scans`). A copy with replace, an accepted body and a crossing of `/tmp` clear the stamp and the source hash, which forces a re-split (READ, `topology.py:1186-1193`, `acceptance.py:479-484`, `session_folders.py:127-135`). Over 6 stores and 70 random steps each, with up to 5 live segments, 6,230 chunk readings held none in two segments (EXECUTED). Decision 1 can therefore leave out no needed block. No test holds the fact it rests on (L2).
2. **The cost of the exact top: honest about the blocks, silent about three things.** The 3.2 times, the 4.5 MB and the 8 statements are right. The page does not multiply by the searches of a day, does not say what is held at once, and does not say that the scoring runs on the event loop. M1.
3. **The entry join on Postgres: the plan is not the one the cost describes.** At one chunk a file and half the store readable, Postgres joined the docs first and sought the entry once for each doc row. Before statistics it did so for every doc row of the segment, the hidden ones included. M2.
4. **`encoded` is false wherever text changed, but for one narrow state.** Writes, deletes, renderings, accepted bodies, copies with replace and session folders all clear it (READ, `writes.py:1370-1410`, `trash.py:884-889`, `render.py:390-393`, and the lines above). The exception is a row beneath `/tmp` that was indexed before the storage kept session folders. L1.
5. **1e-9 is enough.** The worst relative error found for a rest formed by subtraction was 2.4 parts in 10^13, over sets of up to 1,000 maxima that span eight orders of magnitude (EXECUTED). The scorer's own sums stay under the slack up to millions of slots (INFERRED). The reason the spec gives covers a sum and not a difference (L3), and the test named for the slack passes without it (M3).
6. **The name is right, and so is the word.** `search_vector_staleness` keeps the `<verb>_..._staleness` form of its two neighbours, and "index pass" is already the public word for a `rebuild` or a `refresh` (READ, `documentation/reference/glossary.md:32`). `rebuild` would be false, since a refresh embeds. The asymmetry, that `search_staleness` now means the word leg alone, is a cost of keeping a published key, and the docstring of decision 15 states it.

Also asked of every spec of this night. **Buildable without guessing:** yes; every name, signature and message is given. **Facts:** each `path:line` checked holds, but for the claims named in M2, M3 and M4. **Contradictions:** none with the plan; the narrowing to one segment and the value `pass` are named as departures. **Cost:** M1 and M2. **Tests:** each counts, none reads a clock, and one does not hold what it is named for (M3).

## Decisions, one line each

- 1, every other slot of the segment: holds. A chunk's score is at most its round-one score plus the maxima of its segment's overflowing slots, and theta only rises (INFERRED; the spec's outputs agree on every corpus).
- 2, the `segments` argument: holds. The one test that wraps `select_blocks` takes keyword arguments, so it does not break (READ, `tests/storage/database/test_search.py:595`).
- 3, a total less the slot's own: holds; L3 for its rounding.
- 4, the slack: holds for the scorer (EXECUTED: the four-word tie answers 3 and 19 without it, 3 and 10 with it); M3 for its test in block selection.
- 5, no tighter bound: holds.
- 6, no stored row: holds.
- 7 and 8, the grouping and the unchanged oracle: hold.
- 9, three joins on `encoded`: holds; L1 for one state.
- 10, the entry between the visible set and the docs: the answer holds, the stated cost does not on Postgres (M2).
- 11, waiting files by the overlay: holds (READ, `search.py:1028-1033`).
- 12, the lift of 4 at a mean of 0: holds; the fix of M4 makes it unnecessary.
- 13, statistics of the visible set: the ruling holds; its last sentence is false under a rank-only fusion (M4).
- 14, the whole caller as built: holds.
- 15, the second key: holds.

## Acceptance criteria, countable as written

- The kernel tests: countable. `select_blocks_keeps_a_block_that_ties_theta` holds nothing of the slack (M3). The rewritten `select_blocks_answers_in_input_order` gives `[[0], [0], []]` as stated (INFERRED by hand).
- `TestSelectBlocks` and the parity test: countable.
- `TestRounds` in `test_lexical.py`: countable; the nine differing answers on `dev` are in the saved output.
- The partial-caller tests, the window test and the plan test: countable. The plan test reads SQLite alone (M2).
- The trait tests: countable.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) asks for none, so this is a note.
- The scope: one pull request, green at its end.
- Dependencies: none unbuilt. Parts 5 and 7 wait on this one, and neither is written yet.

## Scale and the production posture

- Round two: the statements are chunked by `membership_budget // 3`. The rows they return grow with the words' postings in the whole store, which the page names. What is held and where it is scored is M1.
- `_visible_corpus`: one statement for each slice of the live set. The rows it visits are M2.
- `chunk_ids_for` and `_visible_chunks`: chunked as today, one boolean more.
- `select_blocks` and `score`: in memory, linear in what they are given.
- No lock, and no read waits on a writer. No scale cap is declared. A 10,000-file batch is not touched.

## Constitution and AGENTS.md checks

- Primitives: Entry, Candidate and Mount are composed. No sixth is added.
- The kernel stays in `crates/vfs-core` with its oracle. No numpy, no Python fallback, no clock in a test, no document named in a comment.

## Premortem

1. Three common words are searched on the reference store. Round two pulls hundreds of thousands of blocks and scores them on the event loop, and every other caller of the process waits. M1.
2. A caller who reads half the store pays an entry seek for each chunk and not for each file. M2.
3. A later edit drops the slack from `competing_blocks`, every test stays green, and ties are lost again. M3.

## Findings, most severe first

1. **M1. Round two on common words is not costed at the reference deployment, and nothing stops it** (Cost; Left as it is, "The wall inside the word leg"). The table gives blocks a search and no figure for what is held or where it runs. Three words in one chunk of ten each hold about 234,000 blocks, 135 MB and 30,000,000 postings, by the page's own arithmetic, and the scorer keeps one map entry for each chunk that holds any of them (INFERRED). `chunk_ranking` calls `score_blocks` twice on the event loop, not on the offload pool (READ, `lexical.py:312`, `:325`), and `search_rows` hands it no deadline. This part multiplies that by up to 3.2. Consequence if built: one such search holds the loop, and so every caller of the process, with no wall to end it. Closes with: a decision that bounds it, in these words. "### 16. Round two reads the call's wall, and scores off the loop. `chunk_ranking` takes `executor` and `deadline` and answers `(ranking, completed)`. It reads the deadline before each statement of round two. When it has passed, no more is fetched, what is held is scored, and `completed` is false, for which `search_rows` calls `_record_wall`. Both calls of `score_blocks` go through `call_offloaded`. An answer without the wall's record is the true top." With it: the bullet on the wall leaves "Left as it is"; "No signature they call changes" becomes "`chunk_ranking` gains `executor` and `deadline` and answers a pair"; the Cost section gains "Three words in one chunk of ten each are about 234,000 blocks and 135 MB held at once. At 15,000 searches a day the total rides on how many hold only common words, which is not measured."; and Tests gain `TestRounds::test_a_wall_inside_round_two_keeps_what_was_read_and_says_so`, which sets `HEAD_BLOCKS` to 1 and a small membership budget, expires the deadline after the first statement of round two, and counts one such statement, an answer, and the wall's record.
2. **M2. On Postgres the entry may be sought once for each doc row, not once for each file** (decision 10; Cost, the fifth row and "The entry seek"). The page states "one a visible entry" and 5,000,000 more seeks for a caller of half the store. Over 8,000 files of one chunk, 4,000 readable, Postgres 16 joined the docs to the visible set and then sought the entry for each of the 4,000 doc rows, and the page buffers read went from 33,345 to 61,345. Before `ANALYZE` it sought the entry for all 8,000 doc rows of the segment, and they went from 1,866 to 57,866 (EXECUTED). The spec's own plan has the same order, which one chunk a file hides. At ten chunks a file that order is 50,000,000 seeks. Over 800 files of ten chunks the planner put the entry first, so the order is the planner's to choose (EXECUTED). Closes with: a shape that fixes the order, and a test of it. Fix text for decision 10: "Where the profile's range source is `unnest`, the visible set joined to the entry, with the term on `encoded`, is a subquery fenced by `OFFSET 0`, as `ranges.py` fences its own, and the docs are joined to its `entry_id`. The entry is then judged before any doc row is met, once for each visible file. SQLite keeps the written order." Run over the 800 files, the fenced shape gave the same count, joined the entry before the docs, and read 3,235 buffers where the drafted one read 4,420 (EXECUTED). Test: `test_the_visible_corpus_judges_each_entry_once_on_postgres`, over files of several chunks, reads the plan before and after `ANALYZE` and finds the entry joined to the visible set beneath the join with the docs.
3. **M3. The test named for the slack passes without the slack** (Tests, `select_blocks_keeps_a_block_that_ties_theta`; decision 4). The page says "Without the slack none is". Under decision 3's own arithmetic, a total in input order less the slot's maximum, all three blocks are named with no slack at all (EXECUTED). None is named only where `rest` is a sum over the others, which decision 3 replaced. Consequence if built: nothing holds the slack in block selection. Closes with: another fixture. Fix text: "three summaries of one block at id 1, maxima 8.11, 5.36 and 1.53 in that order, theta `(8.11 + 1.53) + 5.36`: every block is named. Without the slack none is." This one was run under decision 3's arithmetic both ways and does what it says (EXECUTED).
4. **M4. Hidden text can move a rank under the rank-only fusion** (decision 13, "No answer shows it"). `RRF` is public and ranks a leg by its unrounded scores (READ, `src/vfs/storage/ranking.py`, `RRF.fuse`), and `_fuse` hands it those. The scorer adds words in the order of their bounds, and a partial caller's bounds are rescaled from maxima that hidden postings set. Of 3,000 made-up queries of four words over 8 visible chunks, 44 gave other fused scores, at 9 places, when only the maxima moved (EXECUTED, at the kernel and the fusion, not through a mount). The regions of one file are ordered by unrounded scores too (READ, `search.py:1090`). The leak is on `dev` today and is a swap of tied rows, but this part promises that it does not exist. Closes with: the dependence removed at its source. Fix text, in place of decision 12 and of the last two sentences of decision 13: "In `visible_lexicon` every block of a word is bounded by `term_idf * (BM25_K1 + 1.0)`, which no weight reaches under any length or mean. The order in which words are added then depends on visible counts alone, so a score is the same to the last bit whatever is hidden. The cost is that the scorer's cut skips fewer blocks, which saves only the decoding of blocks already fetched. The lift and its case for a mean of 0 go." `test_a_bound_over_a_base_of_no_words_is_never_below_the_truth` stays as written. The leak test gains: "It runs once with the default fusion and once with `Ranker(fusion=RRF())`", and `test_a_hidden_posting_moves_no_bound` asserts that the bounds of the partial caller's lexicon are equal with a hidden file of thirty copies of one word and without it, which fails on `dev`.
5. **L1. One state is `encoded` over superseded text** (decision 9). A pass of a storage that keeps session folders stamps a pending row beneath `/tmp` as `encoded` and not `indexable`, without a re-split (READ, `indexing.py:465-472`). A file there that was indexed before the storage became a root, then edited and refreshed, was `encoded` with a doc row and a chunk of its old text (EXECUTED). No search returns it, and it is counted until a rebuild. Fix text, after the three bullets of decision 9: "The term is `encoded` and `indexable` together. A pass stamps a row beneath `/tmp` as `encoded` though no segment holds its text, and such a row is never `indexable`; every row a publish covers is both."
6. **L2. The fact that decision 1 rests on has no test** (Tests). Fix text: "`TestRounds::test_a_chunks_postings_lie_in_one_live_segment`: files are written, rewritten, put back to an earlier text, deleted, restored and copied over, with a `refresh` after each step. No chunk id is in the postings of two live segments. It guards what holds today."
7. **L3. The reason for 1e-9 covers a sum and not a difference** (decision 4). Fix text, after "so the slack covers any query": "A rest formed by subtraction is wrong by at most about n parts in 10^16 of the segment's total. It matters only where the slot's own maximum is most of that total, and there theta is not far below the total, so the error stays under the slack."

## Checked and found clean

- The two examples of the problem: the kernel's `[[0], []]` and the four-word tie are as stated (READ, the saved outputs; EXECUTED for the tie, in a Python copy of the scorer's loop).
- `df` cannot pass `n_docs`: both joins take the same term and run in one snapshot.
- A posted entry whose flag did not land keeps the new doc rows and is not `encoded`, so it is counted by the overlay alone.
- A failed or rival build is not in the live set, since a delta is live only once it is published (READ, `is_live`).
- The unchanged callers of `select_blocks`, `tests/ranking/driver.py` and `tests/support/lexical_fidelity.py`, read one segment.
- Default answers are rounded before they are ordered, and ties fall to the path (READ, `search.py:1094-1097`), so decision 13 holds for the default fusion's files, scores and records.
- The key `search_vector_staleness` is absent without an embedder, by the rule that already makes `search_signals` say `lexical`.
- Note: the four choices to confirm each take the additive side or the one that is cheaper to reverse.
- Note: nothing was compiled, and nothing was run on another major version of Postgres than 16.

## Disposition

2026-12-25, after round 1. Every finding was checked first, by reading or by a probe, and all seven were right. The new probes are in [probes/part-4/after-review](../probes/part-4/after-review/).

- **M1**: taken in the new decision 16, the Cost section, "Left as it is", "Builds on" and Tests. Round two reads the wall before each statement, `chunk_ranking` takes `executor` and `deadline` and answers a pair, and `search_rows` writes the wall's record. With it one statement of round two ran and not three, with five files and one record. Three departures from the fix text. The sorting and `select_blocks` go into the first hop with the scoring, because they are linear in the same chunks. The scoring of a partial caller's lexicon hops too, because decision 12 makes it decode more. The test of the wall is in `TestRounds` of `test_search.py`, where the record can be seen. The cost also states the scorer's map, about 570 MB, which is larger than the blocks, and names scoring by ranges of ids as the direction. The wall bounds the time of the fetch and not that memory.
- **M2**: taken in decision 10, the Cost section and Tests. The visible set joined to the entry is fenced by `OFFSET 0` on Postgres. Over three stores, before and after `ANALYZE`, the plain joins judged the entry above the docs in five of six plans and the fenced shape in none. One departure: the shape is a private function, `_docs_of_visible`, with a test that compiles it for both engines, so that it is covered with no server.
- **M3**: taken in Tests with the fixture given. It was run under the arithmetic of decision 3 both ways: no block is named without the slack, and all three with it.
- **M4**: taken in decision 12, whose text is replaced, in decision 13, in "What the code does today" and in Tests. The bound is `idf * (k1 + 1)`. Of 3,000 made-up queries 15 moved on `dev` and none with it, and a hidden file moved the bounds on a mount on `dev` and not with it, on SQLite and Postgres. The leak test runs under `RRF` too, and `test_a_hidden_posting_moves_no_bound` is added.
- **L1**: taken in decision 9 as written. The state was reproduced on SQLite and Postgres. A test is added, `test_text_indexed_before_tmp_was_kept_out_is_not_counted`.
- **L2**: taken in Tests as written. The steps named were run on SQLite and Postgres and found no chunk in two live segments.
- **L3**: taken in decision 4 as written. The sentence on the rescaled bounds goes, since decision 12 no longer rescales them.

Found while answering, and added: the seam's `PROTOCOL_VERSION` and `EXPECTED_PROTOCOL` go up with the new argument of `select_blocks` (decision 2), and `test_concatenated_segments_rank_as_the_oracle_does` must pass the two new arguments (Tests).

## Round 2

Dated 2026-12-25, the last round. A fresh reader that did not write the spec read the amended text whole from the working tree, SHA-256 beginning `8b0244d5bb9b`, against round 1, its Disposition, the saved outputs in [after-review](../probes/part-4/after-review/) and the tree at `0b0dbfda`. Four things were run. The tie fixture of M3 was computed under decision 3's arithmetic. The probes of the wall and of the plans on Postgres 16 were run again. `test_fresh.py` and `TestBudgets` were run with decisions 9, 10, 12 and 16 patched in memory, on SQLite: 116 passed. A throwaway probe counted the turns the event loop gets while round one's chunks are sorted on a worker (L4). The Rust rules were not compiled. The box was 45 minutes and every step was reached inside it. The labels are those of the first paragraph.

**The round-1 findings.**

- **M1: closed.** The probe gave the saved answer again: one statement of round two and not three, five files, one wall record, and every scoring on the pool (EXECUTED). The figures hold: 234,375 blocks, 22 statements at 10,889 blocks each, 27,100,000 chunks that hold one of the three words, a map of 33,554,432 places at 17 bytes, and 434 MB for the list (INFERRED, recomputed). One sentence of the new decision is false, L4.
- **M2: closed.** Run again, the fenced shape had one join above the docs in all six plans, and the plain joins had two in five of six (EXECUTED). The pages read differ a little from the table and keep its order. "Not checked" says that the access path at 10,000,000 files is unknown.
- **M3: closed.** Without the slack no block is named, and with it all three are (EXECUTED).
- **M4: closed.** No weight reaches `idf * (k1 + 1)`, since `norm` is at least a quarter of `k1` (READ, `lexical.rs:577-580`). With that bound the order of the words, the cut and theta rest on visible counts and visible chunks alone. A chunk that the cut leaves out is under theta, so which chunks share a block with hidden ones moves nothing in the top k (INFERRED).
- **L1: closed.** Both scans that feed a publish ask for `indexable`, so the added term leaves out no covered file (READ, `indexing.py:557`, `:1070`).
- **L2 and L3: closed.** The test and the sentence are in the text.

**The departures, judged.**

- **The sorting and `select_blocks` in the first hop: sound.** They are linear in the same chunks, and the hop is one.
- **The scoring of a partial caller in a hop: sound.** The count of blocks is known only after the reads, and the hop costs little beside them.
- **The test of the wall in `test_search.py`: sound.** The record is made in `search_rows`, so it can only be seen there.
- **`_docs_of_visible` as a private function: sound.** It lets one test hold both spellings with no server.
- **A wall inside round two answers what was read: sound.** It is how the verb's other stages behave, and the record says so.
- **The protocol number: sound.** Part 8 also takes "the next free number", so the two parts can land in either order (READ, part 8, Scope).

**The questions put to this round.**

1. **One live segment for each chunk: yes**, in every state reached by round 1's walk and by the saved probe on both engines. The test of L2 now guards it.
2. **The cost of common words: honest.** The blocks, the bytes, the statements, the scorer's map and the unmeasured share of such searches are all stated. The wall is now read between the statements, and the text says that it does not bound the memory.
3. **The entry join on Postgres: the order is settled and the access path is not.** The fence holds the entry to one judgement a visible file. The text claims no more than that.
4. **`encoded` over superseded text: only beneath `/tmp`**, which the term on `indexable` now covers.
5. **1e-9 is enough** for a rest formed by subtraction. The rescaled bounds it was also asked about are gone.
6. **`search_vector_staleness` and `pass` are right**, for the reasons of round 1.

**L4 (new, Low, made by the amendment). The sort of round one's chunks does not give the lock up in turns** ([decision 16](../part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md#16-round-two-reads-the-calls-wall-and-every-scoring-runs-off-the-loop), last paragraph). The text says that the sorting "holds the lock in turns, which bounds a stall at the interpreter's switch interval". That is true of a Python loop. `sorted` over integers is one call into C and keeps the lock to its end, and so do `dict(scored)` and the making of the scorer's answer list. Over 294,912 ids, sorted on a worker three times, the loop had 0, 1,353 and 1,802 turns, where a Python loop of like length on the same worker left it 17,114 to 21,392 (EXECUTED, on a loaded machine). The hop is still right, and it is better than today, when the same work ran on the loop with the scoring. Consequence if built: a reader of the text expects a stall of 5 ms where one search over many segments can cause a longer one. Fix text, in place of the paragraph's second sentence:

> The building of the round-one map, its sort and the scorer's answer list are single calls that hold the lock to their end, so each stalls the loop for its own length and not for the switch interval. They are linear, or nearly so, in round one's chunks, which are at most 1,024 for each word in each live segment: 294,912 for three words over 96 segments. The known direction is to answer theta and the sorted chunks from the kernel in one call, which holds no lock while it sorts.

**Notes.** The first outcome says that a search "ends at its wall", and decision 16 gives the exact form: at most one statement and one scoring past it. Part 8 also adds a line to the list of stages in `offload.py`; the second to land merges the first.

Not reached: nothing was run at the reference scale or on another major version of Postgres than 16.

Disposition of round 2, on 2026-12-25: **L4** is taken in decision 16 with the fix text as written. The claim was checked first by a new probe, [what a worker holds while it sorts](../probes/part-4/after-review/what_a_worker_holds_while_it_sorts_output.md): the turns of the event loop grow with the length of a Python loop on the worker and not with that of `dict` or `sorted`. One thing is added to the fix text, found while it was checked: the kernel reads its blocks and the packed `candidates` under the lock too, so decision 16 states that and its size. The third outcome, the cost, "Left as it is", "What the docs must say" and "Not checked" follow. Both notes are taken: the third outcome gives the exact form of the wall, and Scope says that the second of parts 4 and 8 to land merges the list in `offload.py`. M1 to M4 and L1 to L3 stand closed; no third round is held.

## Verdict

Not yet: M1, M2, M3 and M4. On the draft `8dcee4176461` over `0b0dbfda`.

2026-12-25, round 2, re-read on the amended draft `8b0244d5bb9b` over `0b0dbfda`: Fit to build. M1 to M4 and L1 to L3 are closed, and L4 is a write-in that carries its text.
