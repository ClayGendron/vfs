# The word ranking is exact and counts only what the caller can read now

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`, and reviewed twice on 2026-12-25; every finding of [the review](reviews/part-4-spec-review.md) is answered in the text. Nothing is built. It is part 4 of [the plan](plan.md) for the first half of spec 9 of the [ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it serves story E5 of [the roadmap](../../context/standards/roadmap.md). It is converted from three drafts: [the second round fetches every block its top can need](../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md), [the scorer visits each block once](../2026-12-23-the-scorer-visits-each-block-once/spec.md) and [a partial caller's search counts only the text an entry holds now](../2026-12-23-a-partial-callers-search-counts-only-the-text-an-entry-holds-now/spec.md), and from E5 itself. It rests on code that is on `dev` and waits on no other part.

## The outcome wanted

- **A caller who searches common words** gets the ten best files by words, and not ten that a skipped block let through. Today three common words can answer a wrong first file.
- **A caller who may read part of a mount** is ranked by the words its files hold at the time of the call. A rewritten or deleted text changes no count and no score. Neither does a file the caller may not read, under any fusion.
- **Every other caller of the process** goes on being served while the kernel scores a search of common words. The second round of a search stops reading at its wall, so it passes the wall by at most one statement and one scoring.
- **A caller who searches a folder just after many files in it were rewritten** still finds the file that holds the word. Today old text can fill the window and the answer is empty.
- **A host that reads `traits()`** learns that new words are found at once and new vectors at the next index pass.

## Builds on

- The two rounds of the word leg, built on `dev`: `chunk_ranking` (`src/vfs/storage/backends/database/lexical.py:270`) and the kernel's `select_blocks` (`crates/vfs-core/src/lexical.rs:552`).
- The scorer, built on `dev`: `score` (`crates/vfs-core/src/lexical.rs:1006`).
- The visible lexicon, built on `dev`: `visible_lexicon` (`lexical.py:400`), `_visible_corpus` (`:564`) and `_visible_chunks` (`:630`).
- The rule of the `encoded` flag, built on `dev`: a write of text and a delete both clear it, and only the publish of a pass sets it on a file (READ, `src/vfs/storage/backends/database/indexing.py:32-42`).
- The offload pool and the wall, built on `dev`: `call_offloaded` (`src/vfs/offload.py:232`), a hop to a thread of the process's one pool, and `Deadline.expired` (`src/vfs/deadline.py`).
- [Part 10 of the other half's plan](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-10-a-tree-costs-what-it-returns-whatever-was-deleted-and-however-deep.md), specified and not built, gives the visible set a keyword `side`, and has `_visible_corpus` pass `"both"`, which is today's set. Neither part waits on the other, and this part leaves the side as it is. A deleted file leaves a partial caller's counts by the term on `encoded`, which this part puts into `_visible_corpus` and `_visible_chunks` together, so the two never count different sets.
- No sibling part. Parts 5 and 7 wait on this one. Part 5 sets its quality number after the scores have moved. Part 7 calls `chunk_ranking` at greater depths. That function gains `executor` and `deadline` and answers a pair (decision 16). [Part 6](part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md) turns round the join of `chunk_ids_for`, so that it is driven from the entries, and decision 9 here adds a term to the same function. Whichever lands second keeps both changes.

## Terms

- **Posting**: one record that a chunk holds a word, with how often and how long the chunk is.
- **Block**: up to 128 postings of one word, stored as one row. The word's summary row holds the greatest weight in each block, its **maximum**.
- **Segment**: the index rows one pass wrote. The live set is the last rebuild's segment, the **base**, and the refreshes published on it, the **deltas**. A chunk's postings are in one segment.
- **Slot**: one word in one segment. The scorer treats each slot as a word of its own.
- **Head**: a slot's first 8 blocks (`HEAD_BLOCKS`, `lexical.py:94`). A slot with more **overflows**. Its other blocks are its **later blocks**.
- **Round one** fetches every head and scores it. **Round two** fetches the later blocks that `select_blocks` names and scores again.
- **Theta**: the k-th best score so far, or 0.0 while fewer than k chunks are scored.
- **Wall**: the time limit of one search, 10 seconds by default (`WALL_TIME_BUDGET`). A search that reaches it answers what it has, with one `truncated` record.
- **Superseded text**: text that index rows still describe and that its file no longer holds, because the file was rewritten or deleted.

## What the code does today

The probes are in [probes/part-4](probes/part-4/), each with its output beside it. Those run to answer the review are in [after-review](probes/part-4/after-review/).

**Round two leaves out blocks.**

- `select_blocks` takes the overflowing slots by falling maximum. Each block is judged with only the slots after its own counted as still to come (READ, `lexical.rs:558-567`). The oracle has the same rule (READ, `tests/support/oracles/lexical.py:339`), so the parity test cannot see the fault.
- Two slots have one later block each, with maxima 3.0 and 1.0, and theta is 3.5. The kernel answers `[[0], []]`. A chunk in both can score 4.0 (EXECUTED, [output](probes/part-4/round_two_against_every_block_output.md)).
- On a mount of 5,500 files in two segments, 20 of 40 three-word queries answered another top ten than a scoring of every block, and 27 of 40 another top thousand. SQLite and Postgres 16 gave the same numbers (EXECUTED, [output](probes/part-4/a_mounts_top_against_every_block_output.md)).
- The source measured 8,000 files in one segment: of 100 queries of three common words, 34 had another top ten and 18 another first chunk. That run was not repeated here.

**A tie at the cut can be lost.** Two sums of the same weights, added in different orders, can differ in the last bit. The scorer compares such sums with theta (READ, `lexical.rs:1032-1034`). Over 200,000 random sets of small blocks with many ties, it answered another chunk at a tie 8 times (EXECUTED, [output](probes/part-4/where_the_scorers_cut_loses_a_tie_output.md)).

**The scorer reads every block header once for each slot.** `blocks.iter().filter(|b| b.term == term)` runs inside the loop over terms (READ, `lexical.rs:1029`).

**A partial caller counts superseded text.**

- The joins in `_visible_corpus` and `_visible_chunks` have no term on `encoded` (READ, `lexical.py:581-605`, `:640-648`).
- A caller reads three files. One is rewritten and one is deleted, and both held `falcon`. The caller's search exports `n_docs` 3 and `df` 2 for `falcon`, though only one of the three files still holds its indexed text and none holds the word. SQLite, the generic floor and Postgres agree (EXECUTED, [output](probes/part-4/what_a_partial_caller_counts_today_output.md)).
- A refresh cures the rewrite and not the delete. After it `df` is still 1, because `publish_delta` removes the old rows of the entries it posts and of no others (READ, `indexing.py:750-753`). A deleted text is counted until the next rebuild.
- It is a miscount and not a leak of a live file's past. A caller granted `read` after the rewrite reads version 1 of the file (EXECUTED, same output).

**A window fills with superseded text.** `chunk_ids_for` turns a small scope into the chunks to score, with no term on `encoded` (READ, `lexical.py:373`). The rows are dropped later, when their entries are read (READ, `search.py:670`). With a window of 3 and six rewritten files that had held the word, a scoped search answered no file, while a seventh held the word (EXECUTED, the mount output above). The shipped window is 1,000 chunks.

**A bound can be under the truth.** `visible_lexicon` says that a rescaled bound is never below the true one. A refresh is admitted on a base whose one file holds no word, so the base's mean length is 0. The greatest bound was then 0.470 and the greatest true weight 0.787 (EXECUTED, the partial-caller output).

**Hidden text can move a rank under the rank-only fusion, and nothing else.** With 40 hidden files that hold the query's words, or with none, a partial caller's counts and rounded scores are identical on SQLite, the floor and Postgres (EXECUTED, same output). One test holds this for a few files (READ, `tests/storage/database/test_search.py:2093`), on SQLite alone. The last bit of a score is another matter. The scorer adds words in the order of their bounds, and a partial caller's bounds are rescaled from stored maxima, which hidden postings set. `RRF`, a public fusion, ranks the unrounded scores (READ, `src/vfs/storage/ranking.py:203-211`). Of 3,000 made-up queries, 15 gave other fused scores when only the maxima moved (EXECUTED at the kernel and the fusion, [output](probes/part-4/after-review/what_hidden_text_moves_under_a_rank_only_fusion_output.md)).

**Round two reads no wall, and scoring holds the event loop.** The clock was moved past the wall in the first of three statements of round two, and all three ran. Every scoring ran on the main thread, for a whole caller and a partial one (EXECUTED, [output](probes/part-4/after-review/what_a_wall_inside_round_two_keeps_output.md)). The kernel releases the interpreter's lock, but the coroutine that called it still waits (READ, `crates/vfs-core/src/python.rs:808`), so no other caller of that loop is served.

**The staleness trait names one leg.** `search_staleness` is `overlay` whatever the mount has (READ, `src/vfs/storage/backends/database/drivers.py:402`). A vector is made by the embed step of a pass (READ, `maintenance.py:831`), so the word is false for the vector leg.

## The problem

A ranked answer is wrong and nothing says so. The condition is two overflowing words in one query. At 100,000,000 chunks a word needs only 1,025 postings to overflow, so most queries of several words meet it. The count of superseded text grows with every write until a pass, and for deletes until the daily rebuild: 5,000 deletes a day at the reference deployment.

## Decisions

### The top is the true top

### 1. A block competes with every other overflowing word of its segment counted as still to come

`rest` for a slot is the sum of the maxima of the other overflowing slots of the same segment. A block is fetched when its maximum plus `rest` reaches theta, or when the best round-one chunk in its id range would reach theta with that lift.

A chunk that round one did not see can take a later block from each overflowing word, so each is counted. A slot that does not overflow is whole after round one and adds nothing. A slot of another segment adds nothing either, because a chunk's postings are in one segment.

The segment matters. The source counts every other slot. Over eight segments, with one rare and two or three common words at k = 10, that names all 6,097 later blocks. Counting within the segment names 2,807, which is fewer than the 3,779 of the shipped rule, and it was right on all 50 queries where the shipped rule was wrong on 7 (EXECUTED, [output](probes/part-4/what_a_tighter_or_looser_bound_fetches_output.md)). A day of refreshes each 15 minutes leaves up to 96 segments. This narrows the source's decision 1 and keeps its reason.

### 2. `select_blocks` takes the segment of each summary

- Rust: `select_blocks(summaries, candidates, scores, theta, segments: Option<&[i64]>)`. `None` means one segment.
- The binding in `crates/vfs-core/src/python.rs` takes `segments=None` as an optional list of integers. A list of another length than `summaries` is a `ValueError`: "one segment is required for each summary".
- Python: `select_blocks(summaries, candidates, scores, theta, *, segments: Sequence[int] | None = None)` in `src/vfs/models/lexical.py`, and the same in `src/vfs/_native.pyi`.
- `chunk_ranking` passes `segments=[epoch for epoch, _term in overflowing]`, from the helper of decision 16.
- `PROTOCOL_VERSION` in `python.rs` and `EXPECTED_PROTOCOL` in `src/vfs/native.py` go from 28 to 29, since the seam's shape changes (READ, `python.rs:43-45`). If a landing before this one has raised them, the next number is taken.

One call a query stays one call, so the round-one chunks cross the seam once. The default keeps `tests/ranking/driver.py` and `tests/support/lexical_fidelity.py`, which read one segment, as they are.

### 3. `rest` is the segment's total less the slot's own maximum

The kernel sums each segment's maxima once, in input order from 0.0, and subtracts. That is one pass, where a sum over the others would be a square of the slots. The order of the slots no longer changes an answer, so the sort is removed. The oracle uses the same arithmetic in the same order, so the parity test compares equal values.

### 4. Both cuts leave a slack of one part in a billion under theta

A constant `SCORE_SLACK: f64 = 1e-9` stands beside `BM25_B` in `lexical.rs`. `competing_blocks` and `score` compare with `theta * (1.0 - SCORE_SLACK)` in place of `theta`, in all four comparisons.

Without it the rule of decision 1 still loses ties. One text stored many times over two segments gave the wrong chunks at the k-th place in 4 of 60 cases, and with the slack in none (EXECUTED, the bounds output). A sum of n positive numbers is wrong by at most about n parts in 10^16, so the slack covers any query. A rest formed by subtraction is wrong by at most about n parts in 10^16 of the segment's total. It matters only where the slot's own maximum is most of that total, and there theta is not far below the total, so the error stays under the slack. It can only fetch or score more, never less. Scores are not changed by it.

The oracle's `competing_blocks` takes the same constant. The oracle's scorer has no cut and stays as it is.

### 5. No tighter bound is built

A bound that counts, for each other word, only the blocks that share the id range named 5,356 blocks where decision 1 named 5,517, and 2,741 where it named 2,807 (EXECUTED, the bounds output). It adds a second kind of bound for 2 to 3 blocks in a hundred. Leaving it out can be reversed at any time, since no stored row is concerned.

### 6. No stored row changes

Each summary already holds every block's maximum. `INDEX_FORMAT_VERSION`, `SCHEMA_FORMAT_VERSION` and the options hash stay. No store is rebuilt for this part.

### Each block is visited once

### 7. The scorer's loop reads blocks through a grouping, and cannot reach the whole slice

A private type `ByTerm` in `lexical.rs` is built once in `score`. Its first pass over the slice counts the blocks of each term and takes each term's greatest bound. Its second fills one vector of block positions, in the given order within a term. `ByTerm::of(term)` yields the blocks of that term. It uses no hash map, because term numbers run from 0 to `idfs.len()`.

The order of blocks within a term is unchanged, so every sum is formed in the same order and every score is the same to the last bit. A block that the cut skips is still visited once.

### 8. The oracle's scorer is unchanged

It pins results, and the results of decision 7 do not change.

### Only the text a file holds now is counted

### 9. Three joins admit a doc row only where its entry is `encoded` and `indexable`

- `_visible_corpus`: the term goes into the join of decision 10 for the first branch, and into `in_live` for the other two.
- `_visible_chunks`: the term goes into the `WHERE`.
- `chunk_ids_for`: the same.

The term is `encoded` and `indexable` together. A pass stamps a row beneath `/tmp` as `encoded` though no segment holds its text, and such a row is never `indexable`; every row a publish covers is both (READ, `indexing.py:465-472`, `:557`, `:1070`). A file there that was indexed before its storage kept session folders, then edited and refreshed, was `encoded` and not `indexable`, with a doc row of its old text (EXECUTED, [output](probes/part-4/after-review/which_rows_are_encoded_over_an_old_text_output.md)). One private function in `lexical.py`, `_text_is_current(entry)`, returns the two as one clause, and the three joins use it.

`encoded` on a file says that the live set holds its present text. A doc row of an entry that is not both is superseded. The first two must change together, or a word's `df` could pass `n_docs`. All run in one snapshot: a read on Postgres is `REPEATABLE READ` (READ, `dialects.py:551`).

`chunk_ids_for` is not in the source. It is taken because it is the same fault with a worse result, an empty answer, and it already reads the entry row.

### 10. The branch driven from the visible set joins the entry between that set and the docs

The source says that the joins already read the entry row. That is true of two branches of `_visible_corpus` and not of the first: the visible set carries `entry_id` alone (READ, `ranges.py`, `VISIBLE_ALIAS`). The first branch reads its rows from a new private function in `lexical.py`:

```python
def _docs_of_visible(visible, entry, docs, profile):
    current = and_(entry.c.entry_id == visible.c.entry_id, _text_is_current(entry))
    held = pinned_join(visible, entry, current, profile)
    if profile.range_source != "unnest":
        return pinned_join(held, docs, docs.c.entry_id == entry.c.entry_id, profile)
    judged = select(entry.c.entry_id).select_from(held).offset(_FENCE).subquery("judged")
    return pinned_join(judged, docs, docs.c.entry_id == judged.c.entry_id, profile)
