# Lifting the cap keeps the order of files, about triples the regions, and makes the MCP reply drop whole files

Study 02, on the tree at `59b5d7fe`. Nothing under `src/` was edited: the cap was lifted at run time by assigning the lexical leg's constant and giving the mount `Ranker(aggregate=MaxP(10**9))`. The scripts are in `spikes/02/`.

READ means read in the tree. EXECUTED means a script ran and the claim reports its output. INFERRED means reasoned from those. Line numbers are those of `59b5d7fe`. A path given as `search.py` is `src/vfs/storage/backends/database/search.py`.

The answer: on one mount, lifting the cap changes no file's place and no file's score. An ordinary answer of ten files goes from 26 regions to 62 at the median and from 30 to 326 at the most. No statement is added. What then bounds an answer is the ranking depth alone, 4,000 lexical chunks plus the vector leg's, and that bound was reached: 4,000 regions and 7.9 MB of text for five files. The cost that matters is in the reply. The MCP reply keeps a file whole or not at all and stops at the first that does not fit, so 32 of 100 ordinary answers lost files, 127 files of 1,000, and the five-file worst case reached the agent with no file at all. The evidence supports a total of regions for the whole answer, about 64 at the default limit, recorded when it cuts.

## 1. The findings

1. **The cap lives in two places and they do not agree.** The lexical leg cuts to the constant. The answer cuts to the ranker's own number. The vector leg cuts nothing. A mount declared `MaxP(5)` with no embedder carries at most 3 (EXECUTED `bounds.py`), so the declared setting cannot raise the lexical leg today.
2. **One mount's order is safe.** The order of files and every file's score were equal in 100 of 100 queries on the lexical leg at limit 10 and at limit 50, and on both legs at limit 10 (EXECUTED `ordinary.py`).
3. **A merge of two mounts is not.** The merge scores a file by the regions it carries, so more regions can move it. The merged order changed in 1 of 40 queries with the lexical leg and in 15 of 40 with both legs (EXECUTED `merge.py`). The recorded pin of the merge fails (EXECUTED, section 8).
4. **The regions themselves can change, not only grow in number.** With both legs, the first three regions differed for 102 of 1,000 files. The lexical leg's cut hid part of a chunk's score from the fusion.
5. **The reply is where an unbounded answer does harm.** The library's caller gets everything. The agent gets fewer files than today.
6. **Neighbours are common.** Merging touching regions would cut the count by 54% on the lexical leg and 46% on both legs.
7. **A pending file is untouched by lifting the cap.** It answers one region of the whole document, at any cap.

## 2. The code path

Every site that reads or documents the cap, and whether it changes when the cap goes. All READ.

| Place | What it does | Change |
|---|---|---|
| `src/vfs/storage/ranking.py:66-67` | `TOP_CHUNKS = 3`, "chunk regions an entry carries by default" | yes |
| `src/vfs/storage/ranking.py:217-235` | `MaxP(chunks_per_entry=TOP_CHUNKS)`: the default, the refusal below 1, equality, hash, repr | yes |
| `src/vfs/storage/ranking.py:416` | `Ranker` takes `MaxP()` when given none | follows |
| `search.py:150`, `:596` | the lexical leg's cut, on the constant and not on the ranker | yes |
| `search.py:551-552` | docstring: "its best `TOP_CHUNKS` chunks" | yes |
| `search.py:502-505` | the answer's cut, `ranker.aggregate.chunks_per_entry` | yes |
| `search.py:485-487` | the list of chunk texts to read, taken before the answer's cut | yes, if a total bound is chosen: it belongs before this line |
| `search.py:715` | the vector leg appends every ranked chunk | no |
| `search.py:67-73` | module docstring: "each entry's top chunks from either leg" | yes |
| `search.py:927-965` | `_fuse`: chunks fused under the entries' range, best first | no |
| `search.py:974-990` | `_chunk_texts`: one keyed read for each 32,668 ids | no |
| `search.py:993-1042` | `_observe`: builds regions, one preview each, on the event loop | no, but see section 3 |
| `search.py:885` | the overlay's one region with id -1 | only if pending files change (section 7) |
| `src/vfs/rerank.py:135`, `:280`, `:311`, `:349-352` | the merge scores, counts and rescales every region of a row | no code need; behaviour moves (section 5) |
| `src/vfs/results/render.py:1377` | one hit, with all its regions, is one block | yes, or a bound upstream |
| `src/vfs/results/render.py:694`, `:703` | the reply's fit keeps whole blocks | the same decision |
| `src/vfs/results/preview.py:106` | docstring: "a 10-entry page of 30 regions costs one to two milliseconds" | yes |
| `src/vfs/models/entry.py:793` | `SearchHit`: "`regions` are its best regions, best first" | wording |
| `documentation/reference/python-api/results.md:96` | "`regions` are the parts of the entry that earned the score, best first" | says no number; should say what bounds them |
| `documentation/reference/glossary.md:185` | the same in the glossary | the same |
| `documentation/reference/python-api/ranking.md:16` | renders the docstrings of `vfs.ranking`, `MaxP` among them | follows the docstring |
| `tests/storage/database/test_search.py:336`, `:1612` | regions equal to `TOP_CHUNKS` | yes |
| `tests/storage/database/test_vector_leg.py:181-183` | three regions from the vector leg | yes |
| `tests/storage/test_ranking.py:98-104`, `:166-167` | `MaxP(3)` as the default, its repr, its refusal of 0 | yes |
| `tests/fixtures/ranking/vfs_native/top10_merge.json` | the merged order, recorded with three regions a file | yes, recorded again |

