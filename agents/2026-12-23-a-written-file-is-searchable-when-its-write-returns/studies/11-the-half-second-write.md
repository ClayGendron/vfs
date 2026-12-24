# The half-second write

Study 11. Checked against `dev` content at `041f0fc8`. Scripts and raw JSON are in `spikes/11-half-second-write/`. Its `README.md` maps each script to its result. Counted work comes first. Times are indicative: one four-core virtual machine, both engines local, load about 1 unless a table says otherwise.

READ means read in the tree, at the line given. EXECUTED means run, by the script given. INFERRED means reasoned from those.

## 1. The answer

1. **Today a write is far inside half a second.** One file takes 14 to 20 ms at 4 KB and 32 to 53 ms at 2 MB, on both engines. It is 13 to 15 statements. Rights, opening the transaction and the entry rows take most of it.
2. **Everything except vectors and rendering also fits, with one change.** Chunk rows, words and signature add 3 to 7 ms at 4 KB and about 35 to 50 ms at 100 KB. The splitter that follows grammar costs 0.23 to 0.33 ms a kilobyte, so a 1 MB Markdown file takes 320 to 430 ms and a 2 MB file 620 to 680 ms. Past 256 KB the plain splitter should be used. Then a 2 MB file takes about 210 to 275 ms.
3. **No write should wait for a provider.** With a middling provider, a wait that stops at 0.45 s stores 76% of writes' vectors in time, makes every write six times slower at the middle, and throws away 24% of the tokens. A step that runs just after the write stores 94% within 1 s and 99.9% within 5 s, and the write does not change.
4. **The recommended mechanism is two things.** A verb, called `settle` here, that fills the vectors and renderings of named files. And one bounded owner in the file system that calls it after each write.
5. **The ruling allows the verb. It does not allow the owner as it is worded.** That is a choice for the owner of the ruling. See section 5.
6. **The prototype held.** Eight writers and four readers ran on both engines. On Postgres write p95 was 52 to 79 ms without the owner and 64 to 106 ms with it. Vectors were stored in 311 ms at the middle and 1.1 to 1.4 s at p95. No chunk was lost. No vector was stored against another text.
7. **SQLite has a separate problem.** Beside searches, its write p95 passed 0.5 s in most runs, with and without the owner. Two thirds or more of a write's time there is the wait to open its transaction. Vectors do not cause it, and nothing here cures it.
8. **Search must change too.** A file with no vector scores zero on the vector side today, so it sinks. One rule fixes it: a file missing from the vector list gets that list's lowest score, not zero. It also helps files whose vectors are stored.

One line: the write stores all that the processor can make, returns, and one bounded owner brings the vectors about a third of a second later.

## 2. Terms

- **Provider**: the service that turns text into vectors, over a network.
- **Chunk**: the piece of a file that `search` ranks. **Pending**: a chunk with no vector, or a binary file not yet rendered.
- **Rendering**: the text made from a PDF or an office file. **Splitting**: cutting a text into chunks.
- **Signature** and **words row**: what a write stores so that `grep` and ranked words find a file before the next index pass. Study 08 merged them into one row, called the **fresh row** here.
- **BM25**: the score for matching words. A **leg** is one of the two ranked lists, words or vectors, that a search joins. Joining them is **fusion**.
- **Refresh**: the index pass that the operator schedules.
- **Settle**: to store the vectors and renderings that a write left for later. The **owner** or **settler** is the object that runs that work.
- **p50, p95, p99**: the value that half, 95% or 99% of the samples stay under.

## 3. Where the half second goes today

EXECUTED (`s1_where_time_goes.py`). Calls go through `AsyncVirtualFileSystem`, one at a time, each on its own file. Milliseconds are p50 / p95. Samples are 400 at 4 KB, 250 at 27 KB, 200 at 100 KB, 40 at 1 MB, 25 at 2 MB, 60 for 10 files and 25 for 100 files. p99 is in the JSON where there are 200 samples or more.

**SQLite, a file database as vfs configures it**

| Call | Today | With index rows | With index rows, plain splitter past 256 KB |
|---|---|---|---|
| new, 4 KB | 19 / 23 | 23 / 30 | same |
| new, 27 KB | 21 / 27 | 31 / 37 | same |
| new, 100 KB | 20 / 28 | 65 / 78 | same |
| new, 1 MB | 24 / 35 | 431 / 465 | 134 / 171 |
| new, 2 MB | 32 / 46 | 622 / 757 | 274 / 333 |
| overwrite, 4 KB, 100 KB | 18 / 22, 20 / 25 | 23 / 30, 68 / 81 | same |
| overwrite, 1 MB, 2 MB | 30 / 45, 39 / 56 | 358 / 472, 669 / 904 | 158 / 199, 274 / 329 |
| edit, 4 KB, 100 KB | 19 / 24, 19 / 23 | 24 / 29, 66 / 80 | same |
| edit, 1 MB, 2 MB | 30 / 45, 49 / 64 | 337 / 380, 638 / 722 | 129 / 171, 224 / 309 |
| append, 4 KB, 100 KB | 20 / 27, 21 / 24 | 27 / 33, 67 / 82 | same |
| append, 1 MB, 2 MB | 30 / 45, 40 / 59 | 329 / 442, 649 / 875 | 138 / 175, 208 / 239 |
| 10 new files | 26 / 31 | 51 / 87 | not run |
| 100 new files | 54 / 64 | 210 / 305 | not run |