```

That branch's `WHERE` is then the epochs alone. `_FENCE` is `literal_column("0")`, a constant of `lexical.py` spelled as the one of `ranges.py:113`. It is not imported, because that one is private and `ranges.py` belongs to another part.

**The entry is judged before any doc row is met, once for each visible file.** SQLite keeps the written order, so it seeks the visible set, the entry and the docs, each by index (EXECUTED, the partial-caller output). The hint on `LEX_DOCS_ENTRY_INDEX` stays. Postgres is free to turn joins round, and it did. With the plain joins it met the docs first and judged the entry above them, in five of six plans over three stores. `OFFSET 0` makes a subquery that the planner plans alone, as `ranges.py` fences its own. With it, all six plans judged the entry first:

| Store, half readable, Postgres 16 | Statistics | Pages read, plain joins | Pages read, fenced |
|---|---|---|---|
| 4,000 files of one chunk | before `ANALYZE` | 11,772 | 849 |
| the same | after | 19,610 | 9,316 |
| 600 files of ten chunks | before | 2,171 | 202 |
| the same | after | 1,107 | 262 |
| 2,000 files, forty grants read by the statement | before | 8,159 | 814 |
| the same | after | 8,356 | 3,146 |

All of it is EXECUTED ([output](probes/part-4/after-review/which_order_judges_the_entry_on_postgres_output.md)). The counts were the same in every shape. A column on the visible set was the other shape. It was not taken because `rights.py` and `ranges.py` belong to another part of spec 9.

### 11. A file waiting for a pass is ranked by the overlay, as today

Its present text is counted there: with the term added, the rewritten file was found by its new word (EXECUTED, same output). When every file a caller may read is waiting, `n_docs` is 0 and the overlay is the corpus, as for a store with no index (READ, `search.py`, `_overlay_blocks`).

### 12. A partial caller's bound on a word is `idf * (k1 + 1)`, whatever the stored maxima say

In `visible_lexicon` every block of a word is bounded by `term_idf * (BM25_K1 + 1.0)`. A weight is the idf times `tf * (k1 + 1) / (tf + norm)`, and `norm` is above 0 under any length and any mean (READ, `lexical.rs:577-580`), so no weight reaches the bound. It is stated from visible counts alone.

- **The order in which words are added then depends on nothing hidden.** Two bounds are equal where two idfs are, and the scorer breaks that tie by the word's place in the query. A score is the same to the last bit whatever is hidden. With this bound none of the 3,000 queries moved. The bounds of a lexicon were equal with a hidden file of thirty copies of one word and without it, and they differ on `dev` (EXECUTED on SQLite and Postgres, [output](probes/part-4/after-review/what_hidden_text_moves_under_a_rank_only_fusion_output.md)).
- **It is right over a base of no words too**, so no case for a mean of 0 is needed (EXECUTED, same output). `lift` goes, and so does the decoding of summaries in this function. The exported row's `max_weight` is the same number.
- **The cost** is that the scorer's cut skips fewer blocks. That saves only the decoding of blocks already fetched, and decision 16 takes the scoring off the loop.

The first draft lifted the rescaled bound by 4 over a mean of 0. That kept the stored maxima, and with them the leak.

### 13. A partial caller's statistics stay those of its visible set

This is the plan's ruling. `n_docs`, the mean length and each `df` count what the caller may read. A hidden file changes no count and no score, compared as the answer carries them, rounded to 9 places (`SCORE_DECIMALS`, `src/vfs/storage/ranking.py:75`). With decision 12 the unrounded scores do not move either, so no rank under `RRF` does, and neither does the order of a file's regions.

### 14. A whole caller's statistics are left as they are

They are read from one row a segment. They over-count superseded text until a pass, for a caller who may read all of it. An exact count would need a counter that every write updates, which is one hot row.

### The trait names both legs

### 15. A second key, `search_vector_staleness`, says when a new vector is found

- `search_staleness` keeps its key and its values, `none` and `overlay`, and is defined as the word leg's.
- `search_vector_staleness` has the values `none` and `pass`. `pass` means that text written since the last index pass has no vector until the next one, which a `refresh` or a `rebuild` is.
- `declared_traits` answers `pass` where the mount has an embedder, and leaves the key out where it has none. That is the rule by which `search_signals` says `hybrid`.

A trait has one value a key, and the two legs have two answers. One joined value such as `overlay+rebuild` would have to be split by its reader. E5 names the value `rebuild`. `pass` is used because a refresh is enough, and `rebuild` would send a host to the dearer call. A storage of another author that declares `search_staleness` stays valid.

### The rounds end at the wall, and off the loop

### 16. Round two reads the call's wall, and every scoring runs off the loop

- `chunk_ranking` takes `executor: Executor` and `deadline: Deadline`, last and by position as its neighbours in `search.py` do, and answers `(ranking, completed)`.
- Round one's scoring, its theta, the sorting of its chunks and `select_blocks` move into one private function, `_tail_wanted(blocks, idfs, avg_dl, k, candidates, summaries, slots)`. It answers the later blocks each overflowing slot wants. It runs in one hop, `call_offloaded(executor, partial(_tail_wanted, ...))`.
- Before each statement of round two `chunk_ranking` reads `deadline.expired()`. Once it has passed, no more is fetched and `completed` is false. What is held is scored, in a second hop. A round two that wants no block is complete whatever the clock reads.
- `search_rows` hands both in and calls `_record_wall(truncations)` where `completed` is false. The record is the one the call writes at every other place its wall stops it.
- `search_rows` scores a partial caller's lexicon through `call_offloaded` too (`search.py:458`).

An answer without the wall's record is the true top. With it the answer is the best of what was read: a chunk can lack the weight of a word whose block was not fetched. The other side was to answer nothing at the wall. It was not taken because a search keeps what it reached at its other stages (READ, `search.py:485`, `:557`). A scope with a glob still to be judged answers no file past the wall, as today, because the judging reads the same wall (EXECUTED).

With this in place the case above sent one statement of round two and not three, answered five files with one record, and scored on the pool alone (EXECUTED, [output](probes/part-4/after-review/what_a_wall_inside_round_two_keeps_output.md)). The wall is passed by at most one statement and one scoring.

The pool is threads, and the kernel releases the interpreter's lock, so nothing is copied to a worker. The building of the round-one map, its sort and the scorer's answer list are single calls that hold the lock to their end, so each stalls the loop for its own length and not for the switch interval. They are linear, or nearly so, in round one's chunks, which are at most 1,024 for each word in each live segment: 294,912 for three words over 96 segments. The known direction is to answer theta and the sorted chunks from the kernel in one call, which holds no lock while it sorts.

The kernel also reads what it is handed under the lock, before it lets go: one record for each block, 234,375 for the three common words of the cost below, and the packed ids of `candidates` where the search has them (READ, `python.rs:793-808`, `src/vfs/models/lexical.py:328-329`). That too is linear in what is handed over, and the decoding and the summing hold no lock. While a worker ran a Python loop over 294,912 chunks and then over four times as many, the turns the event loop got grew from 5,301 to 24,543. Over `dict`, `sorted` and the reading of the blocks they did not grow with the length, and the least of nine runs was near none (EXECUTED, [output](probes/part-4/after-review/what_a_worker_holds_while_it_sorts_output.md)). All of this runs on the loop today, with the scoring beside it, so the hop makes no stall longer.

## Cost

| What | Multiplier | Today | After | Bound |
|---|---|---|---|---|
| Later blocks, the source's replay of 269 queries on 8,000 files | per search | 79 a query | 93 a query with every other slot counted | the statements of `tail_block_statements` |
| Later blocks, this part's mount of 5,500 files, k = 1,000 | per search | 1,223 for 40 queries | 1,478, which is all of them | the same |
| Later blocks, common words alone, 12,000 made-up chunks, k = 10 | per search | 5,065 of 16,317 | 16,317, all of them | the same |
| Block headers read by the scorer | per search | slots × blocks | three passes over the blocks | in memory |
| Entries judged by `_visible_corpus`, first branch | per search by a partial caller | none | one a visible file, never one a chunk | one seek each on SQLite; one seek each or one scan of the entries on Postgres |
| Hops to the offload pool | per search | the overlay's and the globs' | 2 more for a whole caller at each depth, 1 more for a partial one | the pool's width |
| Statements of a search | per search | 14 in the probe | 14 | |

**The exact top is not free for common words.** Where no word of the query is rare, no bound can exclude a block, and round two reads all of them. The most measured is 3.2 times the shipped rule. A rare word restores the cut: with one, 5,517 of 12,501 later blocks were read at k = 10.

At 100,000,000 chunks a word in one chunk of a hundred has 1,000,000 postings, or about 7,800 blocks. At about 4.5 bytes a posting (READ, `lexical.rs`, module notes) that is about 4.5 MB. A word in one of ten has ten times that. This is INFERRED arithmetic. The shipped rule reads between three tenths and all of the same blocks, so the growth with the corpus is there today, and this part multiplies it by a factor and not by the corpus.

**Three common words at once.** Three words in one chunk of ten each are about 234,000 blocks and 135 MB held at once, fetched in 22 statements. The scorer keeps one map entry for each chunk that holds any of them, about 27,000,000. At 17 bytes a place that map is about 570 MB, and the list it is sorted into is about 430 MB more. This is INFERRED arithmetic. The shipped rule fetches between three tenths and all of the same blocks, so today's search holds most of this too. The wall bounds the time of the fetch and not the memory, and no ceiling is declared. The known direction is to score one range of chunk ids at a time and keep the best k between ranges, which needs no stored row to change. It is not built here, because it is a new loop over fetches and this part changes a rule.

At 15,000 searches a day the total rides on how many hold only common words, which is not measured. If one search in a hundred is of this kind, that is 150 × 234,000 = 35,000,000 block rows a day. At the peak of 20 calls a second, searches are at most two a second, so two such searches at once hold twice the memory above. Under decision 16 neither holds the event loop while it decodes and sums. Each still holds it for the short single calls that the decision names.

The statements stay bounded. Each carries `membership_budget // 3` blocks, 10,889 at a budget of 32,668. The source says that their number does not grow with the corpus. That is wrong: a word in one chunk of ten needs 8 statements where a rarer one needs 1. The known direction for common words is a bound on ranges of ids, or postings ordered by weight, and each changes stored rows. No cap is declared.

