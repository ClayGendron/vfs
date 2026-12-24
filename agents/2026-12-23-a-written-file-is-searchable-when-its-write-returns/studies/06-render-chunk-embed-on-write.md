# Chunk rows belong in the write's transaction; rendering and embedding belong after the commit, under a deadline, before the write returns

This study covers what happens before the two text indexes: rendering a binary to text, cutting text into chunks, and embedding the chunks. READ means read in the tree, cited by path and line. EXECUTED means run, citing a script in `../spikes/06-embed/`. INFERRED means reasoned from those. Paths without a directory are under `src/vfs/storage/backends/database/`.

The machine was shared, with a load average of 10 to 22 on 4 cores. Wall times are therefore high and noisy. Counts, bytes and CPU time are the firmer figures.

## 1. The answer

| Step | Placement | Default deadline | When the deadline passes |
|---|---|---|---|
| Chunk | split before the transaction, rows inside it | none, it is local CPU | not applicable |
| Render | after the commit, before the return | 10 s | row stays `pending`; refresh renders it |
| Embed | after the commit, before the return | 2 s, and only for a call that fits one provider request | vectors stay NULL; refresh fills them |

- The vector leg has no fresh-tier problem. A vector is searchable when its row commits, on both engines. The gap is the time to get the vector, not the index.
- **Refresh does not fill vectors a write leaves behind.** Today only rebuild does. This must change before any deadline is safe.
- A 4 KB file costs about 0.25 s to write with a 200 ms provider, and under 50 ms with the hashing provider.
- A 10,000-file batch cannot embed inside its call. It lands its chunks and returns vectors pending.
- On Postgres the vector index is the slow part of a batch: 2 to 4 ms a vector.

## 2. Terms

- **Chunk:** a passage of a file, one row of `vfs_chunks`. It carries the text and the embedding.
- **Embedding, vector:** the list of numbers a provider returns for a chunk.
- **HNSW:** the graph index pgvector uses for nearest-neighbour search.
- **Carry:** copying a vector from an old chunk row to a new one with the same text hash.
- **Pending:** committed, but not yet rendered or embedded.
- **Offload pool:** the one process-wide thread pool vfs runs CPU work on.
- **WAL:** the Postgres write-ahead log.

## 3. Chunking on the write

### 3.1 CPU

EXECUTED, `s1_chunk_cpu.py`, over 2,000 corpus files (mean 9.2 KB): 5.97 chunks a file, 3 at the median, 46 at the 99th percentile. A chunk averages 1,544 characters. Chunk text totals 1.0 times the body, so the body is stored a second time.

| Body | Split, CPU ms | Link extraction, CPU ms | Chunks |
|---|---|---|---|
| 4 KB Markdown | 2.1 | 3.3 | 3 |
| 100 KB Markdown | 27 | 54 | 62 |
| 4 KB Python | 0.8 | 0 | 3 |
| 100 KB Python | 18 | 0 | 61 |
| 4 KB plain text | 0.13 | 0 | 3 |

For 2,000 files, splitting took 4.2 CPU-seconds and link extraction 6.5. Link extraction costs more than the split, and search does not need it.

### 3.2 Statements and bytes

EXECUTED, `s2_chunk_rows.py`. A COPY is counted apart from a statement. Links are off.

| Write | SQLite statements, today to chunked | Postgres statements + COPYs | Postgres WAL |
|---|---|---|---|
| create, 4 KB | 17 to 18 | 10 + 4 to 10 + 5 | 6.5 to 12.1 KB |
| overwrite, 4 KB | 14 to 17 | 7 + 2 to 9 + 3 | 9.0 to 14.6 KB |
| create, 100 KB | 24 to 18 | 10 + 4 to 10 + 5 | 63 to 202 KB |
| batch of 100 | 32 to 33 | 24 + 4 to 24 + 5 | 0.9 to 1.9 MB |
| batch of 10,000 | 71 to 92 | 48 + 13 to 54 + 28 | 100 to 219 MB |

Counts are those of the last write in each run. The 24 in the "create, 100 KB" row was not explained; chunking does not remove statements. The batch of 10,000 wrote 62,514 chunk rows. No count grows by the file. At the design ceiling, 100,000 single writes a day times about 5.6 KB is about 0.6 GB of extra WAL a day.

### 3.3 The memo that kept chunking off the write

READ, `context/research/2026-08-25-semantic-chunking-write-vs-reindex.md`. Its reasons, and which still hold:

| Reason | Now |
|---|---|
| The parser could not leave its thread | Gone. The split runs in Rust on the offload pool (`indexing.py:737`) |
| It would block the event loop | Gone, for the same reason |
| An edit pays the split every time | Holds. The request accepts it |
| A batch pays 10 to 12 times its write | Holds in kind. A 10,000-file batch adds 26 to 31 CPU-seconds (EXECUTED, `s7_latency.py`) |

The batch cost is moved, not added: refresh pays the same split today.

### 3.4 Where the split runs

- **A write knows its bodies before the transaction.** The split belongs beside `measured_entries` (`writes.py:177`), which already runs there. A refused write then wastes some CPU and nothing else.
- **An edit or append does not.** The new body is made inside the transaction (`backend.py`, `run` calling `edit_rows`, `writes.py:319`). The split must run there too. INFERRED: on SQLite that holds the single writer about 27 ms of CPU longer for a 100 KB Markdown file. That is bounded by the file.

### 3.5 Laws to keep

- **Chunk ids stay new on every re-split.** An index segment holding old ids then matches nothing. Updating rows in place would make old postings point at new text.
- **The write stamps what the chunk pass stamps:** `chunked`, `indexable`, `chunk_source_hash`, `chunk_generation`, and `indexed_epoch` to NULL. The chunk pass skips a row whose hash and generation match (`indexing.py:752`), so refresh does not split again.
- **Encoding needs no new state.** Chunked but not encoded is already the state between two phases. EXECUTED, `s8_who_fills.py`: refresh encoded five such files with no change.
- **Links need their own dirty flag.** They ride the `chunked` flag today. EXECUTED, `s8_who_fills.py`: after a write that chunked and skipped links, refresh added none of the five; rebuild added all five. A write that sets `chunked` must therefore extract links too, or links need their own predicate. The second is recommended.
- **Every door that resets `chunked` needs the same path:** `writes.py:1359`, `topology.py:1166`, `trash.py:1453`, `session_folders.py:128`, `acceptance.py:464` and `render.py:377`. A copy or a restore can copy chunk rows and vectors instead of deriving them.
- **An ineligible body has no chunks.** A body past the gates (over 2 MiB, or over 20,000 distinct trigrams) has no chunk rows and so no vectors (`indexing.py:760`). EXECUTED: every mixed 2 MB sample was ineligible. This holds at any placement and should be named in the answer.

### 3.6 Rewrites of one file

EXECUTED, `s5_rewrites.py`: 50 edits of a 100 KB file of about 60 chunks.

| | With carry | Without |
|---|---|---|
| Chunks embedded per edit | 1.3 to 1.6 | 61 |
| Write transaction p50, Postgres | 123 to 169 ms | 40 to 46 ms |
| Write transaction p50, SQLite | 47 to 61 ms | 23 to 41 ms |

Carry cuts provider work about 40 times for a file this size. It moves index cost into the write's transaction. On Postgres every edit replaced all 61 rows and wrote about 0.45 MB of WAL. No update was a cheap in-page one, so INFERRED: all 61 vectors enter the HNSW graph again. Skipping unchanged rows would need stable chunk ids, against the first law above. It is left as later work.

## 4. Embedding on the write

### 4.1 The placements

**(a)** embeds before the transaction. **(b)** embeds after the commit and holds the return to a deadline. **(c)** returns at once and embeds in a background task.

EXECUTED, `s4_embed_placement.py`, 4 KB files, 2 s deadline. The twenty-writer row is from `s11_twenty_writers.py`.

| p50 ms, SQLite / Postgres | (a) before | (b) after | (b) one shared filler | (c) later |
|---|---|---|---|---|
| provider at 50 ms | 97 / 112 | 113 / 103 | 134 / 115 | 74 / 67 |
| provider at 200 ms | 242 / 241 | 274 / 259 | 268 / 275 | 74 / 75 |
| 20 writers at once, 200 ms | 638 / 628 | 705 / 524 | 837 / 760 | not rerun |
| requests for those 40 writes | 40 / 40 | 40 / 40 | 12 / 4 | not rerun |
| vectors there at return | yes | yes | yes | **no** |

With 30% of requests failing, 9 of 12 writes had their vectors at return. All 12 writes succeeded. Grep and search still found the last file written. With a provider that hangs 5 s and a 1 s deadline, (a) and (b) returned in 1.05 to 1.14 s.

(a) and (b) cost the same. They differ in what goes wrong:

- **(a) sends the text to an outside service before the write has passed its rights and version checks.** A refused write has already disclosed its body and paid for it.
- **(a) delays durability by the provider's time.** A crash in that window loses the file.
- **(b) has a moment when the file is committed and its vectors are not.** Text search covers it.
- **(c) breaks the goal.** A search straight after the write misses the vector leg.