`MaxP` is public, listed in `ranking.py`'s `__all__`. `TOP_CHUNKS` is not. The memory, SQLite and Postgres backends share the one search module; no other backend ranks files. `src/vfs/manual_search.py:258` gives a connected tool one region and has no cap.

The shell's `search` prints paths only (`src/vfs/shell/programs.py:167-168`), so a shell line, and the MCP `cli` tool that runs one, shows no region at any cap. The MCP `search` tool is the surface where an agent reads regions.

## 3. What bounds an answer with no cap

**The ranking depth is the only bound, and it is larger than 1,000.** The lexical leg ranks `FUSION_K = 1000` chunks. When that window is full, the scope is wide and fewer files than the limit were found, it ranks 4,000 (`search.py:370-405`). A few large files are exactly the case that finds too few files. The vector leg ranks `max(10 × limit, 100)` chunks and four times that on its second probe (`search.py:411`, `:691-702`). The two add. At the default limit that is at most 4,000 + 400 chunks. At the MCP ceiling of 1,000 files it is 4,000 + 40,000 (INFERRED; the second figure was not built). A file is indexed only to 2 MiB (`src/vfs/storage/backends/database/indexing.py:124`), which was 1,066 chunks in the files built here.

Worst cases, built (EXECUTED `worst.py`, and `pg.py` for the second case). Every chunk holds the query's one word. "Drawn" is `to_str()` with no budget, in characters.

| Case | Cap | Regions | Region text | Texts read | Statements | Drawn | MCP text | Files in the reply |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| One 2 MiB file, nine small, lexical | 3 | 12 | 6 KB | 12 | 9 | 1,398 | 1,398 | 10 of 10 |
| | none | 1,000 | 1.95 MB | 1,000 | 9 | 184,071 | 954 | 9 of 10, the big file lost |
| Five 2 MiB files, lexical | 3 | 15 | 30 KB | 15 | 12 | 3,193 | 3,193 | 5 of 5 |
| | none | 4,000 | 7.91 MB | 4,000 | 12 | 744,018 | 500 | **0 of 5** |
| One 2 MiB file, nine small, both legs | 3 | 12 | 6 KB | 103 | 10 | 1,243 | 1,243 | 10 of 10 |
| | none | 1,016 | 1.98 MB | 1,016 | 10 | 186,882 | 789 | 9 of 10, the big file lost |
| Five 2 MiB files, both legs, limit 1,000 | 3 | 15 | 30 KB | 5,330 | 13 | 3,045 | 3,045 | 5 of 5 |
| | none | 5,330 | 10.48 MB | 5,330 | 13 | 991,460 | 336 | **0 of 5** |