**The entry seek.** A caller who reads half of 10,000,000 files pays 5,000,000 entry seeks more a search, beside the 5,000,000 entries and about 50,000,000 doc rows that the statement reads already. The fence of decision 10 holds that number to files. Without it Postgres may probe the entry once for each visible doc row, up to 50,000,000 times. A cache can answer some of those: in the store of ten chunks a file it sought 300 times for 3,000 rows. The plan leaves the rest of the cost to the path-ordered numbering.

No lock is added, and no read waits on a writer.

## Left as it is

- **The shape of the partial caller's search.** It reads every block of every query word (READ, `visible_lexicon`, "Cost profile"), so round two and decisions 1 to 3 do not touch it.
- **The wide search of a whole caller.** Superseded chunks can still hold places in its window of 1,000 before their entries are dropped. Part 7 deepens a window that runs short.
- **The wall in a partial caller's reads.** The statements of `visible_lexicon` read no deadline, today or after. This part adds none to them. Its set operations on chunk ids (`candidate_ids`) stay on the event loop too; only the scoring moves off it.
- **The memory of a search of common words.** The cost above states it and names the direction.
- **The single calls that keep the interpreter's lock on a worker.** Decision 16 names them, their size and the direction. A kernel call that answers theta and the sorted chunks is a second new shape of the seam, and no answer depends on it.
- **`publish_delta`.** It goes on keeping a deleted entry's doc rows until the rebuild. Decision 9 makes them harmless to a partial caller.

