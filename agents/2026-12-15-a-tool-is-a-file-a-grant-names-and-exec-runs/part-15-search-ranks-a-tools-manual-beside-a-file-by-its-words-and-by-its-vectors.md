# `search` ranks a tool's manual beside a file, by its words and by its vectors

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed, and nothing is built. It is part 15 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it has no source among the earlier directories: the plan first took ranked search over the tool catalogue as after 0.1.0, and three rulings of 2026-12-15 put it in. The rulings are that a `search` that names no path returns tools beside files; that `grep` and `glob` find a tool when their `paths` name a tool directory, as parts 4 and 11 have it; and that a manual is ranked by its words and by its vectors. Every claim about the tree below is read on `dev` at `c279eb26`, and every result quoted from a run is from [the probe](probes/part_15_what_search_answers_today_and_what_one_more_answerer_of_the_merge_hands_over.py), whose [output](probes/part_15_output.md) is beside it. `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: no decision changed, and the reversal of part 2's earlier decision 7 now names `/tmp`. The probe was run again on the merged tree and printed what it printed before, the nine statements of a warm search included. The restated text has not been reviewed. The probe's last two sections are a sketch of the rules below and not the build. The text was written when a tool's address was `/.vfs/bin/<name>`; a ruling later the same day laid the root out with Unix names, and every address below was changed to it, so the heads are `/bin` and `/mcp` by [part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md). What the probe ran, it ran at the earlier addresses, and those lines keep them.

## The outcome wanted

An agent that does not know which tool it needs finds one by searching, with the verb it already uses for files.

- `search "send an email"` with no path answers one ranked list that holds files and tools together. A tool's row is at the tool's own path, `/bin/send_email` or `/mcp/mail/tools/send`, and its region is the tool's manual.
- `search "send an email" /bin` ranks the registered tools alone, and `search "geocode" /mcp/maps` one connected server's.
- A manual is ranked by its words, with the tokenizer and the formula the lexical index uses, and by its vector, where the file system holds an embedder for tools.
- A tool the caller may not read is not ranked, counted or scored against. The answer is the one a file system without that tool gives.
- `grep` and `glob` find a tool when they are scoped to a tool directory, as parts 4 and 11 have it. A `grep` that names no path reads no manual.
- No tool is stored. Nothing is added to a write, an index pass or a rebuild.

## Builds on

- **`search` and its merge**, on `dev`: where more than one mount answers, each is asked for `min(3 * limit, 256)` rows and the kernel merges them with one BM25 over the text that came back, and "never changes the order a mount gave its own rows" (`src/vfs/base.py:2287-2291`, `src/vfs/rerank.py:1-14`, `:47-53`, `:201-213`). The merge sums the statistics each answer exports (`rerank.py:288-303`).
- **The lexical formula**, on `dev`: `tokenize`, `idf` and `term_weight` of `src/vfs/models/lexical.py` (`:160`, `:200`, `:205`).
- **The cosine kernel**, on `dev`: `cosine_topk` of `src/vfs/models/vector.py` (`:316-335`), the Rust kernel that is "the referee of the vector leg".
- **The fusion a mount declares**, on `dev`: `Convex`, `min_max` and `unit_cosine` of `src/vfs/storage/ranking.py` (`:89`, `:94`, `:123-155`).
- **The embedding provider seam**, on `dev`: `EmbeddingProvider`, with `embed_query` and `embed_documents` and the caps one request stays inside (`src/vfs/embedding/provider.py:58-91`).
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**, drafted and not built: `rungs_at`, by its decisions 2, 4, 7 and 8.
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: the catalogue's immutable snapshot (decision 6), the manual built once at installation (decision 8), how a read of the head is admitted (decision 9), the manual's row (decision 10), "a name the caller may not list is answered exactly as a name that is not registered" (decision 11), and who is asked for a rung (decision 14). This part reverses the last sentence of its decision 15.
- **[Part 11](part-11-a-connected-mcp-server-is-a-directory-listed-and-read-by-the-callers-rung-and-nothing-is-called.md)**, drafted and not built: a server's immutable snapshot and its manuals (decisions 18 and 32), a read that never waits on a walk (decision 21), the warning for a server that is down (decision 22), the rows by rung (decision 25) and the cleaning of a peer's text (decision 33). This part reverses the last clause of its decision 31.
- **[Part 13](part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md)**, drafted and not built: each caller of a per-caller server reads its own snapshot, and "a listing from above opens nothing" (decision 25).
- This part is built after part 4. Its half for a connected server is built after part 11, and after part 13 where a server acts as its caller.

## Terms

- **Head.** One of the two directories the router serves from memory: `/bin` and `/mcp`.
- **Answerer.** Something that hands the kernel's merge one ranked answer of its own: a mount today, and after this part each head.
- **Manual.** The text a tool's path reads as, by part 4's decision 8 and part 11's decision 32.
- **Words leg.** The ranking of manuals by BM25 over their words.
- **Vector leg.** The ranking of manuals by the cosine of each manual's vector with the query's.
- **Tool embedder.** The embedding provider that makes those vectors.
- **Region text.** The part of a manual a hit carries and a vector is made from: the manual from its first line, to `TOOL_REGION_BYTES`.

## What the code does today

Run on 2026-12-15 on the default file system with a second storage mounted at `/data`, three files written.

- **`search` reaches mounts and nothing else.** With no path it answered a file of each mount, and the merge's record named the two mounts, a depth of 30 and one reranker, `BM25Rerank()`. Scoped to `/.vfs`, to `/.vfs/bin`, to `/.vfs/bin/publish` and to `/.vfs/mcp`, the addresses a tool had when the probe was run, it answered `vfs.not_found` at `/.vfs`.
- **An answer of several mounts is merged by text.** "If one mount answers, its order and its scores are the answer"; otherwise the union is scored again by one BM25 over each row's region text, under the law that a mount's own order is never changed (`rerank.py:1-14`). Rows are deduplicated on `content_hash`, and a row with none is kept (`rerank.py:275-279`).
- **A mount's answer exports its statistics.** A storage's own answer held `lexical_stats` with `n_docs`, `avg_dl` and `terms`, and `legs` named `fused`, `fusion`, `lexical`, `signals` and `vector`. The kernel's merged answer holds no `lexical_stats`.
- **A storage holds its own embedder and fusion.** The root storage's `embedder` was a `HashEmbeddingProvider` of 64 dimensions, and its ranker `Convex({'vector': 0.5, 'lexical': 0.5})`. Both are given to a storage when it is built (`src/vfs/storage/backends/database/backend.py:244`, `:324`); the file system class takes neither.
- **One warm search cost the root storage nine statements for a named caller**, a `BEGIN` and eight reads.
- **The kernel's functions rank a text held in memory.** Run: `tokenize` of a manual's first line gave five terms, `idf` and `term_weight` scored one posting, `unit_cosine` put a cosine on the unit interval, and `min_max` scaled two scores.
- **The merge takes an answer no storage made.** Run on the sketch: three manuals ranked in memory by the functions above were handed to `merge_ranked` beside the root storage's answer, as a second answer at `/.vfs/bin`. The merge raised nothing and answered four rows: the file first, then the three manuals in the sketch's own order. The two manuals that shared no word with the query were given a merged score of 0.
- **A vector leg ranks every document.** Run on the sketch: the words leg answered the one manual that held a query term, and the vector leg answered all three, the least alike at 0.5, which is a cosine of 0.
- **A line's `search` with no path searches every mount.** It passes `paths=None` (`src/vfs/shell/programs.py:128`), where a line's `grep` with no path reads its own directory (`src/vfs/shell/served.py:272`).
- **Parts 4 and 11 keep `search` out.** Part 4's decision 15 ends "`search` returns no tool", and part 11's decision 31 has it that `search` never returns the head.

## The problem

Parts 4 and 11 make a tool a path an agent can list and read. That serves an agent that knows where to look. An agent that has a task and no tool in mind searches: it types `search "send an email"`, and today the answer holds files alone. With 10,000 tools registered and connected, a listing is no way to choose one, and a `grep` finds only the word that was typed.

The plan left ranked search out because a manual is in no index: a tool is no row of a storage, so nothing chunks it, embeds it or posts its terms. Ranking it must therefore happen where the manual is, in the process, and three things must hold at the reference deployment. A search must not show, count or score against a tool its caller may not read. A search must not wait on an embedding provider for a manual, as a read must not wait on a walk. And the files a search ranks today must keep the order their storage gives them.

## Decisions

### Who answers

1. **Each head is one more answerer of `search`, asked beside the mounts.** A `search` reaches a head where a root of the search is at or above the head, or at or beneath it; `paths=None` is the root `/`. So a search that names no path, and one rooted at `/`, reach both heads; one rooted at `/bin` reaches the registered tools alone; one rooted at `/mcp/maps`, at its `tools` directory or at one tool's path reaches what lies there; and one rooted at `/docs` reaches neither and costs nothing more than today. A head's answer is handed to `merge_ranked` after the mounts' answers, `/bin` before `/mcp`, under the head's own path. Ruled 2026-12-15. Reason: `search` is the verb an agent discovers with, and a line's `search` with no path already searches everything. Precedent: the merge takes an answer for each answering mount and was run with one more.
2. **A head answers only a search the root mount would be asked.** The closed check, the path grammar, the root mount's capabilities, the hop budget and every policy that matches the search run first, as part 4's decision 9 has it for a read of the head. Where the root mount does not hold `search`, which is so on the generic floor, no head answers one. A head adds no step for a policy: the one `search` step is judged as today, and a policy that denies it denies the heads with the mounts. Reason: part 4's decision 9; a head is the root mount's.
3. **Only a tool's manual is ranked.** A prompt's manual, the resources' index and a resource's body are not, and no search sends a request to a connected server. Reason: the ruling asks for tools; a body is fetched for a caller who named it and for no other (part 11's decision 28). It is choice 3. By the ninth ruling of 2026-12-15 the catalogue of `/bin` also holds the shell's words, 49 entries on `dev`, and a manual of one is ranked as a tool's is, for every named caller and for a caller with no name who holds `read` at its path ([part 19](part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md), decisions 8 and 22); how often such a manual outranks a stored file was not measured.
4. **`grep` and `glob` are as parts 4 and 11 have them.** Each reaches a head only when its `paths` name the head or a path beneath it, and a `grep` or `glob` scoped to `/`, or to nothing, enters neither, by part 2's decision 11. Ruled 2026-12-15. Reason: the two are most of a day's reads, and a caller of either names where to look; a `grep` that read every manual on every call would pay for the catalogue whether or not a tool was wanted.

### Rights

5. **The caller's rung at every tool the head holds is read first, by one `rungs_at`.** A head asks the root storage one question for the paths of the tools it would rank: every registered tool, and every tool of each snapshot the caller is shown. Where a search reaches both heads the two ask together, in one question. The system asks none. Who is asked, and what is answered where the root storage cannot say, are part 4's decision 14. A failed question answers its refusal for the head, as an error of that answerer, and the mounts' rows stand.
6. **A tool below `read` is no document of the ranking.** The words leg's statistics, the vector leg's candidates, every score and every count are made from the tools the caller holds `read` or above at, and from no other. So a tool the caller may only list is found by `ls` and by a `glob` of its name and never by `search`, as its manual is refused to `read`. For every answer of this part, the rows, their scores, their regions, the records and the `legs` are the same on a file system that holds a tool the caller cannot read as on one that does not hold it. Reason: part 4's decision 11; a document frequency taken over every registered manual would move a readable tool's score by what a hidden manual says.

### The words leg

7. **A manual's terms are counted once, when its snapshot is built.** The catalogue's snapshot, and each server's, holds for every tool the count of each term of its manual and the manual's length in terms, tokenized by `vfs.models.lexical.tokenize`, and for every term the names of the tools that hold it. The whole manual is counted, whatever its length. Reason: a manual is built once (part 4's decision 8), and a query then reads counts and tokenizes nothing but itself.
8. **A query is scored by the formula the lexical index uses, over the readable manuals.** The query's distinct terms are read. `n_docs` is the number of readable manuals of the head, `avg_dl` their mean length, and a term's `df` the number of them that hold it. A manual's score is the sum, over the query's terms it holds, of `term_weight(tf, dl, avg_dl, idf(df, n_docs))`. A manual that holds no term of the query has no score in this leg. The leg keeps its best `depth` manuals, where `depth` is what the kernel asks every answerer for. Reason: one formula for a file and a manual, so the merge's own BM25 and the head's agree on what a word is worth.
9. **A head exports its statistics as a mount does.** Its answer's `lexical_stats` holds `n_docs`, `avg_dl`, and for each query term its `df` and `idf`, over the readable manuals. The kernel's merged answer holds none, as today. Reason: the merge sums what each answerer exports, so a term's rarity is judged over files and manuals together.
10. **The pass leaves the event loop at `MEASURE_OFFLOAD_ITEMS` manuals.** A head whose readable manuals number 256 or more scores its legs in one hop to the offload pool. The scoring is Python over counts held in memory, linear in the manuals that hold a query term; a kernel in `crates/vfs-core` is the direction where a counted measurement of a real catalogue asks for one. Reason: AGENTS.md, the loop every other caller's call waits on; and small sets stay stdlib Python.

### The vector leg

11. **Both file system classes take `tool_embedder=` and `tool_vectors=`.** `tool_embedder` is an `EmbeddingProvider`, or `None`, which takes the root storage's own `embedder` where the storage has one that is an `EmbeddingProvider`. `tool_vectors` is `True` by default, and `False` ranks manuals by their words alone. A `tool_embedder` that is no `EmbeddingProvider` raises `TypeError`, and a `tool_vectors` that is no `bool` raises `TypeError`. Where there is no embedder, every manual is ranked by its words alone and nothing is embedded. Ruled 2026-12-15, that vectors are in. Reason: a host that gave its storage an embedder has said which model it trusts with its text, and a tool's manual is the host's text; the vectors of manuals are compared with the query's alone, so they need share no space with a storage's. It is choice 1.
12. **A manual's vector is made from its region text, off every call.** No verb awaits an embedding of a manual. A manual whose vector is not held is ranked by its words alone until it is. One task of the file system embeds the region texts that have no vector, in batches inside the provider's own caps (`max_batch_inputs`, `max_batch_tokens`), a text cut to `max_input_tokens` by the provider's `estimate_tokens`. The task is started by the first `search` that reaches a head and finds a readable manual with no vector, and by a catalogue or a snapshot that is swapped in while the task has run before. A vector is scaled to unit length and held as packed float32, under the SHA-256 of the region text it was made from, so two tools with one manual hold one vector and a manual that did not change is not embedded again. A vector no snapshot's manual names is dropped when that snapshot is swapped out. `close()` cancels the task. Reason: `add_tool` is a plain method and awaits nothing (part 4's decision 6), and a provider is a network call that can hang; part 11's decision 21 has a read never wait on a walk for the same reason.
13. **A provider that fails is tried again by a search, after a wait.** A batch that raises leaves its manuals with no vector, logs one `WARNING` on the logger of the module for the first failure of a run of failures, with the exception's type and no text of a manual, and sets an instant before which no batch is sent: 250 ms, doubling to 30 s, reset by a batch that succeeds. No timer runs: the next `search` that reaches a head at or after the instant starts the task again. Reason: part 11's decision 14, a thing that failed is tried when something reads.
14. **A connected server's manuals are embedded unless the host says not, and under two bounds.** `add_mcp` gains the keyword `embed=`, `None` for `True`; a value that is no `bool` raises `TypeError`. With `embed=False` a server's tools are ranked by their words alone. With it, at most `MCP_EMBED_MANUALS`, 4,096, manuals of one server hold a vector, the first in name order, and a tool whose region text changed is embedded again no sooner than `MCP_EMBED_FLOOR_MS`, 3,600,000, after its name was last embedded; until then it is ranked by its words alone. One `WARNING` a walk names the server and the count of tools left with no vector, and holds no peer string. Reason: a server's text is a peer's, and each embedding is a request the host pays for and a text the host's provider is sent. A server that changes a description at every walk would otherwise be embedded at every walk. The two bounds make the most one server costs an hour 4,096 region texts. Both figures rest on no measurement. It is choice 2.
15. **A search that reaches a head with a vector embeds the query once.** The query is embedded by `embed_query`, beside the dispatch to the mounts and under the wall a search's stage has, `WALL_TIME_BUDGET`. Where the embedding raises or the wall passes, the head answers by its words leg alone, and one record of severity `warning` and kind `vfs.unavailable` says "the tools were ranked by their words alone; the embedder did not answer". Where no readable manual holds a vector, the query is not embedded. Reason: a search that failed because a provider was slow would take the files' answer with it.
16. **The leg ranks the readable manuals that hold a vector, by the kernel's own cosine.** `cosine_topk` is asked for every vector of the head, in one call, and the readable manuals are read from its answer in order, to `depth` of them. A score is `unit_cosine` of the cosine. A hidden manual's score is computed and dropped; no readable manual's score depends on it, since a cosine is of two vectors and is scaled by its own range. Reason: the vectors of a snapshot are one packed buffer, and a copy of the readable ones for each search would cost more than the products. Departure: AGENTS.md says there is "no client-side vector floor", of a storage whose engine has no cosine function. This leg ranks vectors held in memory with the kernel the engines are pinned against; it is no floor for a storage, and it stores nothing.

### The answer

17. **The two legs are fused as a mount fuses its own.** The words leg is scaled by `min_max` over its candidates, the two are fused by `Convex()`, the even split, the fused scores are scaled by `min_max`, rounded to `SCORE_DECIMALS` and ordered by score, best first, and then by path. A head with no vector leg answers its words leg. The head's answer is cut to `depth` rows. Its `legs` names what each leg did and how many readable manuals had no vector. The fusion is not the host's to set in this part. Reason: `Convex` is the reference fusion and the default of every mount. It is choice 4.
18. **A hit is the manual's row with a score and one region.** The row is part 4's decision 10's for a caller at `read` or above, and part 11's decision 25's for a server's tool: `path`, `kind` `file`, `source` `text`, `mime_type` `text/plain`, `size_bytes`, and `executable` by the caller's rung. It carries no `content_hash`, so the merge drops none as a duplicate. Its one region starts at line 1 and holds the region text as `content`: the manual from its first line to the last whole line inside `TOOL_REGION_BYTES`, 4,096 bytes, and the whole manual where it is shorter. The region's score is the row's. Reason: the merge scores a row by its region's text, and a manual has no chunks; the bound keeps one peer's manual of a megabyte out of every reply. The figure rests on no measurement.
19. **Where a head is the one answerer, its order and its scores are the answer.** Where a mount answers too, the kernel's merge places every row by one BM25 over region text and changes no answerer's own order. So a tool that matches the query by meaning and shares no word with it keeps its place among the tools, and is placed after every row that shares a word, since its text scores 0; run on the sketch. A host that wants meaning to place a tool among files gives the file system a `rerankers=` stage of its own, as it would for two mounts. Reason: this is the merge's law on `dev` for any two answerers, and a second law for a head would be a second merge.
20. **A search starts a walk and never waits for one.** A search that ranks at least one tool of a server whose snapshot is due tells the owner to walk, by part 11's decision 21, and is answered from the snapshot it holds. A hit of a server that is not connected, or whose last walk failed, carries part 11's decision 22's warning.
21. **A per-caller server is ranked from the caller's own live snapshot, and a search opens nothing.** A caller with no live connection to such a server is ranked none of its tools, the store is not asked, and no connection is opened. The record part 13's decision 25 writes for a listing from above is written where a root of the search is `/mcp` itself, and the record of part 13's decision 25a where a root lies at or beneath a per-caller server's directory and is proven by its rung; a search that reached the head from `/` or by naming no path carries none. Reason: part 13's decision 25; and a plain `search` is a ranked sample and never a whole listing, so a record on each one would make every search of such a caller read as cut.

## Cost

The multiplier is the verb call, about 150,000 a day, of which `search` is under a tenth: about 15,000 a day. Let `T` be the tools a head holds and `R` those the caller may read.

| What | Multiplier | Cost |
|---|---|---|
| The rights question | per `search` that reaches a head | one `rungs_at` of `T` paths: the reads of one resolution and `ceil((T + 3) / 32,668)` posture reads, one at 10,000 tools; none for the system |
| The words leg | the same | counts read from memory for the manuals that hold a query term; one hop to the pool where `R` is 256 or more |
| The query's vector | per `search` that reaches a head with a vector | one `embed_query`, awaited beside the mounts' dispatch and under one wall |
| The vector leg | the same | one `cosine_topk` over `T` vectors: `T` times the dimension in float32 products, 15,360,000 at 10,000 tools of 1,536 dimensions |
| A manual's vector | per manual that changed | one text of at most 4,096 bytes in one batch of the provider, off every call |
| The merge | per `search` with more than one answerer | as today, with at most `depth` rows more a head |

If every one of the day's 15,000 searches named no path, the day adds 15,000 rights questions of `T` keys, 15,000 embeddings of a query and no visit of the corpus. A search rooted beneath a mount adds nothing. No statement is added to a storage's own search, to a write, to an index pass or to a rebuild, and no lock is taken: a search reads the snapshot it began with.

Memory is per head: the term counts of each manual, which are no larger than the manuals, and one vector a distinct region text, `T` times the dimension times four bytes, 61 MiB at 10,000 tools of 1,536 dimensions and 2.5 MiB at 64.

Two costs follow the catalogue and not the answer, and both are named: the rights question asks about every tool on every search that reaches a head, and the vector leg scores every vector. Neither is capped. The embedding of a connected server's manuals is the one cost a peer can drive, and decision 14 bounds it at 4,096 region texts an hour a server.

## Left as it is

- **`grep`, `glob`, `ls`, `tree`, `stat` and `read`** at and above the heads: parts 2, 4 and 11.
- **A storage's own `search`**: its legs, its index, its embedder and its fusion. No storage is told of a tool.
- **The merge**: `merge_ranked`, its order law and its rerankers. It is handed one or two answers more.
- **The signature of `search`** and the class of its answer.
- **`ctx.search` of a tool's context**, which part 7's decision 4 scopes to the directory the tool was run in. It reaches a head only when that directory is at or above one.

## Tests

Each is written first and seen failing. Counts and states, never clocks.

`tests/test_manual_search.py`, on the ranking alone, with no file system:

- `test_the_words_leg_scores_by_the_index_formula`: three manuals and a query; each score equals `term_weight` and `idf` computed by hand over the readable set; a manual with no query term has no score.
- `test_statistics_are_of_the_readable_manuals_alone`: with one manual of three held unreadable, `n_docs`, `avg_dl`, each `df` and every score equal those of a set that never held it.
- `test_the_vector_leg_reads_the_kernels_order`: vectors handed in; the order is `cosine_topk`'s, each score is `unit_cosine` of its cosine, and an unreadable manual's vector changes no score.
- `test_the_two_legs_are_fused_by_the_even_split`: the fused scores equal `Convex().fuse` of the two scaled legs, and a head with no vector answers its words leg unchanged.
- `test_a_region_is_the_manual_to_the_bound`: a manual of 10,000 bytes has a region that ends at a line end inside `TOOL_REGION_BYTES`; a short manual's region is the whole of it.

`tests/base/test_tool_search.py`:

- `test_a_search_with_no_path_ranks_a_tool_beside_a_file`: one file and one tool that hold the query's words; both are rows; the tool's row is the manual's row with one region; the file's row is the storage's own.
- `test_which_roots_reach_a_head`: `None`, `/`, `/bin`, `/bin/<name>`, `/mcp`, `/mcp/<server>` and its `tools` each reach what decision 1 says; `/docs` reaches none, and a spy counts zero rights questions for it.
- `test_a_tool_the_caller_cannot_read_changes_nothing`: the leak test. Two file systems that differ by one tool the caller holds `none` at, and two that differ by one it holds `list` at; for a search with no path and one scoped to the head: equal rows, scores, regions, records and `legs`. Equal counts of statements on the root storage.
- `test_the_files_keep_their_storages_order`: the rows of a mount, read out of a merged answer in order, are that mount's own answer in order, with and without a tool registered.
- `test_a_sole_head_answers_its_own_order_and_scores`: a search scoped to `/bin` answers the head's fused order with no merge record.
- `test_a_tool_that_matches_by_meaning_alone_follows_the_rows_that_share_a_word`: decision 19, with vectors handed in.
- `test_no_search_awaits_an_embedding_of_a_manual`: a provider whose `embed_documents` is held open; a search answers by words, its `legs` counts the manuals with no vector, and a search after the provider is let go ranks by both.
- `test_a_manual_is_embedded_once_by_its_text`: two tools with one manual send one text; a second registration of the same manual sends none; a removed tool's vector is dropped at the swap.
- `test_a_provider_that_fails_is_tried_again_after_its_instant`, with the clock handed in: one `WARNING` for a run of failures, no text of a manual in it, and no batch before the instant.
- `test_a_query_the_embedder_does_not_answer_is_ranked_by_words`: `embed_query` raises, and in a second case is held past the wall; the files' rows stand, the tools are ranked by words, and one warning record of kind `vfs.unavailable` is carried.
- `test_tool_vectors_false_embeds_nothing`, and `test_the_root_storages_embedder_is_taken_where_none_is_given`.
- `test_a_head_answers_no_search_the_root_would_not_be_asked`: a policy that denies the `search` step, and a root mount with no `search`.
- `test_grep_and_glob_with_no_path_read_no_manual`: a spy on the catalogue's matcher counts zero.
- `test_a_search_of_ten_thousand_tools_asks_one_rights_question`, marked `slow`, on SQLite and marked for Postgres: one `rungs_at` of 10,000 paths, one posture read, and one hop to the pool.

`tests/mcp_servers/test_search.py`:

- `test_a_servers_tool_is_ranked_from_the_snapshot_and_nothing_is_sent`: requests to the server counted at zero.
- `test_a_peers_manual_is_bounded_in_what_is_embedded`: 5,000 tools give 4,096 texts and one `WARNING` with the count and no peer string; a tool whose description changes at each of three walks inside the floor is embedded once; `embed=False` sends none.
- `test_a_search_starts_a_due_walk_and_does_not_wait`, and `test_a_hit_of_a_server_that_is_down_carries_the_warning`.
- `test_a_per_caller_server_is_ranked_from_the_callers_own_snapshot`: Ann's search ranks the tools the server gave Ann; a caller with no live connection is ranked none, the store's count is zero, the record of part 13's decision 25 is carried by a search rooted at `/mcp`, the record of part 13's decision 25a by a search rooted at the server's directory, and none by a search from `/` or naming no path.

`tests/shell/test_programs.py::test_a_lines_search_prints_a_tool`: `search "count words"` in a line prints the tool's path and its region.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`, because two keywords and one keyword of `add_mcp` are new and the docstring of `search` changes; and the Postgres leg for the count.