### 4.2 Recommendation: (b), 2 s

- 2 s leaves room for several times a 200 ms request, and bounds what a sick provider costs a writer. The figure is a judgement, not a measurement. It should be a setting.
- One attempt, no `Retry-After` wait. Waiting out a rate limit is refresh's work.
- Embed inside the call only when the chunks fit one provider request (2,048 inputs or 300,000 tokens for OpenAI, `src/vfs/embedding/openai.py:33`, planned at five sixths, `embed.py:92`). That is roughly 100 files of the corpus mean.
- **No work outlives the call by default.** A recorded ruling says storage owns no background work (READ, `context/research/2026-07-17-write-path-prior-art-and-scaling.md:110`). So a passed deadline cancels the request, and its cost is wasted.
- The shared filler cut 40 requests to 4 to 12. It is a task owned by the host, so it needs that ruling revisited. There is a precedent of the same shape: `request_analysis` (`engine.py:390`). At the reference load it saves little, as section 4.4 shows. It is not in the first build.

### 4.3 Landing the vectors

- Vectors land in a short transaction, keyed by entry and text hash, only where `embedding IS NULL`. A rival rewrite makes the landing miss.
- It must check the recorded model and dimension, so vectors of two models never mix.
- **Lock order matters.** EXECUTED, `s10_first_landings.py`: sharing the meta row and then updating it on first use deadlocked 19 of 20 concurrent first landings on Postgres. Recording the space first, by a guarded update in its own transaction, failed none. SQLite failed none either way.

### 4.4 Cost at the reference deployment

Tokens are estimated at four characters each. INFERRED arithmetic over the stated counts.

| Load | Requests | Tokens |
|---|---|---|
| 50,000 to 100,000 single writes a day | one each; 1.7 to 3.5 a second over eight hours, 7 to 14 at a fourfold peak | 51 to 102 M a day at the 4 KB median |
| requests in flight at peak, 200 ms each | 1.4 to 2.8 | about 0.4 to 0.9 M a minute |
| one 10,000-file batch (59,680 chunks, EXECUTED `s9_providers.py`) | 93 | 23 M |
| nightly million files | about 9,300 | 2.3 to 5 billion; 6.4 to 14 M a minute over six hours |

- A 10,000-file batch needs 23 minutes at 1 M tokens a minute, 4.6 at 5 M, and 2.3 at 10 M. It cannot sit inside a call.
- The nightly load is near or past a 10 M tokens-a-minute limit. Vectors for it arrive when the provider allows, whatever vfs does.
- Four requests in flight at 1 s each would take 23 s for the batch, so the token limit binds, not latency.
- The hash cache saves only repeated text: unchanged chunks of an edited file, and copies.
- Local providers: hashing embeds 6,800 chunks a CPU-second at 256 dimensions. The model2vec library ran 1,200 on a made-up table of the default model's shape. The real model could not be fetched. For local providers a batch is 9 to 50 CPU-seconds.

### 4.5 Who fills what is left

EXECUTED, `s8_who_fills.py`, both engines. A write left five vectors NULL. Refresh reported 0 embedded and left all five. Rebuild embedded them.

READ: refresh embeds only the entries its own chunk pass split (`maintenance.py:209`), and says so at `maintenance.py:775`. Once the write chunks, refresh splits almost nothing, so it would embed almost nothing. Without a fix, chunking on the write makes the vector gap **worse**: from minutes to hours.

The fix is a partial index on `vfs_chunks (id) WHERE embedding IS NULL`, made only when a provider is configured. EXECUTED: on Postgres, finding the five rows among 9,475 read 3,673 pages without it and 3 with it. SQLite used it as well. INFERRED: during a bulk load every new chunk enters and leaves that index, one small extra index write each.

## 5. The vector index at insert

READ: Postgres gets an HNSW index up to 2,000 dimensions, and scans exactly above that (`embed.py:644`, `src/vfs/models/rows.py:1177`). SQLite has no vector index: sqlite-vec computes the distance to every candidate row.

EXECUTED, `s3_vector_insert.py`, on a table already holding 10,000 vectors. Rows land without a vector, then get one in a set-based update.

| Milliseconds | 1 row | 100 rows | 10,000 rows |
|---|---|---|---|
| Postgres, HNSW, 256 dimensions | 7 | 264 | 23,356 |
| Postgres, no vector index, 256 | 5 | 20 | 1,566 |
| Postgres, HNSW, 384 | 8 | 310 | 42,052 |
| Postgres, HNSW, 1,536 | 3 | 197 | 1,960 for 1,000 rows |
| SQLite, 256 (row-by-row update) | 0.9 | 5 | 371 |
| SQLite, 1,536 (row-by-row update) | 0.6 | 5 | 394 |