## Tests

Each is written first and fails on `dev`, unless it says that it guards what holds today. A leg on Postgres is `ENGINE_LEGS`, from `tests/support/server_schemas.py`.

**In `crates/vfs-core/src/lexical.rs`:**

- `select_blocks_counts_every_other_overflowing_term`: summaries `([1], [3.0])` and `([1], [1.0])`, no candidate, theta 3.5, no segments: `[[0], [0]]`.
- `select_blocks_counts_only_its_own_segment`: the same with segments `[1, 2]`: `[[], []]`; with `[1, 1]`: `[[0], [0]]`.
- `select_blocks_keeps_a_block_that_ties_theta`: three summaries of one block at id 1, maxima 8.11, 5.36 and 1.53 in that order, theta `(8.11 + 1.53) + 5.36`: every block is named. Without the slack none is (EXECUTED both ways under the arithmetic of decision 3).
- `score_keeps_the_lower_id_at_a_tie_under_the_cut`: tf 1, length 10 and mean 10 throughout; idfs 1.5377414732269903, 6.919836629521456, 4.613224419680971 and 0.7688707366134951; ids `[10, 20, 24]`, `[3, 19, 27]`, `[10, 16, 20, 25]` and `[10, 16, 26]`; each bound the block's true maximum. The top 2 are ids 3 and 10. Today they are 3 and 19.
- `score_visits_each_block_once`: 64 terms of one block each. A thread-local counter under `cfg(test)`, raised for each block that `ByTerm::of` yields, reads 64. The ranking equals the one at a k past the corpus, cut to k.
- `select_blocks_orders_terms_by_maximum_and_answers_in_input_order` (`:1333`) is rewritten as `select_blocks_answers_in_input_order`. Its expectation becomes `[[0], [0], []]`.