- Postgres gave the same counts as SQLite for the five files, the 12 statements included.
- The statements do not grow. The read of the texts is one statement until an answer carries more than 32,668 chunks.
- The vector leg's chunks are read today whether or not they are carried. The last case reads 10.48 MB at a cap of 3 to carry 30 KB.
- The rows that name each ranked chunk's file are read at full depth today, so lifting the cap adds nothing there.
- Building the regions runs on the event loop, one preview each. One indicative clock: 4,000 regions held the loop for 73 ms, against 0.6 ms for 15 (EXECUTED `loop.py`).

**The budgets that exist act on the reply and not on the answer.** The reply's text is cut to 32,768 characters and its JSON to 4 MiB (`src/vfs/results/cut.py:29`, `src/vfs/mcp/budgets.py:47`). A cut is recorded, with one truncated warning that counts the files left out. There is no budget on the answer a Python caller receives, and none on the bytes of the read of the texts.

**The reply's budget turns more regions into fewer files.** A hit is one block. The fit keeps whole blocks and stops at the first that does not fit. A region draws about 370 to 420 characters on the repository's files, so a file of about 80 regions fills the budget alone. When that file is first, the reply holds nothing but the truncation marker and the warnings. The whole reply text of the five-file case is `[output truncated: 743633 characters removed, 5 rows remaining; scope with paths, add ext or globs, or lower limit]` and two records. The hint's advice to lower the limit cannot help there.

`to_str(budget=32768)` cuts inside a hit, and in the same case shows about 175 regions of the first file and none of the others. So a cut by line alone would still hide the lower files.

## 4. The ordinary answer

The corpus is the repository's own text: 4,733 files (Markdown, Python, Rust, TypeScript, Svelte, TOML, SQL and YAML, without the ranking fixtures), 82 MB, 52,103 chunks. A file has 5 chunks at the median, 27 at p90, 65 at p99 and 345 at the most, and 11.0 on average, close to the ten a file of the reference deployment. The 100 queries are the harness's 40, 20 common words, 20 phrases and 20 identifiers. Vectors are the deterministic hashing embedder's at 64 dimensions. EXECUTED `build.py`, `ordinary.py`.

| Limit 10, 1,000 files answered | Lexical, 3 | Lexical, none | Both, 3 | Both, none |
|---|---:|---:|---:|---:|
| Regions a file: median, p90, p99, max | 3, 3, 3, 3 | 5, 17, 58, 111 | 3, 3, 3, 3 | 4, 14, 44, 76 |
| Regions an answer: median, p90, max | 26, 29, 30 | 62, 143, 326 | 27, 29, 30 | 59, 108, 192 |
| Region text an answer, KB: median, p90, max | 45, 50, 56 | 106, 237, 621 | 42, 49, 52 | 97, 180, 316 |
| Drawn characters: median, p90, max | 10,780, 12,683, 14,528 | 24,364, 53,889, 126,009 | 10,423, 12,023, 14,744 | 22,934, 41,473, 69,011 |
| Structured JSON of the reply, KB: median, max | 63, 75 | 127, 231 | 60, 72 | 127, 215 |
| Chunk texts read, mean | 25.9 | 78.2 | 30.2 | 67.6 |
| Statements, median | 9 | 9 | 10 | 10 |
| Replies cut | 0 | **32** | 0 | **22** |
| Files left out of replies | 0 | **127** | 0 | **74** |

With 100 queries the p99 of an answer is the maximum, so the table gives the maximum. About 60% of files have more than three ranked chunks (610 and 587 of 1,000). The structured JSON is that of the files the reply kept.

The fewest files a cut reply kept was one of ten. For the query `mount` on both legs the fourth file held 76 regions, and the reply ended after three files at 7,475 characters, with three quarters of its budget unused.

At limit 50 on the lexical leg the reply is already cut today: 99 of 100 replies, with 3,153 of 5,000 files kept. With no cap the same number are cut and 1,433 files are kept. The most regions in an answer there was 801.

## 5. Order and score

**Files.** Each leg takes a file's score from its best chunk before any cut (`search.py:595`, `:712`), and the files are fused from those scores alone (`search.py:938-957`). The cut list of chunks enters neither. The runs agree: order and scores equal in every query of the three single-mount runs.

**Regions.** A file's chunks are fused by the same weights as files, sorted by fused score, and ties go to the lower chunk id (`search.py:958-964`). Each is then multiplied by the file's shown score over its fused score (`search.py:1013-1016`). Regions were best first in every file of the single-mount runs.

