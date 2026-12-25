# A search beneath a folder or over a list ranks what is inside it

Written on 2026-12-25 against `dev` at `0b0dbfda`, reviewed twice on 2026-12-25; every finding of [the review](reviews/part-7-spec-review.md) is answered in the text. Nothing is built. It is part 7 of [the plan](plan.md), which is spec 9 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves the finding verbs of [the roadmap](../../context/standards/roadmap.md); its sources serve no numbered story. The sources are [the long list](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md), what is left of the rank in [search and grep agree over rows in hand](../2026-11-21-search-and-grep-agree-over-rows-in-hand/spec.md), and [the plan's probe](probes/plan_what_dev_does_today_output.md), which found a folder whose search is empty. It rests on [part 4](part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md), [part 5](part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md) and [part 6](part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md), and is built after all three.

## The outcome wanted

- **A search beneath a folder answers the best files of that folder**, whatever the rest of the store holds. A folder with one matching file answers that file.
- **A search over a list of files answers the best files of the list**, whether the list holds 50 files or 50,000.
- **An empty answer with no `truncated` record means that nothing inside matched.** So does a short one: an answer below its limit with no such record holds every file inside that the index or the pending text matched. Where the search stopped early, a record says why.
- **A caller with partial rights gets the same.** Files that it may not read change neither its rows nor its scores, and not how the scope was read.

## Builds on

- **[Part 4](part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md), not built.** Decisions 1 and 4 make a ranking the true top, so the top 1,000 is the start of the top 4,000. Decision 9 gives `chunk_ids_for` its term on the entry. Decision 13 keeps a partial caller's `n_docs` a count of what it can read. Decision 16 gives `chunk_ranking` an `executor` and a `deadline` and makes it answer `(ranking, completed)`.
- **[Part 5](part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md), not built.** Decision 1 chooses between an index walk and an exact read. Decision 6 gives `_VectorRead(hits, rows, completed, tier, cut)`, and the arguments `walk` and `widest` of `_vector_leg`. Decision 7 says when a walk is cut, that a partial caller's short walk is read again exactly, and writes the record "vector walk's end". Its decision 7 also holds a rule for the narrow rung, which decision 4 here retires.
- **[Part 6](part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md), not built.** Decision 1 gives `ScopeBounds`, with `keys`, `loose_keys`, `spans`, `joins`, `bounded` and `ids(ceiling)`. `keys` leaves out directories and the files that the caller may not read, and `ids` includes the directories beneath a folder. Decision 6 judges listed files by the caller's rights. Decision 7 gives the tested spelling of a bound. Decision 8 ends `ids` at the wall, where it answers `None` too. Decision 9 reads a list of files by its ids in `grep`, whatever their number. Decision 10 forbids telling a caller the count of a scope. Decision 11 makes `search` ask for 5,000 ids until this part lands.
- **[Part 3](part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md), not built.** Its rule on the vectors of an embedder without meaning is applied after both legs and is not touched.
- **The wall, the offload pool and the record writers, built on `dev`**: `Deadline` (`src/vfs/deadline.py`), `_record_wall` and `_truncation_record` (`src/vfs/storage/backends/database/search.py`).

The build order is 4, 5, 6, then this part.

## Terms

- **An entry** is a file or a directory. **A chunk** is a piece of a file's text. The reference table takes ten chunks a file.
- **The scope** is what the call's paths and patterns admit.
- **The word leg** ranks chunks by the query's words. **The vector leg** ranks them by meaning. The answer joins the two.
- **The exact rung**, called narrow in the code: the scope's chunks are found first, and only they are ranked.
- **The wide rung**: the store's best chunks are ranked first, and those outside the scope are dropped.
- **The ceiling**: the most entries a scope may hold and still take the exact rung.
- **The depth**: how many of the best chunks one probe asks for. The vector leg's is called **the window**. **To deepen** is to ask again for four times as many.
- **A whole caller** can read everything. **A partial caller** reads by a set of grants.
- **The wall**: the time limit of one search, 10 seconds by default.
- **A cut walk**: a read of the vector index that its own caps ended.
- **A span** is one range of paths, such as a folder. **A join** is an arm of a glob that names folders at any depth, such as `/src/**/test/**`. Both are part 6's.
- **A caller with no name** is one that a public mount serves without a sign-in. It reads what everyone may read.
- **The second deadline** is half of the wall, decision 6.

## What the code does today

`search_rows` takes the exact rung where the scope's list holds at most 5,000 entries, `SCOPE_ID_BUDGET` (READ, `src/vfs/storage/backends/database/search.py:196`, `:450`, `:741`). The list is counted without rights (READ, `src/vfs/storage/backends/database/pathterms.py:181`).

- **A folder past the budget can answer nothing.** EXECUTED on SQLite, [output](probes/part-7/what_a_scope_answers_today_output.md): 600 matching files beneath a folder, 4,500 better ones outside it, and the budget planted at 500. A whole caller got no row, with the record "scope probe budget". A partial one got no row after a single probe, with the record "candidate window". Scored exactly, each got ten rows.
- **The record names a depth that was never read.** The depth is multiplied after the last probe (READ, `search.py:490`), so the record said 16,000 where 4,000 were scored. EXECUTED, same output.
- **A list can answer short with no record.** EXECUTED, same output: twelve listed files, one of them long enough to fill the vector window. Limits of 3 and of 10 both answered one row and no record. The exact rung of the vector leg sends one probe and records nothing (READ, `search.py:773-781`).
- **Hidden files move a partial caller's scores.** EXECUTED, same output: 20 readable files in a folder, and a budget of 100. With 0 and with 60 hidden files beside them the answers were equal. With 160 the scope went to the wide rung: the vector leg gave 5 files and not 20, the second score went from 0.603 to 0.722, and the last row was another file.
- **A list is read 200 paths to a statement** and by the store's text files (READ, `documentation/reference/shell.md:299`). Part 6 mends that.

## The problem

A person searches a folder and gets nothing, although the word is in it. An agent pipes a list from `grep` into `search` and gets one file of twelve. The first case says that it was cut short, but its advice, to scope with paths, is what the caller just did. The second says nothing.

At the reference deployment this is ordinary. A folder of 6,000 files is 0.06% of 10,000,000. The top 4,000 chunks of the store hold two or three of its files by chance, and none where better files lie elsewhere.

## Decisions

### Which rung

### 1. The rung follows the entries of the scope that the caller may read

Decided 2026-12-25: a scope is read exactly where the entries in it that the caller may read number at most the ceiling. Otherwise it takes the wide rung. Hidden entries do not count.

A private function in `search.py`, `_scope_ids`, answers one value, `allow`: the readable entry ids in ascending order, or `None` for the wide rung. Both legs use it. It decides in this order.

1. The scope is not bounded, such as `**/*.md` or no scope: `None`, and no statement.
2. The scope is files alone, so `ScopeBounds` holds keys and neither a span nor a join: the ids of the keys. Part 6 has judged them by rights. No statement.
3. `bounds.ids(ceiling)`, for a whole caller, who takes what it answers, and for a partial caller whose scope has no join.
4. A partial caller, where step 3 answered a list: one read of those ids with their path and rights columns, in chunks of `membership_budget`, keeps the ones that `view.holds`.
5. A partial caller, where step 3 answered `None` or the scope has a join: `bounds.readable_ids(ceiling, view)`.

`readable_ids` is a new method of `ScopeBounds` in `pathterms.py`, because the merged spans and the statement of a join are there. It answers the readable ids in ascending order, or `None` where they number more than the ceiling. It holds them in a set, which starts with the ids of `loose_keys`: part 6 has judged those. It never declines the bound and never widens it, as the filter of part 6's decision 7 may. It sends these statements, each with part 6's side term (live, or newest deleted) and `LIMIT ceiling + 1` with no order. It sends no more once the set holds more than the ceiling.

- **The spans**, at most 200 to a statement, tested on `path || ''`. The statement joins `view.entries()`, the caller's visible set, to the entries by `pinned_join`.
- **The spans, where `view.entries()` is `None`.** This is so on both engines for a caller whose rights are the everyone level alone, and a caller with no name is one (READ, `src/vfs/storage/backends/database/rights.py:990`, `src/vfs/storage/grants.py:615`). The same statement then reads the entries with no join, with the predicate of `view.row_predicate()` in its `WHERE`.
- **Each join**, one statement: the one that `ids` sends for that arm, rarest term first and at most four terms joined, with the predicate of `view.row_predicate()` in its `WHERE`. Each term past the fourth is tested too, as `(path || '').contains('/' + term + '/', autoescape=True)`. The grouped count that orders the terms is sent before the first, as in `ids`, and is not kept for the filter of the wide rung.

**Steps 4 and 5 answer the same set**, so the rung is the same whichever ran. For spans both take the same ranges, the same side and the same law of rights. A join always takes step 5. `ids` keeps an arm's four rarest terms, and which four those are follows the postings of hidden files. With every term tested, the set is that of all the terms, whatever is hidden.

The wall is read before each statement; where it has passed, the answer is `None` and `_record_wall` runs. Where the profile has no range source, step 5 is not taken and the answer is `None`. That is the generic floor, which is fit for testing only.

For a scope of at most 200 spans and no join, steps 3 and 4 are two statements and so are steps 3 and 5. Past that their numbers can differ, which no answer or record says.

Reasons. A caller must not learn from its scores how much lies in a folder beside its own files. And a partial caller with twenty files in a folder of a million has a small scope, which the exact rung reads cheaply.

EXECUTED by a prototype patched in memory, [output](probes/part-7/what_the_rule_answers_output.md), on SQLite and on Postgres 16: with 0, 60 and 160 hidden files the rows, the scores, the region counts and `legs` were equal. On `dev` they were not. EXECUTED again for the rule as it stands here, [output](probes/part-7/round-1/what_the_amended_rule_answers_output.md), on both engines: for a caller with grants and for one with no name on a mount beneath the root, with 0, 60 and 160 hidden files; for both callers over 201 folders, with 0 and 400; and for a glob of five folder names of which hidden files made another one rare. The answers were equal in every group, statistics and records included.

### 2. The ceiling is 10,000 entries, or a thousandth of the store where that is more

Decided 2026-12-25: `SCOPE_ID_BUDGET` goes, and two constants and a function take its place.

```python
SCOPE_FLOOR: Final = 10_000
SCOPE_SHARE: Final = 10_000

def _scope_ceiling(readable: int) -> int:
    return max(SCOPE_FLOOR, readable // SCOPE_SHARE)
```

`readable` is the figure part 5 uses: `stats.n_docs` for a whole caller, and the visible count for a partial one. It counts chunks. At ten chunks an entry, one ten-thousandth of the chunks is one thousandth of the entries. With no published index it is 0, and the ceiling is the floor.

The plan's starting share was one hundredth, and it lets this part lower the share and not the 10,000. The share is lowered because the wide rung is cheaper there. All of this is INFERRED at 100,000,000 chunks, from the page counts part 5 measured.

- **The vector leg.** A scope of one hundredth is 1,000,000 chunks. An exact read touches about 4.6 pages a chunk, so 4,600,000 pages. A walk under that scope visits about 10,000 rows at 12 pages, so 120,000 pages. The two meet near one chunk in 600.
- **The word leg.** A scope of one hundredth whose files rank like the rest fills ten rows within the first 1,000 or the next 4,000 chunks. The exact rung must first hold 1,000,000 chunk ids.
- **At one thousandth** the exact read is 100,000 chunks and 460,000 pages, and the walk is about 100,000 rows and 1,200,000 pages. Exact is the cheaper, and it misses nothing.

At exactly 100,000,000 chunks the share and the floor are the same 10,000 entries. Above it the share leads. This is the edge between two ways to read, and no limit on a store or a scope.

EXECUTED on Postgres 16, [output](probes/part-7/what_each_rung_costs_on_postgres_output.md), for the word leg over 20,000 one-chunk files that rank alike: a scope of a thousandth touched 435 pages exactly and 11,327 the wide way. A scope of a tenth touched 11,475 exactly and 3,881 the wide way.

### 3. A list of files is ranked exactly, whatever its length

Decided 2026-12-25: step 2 of decision 1 has no ceiling. The caller named each file, so the work follows what it handed over. This is the first of the three choices the long-list draft left, and the other two are decision 2. It is also part 6's rule for `grep`.

A list that also holds a folder has a span, so it takes steps 3 to 5 and the ceiling. A file of the list that lies in the folder counts once.

### 4. A partial caller on the exact rung is told the truth about it

Decided 2026-12-25: on the exact rung the vector leg reads exactly for every caller, `tier` is `native_exact`, `cut` is false, and `widest` does not narrow the window.

Part 5 makes a partial caller's exact rung imitate a walk, because the rung was counted without rights and every field that followed it told of hidden files. By decision 1 the rung now follows the caller's own files, so nothing is left to hide. Keeping the imitation would cut an exact read short for no reason. The wide rung keeps part 5's rules on `tier`, `widest`, the reread and `cut`.

The rule holds for every caller, because decision 1 counts readable entries on every path to it.

The exact statements carry no rights clause, because the ids in `allow` are readable already. So their number is that of the id chunks, and no longer that times the clauses. `view.holds` still judges every row that comes back, and stays the gate.

### How deep

### 5. Both legs deepen until the page is full or nothing is left

Decided 2026-12-25: one rule for both legs, both rungs and every caller. After a probe, the leg stops at the first of these.

- **Enough**: the admitted entries number `wanted`. That is `limit` on the wide rung, and `min(limit, len(allow))` on the exact one.
- **Nothing left**, for the word leg and for an exact read: the read answered less than it was asked for. A walk never ends this way: a short one is cut for a whole caller, and is read again exactly for a partial one.
- **A cut walk**, by part 5's decision 7. Its caps ended it, so a wider window would end the same way.
- **The widest window**, for a partial caller on the wide rung: the probe asked for part 5's `widest`. The loop ends whatever filled the window, and `cut` is part 5's, by the merged list.
- **Time**, by decision 6.

Otherwise the depth is multiplied by `PROBE_DEEPEN`, 4, as today. The first depths stay 1,000 chunks for words and `max(10 × limit, 100)` for vectors. Both are held to `SQL_INT_MAX`, as the first window is today. The loop has no count of probes.

For the word leg "less" is a ranking shorter than the depth. For an exact vector read it is a merged list shorter than the window, taken after `_nearest` has dropped a chunk named twice and a chunk with no distance. The lists of single statements are not looked at. Today's test looks at them alone, so two statements of 60 rows each, merged and cut to 100, read as the end and lose 20 chunks (READ, `search.py:784-794`).

The merged list is enough because a chunk with no distance sorts last on both engines. A distance is missing where a stored vector is all zeros. EXECUTED on SQLite and Postgres 16 through the leg's own statement, [output](probes/part-7/round-1/where_a_missing_distance_sorts_output.md): of 40 chunks, ten with zero vectors, a window of 32 came back as 30 with a distance and then two without. So a statement that filled its window and ends in such a row has given every chunk that has a distance. A statement that filled its window with distances makes the merged list at least as long.

**A query whose vector is all zeros sends no vector statement.** `_vector_leg` answers no hit, `completed` true, `cut` false and `tier` `native_exact`, because no distance is defined. A provider may answer such a vector for words that it does not know, and nothing refuses it (READ, `embed.py:553`, `:704`). The first draft of this decision read the whole store for it, in windows of 100, 400, 1,600 and so on.

After a reread every later probe is exact, as in part 5.

A partial caller's word leg deepens too. Today it never does.

EXECUTED by the prototype, on both engines: the folder of 600 files, which `dev` answers with nothing, gave the same ten rows in the same order on both rungs and for both callers. A folder with one matching file among 5,101 that match gave that file on both rungs, after depths of 1,000, 4,000 and 16,000. The long file beside eleven short ones took two windows, 100 and 400, and answered ten rows. That prototype kept today's test of the end. The later one has the test above and none of the answers moved.

### 6. A deeper probe starts only in the first half of the call's time

Decided 2026-12-25: `search_rows` makes a second deadline beside the first, at `wall_seconds × DEEPEN_SHARE`, with `DEEPEN_SHARE = 0.5`. Every probe after the first runs under it. Where it has passed, the leg keeps what it holds and `_record_wall` runs, so the answer carries the one wall record of the call.

**A probe after the first** reads the second deadline before it starts and before each of its statements: in `chunk_ranking`, which is handed it as its `deadline`; in `_entries_for_chunks`; and in the vector leg, where a walk's settings and its read count as one statement. So a deeper probe passes half the wall by at most one statement, and by the scoring of what was fetched.

**Before the reread of any probe but the first, the second deadline is read.** Where it has passed, the short walk is dropped, the rows of the probe before it are kept, and the wall's record is written. The first probe's reread is joined to its walk, as part 5 has it.

**The first probe, and the judging of fetched rows in every probe**, read the call's own wall. The first probe reads it between its statements: `chunk_ranking` by part 4, `_entries_for_chunks` between its id chunks, the vector leg before each statement but the first, and `chunk_ids_for` between its chunks. A stop there gives the same record. What was read is kept.

- `_entries_for_chunks` takes both, `deadline` for the judging and `stop` for its statements. It reads ranks in order, so what it keeps is the best-ranked part.
- `chunk_ids_for` gains `deadline` and answers `(ids, completed)`. The ids read so far are ranked.
- The first statement of the vector leg runs as today, since the leg is entered only before the wall.

The two legs share one second deadline. Where the word leg used all of it, the vector leg sends its first probe and no other, and says so where that left it short.

Reason: a scope whose files all rank last makes the word leg go down through everything that matches. Without a second deadline it would use the whole call, and the vector leg and the files written since the last pass would never be read. A probe that read the call's own wall once begun would undo this: each word probe resolves three times the ranks of all before it, so one begun after a quarter of the wall could use the rest. Half is part 6's figure for the same case in `grep`, `SCOPE_WALK_SHARE`.

EXECUTED by the later prototype with the second deadline planted after 0, 2 and 5 readings, on both engines, [output](probes/part-7/round-1/what_the_amended_rule_answers_output.md): the word leg sent 2, 3 and 6 statements to resolve its ranks, where it sends 8 when nothing stops it. Each time the vector leg ran, a file written since the pass was in the answer, and there was one wall record.

### 7. A deeper word probe resolves only the ranks it adds

Decided 2026-12-25: the loop moves out of `search_rows` into `_lexical_leg`, which answers a `NamedTuple`, `_LexicalRead(hits, rows, completed)`. After a deeper ranking it passes `ranking[seen:]` to `_entries_for_chunks` and adds what comes back. An entry already held keeps its score and gains the chunks.

This is right because part 4 makes a ranking the true top, so a deeper one starts with the shallower one. A redrive on a moved generation drops the whole call, as today.

**A deeper ranking that answers `completed` false is dropped**, and the leg keeps the hits of the probes before it. Part 4's decision 16 says that such a ranking lacks the weight of blocks not fetched, so it does not start with the shallower one. A chunk already held could stand past `seen` and be added twice, and a new one before it and be lost. A first ranking that is not complete is used, since nothing is held yet, and no probe follows it.

**The rows of a deeper vector probe that was stopped are merged with those of the probe before it**, by `_nearest`, each chunk once, at the deeper window. A distance does not depend on the probe, so the merged list is in order. Both cases write the wall's record. EXECUTED by the later prototype over four id chunks of a list: stopped after 0, 1 and 2 readings the leg held 4, 4 and 5 files and its complete run 10, and no chunk came twice.

**Before a deeper vector probe, the leg drops the rows that were refused**, and holds the admitted ones alone, which are of fewer than `wanted` entries. A row refused once is refused at every depth, so a merge after a stop, or a reread that is not begun, loses nothing. Otherwise a probe would hold the whole window before it beside its own. EXECUTED by the later prototype with this one change, [output](probes/part-7/round-2/what_a_deep_vector_window_holds_output.md), on both engines: at the third window 4,000 or 4,001 rows were held and not 5,200, and the answers were equal.

`_entries_for_chunks` judges the rows of each statement as they come and drops what is not admitted, where it holds them all today. A deep probe drops nearly all that it reads, so it must not hold it.

Each deeper ranking reads the query's blocks again for a whole caller, which Cost states. A partial caller's blocks are in memory, and only the scoring repeats, off the event loop.

### What the answer says

### 8. Two records go, and three ends of a search are left

Decided 2026-12-25: the records "scope probe budget" and "candidate window" are removed. Neither can happen: a leg that is short has read all, or was stopped by something that writes its own record. An answer can say that it is incomplete for these reasons only, each a `truncated` record.

- The wall, one record a call.
- The vector walk's end, part 5's record. It keeps its words, its data and its condition, which is a cut leg with fewer than `limit` entries.
- The overlay budget: more than 25,000 files wait for the index in the scope (READ, `src/vfs/ops.py:426`).

A pending rendering keeps its own record. A file that the index refuses has no chunk and is matched by neither leg; naming it is [part 9](part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md)'s.

### 9. No answer, record or log line tells the size of a scope

Decided 2026-12-25, following part 6's decision 10: neither `len(allow)`, nor the ceiling, nor the rung is reported. `legs["vector"]["tier"]` may let a caller infer the rung, and by decision 1 that tells it about its own files only. `legs["vector"]["depth"]` stays the first window, as today.

### 10. The open choices of the two sources are closed

Decided 2026-12-25:

- The long-list draft asked for a measurement at 5,000, 50,000 and 200,000 entries to choose between its three options. The plan ruled all three into one rule, and decisions 1 to 3 build it. The probes here measured the two rungs at 20,000 files, and Cost carries the arithmetic to the sizes the draft names.
- It asked whether a partial caller's words in memory have the same edge. They do, and the same rule serves them.
- It asked what a long list does with files not yet indexed. They are read by the overlay, up to its 25,000, with its record.
- In the rows-in-hand spec, rows no longer reach `search` or `grep`; both take paths. So its choices about rows are moot. Its demand that the two verbs agree over one list is kept as a test here.

## Cost

Each figure rides on ranked searches, at most 15,000 a day. Page counts at 100,000,000 chunks are INFERRED from the per-row costs named.

| What | Statements | Bound |
|---|---|---|
| Ids of a folder, whole caller | 1 | `ceiling + 1` ids, 10,001 |
| Ids of a folder, partial caller | 2 | the first as above; the second reads at most `ceiling` ids, or the caller's visible set once |
| Ids of more than 200 folders, partial caller | 2 for each 200 | the same, the visible set once for each 200 folders |
| Ids of a join, partial caller | 1 count, then 1 an arm, at most 200 arms | the postings of the arm's rarest term, as today |
| Chunk ids at the ceiling | 1 of 10,000 entry ids | about 100,000 chunk ids in memory, about 3.6 MB |
| Exact vector read at the ceiling | 1 a probe, for a caller with one clause or with many | 100,000 chunks, 460,000 pages a probe |
| Wide word probe | the blocks, then 1 for each 32,000 new ranks or so | the depth |
| Wide word probe after the first, whole caller | the query's blocks again | up to 135 MB for three common words, by part 4, fetched and dropped at each depth |
| Walk of a whole caller | part 5's 2 a probe and 1 after | at the usual limit windows of 100, 400, 1,600, 6,400, 25,600 and 102,400: six walks of at most 100,000 rows and 1,200,000 pages each, 7,200,000 in all |
| Walk of a partial caller | the same, and a reread's | the windows up to `widest`; for a caller of half the store 100, 400, 1,600, 6,400 and 9,313 |
| Reread after a walk | one for each rights clause | part 5's; at a window of 9,313 up to 43,000,000 pages, now reached at a limit of 10 and not only at 1,000 |
| Exact read on the wide rung, whole caller: on SQLite, and on Postgres where no index can serve (part 5's `walkable` false) or the store is at or below part 5's 20,000 chunks or 40 a row | 1 a probe | every chunk that the statement admits, again at each window. The store is no bound where no index can serve: 100,000,000 chunks are 300,000,000 pages or more, which `dev` reads too |
| Exact read on the wide rung, partial caller whose leg is not served | one for each rights clause, a probe | up to 536,870 chunks and 2,500,000 pages, again at each window |

- **The plan's worst row is gone.** It foresaw 1,000,000 chunk ids and 31 membership statements a leg, times the caller's clauses. Memberships are of entry ids and not chunk ids, so one hundredth would be 100,000 ids and 4 statements. At the lowered share it is 10,000 ids and 1 statement, and clauses multiply nothing.
- **A search at the ceiling is dear.** With all 15,000 searches of a day at the ceiling, the exact vector read is 6.9 × 10^9 page touches. In a store of 1,000,000 chunks the same scope is a tenth of it, and a walk would touch about 12,000 pages, not 460,000. The floor buys an answer that misses nothing, and today's 5,000 entries already cost half of it. The plan fixes the floor.
- **A long list** costs in proportion to its length. 6,000 files are about 60,000 chunk ids and 1 statement a leg. 50,000 files are 2 statements a leg, 500,000 chunk ids and about 2,300,000 pages. The shell's bound of 16 MiB is up to about 200,000 paths, 7 statements a leg and 2,000,000 chunk ids, about 72 MB held for the call. The wall ends what does not fit, and says so.
- **Deeper vector probes are ended by half the wall.** Part 5 costed two probes, and this part sends as many as the page needs. Each of the rows above is read again only while the second deadline stands, which is read before every statement and before a reread. What it cannot stop is one statement that has begun. The dearest is a reread for a caller of few clauses, and it needs a scope that holds under about one chunk in a thousand near the query, yet more readable entries than the ceiling. A `dev` search of such a caller reads as much each time.
- **A deep vector window is held in Python whole**, about 1,240 bytes a row, because the lists of its statements are merged before they are judged. A window of 1,600 is 2 MB, and one of 102,400 is about 130 MB. The most is one row for each chunk that the read admits, and one more for each rights clause that names the same chunk again. That is about 670 MB for the 536,870 chunks of a partial caller who is not served. For a whole caller whose read is exact it is every chunk that the statement admits, and each window reads them again. The second deadline bounds how often this happens, and not how much the last window holds. `dev` stops at 400 rows for a limit of 10.
- **What it takes to go that deep** is an exclusion, or a filter that part 6 declines, that refuses nearly all of the nearest files. A scope that the statement carries drops its rows in the engine. EXECUTED, [output](probes/part-7/round-2/what_a_deep_vector_window_holds_output.md): with an exclusion that refuses every file, the last window took all 4,000 chunks of the store, at 860 to 1,300 bytes a row on the two engines. The larger sizes are INFERRED from the review's 1,240, which lies in that range. The known direction is to fetch the chunk, the entry and the distance alone, and the other columns for the entries that are kept. It is not done here, because the gates judge those columns, and it would add a statement to every search.
- **The query's blocks could be held between depths.** That is the known direction for the repeated fetch. It would hold up to 135 MB for the length of the leg, so it is not done here.
- **An exact read is repeated whole at each deeper window.** Two probes are usual where one file is long. Six reach a window of 102,400, which takes a scope where fewer files than asked hold that many chunks.
- **The wide word leg.** Just above the ceiling a scope holds one chunk in a thousand. Ranked like the rest, ten files are reached near rank 10,000, so the third probe, of 16,000, fills the page. EXECUTED, [output](probes/part-7/what_each_rung_reads_output.md) on SQLite and [output](probes/part-7/what_each_rung_costs_on_postgres_output.md) on Postgres: 16,000 ranks resolved and 17 statements in all.
- **The worst word search** is a wide scope whose files rank below every other match. It goes down until half the wall, and passes it by one statement and one scoring at most. The ranking it holds is as long as its depth, about 100 bytes a rank, so a depth of 1,024,000 is about 100 MB. That depth takes about 30 statements to resolve. It needs a word that a million chunks hold.
- **The readable ids** read the visible set once more, and the search has read it already for its statistics. EXECUTED, [output](probes/part-7/what_the_readable_ids_read_output.md), for a caller of 10,000 files in a store of 40,000 and a folder of 30,200 of which it reads 200: on Postgres 16, 12,849 pages beside 7,942 for the statistics; on SQLite, 211,600 steps beside 240,200. On Postgres the plan read the entries table whole. On an earlier run with no statistics, whose output was not kept, both statements touched about 540,000 pages, by one bad plan they share. Part 5's analysis after a rebuild is the remedy for both.
- **The same read for a caller with no name.** EXECUTED, [output](probes/part-7/round-1/what_a_caller_with_no_name_reads_output.md), for a store of 12,000 files and a folder of 9,200 of which everyone may read 200: 252 hundred steps on SQLite, along the index of what everyone may read, beside 450 for the statistics. On Postgres 16 it was 2,770 pages after `ANALYZE` beside 2,882, by a read of the whole entries table, and 2,654 before it beside 75,744. So it costs no more than the count that the search makes already.
- **More than 200 folders** read the visible set once for each 200. A caller who names 10,000 folders that hold more than the ceiling, hidden entries counted, has it read up to 50 times. The reads end once more than the ceiling are held, and at the wall. The rows of the folders themselves could drive the read in its place; that would visit every hidden entry of a large folder.
- **Declined filters.** A bound that part 6 declines to spell, past 200 terms, and every exclusion are judged in Python (part 6, decision 7). A deep window then fetches rows that are dropped. They are held for one probe.
- **No lock** is taken, and nothing waits on a writer.

## Left as it is

- **A wide search does not turn exact when it runs long.** It is listed below.
- **A displayed score can differ between the rungs** for a whole caller. Scores are scaled over what each leg found, and the wide rung finds other files deep down (READ, `_fuse`, `search.py`). The rung changes only when the scope or the store does.
- **The number of chunks under the ceiling.** 10,000 very long files hold more than 100,000 chunks. The wall bounds the read. A count of chunks would cost the read it wants to avoid.
- **A partial caller's visible set** is read whole for each search. The plan leaves it open.
- **`globs_not` and `ext_not`** are not sent to the database. They thin a probe, and the leg deepens.
- **A query vector that holds a number that is not finite.** Postgres refuses it and SQLite finds no distance, as today.
- **The overlay**, its order and its budget.
- **`grep` and `glob`**: part 6.

## Tests

Each is written first and fails on `dev`, unless it says otherwise. `SCOPE_FLOOR` is patched where a test needs a wide scope. Tests marked "both engines" run on SQLite and on `ENGINE_LEGS`, which is the Postgres leg on 15 to 19. No test reads a clock; a deadline is planted.

`tests/storage/database/test_search.py`, a new class `TestAScopeRanksItsOwn`:

- `test_a_scope_with_one_matching_file_answers_that_file`, both engines, for a whole and a partial caller and for both rungs: 40 better files outside, `FUSION_K` at 4. One row and no record. This is the test that defines the part.
- `test_both_rungs_give_one_order`, both engines: the folder of the first probe, made smaller, 30 files inside and 200 better outside. The ten rows are equal for both rungs and both callers, with no record.
- `test_a_list_is_exact_past_the_ceiling`: `SCOPE_FLOOR` at 2, twelve listed files, and better ones outside. `chunk_ids_for` receives 12 ids. Ten rows, no record.
- `test_a_list_with_a_folder_keeps_the_ceiling`: the same list and a folder. `chunk_ids_for` is not called.
- `test_the_ceiling_is_the_floor_or_the_share`: `_scope_ceiling` at 0, 100,000,000 and 200,000,000 is 10,000, 10,000 and 20,000.
- `test_a_long_file_does_not_hide_the_rest_of_a_list`: one file whose chunks fill the vector window beside eleven others, with `VECTOR_DEPTH_FLOOR` at 5 and `VECTOR_DEPTH_FACTOR` at 1. The vector leg finds as many files as the limit asks.
- `test_a_deeper_probe_resolves_only_new_ranks`: the chunk ids passed to `_entries_for_chunks` over three probes do not overlap, and their union is the last ranking.
- `test_a_deep_search_stops_at_half_the_wall_with_one_record`: the second deadline is planted as passed. One word probe, one vector probe, the overlay is read, and one wall record.
- `test_a_deeper_word_probe_stops_between_its_statements`: the second deadline passes inside the second word probe, once in `chunk_ranking` and once in `_entries_for_chunks`, with `membership_budget` small. No further statement of that probe is sent, the vector leg sends one, and a pending file is in the answer beside one wall record.
- `test_a_deeper_ranking_that_is_cut_is_dropped`: `chunk_ranking` is replaced by one that answers the true ranking, and then, at the second depth, a ranking in another order with `completed` false. The hits are those of the first probe, each chunk once with its first score, and there is one wall record.
- `test_a_query_of_zeros_sends_no_vector_statement`, both engines: the embedder answers zeros for the query. No statement reads a distance, the word leg answers, and there is no `truncated` record.
- `test_the_chunk_ids_of_a_list_stop_at_the_wall`: `membership_budget` small and the wall planted between two chunks. One wall record, and rows from the ids read.
- `test_search_and_grep_agree_over_one_list`, both engines: for one word and a limit as long as the list, the two verbs answer the same set of files.

`tests/storage/database/test_search.py`, a new class `TestHiddenFilesMoveNoRung`, the leak tests, both engines:

- `test_hidden_files_beside_a_scope_change_nothing`, for a caller with grants and for one with no name on a mount beneath the root: 20 readable files, `SCOPE_FLOOR` at 100, and 0, 60 and 160 hidden files. Rows, scores, region counts, `legs`, `lexical_stats`, the records and the number of statements are equal for all three. No hidden path appears.
- `test_hidden_files_beneath_many_folders_change_nothing`, for the same two callers: 201 folders with one readable file in each, 1,200 readable files elsewhere, `SCOPE_FLOOR` at 500, and 0 and 400 hidden files in the folders. Rows, scores, `legs`, `lexical_stats` and the records are equal, and the exact rung ran in both.
- `test_hidden_files_that_make_a_folder_name_common_change_nothing`: the glob `**/a/**/b/**/c/**/d/**/e/**` beneath one folder, 20 readable files that match and 30 that lack `e`, `SCOPE_FLOOR` at 30, and 200 hidden files elsewhere beneath a folder named `e` or one named `a`. The two answers are equal, and the exact rung ran in both.
- `test_a_readable_file_past_the_ceiling_moves_the_rung`: 100 and 101 readable entries, directories counted. It shows that the test above can fail.
- `test_a_listed_hidden_file_and_an_absent_one_answer_alike`: a list with one hidden file and a list with one absent path. This one is green after part 6, and is kept green.

`tests/storage/database/test_vector_leg.py`:

- `TestTheWalk::test_the_exact_rung_carries_no_rights_clause`: a caller of 50 grants and a folder it reads. One vector statement. On `dev` the grants add statements or a clause.
- `TestTheWalk::test_the_exact_rung_says_that_it_is_exact`: with `serves` planted true, a partial caller on the exact rung answers `native_exact`, `cut` false, and a window that `widest` did not narrow.
- `TestTheWalk::test_two_short_lists_that_fill_the_window_are_not_the_end`: a partial caller on the wide rung, with `range_fence` taken off the SQLite profile, and with two grants. Each statement answers fewer rows than the window and together more, and an exclusion refuses the nearest. A second probe is sent.
- `TestTheWalk::test_a_whole_callers_walk_deepens_until_it_is_full`: with `VECTOR_DEPTH_FLOOR` and `VECTOR_DEPTH_FACTOR` patched low, three windows, each four times the one before, and no record.
- `TestTheWalk::test_a_stopped_vector_probe_keeps_what_the_leg_holds`: a list read in several id chunks, an exclusion that starves the first window, and the second deadline planted between two statements of the second. No chunk comes twice, no entry of the first probe is lost, and there is one wall record.
- `TestTheWalk::test_a_deeper_vector_probe_holds_no_refused_row`: an exclusion that refuses all but three files, over two windows. A spy on `_nearest` counts what it is handed for the second window: the rows that the second statement answered, and at most the three admitted rows of the first probe. The three files answer.
- `TestTheWalk::test_no_reread_begins_after_half_the_wall`: `serves` planted true, a partial caller, the second walk answers one row short, and the second deadline passes with it. No exact statement is sent, the rows are those of the first probe, and there is one wall record.
- `TestTheWalk::test_chunks_without_a_distance_end_an_exact_read`, both engines: ten of 40 stored vectors are set to zeros and the window is 32. One probe, 30 hits.

`tests/storage/database/test_pathterms.py`, class `TestScopeBounds`, which part 6 makes:

- `test_readable_ids_agree_with_ids_judged_by_rights`, both engines: for folders, for 201 folders, for a list beside a folder and for joins of one, four and five terms, `readable_ids` is what `view.holds` keeps of the entries whose path the bound admits. The callers are one with grants, one with no name, and one with an own folder.
- `test_readable_ids_stop_at_the_ceiling`: 40 readable entries under a ceiling of 10 answer `None`, and the rows fetched are 11.

Part 5's `TestTheWalk::test_a_whole_callers_short_walk_is_cut_and_not_deepened` and `test_a_second_probe_held_back_by_the_widest_window_is_cut` hold the ends of a walk in decision 5, and stay as they are.

Existing tests that change:

- `test_search.py::TestScope::test_globs_take_the_narrow_rung` (`:389`): the spy takes `chunk_ids_for`'s new argument and answers a pair.
- `test_search.py::TestScope::test_a_wide_scope_takes_the_probe_rung_and_answers_identically` (`:404`) and `test_a_small_scope_under_a_wide_parent_takes_the_exact_rung` (`:535`): patch `SCOPE_FLOOR`.
- `test_search.py::TestProbes::test_a_wide_rung_that_runs_short_deepens_then_records` (`:620`) and `test_a_narrow_rung_with_a_full_window_records_it` (`:634`): both become tests that the page is filled with no record. The first patches `PROBE_DEEPEN` to 1, which would now never end; it drops that patch.
- `test_search.py::TestOverlay::test_the_overlay_reads_the_shared_scan_tier_budget` (`:812`): `SCOPE_ID_BUDGET` leaves the expected set.
- `test_vector_leg.py::test_the_narrow_rung_merges_per_chunk_lists_and_the_wide_rung_gates` and `test_the_wide_rung_deepens_once_when_the_gate_starves_it`: patch `SCOPE_FLOOR`, and the second loses "once" from its name.
- `test_vector_leg.py::test_partial_view_vector_leg_judges_by_clause_or_fenced_visible_set_and_matches_model_validate`: its narrow case expects no clause.
- Two tests that part 5 adds: `TestTheWalk::test_the_rung_of_a_scope_tells_nothing_of_hidden_files` and `test_an_exact_read_is_deepened_on_either_rung`. They patch `SCOPE_FLOOR`. In the first both stores now take the exact rung, with `native_exact` and 20 hits. The equality they assert stays.

## Scope

**In.**

- `src/vfs/storage/backends/database/search.py`: `_scope_ids`, `_scope_ceiling`, `_lexical_leg`, `_LexicalRead`, the loop of `_vector_leg`, `_entries_for_chunks`, the constants, the records and the docstrings.
- `src/vfs/storage/backends/database/lexical.py`: `chunk_ids_for` alone.
- `src/vfs/storage/backends/database/pathterms.py`: the method `ScopeBounds.readable_ids` alone.
- The three test files above.
- `context/standards/mutant-ledger.md`, row I2 (`:187`), which quotes the condition that goes.
- `documentation/reference/shell.md`, `documentation/reference/python-api/results.md`, and `src/vfs/base.py`, the docstring of `search`.

**Out.**

- How a scope becomes ids for a caller who reads all of it, and `grep` over a list: part 6.
- The walk, its settings and its cut: part 5.
- The word ranking: part 4.
- Naming files that the index refuses: part 9.
- A path-ordered numbering of chunks, which would make a folder a range of them: the open pull request the plan names.

## What the docs must say

- `documentation/reference/shell.md`, the two paragraphs on a list and the one on `glob` after them (`:299-309`): the listed paths are read by path, tens of thousands to a statement, and the time follows the list and not the store. The measured seconds go. The sentence on the wall and its example stay. The advice to hand over a directory stays.
- The docstring of `VirtualFileSystem.search` and its async twin: after the sentence on `paths`, "The files beneath `paths` are ranked among themselves. An answer shorter than `limit` with no `truncated` error holds every file beneath them that the search matched, by its words or by a vector that the last index pass stored." It names the kind of error because a mount with no embedder adds a note to `errors` on every search (READ, `embed.py:667`).
- `documentation/reference/python-api/results.md`, at `legs`, in the sentence that part 5 writes: `tier` is the read the leg took. A scope of which the caller may read few entries, and a list of files, are read exactly and say `native_exact`. The words "whatever the scope" go.
- The module docstring of `search.py`: the paragraph on the ladder is rewritten around the readable count, the list with no ceiling, the deepening and the second deadline.
- The docstrings of `_vector_leg`, `_entries_for_chunks`, `chunk_ids_for` and `PROBE_DEEPEN`. That of `_vector_leg` says that a window is held whole, and names the narrower fetch as the direction.

## Earlier decisions this reverses

- **The budget of 5,000 entries and the single deeper probe**, in the module docstring of `search.py` (`:19-29`).
- **Part 5, decision 7, "The narrow rung follows the same rules"**, and in decision 6 the paragraph that has a partial caller's exact rung answer `native_ann`. Decision 4 here gives the reason.
- **Part 5's second probe as the last one**, for walks and exact reads alike, and its cost of two probes.
- **Part 5's sentence in the page of results** that `tier` is chosen whatever the scope.
- **Part 6, decision 11**, which was written to hold until this part.
- **The plan's starting share** of one hundredth, by the leave the plan gives.

## Not checked

- No probe ran at 100,000,000 chunks. The figures there are arithmetic on part 5's page counts.
- The prototype ran on `dev`. Parts 4, 5 and 6 are not built, so the walk with part 5's settings, `ScopeBounds`, and the statements of a real tested spelling were not run together with this rule. The first prototype kept today's test for "nothing left". The later one has the test of decision 5 and a planted second deadline, and it does not stage a cut inside `chunk_ranking` or a reread, which need parts 4 and 5.
- The page counts of repeated walks and rereads are arithmetic on part 5's figures.
- The page counts on Postgres are for one-chunk files with no embedder. The vector leg was not costed again.
- Postgres 15 and 17 to 19 were not run.
- The memory of a very deep ranking is an estimate. That of a deep vector window was measured at 4,000 rows with short paths, and is arithmetic past that.

## Choices to confirm

- **The ceiling's share.** Options: one thousandth, taken; the plan's one hundredth; or 10,000 with no share. Taken because the wide rung is cheaper at one hundredth, by about 40 times for the vector leg. With no share the rule would be simpler and equal up to 100,000,000 chunks. It is one constant, and easy to change.
- **A list of files with no ceiling.** Options: exact at any length, taken; or under the ceiling like a folder. Taken because the caller named each file, and `grep` does the same. The cost is a call of up to 72 MB for the longest list the shell takes.
- **Counting only readable entries**, at one more statement for a partial caller, and more past 200 folders. Options: this, taken; or the count without rights, with part 5's imitation on the exact rung. Taken because the other lets hidden files change the word leg's scores, which no imitation covers.
- **Half the wall for deepening.** Options: half, taken; the whole wall; or a quarter. Taken as `grep` has it. The whole wall would leave no time for files written since the last pass.
- **No turn from wide to exact.** A wide search that has gone deep could read its scope exactly for the time left. Options: leave it, taken; or build it. Taken because it adds a third path to test, and the record tells the caller to narrow the scope. It can be added later with no change to an answer that is complete today.

## One line

A search ranks a scope's own files, exactly where the caller may read at most 10,000 of its entries or named each file, and otherwise by going deeper until the page is full, nothing is left, or a record says why it stopped.