**Postgres 19, on the same machine**

| Call | Today | With index rows | With index rows, plain splitter past 256 KB |
|---|---|---|---|
| new, 4 KB | 14 / 17 | 17 / 23 | same |
| new, 27 KB | 12 / 15 | 24 / 29 | same |
| new, 100 KB | 18 / 21 | 53 / 70 | same |
| new, 1 MB | 24 / 26 | 325 / 349 | 137 / 177 |
| new, 2 MB | 37 / 44 | 634 / 921 | 240 / 322 |
| overwrite, 4 KB, 100 KB | 16 / 19, 19 / 23 | 19 / 23, 56 / 72 | same |
| overwrite, 1 MB, 2 MB | 34 / 37, 53 / 59 | 342 / 443, 677 / 834 | 156 / 174, 271 / 375 |
| edit, 4 KB, 100 KB | 15 / 18, 17 / 21 | 20 / 24, 53 / 67 | same |
| edit, 1 MB, 2 MB | 31 / 34, 52 / 59 | 320 / 336, 650 / 915 | 126 / 170, 248 / 338 |
| append, 4 KB, 100 KB | 14 / 17, 20 / 23 | 21 / 24, 55 / 73 | same |
| append, 1 MB, 2 MB | 30 / 34, 46 / 52 | 329 / 460, 639 / 734 | 133 / 171, 243 / 386 |
| 10 new files | 20 / 26 | 48 / 77 | not run |
| 100 new files | 60 / 73 | 214 / 321 | not run |

**Counted work.**

| Call | Statements today | With index rows | Rows today | With index rows |
|---|---|---|---|---|
| new | 15 | 17 | 7 | 11 at 4 KB, 69 at 100 KB, 618 at 1 MB |
| overwrite | 13 | 19 | 6 | 13 at 4 KB |
| edit | 13 | 18 | 6 | 10 at any size here: one chunk out, one in |
| append | 14 or 15 | 19 or 20 | 6 | 10 |
| 100 new files | 16 | 18 | 1,074 | 1,789 |

These counts are through the file system. Study 02 counted 11 at the storage. A new file on Postgres also sends 2 control statements, and SQLite 6 local ones.

**The phases of one new 4 KB file today**, p50 in milliseconds. EXECUTED.

| Phase | SQLite | Postgres |
|---|---|---|
| rights and admission | 3.1 | 4.0 |
| open the transaction, with its connection | 5.8 | 0.1 |
| read the old row | 0.8 | 0.7 |
| entry, history, body and other rows | 4.9 | 5.4 |
| planner check | 0.9 | none |
| commit | 1.3 | 0.3 |
| rest of the storage call | 1.5 | 1.4 |
| router, policy and call log | 0.6 | 1.4 |

Hashing the body is 0.02 ms at 4 KB and about 1.5 ms at 1 MB.

**What a network adds.** EXECUTED. A proxy held each message back; its measured round trip was 1.4 ms where 1 ms was asked for. A new 4 KB file on Postgres went from 14 to 40 ms today, and from 17 to 45 ms with its index rows. That is 17 to 19 round trips. INFERRED: each millisecond of round trip adds about 20 ms to a write, so a 2 ms network adds about 40 ms. Statements inside a call do not grow with the body.

**What a real disk adds.** Both engines waited for the disk at commit here: Postgres ran with `fsync` and `synchronous_commit` on (EXECUTED, `SHOW`), and vfs sets SQLite's `synchronous` to `FULL` (READ, `src/vfs/storage/backends/database/dialects.py:483`). A write commits once, so a slow disk adds one flush, INFERRED 1 to 10 ms.

### 3.1 What dominates past the small sizes

The splitter. EXECUTED, both engines alike, processor time:

| Body | Grammar splitter, Markdown | Plain splitter | Words |
|---|---|---|---|
| 100 KB | 23 to 30 ms | 3 ms | 6 to 8 ms |
| 1 MB | 226 to 325 ms | 30 to 37 ms | 45 to 62 ms |
| 2 MB | 460 to 475 ms | 60 to 81 ms | 85 to 120 ms |