## Scope

In: a new `src/vfs/manual_search.py` (the term counts of a manual, the two legs, the fusion, the hit and its region, the vectors held by their text, and the task that embeds); `src/vfs/catalogue.py` and `src/vfs/mcp_servers/snapshot.py` (the counts built with a snapshot); `src/vfs/mcp_servers/directory.py` (the head's answer, from the caller's snapshots); `src/vfs/base.py` and `src/vfs/sync.py` (the two keywords, the selection of the heads in `_route_fanout` for `search`, `embed=` on `add_mcp`, and the cancelling of the task in `close()`); the documentation named below; and the tests named.

The part lands as two pull requests. The first is the registered tools: decisions 1 to 13 and 15 to 19. The second is the connected servers: decisions 14, 20 and 21, after part 11.

Out, and where each goes:

- An unscoped `grep` or `glob` that returns a tool: ruled out on 2026-12-15 (decision 4).
- A prompt, the resources' index and a resource's body as hits: choice 3.
- A fusion or a ranker the host sets for tools: choice 4.
- A kernel in `crates/vfs-core` for the words leg: when a counted measurement asks for one (decision 10).
- A change to how the merge places a row that shares no word with the query: the merge is `dev`'s, and a host's `rerankers=` is the lever (decision 19).
- Edges at a tool's path and what `traverse` answers there: part 16.