- **Visible at once: yes, on both.** On Postgres a new row was the nearest hit through the index straight after its commit. In s4 the vector leg found files as soon as they landed.
- WAL on Postgres with HNSW is 7 to 13 KB a row at 256 and 384 dimensions, in the 10,000-row measure, and 20 KB at 1,536.
- A set-based update beat one update a row at 256 dimensions (23 s against 42 s) and barely differed at 384 (42 against 44). `write_vectors` uses one a row (`embed.py:362`).
- INFERRED: the nightly 6 to 10 million chunks at 2 to 4 ms each is 3 to 11 hours on one connection, against a six-hour window. This cost exists today and no placement removes it. Several connections, or building the index after a bulk load, are the ways out. The graph here held only 10,000 to 20,000 vectors. A graph of 100 million was not measured and would cost more a row.

## 6. Rendering on the write

### 6.1 Today

A PDF upload commits its bytes with `render_status` `pending` (`writes.py:1363`). EXECUTED, `s7_latency.py`: the write reports nothing about it. A ranked search then warns `pending_rendering`, one binary not searched, run refresh. **Grep says nothing.** The grep in that probe returned no record, and READ: only `search.py:454` asks for the warning. So a grep over a pending PDF looks like a clean miss.

Bundled renderers cover PDF, Word, PowerPoint and Excel. **Images have none.** EXECUTED: a PNG answers `unsupported`. An uploaded image is not searchable by content at any placement.

### 6.2 Time

EXECUTED, `s6_render.py`.

| Document | CPU ms | Wall on the pool, ms | Worst event-loop gap, ms |
|---|---|---|---|
| PDF, 2 pages | 45 | 70 | 11 |
| PDF, 1.1 MB, 20 pages with images | 297 | 739 | 20 |
| PDF, 0.3 MB, 100 pages of text | 1,502 | 4,391 | 461 |
| PDF, 1.3 MB, all text | 7,392 | 14,289 | 408 |
| Word, 40 KB of text | 14 | 50 | 7 |
| PowerPoint, 40 slides | 25 | 50 | 6 |
| Excel, 5,000 rows | 772 | 866 | 16 |
| Excel, 50,000 rows (truncated) | 6,434 | 15,630 | 526 |

Cost follows the amount of text, not the file size. PDF samples were made by hand, so real files may differ.

**A render starves the shared pool.** EXECUTED: an empty job queued behind four large renders waited 60 s. That pool also runs grep's checks and every edit (`src/vfs/offload.py:146`). Renders on the write must have a separate small pool. They are pure Python, so they still share the interpreter lock; the loop gaps above remain.

### 6.3 Recommendation: after the commit, 10 s

- Before the commit, a slow or broken PDF would delay or endanger the upload itself. After it, the bytes are safe.
- 10 s covers every sample's CPU time and not every wall time on this loaded machine. It is a judgement and should be a setting.
- The render lands through `land_renderings`, guarded on the bytes hash and generation. Chunk rows land in the same transaction. Vectors follow.
- **A render the write's deadline stops must not be landed.** INFERRED from `src/vfs/rendering/markdown.py:296`: a render out of time returns `partial` with the lines so far. Landing it would settle the file with half its text. The row must stay `pending`.
- A running render cannot be cancelled. The render limit must be set to the deadline, so its thread stops at the next page.
- A failed render is final, as today: the file is stored and its text is not searchable.
- **Batches:** render inside the call until the deadline, then leave the rest pending. INFERRED: 10,000 PDFs at 0.3 CPU-seconds is 50 CPU-minutes. No call can hold that.
- `cached_renderings` lends a finished rendering to identical bytes, so a repeated upload can skip the render.

## 7. What the write answers

`Rows[Change]` already carries `errors` with a severity, and a warning or info record does not change `success`. The proposal adds no field:

- Nothing pending: no record. Silence means searchable by every leg.
- Pending work: one `info` record for the call, kind `unavailable`, never one a file. For example `{"reason": "pending_vectors", "files": 3, "chunks": 41, "cause": "deadline"}`.
- `reason` is `pending_rendering`, `pending_vectors`, or `not_indexable` for a body past the gates. `cause` is `deadline`, `batch` or `provider`.
- Grams and words need no record: they are written with the file or the write fails.
- A replayed answer cannot carry it. The stored answer is made inside the transaction (`replays.py:382`), before the vectors are tried. The record should be added after, and documented as describing the first call only.
- A client that needs vectors can wait for a refresh. Search should report `pending_vectors` as it reports `pending_rendering`.