- **The words are counted in Python in the prototype.** A Rust kernel would take most of that away. INFERRED.
- **The signature is not in these times.** The prototype stored bytes of the right size. Study 08 puts a Rust signature near 0.3 ms at 100 KB, so about 6 ms at 2 MB. INFERRED.
- **Large repository text often skips all this.** A body with over 20,000 distinct three-character runs, or over 2 MiB, is not indexed (READ, `indexing.py:843`). Mixed Markdown of 2 MB and mixed Python of 1 MB were refused by that gate. The bodies timed above repeat a 200 KB text so that they pass it.

**The largest write that fits.** "Fits" means p95 under 0.5 s on this machine when it was quiet.

| | Grammar splitter always | Plain splitter past 256 KB |
|---|---|---|
| One file, both engines | about 1 MB, with nothing to spare | the 2 MiB gate; p95 239 to 386 ms at 2 MB |
| A batch, both engines | about 100 files of 9 KB; p95 263 to 321 ms. 200 files miss: p95 550 to 700 ms | the same |

The 1 MB figure has no margin. On the busy machine the same calls had a p95 of 365 to 623 ms (`results/busy/`). With the grammar splitter 0.5 MB is the prudent figure, INFERRED. With the bound, 2 MB stayed under 0.45 s even when the machine was busy.

**So the split is bounded, not skipped.** Past 256 KB the plain splitter cuts at blank lines and line ends. It keeps line numbers. It loses only the boundaries of functions and headings. The threshold must be part of the splitter's generation stamp, or a refresh would cut the file differently and embed it again.

**An edit or an append splits inside its transaction.** The new body is known only there (READ, `backend.py:949`, `writes.py:319`). At 1 MB with the grammar splitter that holds SQLite's one write lock for about 300 ms. A write of a whole body splits before the transaction. An edit should do the same: read the body, make the edit, split, then open the transaction and use the result only if the body's hash still matches. INFERRED; not built.

## 4. Bringing vectors without waiting

### 4.1 The mechanisms

- **Wait, then cancel.** The write waits up to what is left of its half second. Then it cancels the request.
- **Wait, then leave it running.** The same, but the request lives on after the write returns.
- **One task a write.** The write returns at once and starts a task for its own chunks.
- **One owner.** The write returns at once and hands its entry id to one bounded object, which has at most four requests in flight and never two for the same file.
- **The host runs it.** The write returns and says what is pending. The host calls a verb.
- **The next write carries it.** Each write first embeds what earlier writes left, under its own bound.
- **A search carries it.** Each search first embeds what is pending.

### 4.2 Replayed over the same writes

EXECUTED (`s3_mechanisms.py`). Virtual time, no database, 14 writes a second for ten minutes, one write in three an edit of a recent file, 1 to 6 new chunks a write. **The provider's times are an assumption.** They are log-normal with p50 / p99 of 0.1 / 1 s (fast), 0.2 / 2 s (middle) and 0.3 / 3 s (slow). No published figures could be read from this environment. An outage is five minutes in which each request hangs. A refusal is one minute in which each request is rejected. A write is *served* when each chunk it made has a vector or was replaced by a later edit. The write's own work is set at 40 ms.

Shares of writes served, in percent: before the write returned / within 1 s / within 5 s / only by the next refresh.

| Mechanism | Fast | Middle | Slow | Outage | Refused for a minute |
|---|---|---|---|---|---|
| refresh only (today) | 0 / 1 / 3 / 76 | same | same | same | same |
| wait, then cancel | 92 / 92 / 92 / 6 | 76 / 76 / 77 / 17 | 62 / 62 / 63 / 27 | 38 / 38 / 40 / 46 | 68 / 68 / 69 / 23 |
| wait, then leave it | 92 / 99 / 100 / 0 | 76 / 94 / 99.9 / 0 | 62 / 88 / 99.8 / 0 | 38 / 47 / 51 / 38 | 68 / 85 / 90 / 7 |
| one task a write | 0 / 99 / 100 / 0 | 0 / 94 / 99.9 / 0 | 0 / 88 / 99.8 / 0 | 0 / 47 / 51 / 38 | 0 / 85 / 90 / 7 |
| **one owner, four lanes** | 0 / 99 / 100 / 0 | 0 / 94 / 99.9 / 0 | 0 / 86 / 99.7 / 0 | 0 / 43 / 48 / 0 | 0 / 82 / 88 / 0 |
| the next write carries it | 38 / 100 / 100 / 0 | 48 / 100 / 100 / 0 | 51 / 99.9 / 100 / 0 | 23 / 47 / 48 / 0 | 43 / 89 / 90 / 0 |
| a search carries it | 0 / 99 / 99.9 / 0.1 | 0 / 97 / 99.9 / 0.1 | 0 / 96 / 99.9 / 0.1 | 0 / 43 / 46 / 0.1 | 0 / 87 / 90 / 0.1 |

The 76% for "refresh only" is not 100% because the rest were replaced by a later edit first. The host's verb equals "one owner" when the host calls it after each write, and "refresh only" when it never does. INFERRED. At 1.7 writes a second the owner's shares barely move. The two that lean on later calls drop to 57 to 72% and 35 to 45% within 1 s, because the next call comes too late.