## What the docs must say

- The docstring of `search` on the four faces: a search that names no path also ranks the tools the caller may read; which roots reach them; that a tool's row has one region, its manual; and that a tool below `read` is never ranked.
- The how-to page "Give an agent a tool" gains a section on finding a tool: `search` with no path, `search` scoped to `/bin`, `grep` and `glob` scoped there; `tool_embedder=` and `tool_vectors=`; that a manual is ranked by words until its vector is made; and that a tool which matches by meaning alone is placed after rows that share a word, with `rerankers=` as the lever.
- The how-to page "Connect an MCP server": a server's tools are found by `search`; `embed=`, what is sent to the embedding provider and the two bounds; and that a search opens no connection to a server that acts as its caller.
- `documentation/how-to/take-vfs-to-production.md`: a connected server's manuals are sent to the embedding provider unless `embed=False`; what one server can cost an hour; and that a posture of `list` at `/bin` lets a caller list tools and not find them by `search`.
- `documentation/reference/shell.md`: `search` in the table of host programs, with a tool's line.
- `documentation/reference/access-levels.md`: `read` at a tool's path is what `search` needs to rank it.

## Earlier decisions this reverses

- **The plan's choice 6**, "ranked search over the tool catalogue is not in 0.1.0", by the ruling of 2026-12-15.
- **Part 4's decision 15**, in its last sentence, "`search` returns no tool", and its reason that a ranked search over text in no index "would be a scan on every query". A search reads counts built with the snapshot (decisions 1 and 7).
- **Part 11's decision 31**, where `search` never returns the head (decisions 1 and 3).
- **Part 2's earlier decision 7**, where an unscoped `search` answered as today. That decision was withdrawn with the meta root, and part 2's decision 11 now names this part as the one exception to "a pattern verb that names no scope matches nothing inside a view". An unscoped `search` still answers no deleted row and no row a storage holds beneath `/.vfs`. At `29591618` it also answers no row beneath `/tmp`: a database storage's search is handed `index_bounds=outside_tmp(...)` (`src/vfs/storage/backends/database/backend.py:814`, `src/vfs/storage/backends/database/descent.py:345`), and an index pass takes no body there (`src/vfs/storage/backends/database/indexing.py:302-307`). A root at `/tmp` reaches neither head by decision 1, so this part changes nothing there.
- **The plan's cost rule**, "nothing is added to an index pass, a rebuild or a write", stands. Its sentence that a tool's name and manual are in the process that registered it now also covers the manual's term counts and its vector.