## 8. Latency budget

EXECUTED, `s7_latency.py`, 256 dimensions, wall milliseconds, p50 of 3 to 12 runs under load. Each total is the sum of the phases, not one timed call. "Rows" is the whole file write with its chunk rows. The rows of the gram and word fresh tiers are **not** included: other studies measure them.

| Case, 200 ms provider | Today | Render | Chunk | Grams, words | Rows | Embed | Land vectors | Total |
|---|---|---|---|---|---|---|---|---|
| 4 KB, SQLite | 36 | | 5 | 1 | 42 | 202 | 14 | 263 |
| 4 KB, Postgres | 29 | | 7 | 0 | 33 | 204 | 15 | 259 |
| 100 KB, SQLite | 56 | | 107 | 12 | 43 | 226 | 23 | 411 |
| 100 KB, Postgres | 45 | | 139 | 9 | 53 | 232 | 68 | 501 |
| 2 MB, SQLite | 58 | | 1,708 | 99 | 74 | 633 | 200 | 2,712 |
| 2 MB, Postgres | 78 | | 1,908 | 125 | 126 | 736 | 1,240 | 4,134 |
| 1 MB PDF, SQLite | 61 | 894 | 20 | 8 | 28 | 220 | 20 | 1,251 |
| 1 MB PDF, Postgres | 45 | 739 | 16 | 4 | 22 | 230 | 120 | 1,176 |

The PDF is the 20-page one with images. Its total includes the write of its bytes, in the "Today" column. The 2 MB body is repeated text that passes the gates; mixed text of that size does not.

| Case, hashing provider | SQLite total | Postgres total |
|---|---|---|
| 4 KB | 45 | 36 |
| 100 KB | 229 | 221 |
| 2 MB | 2,384 | 4,078 |
| 1 MB PDF | 449 | 858 |

| 10,000 files, 63,371 chunks, seconds | Today | Chunk | Grams, words | Rows | Embed | Land vectors |
|---|---|---|---|---|---|---|
| SQLite, hashing | 6.9 | 49.1 | 6.4 | 7.6 | 13.4 | 7.4 |
| SQLite, 200 ms | 6.9 | 60.6 | 9.3 | 9.1 | 22.7 | 7.6 |
| Postgres, 200 ms | 11.6 | 29.5 | 4.2 | 5.6 | 11.9 | 6.1 for 4,096 vectors |

"Today" for the batch comes from `s2_chunk_rows.py`, a separate run. The Postgres vector landing was cut to one page because the first run was stopped with the batch still landing after 83 CPU-seconds in the server; at the page's rate the batch would take about 95 s. The fake provider has no token limit; a hosted one takes minutes (section 4.4). The split ran as one job, and cutting it across the pool should shorten it (INFERRED).

## 9. Build order

1. **Refresh seeks pending vectors**, with the partial index. Nothing else is safe before it.
2. **Chunk rows in the write's transaction**, at every door, with links under their own flag.
3. **Embed after the commit, 2 s**, with the pending record.
4. **Render after the commit, 10 s**, on its own pool. This is what makes a PDF upload searchable.
5. Later, if measured load asks for it: the shared filler.

Steps 1 to 3 close the vector gap for text and need nothing from the gram or word tiers. Step 4 gives those tiers their text for uploads.

## 10. The strongest argument against

**The write becomes as slow as its slowest helper, for every caller, to serve searches most writes never get.** Every small write goes from about 30 ms to about 260 ms with a 200 ms provider. A shell line that writes ten files one after another pays that ten times. Under a tenth of agent calls are searches, and grep and word search already find a new file without vectors. Returning at once and letting refresh fill vectors a minute later would serve most callers as well, at no latency.

The answer is that the request accepts the latency, and the deadline is a setting: at 0 s, placement (b) becomes "refresh fills it". The argument still weighs on the default for `edit`, where the caller already knows the file. A default of 0 for edits and 2 s for writes is a fair alternative, and is a choice for the owner.

## 11. Not checked

- No real embedding service was called, and the real model2vec model was not measured.
- No HNSW graph larger than about 20,000 vectors was measured, nor several connections landing large batches at once.
- Vector index cost at 1,536 dimensions was measured to 1,000 rows, not 10,000.
- Placement (c) with twenty writers was measured in s4 only. The Postgres (b) row there is spoiled by the prototype's deadlock and replaced by s11.
- The upload path was timed in phases, not built as one call. A separate render pool was not built.
- Scanned, encrypted and other real-world PDFs were not tried.
- Copy, restore, session folders and `accept_body` were read, not prototyped.
- The refresh fix was not built; only its query plan was measured.