- A lexical chunk is scaled by the range of the files' scores and clamped at 0 (`search.py:946`). A chunk that scores no higher than the lowest file reads 0.0. That is rare: 2 of 7,815 regions on the lexical leg and 8 of 6,757 on both.
- **A chunk only one leg ranked gets nothing from the other.** Its score is that leg's share alone, at most half with the default weights. This is so today.
- **The lexical cut manufactures that case.** A chunk fourth in the lexical leg and also ranked by the vector leg is fused today as if the lexical leg had never seen it. With the cut gone it gets both shares, and it can enter the first three. That is why 102 of 1,000 files show different first regions with both legs. With the lexical leg alone, the first three were the same for all files.
- **The best region does not always carry the file's score, and did not before.** The best lexical chunk and the best vector chunk of a file can be two chunks, and the file's score is built from both. With both legs, the first region carried the file's score for 519 of 1,000 files, at either cap. `src/vfs/models/entry.py:486-489` says it always does.

**A merge of mounts.** `BM25Rerank` scores a file by the best of the regions the file carries (`src/vfs/rerank.py:135-136`). Three regions chosen by one mount's fusion need not hold the chunk that scores best under the merged statistics. EXECUTED `merge.py`, the golden corpus split in two mounts, limit 10:

| | Lexical, 3 | Lexical, none | Both, 3 | Both, none |
|---|---:|---:|---:|---:|
| Regions scored again a call | 138 | 398 | 168 | 563 |
| Characters tokenized again a call | 220,999 | 633,054 | 258,472 | 876,873 |
| Hits whose regions are not best first | 17 of 400 | 108 of 400 | 149 of 400 | 327 of 400 |
| nDCG@10 | 0.7524 | 0.7544 | 0.7346 | 0.7424 |
| Merged order unchanged by the cap | | 39 of 40 | | 25 of 40 |

The merge asks each mount for three times the limit and drops most of it, so it pays for regions no caller sees. It writes new scores on the regions and does not sort them again (`src/vfs/rerank.py:349-353`). The docs say regions are best first; after a merge they are not always, today, and lifting the cap makes that common.

**A file's score as a sum, for information.** EXECUTED `sump.py`, on the golden set of 200 documents, 1,540 chunks and 40 queries, over the lexical chunk ranking. The first row reproduces the recorded baseline of 0.7589.

| A file's score | nDCG@10 | MRR@10 | Recall@10 |
|---|---:|---:|---:|
| Best chunk (today) | 0.7589 | 0.9833 | 0.4134 |
| Sum of the best 2 | 0.7770 | 0.9708 | 0.4118 |
| Sum of the best 3 | 0.7648 | 0.9688 | 0.4081 |
| Sum of the best 5 | 0.7474 | 0.9708 | 0.3991 |
| Sum of all | 0.6269 | 0.8521 | 0.3504 |
| Best, plus half the second, a quarter of the third, and so on | 0.7775 | 0.9833 | 0.4178 |

Summing everything a file carries is much worse. A small, falling share of the next chunks gained 0.019, which the harness's own paired test marked significant. That is 40 queries over one small corpus of the project's own documents, and too little to change the score on.

## 6. Neighbours

Two regions are neighbours by line when the second starts no later than the line after the first ends. By place they are chunks n and n+1 of the file. EXECUTED `ordinary.py`, limit 10.

| | Regions | Neighbour pairs, by line | Spans if merged, by line | Neighbour pairs, by place | Spans if merged, by place |
|---|---:|---:|---:|---:|---:|
| Lexical, 3 | 2,590 | 553 | 2,037 | 550 | 2,040 |
| Lexical, none | 7,815 | 4,225 | 3,590 | 4,144 | 3,671 |
| Both, 3 | 2,611 | 435 | 2,176 | 427 | 2,184 |
| Both, none | 6,757 | 3,137 | 3,620 | 3,066 | 3,691 |

Merging cuts the count materially, to about 3.6 spans a file. It does not bound the text: in the worst case a file whose every chunk ranks would merge to one span of 2 MiB (INFERRED). It also changes what a region is. Today a region is one indexed chunk with that chunk's score, and the merge of mounts scores each region's text as one document against the corpus's average length. A span has neither.