Cost, middle provider at 14 writes a second:

| Mechanism | Write p50 / p99, ms | Requests a write | Tokens wasted | Most requests at once, clear / outage |
|---|---|---|---|---|
| refresh only | 40 / 40 | 0 | 0 | 0 |
| wait, then cancel | 255 / 450 | 1.0 | 24% | 14 / 16 |
| wait, then leave it | 255 / 450 | 1.0 | 0.3% | 16 / 169 |
| one task a write | 40 / 40 | 1.0 | 0.3% | 16 / 169 |
| **one owner** | 40 / 40 | 0.70 | 0.3% | 4 / 4 |
| the next write carries it | 255 / 450 | 1.0 | 68% | 15 / 16 |
| a search carries it | 40 / 40, but a search waits 216 / 2,000 | 0.40 | 53% | 8 / 22 |

- **No connection to the database is held in any of them.** The text is read, the connection given back, and the request made.
- **A day's cost.** INFERRED from the prototype's 3.4 chunks a write and about 375 tokens a chunk: 50,000 to 100,000 writes send about 65 to 130 million tokens. A refresh would send nearly the same. The owner adds requests, not tokens: at most one a write, fewer at a peak.
- **In an outage the owner held 3,046 waiting ids and four requests at most.** One task a write held 169 requests, each to its own timeout, then gave the writes up to refresh.

### 4.3 For and against

| Mechanism | For | Against | The ruling, as worded |
|---|---|---|---|
| wait, then cancel | nothing outlives the call; most writes return complete | slows every write; wastes a quarter of the tokens; an outage makes each write 0.45 s | allowed |
| wait, then leave it | as above, and little waste | the same slow write, and an unowned task | needs a change |
| one task a write | simple, fast write | no bound in an outage; two edits of a file send the same text twice | needs a change |
| **one owner** | fast write; bounded; one request a file at a time; needs no later call | an object with a life of its own; `close()` must know it | needs a change |
| the host runs the verb | nothing runs that the host did not ask for; testable | each host must write the owner itself, or its files stay pending | allowed |
| the next write carries it | no owner | makes a stranger's write wait; bad on a quiet mount; the last file waits for ever | allowed |
| a search carries it | allowed; a quiet mount costs nothing | the asker waits; on SQLite a search takes the write lock to store what it made | allowed ("at read time") |

## 5. What the ruling says

**The words.** Two texts carry it.

- The accepted record: "**Storage owns no background work.** Binding beyond this decision: reapers, derivations, and propagation run inside explicit verbs (reindex/admin family) or at read time — never a daemon, thread, or timer owned by a backend." READ (`tests/fixtures/ranking/vfs_native/corpus/context/decisions/013-per-entry-revisions.md:112-116`; the record itself is now only in history and in this fixture). The same record says "anything periodic must live in an explicit verb, never a daemon or flusher" (`:48-50`).
- The memo it came from. It weighed "an in-process accumulator + background flusher in the MCP server" and resolved: "storage owns no background work — (a) is off the table, for the parent bump and everywhere else". READ (`context/research/2026-07-17-write-path-prior-art-and-scaling.md:108-110`).

**The reasons given.** A flusher "requires a place for the background task and crash-recovery semantics" (the same memo). And work run by a verb can be tested (`context/research/2026-07-22-control-plane-data-plane-prior-art.md:183`).

**What it covers.** Deriving vectors and renderings is a derivation, so it is covered by name. A verb is allowed. Work at read time is allowed. A task, thread or timer owned by a backend is forbidden. A task owned by the file system or by the MCP server is outside the record's words ("owned by a backend") but inside the memo's ("in the MCP server", "everywhere else"). **So any task that vfs starts by itself needs the ruling changed or read narrowly. That is not assumed here.**

**What the tree already does.** Three later pieces run such work. READ.

- The SQLite engine host starts one task after a write to gather planner statistics (`engine.py:390`). A backend's own object owns it, so by the letter it is an exception already.
- The kernel store has one task that writes buffered rows behind the call that made them (`src/vfs/kernel_store/behind.py:146`). The file system owns it.
- The MCP server tracks running writes and waits for them at shutdown (`src/vfs/mcp/serve.py:719`).

**Do the reasons hold here?** The need for a crash story is met without new machinery. A chunk with no vector says so in its own row, committed with the write. A lost task loses nothing. The need for a home and for tests remains, and section 6 answers both: the work is a verb, and the owner only decides when to call it.

## 6. The recommended mechanism

Three layers. Each works without the next.

### 6.1 The write