**In `tests/models/test_lexical.py`, `TestSelectBlocks`:**

- `test_every_other_term_lifts_a_block` replaces `test_later_terms_maxima_lift_the_earlier_term`, whose expectations change: `[[1, 2], [0]]`, and `[[0], [1, 2]]` with the input reversed.
- `test_a_term_of_another_segment_lifts_nothing`, through the Python seam.
- `test_a_segment_list_of_another_length_is_refused`: `ValueError`.

**In `tests/test_native.py`:** `test_generated_selections_match_the_oracle` also draws segments from 1 to 3, and none in a third of the rounds. The parity test of scores stays as it is.

**In `tests/storage/database/test_lexical.py`:**

- A new class, `TestRounds`. `test_the_two_rounds_rank_as_every_block_does` runs on SQLite and on Postgres. `HEAD_BLOCKS` is set to 1. The corpus is that of `small` in [the mount probe](probes/part-4/a_mounts_top_against_every_block.py): 900 files in a rebuild and 500 in a refresh, words drawn with the seed 5. For two, three and four words at k of 1, 10 and 100, `chunk_ranking` answers the ids of a scoring of every block of the live set. On `dev` all nine differ.
- `TestRounds::test_round_two_names_the_segment_of_each_slot`: over the same corpus, a wrapper on `select_blocks` records `segments`. It holds each live epoch once for each word. Without the argument the answers are right and the saving is lost, so no ranking test would see it.
- `TestRounds::test_a_chunks_postings_lie_in_one_live_segment`: files are written, rewritten, put back to an earlier text, deleted, restored and copied over, with a `refresh` after each step. No chunk id is in the postings of two live segments. It guards what holds today, and decision 1 rests on it. The steps were run on SQLite and Postgres and found none (EXECUTED, the output that decision 9 links).
- `TestDeltaStatistics::test_concatenated_segments_rank_as_the_oracle_does` (`:523`) passes `offload_pool()` and `Deadline.never()` and unpacks the pair. The new tests of `chunk_ranking` do the same.
- `test_the_visible_corpus_is_fenced_where_ranges_are_unnested`: `_docs_of_visible` compiled for Postgres holds one `OFFSET 0` around the join with the entries, and for SQLite holds none and names the visible set, the entries and the docs in that order. It covers both spellings with no server.
- `test_a_slot_bound_fetches_a_superset_of_the_flat_bound` (`:559`) is removed. It holds that a slot's bound is looser than a flat one, which decision 1 ends.