## 7. Pending files

**Today.** A file with stored words is scored a chunk at a time and takes its best chunk's score. The scores of its other chunks, and the place of the best one, are dropped (`search.py:884-885`). The answer has one region: line 1 to the last line, no `content`, and one preview cut from the best window of the whole live body (`search.py:1017-1020`). A pending file of 17 matching chunks answered `(1, 1600, None)` with a preview at line 16, at a cap of 3 and at no cap. After a rebuild the same file carried 17 regions with no cap (EXECUTED `pending.py`). So with no cap, the same file goes from one region to all of them when a pass runs.

**What it would take.**

1. Keep every scored document of a file in `_overlay_hits`, with its place: the document's number less the file's first. A chunk's number already gives its place (`src/vfs/models/fresh.py:104-109`). The scores are already computed for every matching document, so this costs no more ranking.
2. Tell apart a chunk by place, a whole document and an indexed chunk id. Three sites read "below zero" as "whole document" (`search.py:489`, `:983`, `:1017`).
3. Cut the live body with the plain splitter once the order is settled. The body is already read for the preview (`search.py:495`). Piece n gives the text and lines of chunk n. In the run every ranked place named a piece that holds the query's word.

**What would be wrong or risky.**

- **The body can differ from the words.** The words name a hash; the body is read later in the call. The docstring at `search.py:769-773` accepts this for a preview. For regions it would put scores on lines they do not belong to, or name a piece that does not exist. The body's hash must be compared with the one the words name, and a mismatch answered whole.
- **The lines will move.** The words are cut by the plain splitter and an index pass cuts by grammar. Of the 4,726 repository files that can have words, 3,939 are cut differently, and 11,892 of 55,813 plain chunks sit at an indexed chunk's lines (EXECUTED `pending.py`). A pending file's regions would be right for its text and different after the pass.
- **A bulk write has no words.** Words are made for calls of at most 100 files, 256 KiB a body and 1 MiB a call (`src/vfs/models/fresh.py:51-57`). A 10,000-file batch has none, and its files would still answer whole.
- **The overlay has no ranking depth.** It ranks every matching document (`search.py:884`). A pending file is bounded only by its size, so a total bound on the answer is needed there too.
- **The split is CPU work.** It belongs on the offload pool, for the pending files that answer and no others.

## 8. Costs at the reference deployment, and the tests that hold the number

At 150,000 verb calls a day and `search` under a tenth, a day has fewer than 15,000 searches. The table multiplies the means of section 4 by 15,000. INFERRED, but for the last row.

| Added by no cap | A search | A day |
|---|---:|---:|
| Chunk rows read, lexical | 52 | 780,000 |
| Chunk rows read, both legs | 37 | 560,000 |
| Text read, lexical | 88 KB | 1.3 GB |
| Text read, both legs | 62 KB | 0.9 GB |
| Statements | 0 | 0 |
| Worst lexical call, built | 4,000 rows, 7.9 MB | |

The read is by primary key and in proportion to what is returned. It is bounded by the ranking depth and never by the size of the corpus. The mean is small. The tail is not: a common word over a few large files costs every such call 8 MB of rows, 4,000 previews on the loop, and an answer the reply then throws away.

**The tests.** With the cap lifted by a plugin, five tests of the search, vector, ranking, rerank, merge, MCP tool and render files failed, and 478 passed (EXECUTED `lift_plugin.py`): `test_a_long_entry_carries_its_best_chunks_with_distinct_bounds`, `test_an_entry_with_one_chunk_gone_answers_whole`, `test_a_long_entry_carries_several_chunks_from_the_vector_leg`, `test_defaults_identity_and_repr` and `test_the_merge_ordered_top10_pin_holds_on_two_sqlite_mounts`. None of those files' tests failed for a file lost from a reply.

## 9. The bounds, compared

Each bound was applied to the 100 uncapped answers of section 4 and the reply was made again (EXECUTED `bounds.py`). Under a total, every file keeps its best region, and the room left goes to the best-scored regions of the whole answer, whichever files they are in. "Drawn" counts a region's preview and 120 characters for its line. The first figure is the lexical leg's and the second is both legs'.