1. Before the transaction: hash, gate, split (plain past 256 KB), count words, make the signature.
2. In the transaction: today's rows, then chunk rows by study 06's rule that keeps a row whose text hash is unchanged, then the fresh row. The entry is marked chunked.
3. Commit. Hand the owner the entry ids that hold a chunk with no vector, and the ids of new binaries. This is a dictionary insert. It cannot wait or fail.
4. Return. The answer holds one `info` record when something is pending: `kind` `unavailable`, `data` `{"reason": "pending_vectors", "files": 3, "chunks": 11}`, and one with `pending_rendering` for binaries. The write still succeeded, and the record says so.

A caller's cancellation before the commit leaves nothing. After the commit it leaves a stored file whose ids the owner has, if the hand-over is the first thing after the commit.

### 6.2 The verb

`settle(entries, *, timeout)` on the storage, beside `refresh` and `rebuild`, as an optional protocol method. It answers a `Maintenance` with the `embedding` and `rendering` reports that exist today. The existing `_embed_step(entries=…)` already fills only named entries (READ, `maintenance.py:753`); the new part is running it without the index lease.

1. Read the named entries' chunks where `embedding IS NULL`, in a short read. Give the connection back.
2. Take what the vector cache holds by text hash. Send the rest, one request where it fits, with a timeout of 10 s.
3. Check the mount's vector model once, in a small transaction of its own, then hold a shared lock on that row while landing. Study 06 measured why: without it 19 of 20 first landings deadlocked on Postgres.
4. Land in one short transaction with this guard: `WHERE id = :chunk AND content_hash = :hash AND embedding IS NULL`.

**The guard on the text.** A chunk row's text never changes under its id; an edit deletes the row and inserts another. So the id alone is enough today. The hash makes it hold if that rule is ever broken. A landing that finds its row gone updates nothing.

### 6.3 The owner

One object for each file system, not for each backend. It holds entry ids, never text.

| Bound | Value | Why |
|---|---|---|
| waiting ids | 10,000; more are dropped and left to refresh | about 1 MB, INFERRED; five minutes at 14 a second is 4,200 |
| requests in flight | 4 (`EMBED_CONCURRENCY` today) | enough for 14 writes a second at 0.3 s, at most 4 connections to the provider |
| ids in one request | 32 | the backlog after an outage leaves in a few seconds |
| requests for one file | 1 at a time | ten quick edits become a few requests, and no text is sent twice at once |
| pause after a failure | 1 s, doubling to 15 s, one probe at a time | an outage costs one hanging request at a time |

- **No timer and no loop.** A task exists only while ids wait. During a pause it sleeps once.
- **Errors.** The owner catches every one. The last failure and the count go on the next mutating answer, as the planner task's advisories do.
- **`close()` cancels and does not wait for the provider.** It then waits only for the cancelled tasks to end. It must run before the storage closes.
- **A process that dies or freezes** loses only the list of ids.
- **SQLite's write lock** is held for the landing alone, one short transaction a request.
- **A serverless host** that freezes after each answer gets no work done after it. It should call the verb itself, or accept refresh.

### 6.4 The refresh, as the safety net

**Today's refresh would not catch these files.** EXECUTED (`s4_prototype.py races`): 83 chunks were left with no vector by a close in an outage. A refresh succeeded and left all 83. A rebuild filled them. The cause is that a refresh embeds only the entries its own chunk pass split (READ, `maintenance.py:697`), and these were split by the write. So refresh must look for `embedding IS NULL` itself, through study 06's partial index, up to a page limit a pass. Without this change the mechanism has no safety net short of a rebuild.

### 6.5 Pending vectors in a search

EXECUTED (`s2_fusion_rules.py`). The real search ran, and each rule was applied to the hits of its two legs. The first test is the tree's 200 judged documents and 40 queries, with 25 documents pending at a time, each once. The score is nDCG@10, where 1 is a perfect first ten. The second is 60 uploads into 5,000 files, asked for by one of their lines or by five of their words. **The hashing provider knows words, not meanings, so these figures favour words.**

| What a pending file gets on the vector side | nDCG@10 | Best document pending: in the first ten | Upload asked by a line: first ten | By five words: first ten |
|---|---|---|---|---|
| zero (today) | 0.667 | 22% | 18% | 15% |
| its word score | 0.701 | 73% | 85% | 88% |
| the vector list's lowest score | 0.704 | 78% | 87% | 93% |
| the list's middle score | 0.707 | 79% | 90% | 93% |
| the mean of its five nearest by words | 0.708 | 79% | 90% | 93% |
| the score at its own word rank | 0.709 | 83% | 90% | 93% |
| **the lowest score, for every file missing from the list** | **0.742** | 76% | 82% | 67% |
| *vectors stored, today's rule* | 0.696 | 73% | 78% | 32% |
| ***vectors stored, the lowest score for every missing file*** | **0.745** | 78% | 83% | 68% |