**In `tests/storage/database/test_search.py`:**

- `test_superseded_text_moves_no_number_a_partial_caller_sees`, on SQLite, the generic floor (`range_source=None`) and Postgres. One file with a word is rewritten without it, another is deleted, and `bob` is then granted `read`. His search exports no `df` for the word, and `n_docs` and the mean length count the untouched files alone. The new text of the rewritten file is found before any pass. After a `refresh` the word is still absent.
- `test_a_partial_callers_statistics_hold_over_many_clauses`: the same rewrite on the floor, for a caller granted twenty folders and with a parameter budget of 56, as `_twenty_folders` and its tests have it, so that the view is cut into several clauses and the third branch of `_visible_corpus` runs.
- `test_a_hidden_half_moves_no_number_a_partial_caller_sees`, the leak test of E5, on SQLite, the floor and Postgres. `bob` reads 40 files. The hidden 40 are absent, present, rewritten since the pass, and deleted since the pass. Each word's `df` and every path, score and record are equal in all four, by the helper `_seen`. It runs once with the default fusion and once with `Ranker(fusion=RRF())`. It guards what holds today over these files.
- `test_a_hidden_posting_moves_no_bound`, on SQLite and Postgres: `bob` reads four files that hold a word one to four times. The bounds of his lexicon, captured as `test_a_partial_caller_scores_and_exports_the_visible_live_set` captures it, are equal with a hidden file of thirty copies of the word and without it. On `dev` they differ.
- `test_text_indexed_before_tmp_was_kept_out_is_not_counted`: a file beneath `/tmp` is indexed, the storage then keeps session folders, and the file is edited and refreshed. `chunk_ids_for` over its id answers nothing, where on `dev` it answers one chunk.
- `test_old_text_fills_no_window_of_a_scoped_search`: `FUSION_K` is 3, six files of a folder that held the word are rewritten, and a seventh holds it. A search of the folder answers the seventh, with no `Truncated` record. On SQLite and Postgres.
- `TestRounds::test_a_wall_inside_round_two_keeps_what_was_read_and_says_so`: 1,100 files of four common words, `HEAD_BLOCKS` of 1 and a membership budget of 30, so that round two is three statements. The clock of `vfs.deadline` passes the wall as the first is sent. One statement of round two is counted, five files are answered, and there is one wall record. With the clock still, three statements and no record.
- `TestRounds::test_the_word_leg_scores_on_the_offload_pool`, for a whole and for a partial caller: a wrapper on `score_blocks` records the thread. Each name begins with `vfs-offload`; on `dev` it is the main thread.
- `test_the_visible_corpus_judges_each_entry_once_on_postgres`, on `ENGINE_LEGS`: `bob` reads half of 600 files of ten chunks. The statement of the aggregate is explained as JSON before and after `ANALYZE`, with autovacuum off on both tables. Its text names `encoded`, and exactly one join stands above the read of `vfs_lex_docs`, so the entry was judged beneath it. Plain joins gave two joins before `ANALYZE`.
- `test_a_bound_over_a_base_of_no_words_is_never_below_the_truth`: a rebuild over one file of `- - -`, then a refresh with a short and a long file. Every block's bound in the partial caller's lexicon is at least its greatest weight.
- `test_a_partial_callers_visible_corpus_seeks_the_docs_from_the_visible_set_on_sqlite` (`:2312`) gains one assertion: the entry is sought by `ix_vfs_entries_entry_id`, between the visible set and the docs.
- `test_traits_declare_the_lexical_leg_and_its_overlay` (`:1361`) also asserts that `search_vector_staleness` is absent.