## Not checked

- Nothing was built and no test was run. The sketch ranked three manuals with the hashing embedder of 64 dimensions; no hosted provider was called.
- The count of statements a `rungs_at` of 10,000 paths issues follows part 3's count, which is itself not measured.
- The cost of `cosine_topk` over 10,000 vectors of 1,536 dimensions was computed and not run.
- That `_route_fanout` can dispatch an answerer that is no mount beside the mounts was read as far as its signature (`src/vfs/base.py:3019`) and not drafted. The merge was run with such an answer; the dispatch was not.
- What the merged `legs` record under `mounts` for an answerer at `/bin` was not run.
- Whether a provider's vectors arrive at unit length, or must be scaled, was not read for each adapter; decision 12 scales them.
- `TOOL_REGION_BYTES`, `MCP_EMBED_MANUALS` and `MCP_EMBED_FLOOR_MS` rest on no measurement, and no census of real servers' manuals was taken.
- How well BM25 over a manual of a few lines orders tools was not measured against any set of queries. No quality figure is claimed.
- What a warning record of kind `vfs.unavailable` makes a line's `search` exit with was not read.
- The Postgres leg was not run. The head issues no statement of its own beyond `rungs_at`.

## Choices to confirm

1. **Where a tool's vectors come from.** The side taken: the provider given as `tool_embedder=`, and the root storage's own where none is given, with `tool_vectors=False` to rank by words alone (decision 11). The other side takes a provider only where the host names one, so a host that set an embedder on its storage gets no vector for a tool until it says so again; it sends no manual to a provider the host did not name for tools.
2. **Whether a connected server's manuals are embedded by default.** The side taken: they are, under two bounds, and `embed=False` turns one server off (decision 14). The other side embeds a server's manuals only where the host passes `embed=True`, which sends no peer's text to the provider and spends nothing until the host asks.
3. **What of a connected server is ranked.** The side taken: its tools alone (decision 3). The other side ranks a prompt's manual and the resources' index too, which finds a document by its description and adds rows of a kind the ruling did not name.
4. **Whether the fusion of the two legs is the host's to set.** The side taken: it is not; the even split is used (decision 17). The other side takes a `Ranker` for tools, as a storage takes one.
5. **What the vector of a manual is made from.** The side taken: its region text, the first 4,096 bytes (decisions 12 and 18). The other side embeds a manual whole, in several chunks, which ranks a long manual by its later lines too and costs a peer's manual of a megabyte in full.
6. **Withdrawn.** It asked whether a search rooted at `/.vfs` reached the heads. The ruling of 2026-12-15 on the root's layout leaves no such root: a face refuses `/.vfs` by part 2's decision 4, the heads are `/bin` and `/mcp`, and the only root above both is `/`, which reaches them as a search that names no path does (decision 1).

## One line

Each tool directory answers `search` as one more answerer of the kernel's merge: it reads the caller's rung at every tool, ranks the manuals the caller may read by the index's own BM25 and by the cosine of vectors made off every call, and hands back hits at the tools' own paths, so a search that names no path finds a tool beside a file and a `grep` that names none reads no manual.