- **Any rule but zero mends the pending file.** They differ by less than this test can tell.
- **None of them hurts the others.** The best document stayed in the first ten 79% of the time for files that were not pending, under each rule for pending files alone. Under the bold rule it rose to 86%.
- **The zero is wrong for settled files too.** The vector list stops at 100 chunks (READ, `search.py:168`). A file just past its end scores zero, as if it were unrelated. In the load runs, uploads whose vectors were all stored still often missed the first ten.
- **A rule for pending files alone makes them sink when their vectors arrive**: 93% to 32% in the last column. The bold rule moves by one point.

**Recommended: the lowest score of the list, for every file missing from it.** It needs no knowledge of what is pending. Repeat the test with a real embedder first, since it changes every fused search.

Two more changes to search:

- **Say what is pending.** One `info` record, `{"reason": "pending_vectors", "files": 3, "exact": true}`, counted through the partial index over files in scope that the caller may read. Today no answer marks such a file (READ, `src/vfs/storage/protocol.py:1026-1031`). `grep` should also carry the `pending_rendering` record; today only `search` does. EXECUTED (`s5`).
- **Bound the query's own embedding.** A search embeds its query first and waits up to the whole search wall, 10 s by default (READ, `embed.py:721`, `deadline.py:38`). EXECUTED: with a 30 s wall, searches begun in an outage took 17 s on average on Postgres. A bound near 1 or 2 s, then words alone with a record, would keep an outage from stalling every search.

**Should a search embed what is pending?** Not by default. It would help the reader who asks 100 ms after an upload. It also makes the reader wait, doubles tokens when searches overlap, and gives a read a write to do.

## 7. The prototype

EXECUTED (`s4_prototype.py load`). The live tree, wrapped in one process. 2,000 indexed files. Eight writers at 14 writes a second together for 45 s, four in ten of them appends, files up to 27 KB. Four readers. A refresh before each run. "Left" stores no vectors. The provider's times are section 4's.

**Postgres**, about 560 writes a run, load about 1:

| Run | Write p50 / p95 / p99, ms | Vectors stored after, p50 / p95 / p99 | Within 1 s / 5 s |
|---|---|---|---|
| middle, left, first and second | 22 / 52 / 73 and 23 / 79 / 151 | never | 0 |
| middle, settled, first and second | 23 / 64 / 122 and 28 / 106 / 191 | 0.31 / 1.1 / 2.2 s and 0.31 / 1.4 / 2.6 s | 93% / 100% and 91% / 99.6% |
| fast, settled | 31 / 114 / 183 | 0.17 / 0.58 / 1.1 s | 99% / 100% |
| slow, settled | 28 / 96 / 169 | 0.47 / 2.0 / 3.9 s | 83% / 99% |
| outage for half the run | 24 / 80 / 246 | 22 / 41 / 43 s | 24% / 25% |
| refused for half the run | 30 / 103 / 169 | 6 / 26 / 28 s | 35% / 44% |

**SQLite**, 293 to 497 writes a run, load 1.3 to 2.8:

| Run | Write p50 / p95 / p99, ms | Vectors stored after, p50 / p95 | Within 1 s / 5 s |
|---|---|---|---|
| middle, left, first and second | 47 / 956 / 1,942 and 289 / 2,177 / 3,675 | never | 0 |
| middle, settled, first and second | 74 / 1,245 / 2,533 and 153 / 1,674 / 2,728 | 0.56 / 2.7 s and 0.70 / 4.3 s | 71% / 99% and 56% / 98% |
| fast, settled | 90 / 1,337 / 3,182 | 0.41 / 3.7 s | 67% / 98% |
| slow, settled | 148 / 2,984 / 4,707 | 1.2 / 8.8 s | 45% / 83% |
| outage for half the run | 31 / 799 / 2,034 | 45 / 54 s | 24% / 28% |
| refused for half the run | 379 / 2,416 / 3,464 | 15 / 35 s | 17% / 32% |

- **On Postgres the owner may cost a little.** Its p95 was 12 to 28 ms higher in each pair. The two "left" runs differ from each other by as much.
- **On SQLite the owner's cost cannot be seen.** The two "left" runs differ by more than any pair does.
- **Why SQLite's tail is long.** EXECUTED (`s7_sqlite_tail.py`): in the same mix with no vectors, 62 to 76% of a write's mean time was spent opening its transaction. That is the wait for the one write lock, with the wait for a connection in it; the two were not told apart. The same writers with no search beside them had a p95 of 57 ms, and with two light searchers 61 ms (`s6_who_blocks.py`). Beside long searches the largest write was 751 ms. A search of one line of common words takes 1.2 s alone on SQLite, nearly all of it reading rows.
- **Work.** Postgres ran 16,544 to 16,653 statements with the owner and 14,681 to 14,730 without: about 13% more, or 4.4 for each request. Each landing updates one row a chunk.
- **What a reader saw.** Every upload asked for at 0.1, 1 and 5 s was found by `grep` and stood in the BM25 leg, on both engines, in every run, outage included. On Postgres with the middle provider, 69 of 100 had all vectors when the first ask's search had ended, 90 of 100 at the 1 s ask, 97 of 100 at the 5 s ask.
- **Nothing was lost or crossed.** After all eight runs each stored chunk was compared with a fresh split of its file, and each vector with a fresh embedding of its chunk. SQLite: 1,798 files, 9,166 chunks. Postgres: 2,644 files, 13,625 chunks. No file differed and no vector belonged to another text. The chunks with no vector are those of the two runs that stored none.