| Bound | Most regions | Most text, KiB | Answers the bound cut, of 100 | Files with every region, of 1,000 | Replies cut | Files lost from replies |
|---|---:|---:|---:|---:|---:|---:|
| None but the ranking depth | 326 / 192 | 606 / 308 | 0 / 0 | 1,000 / 1,000 | 32 / 22 | 127 / 74 |
| 50 regions an answer | 50 / 50 | 98 / 93 | 69 / 62 | 534 / 561 | 0 / 0 | 0 / 0 |
| **64 regions an answer** | 64 / 64 | 125 / 120 | 47 / 44 | 660 / 702 | 0 / 0 | 0 / 0 |
| 100 regions an answer | 100 / 100 | 196 / 186 | 24 / 16 | 829 / 910 | 27 / 20 | 77 / 45 |
| 128 regions an answer | 128 / 128 | 251 / 232 | 12 / 5 | 910 / 970 | 32 / 22 | 117 / 70 |
| 64 KiB of text | 45 / 45 | 63 / 63 | 84 / 79 | 409 / 448 | 0 / 0 | 0 / 0 |
| 128 KiB of text | 83 / 85 | 127 / 127 | 36 / 30 | 742 / 811 | 9 / 6 | 15 / 12 |
| 24,000 drawn characters | 78 / 76 | 152 / 131 | 54 / 51 | 622 / 664 | 0 / 0 | 0 / 0 |
| 28,000 drawn characters | 91 / 90 | 178 / 150 | 44 / 39 | 691 / 746 | 0 / 0 | 0 / 0 |
| 3 a file (today) | 30 / 30 | 54 / 50 | 98 / 100 | 390 / 413 | 0 / 0 | 0 / 0 |

What the numbers support:

1. **No bound beyond the depth is not safe for an agent as the reply stands.** It loses about one file in eight of an ordinary lexical answer, one in thirteen with both legs, and every file of the worst one.
2. **A total of regions, about 64 at limit 10, is the bound the evidence supports.** No ordinary reply lost a file, and more than half the answers were not cut at all. It is not a cap for each file: one file may hold 55 of the 64. It can be applied on scores alone, before the texts are read, so it also bounds the rows, the bytes and the previews: 64 rows and about 128 KB of ASCII text at the most, in place of 4,000 and 7.9 MB.
3. **A total of bytes is the weaker choice.** The size of a chunk is not known until it is read, so the bound cannot limit the read without a first look at the sizes. Text bytes also track the reply poorly: 128 KiB still lost files. Drawn characters track it best, but they tie the storage's answer to one renderer.
4. **The total must follow the limit.** Every file needs its best region, so 64 is a value for limit 10 and not a constant. At limit 50 the reply loses files today at three a file, and no larger total repairs that.
5. **The reply needs its own guard.** The total makes the harm rare, not impossible: 64 regions with previews at the 480-character ceiling and long paths draw more than 32,768 characters (INFERRED). A fit that shortens a hit's list of regions before it drops a hit closes that. A cut by lines alone does not, since the first file would take the room.
6. **The cut needs a record.** `search` already writes a truncated warning for its other cuts (`search.py:509-514`). Close to half of ordinary answers would carry this one, which argues for a quieter fact, such as a count of ranked chunks beside the hit, over a warning on each.

## 10. Not checked

- A real embedding model. The hashing embedder follows words, so a semantic model may rank other chunks and change the counts for both legs.
- A corpus of the reference size. The depth of 1,000 is 2% of this corpus's chunks and a hundred-thousandth of the reference deployment's. Whether a file then holds more or fewer of the ranked chunks was not measured.
- The vector leg's second probe at limit 1,000, whose 40,000 chunks are reasoned from the code.
- The bounds of section 9 at limit 50, on a merge, and on the built worst cases.
- Pending files under a total bound, and the cost of splitting their bodies in a search.
- The BEIR sets, which are not in the cache and need a download. `scripts/fetch_beir.py` fetches them, and `sump.py` would need its corpus changed to read them.
- A file's score as a sum on both legs, on a merge, or tuned.
- Partial views of a caller with grants, where the lexical leg ranks over the visible chunks. The cut sits after that and is the same code.
- Postgres for anything but the five-file case, and the full test suite with the cap lifted.
- How an agent uses more regions, which is what the reply's size is weighed against.