**The trait elsewhere:**

- `tests/storage/database/test_vector_leg.py`, `test_a_mount_with_an_embedder_declares_when_a_vector_is_found`: `search_staleness` is `overlay` and `search_vector_staleness` is `pass`.
- `tests/storage/test_protocol.py`, `test_the_vector_staleness_trait_has_two_values`.
- `tests/support/storage_contract.py`, `test_search_traits_are_declared`: the new key is present exactly where `search_signals` is `vector` or `hybrid`.

The existing drift tests, `test_trait_vocabulary_is_total_and_keyed` and `test_declared_traits_stay_within_the_vocabulary`, need no change.

The existing tests of the changed functions pass under the amended rules but for the one named above, whose call must change. Decisions 9, 10, 12 and 16 were patched in memory, and `TestRounds`, `TestProbes`, `TestBudgets` and `TestLiveSet` of `test_search.py` passed, with the slice, clause-fan and plan nodes (EXECUTED, [output](probes/part-4/after-review/the_amended_rules_in_memory_output.md)). No recorded top ten and no baseline of the native golden set moves (EXECUTED, [output](probes/part-4/what_the_rule_moves_in_the_recorded_rankings_output.md)).

## Scope

In, as one pull request:

- `crates/vfs-core/src/lexical.rs`: `competing_blocks`, `select_blocks`, `score`, `ByTerm`, `SCORE_SLACK` and their tests.
- `crates/vfs-core/src/python.rs`, `src/vfs/_native.pyi` and `src/vfs/native.py`: the `segments` argument and the protocol number.
- `src/vfs/models/lexical.py`: `select_blocks` and its docstring.
- `src/vfs/storage/backends/database/lexical.py`: `chunk_ranking`, `chunk_ids_for`, `visible_lexicon`, `_visible_corpus`, `_visible_chunks`, and the new `_tail_wanted`, `_text_is_current` and `_docs_of_visible`.
- `src/vfs/storage/backends/database/search.py`: the two scoring calls in `search_rows`.
- `src/vfs/offload.py`: its docstring alone. Part 8 adds a line to the same list of stages, and the second to land merges the first.
- `src/vfs/storage/protocol.py` and `src/vfs/storage/backends/database/drivers.py`: the trait.
- `tests/support/oracles/lexical.py` and the test files above.