**Races.** EXECUTED (`s4_prototype.py races`), the same counts on both engines unless given.

| Test | Result |
|---|---|
| one 100 KB file, ten edits in thirty seconds | 61 chunks at first; the ten edits replaced 16 and sent exactly 16 texts in 10 requests; none pending at the end |
| one file rewritten 150 times, 60 ms apart, between three bodies, slow provider, with 30 extra passes that ignore the one-a-file rule | 332 and 395 vectors came back, most for chunks already gone; the final file had all its vectors and none of another text |
| `close()` with the provider hanging and 20 files pending | returned in under 0.5 ms; 83 chunks left with no vector |
| process killed with requests in flight | 5 files, 14 chunks pending; the next process filled all 14 |

## 8. Rendering

**At once.** The write stores the bytes, the name, the type and `render_status` `pending`. It took 24 to 28 ms for a 1 MB PDF. `ls` and `glob` name the file at once. `grep` and `search` cannot find its text.

**Soon after.** The owner has a second queue for binaries, with its own pool, two at a time, one file a pass:

1. Read the bytes. Render outside any transaction. Split the text, count its words.
2. In one short transaction: land the text through the tree's own guard, which requires that the bytes' hash still stands (READ, `render.py:357-367`), then the chunks, the fresh row and the stamps. `grep` and BM25 find it from this commit.
3. Hand the entry to the vector queue.

EXECUTED (`s5_binaries_and_table.py`). The chain ran on both engines, and `grep` found every file after it.

**Render time.** EXECUTED (`s5 render`), the bundled renderers, generated samples, best of three, load 6.4.

| Sample | Bytes | Text | Render |
|---|---|---|---|
| PDF, 1 / 5 / 20 dense pages | 3 / 16 / 62 KB | 4 / 20 / 82 KB | 17 / 54 / 204 ms |
| PDF, 50 / 100 / 300 dense pages | 155 / 310 / 929 KB | 205 / 410 / 1,229 KB | 0.55 / 1.4 / 4.4 s |
| PDF with 1 MB of pictures, 1 / 20 / 50 pages | 1.0 to 1.2 MB | 4 / 82 / 205 KB | 12 / 216 / 557 ms |
| Word, 10 KB / 100 KB / 1 MB of text | 41 / 72 / 383 KB | the same | 10 / 16 / 42 ms |
| slides, 10 / 50 / 200 | 39 / 83 / 253 KB | 5 / 27 / 108 KB | 9 / 28 / 96 ms |
| sheet, 100 / 1,000 / 10,000 rows | 9 / 47 / 438 KB | 8 / 85 / 905 KB | 10 / 72 / 724 ms |

- **Pages decide, not bytes.** A dense PDF page takes about 11 ms. Pictures cost almost nothing.
- **A write cannot wait for this.** A 50-page PDF passes half a second by itself.
- **A render in a thread slows its neighbours.** It holds Python's one interpreter lock in turns. The first `glob` and `ls` after a PDF upload took 284 ms on SQLite and 120 ms on Postgres, against 33 and 27 ms after a text upload. The longest stall of the event loop was 154 ms with a 300-page PDF in a thread, and 7 ms with it in a process.
- **So render in a process, if a process may be started.** A process can also be killed at its deadline, which a thread cannot. That is a choice, in section 10.

## 9. What a caller sees

EXECUTED (`s5_binaries_and_table.py`). One caller, 2,000 indexed files, load about 1. The provider's delay is fixed: 200 ms for p50 and 2 s for p99. Milliseconds from the start of the write, SQLite / Postgres, medians of 20 calls, 8 at p99 and 5 in the outage. The renderer ran in a thread. "At the return" means that the rows are in the write's own commit, and the first call after it found the file.

| | Write returns | `ls`, `glob` | `grep`, BM25 | Vectors, provider at p50 | at p99 | outage |
|---|---|---|---|---|---|---|
| (i) 4 KB text | 25 / 26 | at the return | at the return | 250 / 251 | 2,052 / 2,046 | after it ends |
| (ii) 100 KB Markdown | 54 / 69 | at the return | at the return | 301 / 359 | 2,114 / 2,166 | after it ends |
| (iii) 1 MB PDF, 20 pages | 24 / 28 | at the return | 364 / 367 | 584 / 665 | 2,396 / 2,461 | after it ends |
| (iv) 20 mixed documents | 50 / 52 | at the return | texts at the return; the last binary at 673 / 534 | the last at 881 / 795 | 4,114 / 4,283 | after it ends |