After the Rust edit the extension is rebuilt with `uv sync --all-extras --group dev --reinstall-package vfs-py`.

Out:

- How a scope is ranked at any size, and how deep a window goes: part 7.
- The vector leg and the quality gate: part 5.
- The cost of a partial caller's word search: the plan's first item left out.
- The `side` argument of the visible set: part 10 of [the other half](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md). The live side is the right one for `_visible_corpus`, since a deleted file is never `encoded`.
- Scoring by ranges of chunk ids, which would bound the memory of a search of common words: named in the cost, and in no part yet.
- A damaged chunk row still fails the word build, and no part takes it ([part 9](part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md), choice 9).

## What the docs must say

- `select_blocks`, in Python and in Rust: every other overflowing term of the same segment is counted, and no order of terms.
- `chunk_ranking`: a slot's bound is lifted by the other slots of its segment. The sentence on loosening goes. It says what the flag means, and that a ranking whose flag is true is the true top.
- The module docstring of `offload.py`: the scoring of a search joins the list of stages that hop. The paragraph on the interpreter's lock (`offload.py:38-42`) gains one sentence: a single call into C, such as a sort or the making of a dict, keeps the lock to its end, so a hop does not shorten the stall it makes.
- `visible_lexicon`: the counts are over entries whose present text the live set holds. The sentence on the rescaled bound is replaced: every block of a word is bounded by `idf * (k1 + 1)`, which no weight reaches and which nothing hidden moves.
- `chunk_ids_for`: the entries whose present text the live set holds.
- `SupportsTraits`: a paragraph that defines both staleness keys, in the words of decision 15. It is a published docstring, so `scripts/docs.sh check` runs. No page under `documentation/` names either key today (EXECUTED, a search).

## Earlier decisions this reverses

- The rule of the later terms alone, in the docstring of `select_blocks` (`src/vfs/models/lexical.py:338-351`).
- The rescaled bound of `visible_lexicon`, stated in its docstring (`lexical.py:417-421`).
- Every other slot counted whatever its segment, decision 1 of [the source on the second round](../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md). It was never built.
- The value `rebuild` for the vector leg, in the acceptance of E5.

## Not checked

- Nothing was run at 100,000,000 chunks. The largest corpus here is 24,000 made-up chunks, whose words are spread evenly. Real text is less even, and the source's replay of real queries cost 18% more blocks and not 3 times.
- The BEIR corpora are not cached on this machine, so whether their recorded baselines move is not known. A baseline that moves was recorded from the inexact top and is recorded again.
- The Rust changes were not compiled. Their rules were run in Python against the shipped builder and scorer.
- Whether the slack changes the 8 lost ties of the scorer was reasoned and not run, since that cut is in Rust.
- No leak through the rank-only fusion was reproduced on a mount. It was shown at the kernel and the fusion, and the bounds were shown to move on a mount.
- The memory of a search of common words is arithmetic. No search of that size was run.
- How long the single calls of decision 16 hold the lock was not measured. The probe shows that they hold it to their end, and their sizes are counted. The making of the scorer's answer list was read and not run alone.
- In the leak test, the hidden half was run absent and present. Rewritten and deleted, it is INFERRED to answer alike.
- Postgres 16 alone was run. Its plans were read at up to 6,060 files, where it mostly scans the doc table whole, with or without this change. Which index it takes for the entries at 10,000,000 files is not known. The fence settles the order and not the access path.

## Choices to confirm

1. **The exact top for common words, at up to about three times the later blocks.** The other side keeps a cheaper rule and says in the docs that the order is approximate. Side taken: exact, as the plan rules. It changes no stored row, so a cheaper rule can be put back.
2. **A second trait key, or one key with a joined value.** Side taken: a second key, `search_vector_staleness`. It adds a name and changes none. A name is hard to withdraw after the freeze, so it is confirmed before it.
3. **The value `pass`, or E5's `rebuild`.** Side taken: `pass`, because a refresh is enough to embed new text.
4. **A whole caller's counts still include superseded text until a pass.** The other side makes them exact with a counter on every write. Side taken: as built. A counter can be added later.

## One line

Round two counts every other common word of the same segment, the scorer visits each block once and keeps its ties, off the loop and up to the wall, and a partial caller's counts and bounds hold only the text that its files hold now.