- Row (iv) is ten texts, four PDFs, three Word files, two slide decks and one sheet. A real call may hold longer PDFs: add 11 ms a dense page, shared over two renders at a time.
- Row (iv) at p99 is two provider trips. The four lanes were taken, so the last binaries waited for one.
- After an outage the owner's next probe comes within 15 s and the backlog leaves in seconds. In section 7's outage runs the last vector was stored 11 and 39 s after the last write.
- A search also embeds its own query, one provider trip, before it reads. So a search sent as soon as a write returns often reads after the vectors are stored. That is luck, not a promise.

**What the answers say.**

| State | The write | `grep` | `search` |
|---|---|---|---|
| all stored | nothing | nothing | nothing |
| vectors pending | `info`: `pending_vectors`, files and chunks | nothing; it is complete | `info`: `pending_vectors`, "3 files in scope are ranked by their words alone; their vectors are being made" |
| binaries pending | `info`: `pending_rendering`, files | `warning`: `pending_rendering`, "3 files are still being read and were not searched" (new) | the same warning (exists today) |
| provider down | as vectors pending | nothing | `pending_vectors`, and a record that the query itself was not embedded |
| rendering failed | not known yet | nothing | nothing; `stat` holds the status |

"Still being read" is true only where an owner runs. Without one the text must say "run refresh", as it does today.

## 10. Choices left for the owner

1. **May vfs start this work by itself?** Three ways. (a) Yes, in the file system, one bounded owner: recommended. It needs the ruling restated, for example: "Storage owns no background work. A file system may own a bounded, untimed task that runs an explicit verb, where losing the task loses nothing that refresh does not find." (b) Only in `vfs serve`, with library users calling the verb. The memo's words forbid that place too. (c) No. Then the verb exists, each host calls it, and a write may offer a bounded wait of its own. A caller whose host does nothing keeps today's gap for vectors and for every PDF.
2. **On by default?** Recommended on where an embedder is configured. It moves token spending from the operator's schedule to the time of the write. It also sends requests that nobody scheduled, though a refresh would send nearly the same text.
3. **The size at which the plain splitter takes over.** 256 KB is proposed. 512 KB would put the largest grammar split near 120 to 160 ms, INFERRED.
4. **The fusion rule for a file missing from the vector list.** It changes all fused answers, not only fresh ones.
5. **Rendering in a separate process**, or in a thread with its stalls.
6. **SQLite's tail.** Is half a second a promise there under concurrent searches? It is not kept today, and this design does not change that.
7. **What a batch above about 100 files should do.** It misses half a second on splitting alone. Letting it run longer is recommended, since a batch is not the interactive write the limit is about.

## 11. The strongest argument against

**The mechanism makes freshness depend on a process staying alive, and does it in the case that hurts most quietly.** On a host that freezes or restarts after each answer, no vector is stored until the next refresh. All answers still look healthy apart from an `info` record that an agent may ignore. A bounded wait has no such failure: what it stored is stored when the write returns, and it needs no change to the ruling. For a mount with 1.7 writes a second and a fast provider it would serve 92% of writes before they return, within the half second.

Why it is still not recommended: it spends that half second on each write, including the thousands whose file nobody searches for in the next second. A write at 250 to 450 ms is what the new limit was set to avoid. It fails harder when the provider is slow. And it does nothing for a PDF of 50 pages. A host that cannot keep a process alive can call `settle` and wait, which is the same thing by choice.

A second argument: two texts of the ruling forbid it, and three exceptions exist already. Each was small and reasonable. A fourth makes the ruling a formality unless it is restated with a test that can fail. The proposed wording has one: losing the task must lose nothing that refresh does not find.

## 12. Not checked

- **A real provider.** All request times are assumed, and the hashing provider has no meaning in its vectors. The fusion result most needs a real embedder.
- **A real network and disk.** A proxy delayed the messages. No remote server was used.
- **Several processes on one Postgres database.** Two owners may embed the same chunk when a file is edited through both. The guard keeps the result right; the waste was not measured.
- **The new rows on the live corpus size.** The largest test held 5,000 files. The vector index's landing cost at 100 million chunks is unknown. These runs used 256 dimensions; a real provider has four to twelve times as many.
- **The records.** `pending_vectors` was designed, not built. Its count under partial rights was not measured.
- **Splitting an edit before its transaction**, and the Rust kernel for words and signature.
- **`settle` as a public verb**: its rights, its name, and whether it belongs on the file system as well as the storage.
- **Moves, deletes and copies while a file is pending.** A deleted file's vector would land on a trashed entry's chunk, which is harmless. INFERRED.
- **SQLite's wait**: the write lock and the connection pool were not told apart.
- **An encrypted, broken or hostile PDF in the owner.** The renderer's own limits were not tested here.
- **The first runs shared the machine.** Section 7's races, the render table and `results/busy/` were taken at loads of 4 to 9. Their counts stand; their times are high.
